import base64
import os
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.api.deps import get_current_user
from app.collector.config import Settings
from app.collector.registry import commands
from app.collector.ssh import SSHError, SSHResult, SSHTimeoutError
from app.db.base import Base
from app.db.session import build_engine, get_db
from app.main import create_app
from app.models.assets import (
    Cluster,
    CollectPolicy,
    CollectRun,
    CollectRunItem,
    Node,
)
from app.models.metrics import (
    CpuMetric,
    CustomCollectOutput,
    FsMetric,
    KernelEvent,
    RaidController,
    RaidPd,
)
from app.models.risk import RiskEvent, RiskRule
from app.models.system import SysUser
from app.services.collection import collect_node
from app.tasks.collector import _collect_due_nodes, _run_tick

LSCPU = """Architecture: x86_64
CPU(s): 4
On-line CPU(s) list: 0-3
"""
MVCLI_PD = """Adapter 0 -- Physical Disk Information
================================================
Adapter: 0
PD ID: 0
Size: 1.819 TB
Media Type: HDD
State: Online
Model: ST2000NM0001
Serial Number: ABC123
Firmware: SN04
Total # of PD: 1
"""


class FakeSSHSession:
    def __init__(self, outputs=None, error=None):
        self.outputs = outputs or {}
        self.error = error
        self.calls = []

    def __call__(self, *args, **kwargs):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, command):
        self.calls.append(command)
        if self.error is not None:
            raise self.error
        return SSHResult(
            stdout=self.outputs[command.key].encode(),
            exit_code=0,
            duration_ms=1,
            truncated=False,
        )


class CollectionTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.engine = build_engine(
            f"sqlite:///{Path(self.directory.name).as_posix()}/test.db"
        )
        Base.metadata.create_all(self.engine)
        self.sessions = sessionmaker(self.engine, expire_on_commit=False)
        with self.sessions() as db:
            db.add(
                SysUser(
                    id=1,
                    username="test",
                    password_hash="unit-test",
                    role="admin",
                    status=True,
                )
            )
            db.commit()
        application = create_app()

        def override_db():
            with self.sessions() as session:
                yield session

        application.dependency_overrides[get_db] = override_db
        application.dependency_overrides[get_current_user] = lambda: {
            "sub": 1,
            "username": "test",
            "role": "admin",
        }
        self.client = TestClient(application)
        self.env = patch.dict(
            os.environ,
            {
                "SMARTOPS_CREDENTIAL_KEY_ID": "unit-test",
                "SMARTOPS_CREDENTIAL_KEY": base64.b64encode(b"k" * 32).decode(),
                "SMARTOPS_COLLECTOR_CONFIG": "",
            },
        )
        self.env.start()
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.env.stop()
        self.engine.dispose()
        self.directory.cleanup()

    def cluster(self, code="cluster-1"):
        response = self.client.post(
            "/clusters", json={"cluster_code": code, "name": code}
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["id"]

    def policy(self, cluster_id, items=None, **extra):
        scope_type = extra.pop("scope_type", "cluster")
        scope_id = extra.pop("scope_id", cluster_id)
        with self.sessions() as db:
            policy = CollectPolicy(
                name=f"policy-{cluster_id}",
                scope_type=scope_type,
                scope_id=scope_id,
                items_json=(
                    {
                        command.key: command.key == "lscpu"
                        for command in commands(Settings())
                    }
                    if items is None
                    else items
                ),
                **extra,
            )
            db.add(policy)
            db.commit()
            return policy.id

    def node(self, cluster_id, policy_id=None, credential=True, **extra):
        payload = {
            "cluster_id": cluster_id,
            "hostname": "server-1",
            "ip": "192.0.2.1",
            "ssh_user": "root",
            **extra,
        }
        if policy_id is not None:
            payload["collect_policy_id"] = policy_id
        if credential:
            payload["credential"] = {"auth_type": "password", "secret": "test-only"}
        response = self.client.post("/nodes", json=payload)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["id"]

    def collect(self, node_id):
        return self.client.post(f"/nodes/{node_id}/collect")

    def test_manual_collection_success_persists_metrics_and_evidence(self):
        cid = self.cluster()
        pid = self.policy(cid)
        node_id = self.node(cid, pid)
        fake = FakeSSHSession({"lscpu": LSCPU})
        with patch("app.services.collection.SSHSession", fake):
            response = self.collect(node_id)
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["status"], "success")
        self.assertEqual(
            (body["items_total"], body["items_success"], body["items_failed"]),
            (1, 1, 0),
        )
        self.assertIsNone(body["error_code"])
        self.assertEqual([command.key for command in fake.calls], ["lscpu"])
        self.assertEqual(fake.calls[0].text, "lscpu")
        with self.sessions() as db:
            metric = db.scalar(select(CpuMetric))
            self.assertIsNotNone(metric)
            self.assertEqual(metric.cpu_cores, 4)
            self.assertEqual(metric.node_id, node_id)
            item = db.scalar(select(CollectRunItem))
            self.assertEqual(item.command_key, "lscpu")
            self.assertEqual(item.parse_status, "success")
            self.assertEqual(item.exit_code, 0)
            self.assertEqual(len(item.stdout_sha256), 64)
            self.assertFalse(item.output_truncated)
            run = db.scalar(select(CollectRun))
            self.assertEqual(run.trigger_type, "manual")
            self.assertEqual(
                [entry["key"] for entry in run.policy_snapshot["commands"]],
                ["lscpu"],
            )
            node = db.get(Node, node_id)
            self.assertEqual(node.last_collect_status, "success")
            self.assertIsNotNone(node.last_collect_at)
        with patch("app.services.collection.SSHSession", fake):
            self.assertEqual(
                self.client.post(f"/api/v1/nodes/{node_id}/collect").status_code, 200
            )

    def test_manual_collection_persists_mvcli_pd_to_raid_tables(self):
        cid = self.cluster()
        settings = Settings(raid_tools=("mvcli",))
        items = {command.key: command.key == "mvcli" for command in commands(settings)}
        pid = self.policy(cid, items=items)
        node_id = self.node(cid, pid)
        fake = FakeSSHSession({"mvcli": MVCLI_PD})
        with (
            patch("app.services.collection.load_settings", return_value=settings),
            patch("app.services.collection.SSHSession", fake),
        ):
            response = self.collect(node_id)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([command.key for command in fake.calls], ["mvcli"])
        self.assertEqual(fake.calls[0].text, "mvcli info -o pd")
        with self.sessions() as db:
            controller = db.scalar(select(RaidController))
            self.assertIsNotNone(controller)
            self.assertEqual(controller.tool, "mvcli")
            self.assertEqual(controller.controller_index, 0)
            self.assertEqual(controller.node_id, node_id)
            self.assertEqual(controller.pd_count, 1)
            pd = db.scalar(select(RaidPd))
            self.assertIsNotNone(pd)
            self.assertEqual(pd.controller_id, controller.id)
            self.assertEqual(pd.pd_id, 0)
            self.assertEqual(pd.model, "ST2000NM0001")
            self.assertEqual(pd.serial, "ABC123")
            self.assertEqual(pd.media_type, "HDD")

    def test_disabled_cluster_and_policy_rejected_but_manual_ignores_schedule_flag(self):
        cid = self.cluster()
        pid = self.policy(cid)
        node_id = self.node(cid, pid, monitor_enabled=False)
        fake = FakeSSHSession({"lscpu": LSCPU})
        with patch("app.services.collection.SSHSession", fake):
            self.assertEqual(self.collect(node_id).status_code, 200)
        with self.sessions() as db:
            db.get(Cluster, cid).status = False
            db.commit()
        self.assertEqual(self.collect(node_id).status_code, 409)
        with self.sessions() as db:
            db.get(Cluster, cid).status = True
            db.commit()
        disabled_pid = self.policy(cid, enabled=False)
        disabled_node = self.node(cid, pid, ip="192.0.2.2")
        with self.sessions() as db:
            db.get(Node, disabled_node).collect_policy_id = disabled_pid
            db.commit()
        self.assertEqual(self.collect(disabled_node).status_code, 409)

    def test_custom_items_command_override_batch_and_outputs(self):
        cid = self.cluster()
        created = self.client.post(
            "/collect/custom-items",
            json={
                "name": "自定义回显",
                "category": "other",
                "description": "验证原文快照",
                "command_text": "echo custom-ok",
                "parser_key": "raw",
                "default_enabled": False,
            },
        )
        self.assertEqual(created.status_code, 201, created.text)
        item = created.json()
        key = item["key"]
        catalog = self.client.get("/collect/catalog").json()
        row = next(entry for entry in catalog if entry["key"] == key)
        self.assertEqual(row["source"], "custom")
        self.assertEqual(row["parser"], "raw")
        items = {command.key: command.key == "lscpu" for command in commands(Settings())}
        items[key] = True
        pid = self.policy(
            cid,
            items=items,
            command_overrides_json={"lscpu": "lscpu -V"},
        )
        node_id = self.node(cid, pid, monitor_enabled=False)
        preview = self.client.get(f"/nodes/{node_id}/collect-preview").json()
        self.assertTrue(preview["manual_allowed"])
        lscpu_item = next(entry for entry in preview["items"] if entry["key"] == "lscpu")
        self.assertEqual(lscpu_item["command_text"], "lscpu -V")
        invalid = self.client.put(
            f"/collect/policies/{pid}",
            json={
                "name": "bad-alert",
                "scope_type": "cluster",
                "scope_id": cid,
                "interval_sec": 300,
                "raid_interval_sec": 900,
                "kernel_interval_sec": 600,
                "timeout_sec": 20,
                "retry_times": 1,
                "items_json": {"lscpu": True},
                "alert_rules": [
                    {
                        "name": "bad",
                        "item_key": "lscpu",
                        "min_severity": "P1",
                        "keywords": "",
                        "only_new": True,
                        "enabled": True,
                    }
                ],
                "enabled": True,
            },
        )
        self.assertEqual(invalid.status_code, 422)
        updated = self.client.post(
            "/nodes/batch-update",
            json={"node_ids": [node_id], "monitor_enabled": True},
        )
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()["updated"], 1)
        with self.sessions() as db:
            self.assertTrue(db.get(Node, node_id).monitor_enabled)
        fake = FakeSSHSession({"lscpu": LSCPU, key: "custom-ok\n"})
        with patch("app.services.collection.SSHSession", fake):
            batch = self.client.post(
                "/nodes/batch-collect", json={"node_ids": [node_id]}
            )
        self.assertEqual(batch.status_code, 200, batch.text)
        self.assertEqual(batch.json()["success"], 1)
        with self.sessions() as db:
            output = db.scalar(select(CustomCollectOutput))
            self.assertIsNotNone(output)
            self.assertEqual(output.item_key, key)
            self.assertEqual(output.raw_text, "custom-ok\n")
        outputs = self.client.get(f"/nodes/{node_id}/custom-outputs")
        self.assertEqual(outputs.status_code, 200)
        self.assertEqual(outputs.json()["items"][0]["item_key"], key)
        deleted = self.client.delete(f"/collect/custom-items/{item['id']}")
        self.assertEqual(deleted.status_code, 200)
        with self.sessions() as db:
            policy = db.get(CollectPolicy, pid)
            self.assertNotIn(key, policy.items_json)

    def test_builtin_df_exclude_keywords_filters_overlay_records(self):
        cid = self.cluster()
        items = {command.key: command.key == "df -h" for command in commands(Settings())}
        pid = self.policy(cid, items=items)
        node_id = self.node(cid, pid, monitor_enabled=False)
        updated = self.client.put(
            "/collect/builtin-items/df%20-h",
            json={
                "name": "文件系统容量",
                "category": "filesystem",
                "description": "文件系统容量与使用率",
                "command_text": "df -hP",
                "default_enabled": True,
                "exclude_keywords": ["overlay", "docker"],
            },
        )
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()["exclude_keywords"], ["overlay", "docker"])
        preview = self.client.get(f"/nodes/{node_id}/collect-preview").json()
        df_item = next(entry for entry in preview["items"] if entry["key"] == "df -h")
        self.assertEqual(df_item["exclude_keywords"], ["overlay", "docker"])
        df_output = (
            "Filesystem Size Used Avail Use% Mounted on\n"
            "/dev/sda1 100G 20G 80G 20% /\n"
            "overlay 100G 30G 70G 30% /var/lib/docker/overlay2/abc/merged\n"
            "tmpfs 1G 0 1G 0% /run\n"
        )
        fake = FakeSSHSession({"df -h": df_output})
        with patch("app.services.collection.SSHSession", fake):
            response = self.collect(node_id)
        self.assertEqual(response.status_code, 200, response.text)
        with self.sessions() as db:
            mounts = [row.mount_point for row in db.scalars(select(FsMetric)).all()]
        self.assertEqual(sorted(mounts), ["/", "/run"])
        toggled = self.client.put(
            "/collect/builtin-items/df%20-h",
            json={
                "name": "文件系统容量",
                "category": "filesystem",
                "description": "文件系统容量与使用率",
                "command_text": "df -hP",
                "default_enabled": False,
            },
        )
        self.assertEqual(toggled.status_code, 200, toggled.text)
        self.assertEqual(toggled.json()["exclude_keywords"], ["overlay", "docker"])
        self.client.delete("/collect/builtin-items/df%20-h")

    def test_builtin_item_edit_region_scope_and_disabled_binding(self):
        for command_text in (
            "df -hP | grep -v docker",
            "lscpu | head -n 5",
            "systemctl status sshd --no-pager",
            "ipmitool sel elist",
            "smartctl -H /dev/sda",
            "lscpu -J",
        ):
            allowed = self.client.post(
                "/collect/custom-items",
                json={
                    "name": "允许的采集命令",
                    "category": "hardware",
                    "description": "开发阶段放开只读白名单与管道限制",
                    "command_text": command_text,
                    "parser_key": "raw",
                    "default_enabled": False,
                },
            )
            self.assertEqual(allowed.status_code, 201, allowed.text)
            self.client.delete(f"/collect/custom-items/{allowed.json()['id']}")
        too_long = self.client.post(
            "/collect/custom-items",
            json={
                "name": "超长命令",
                "category": "other",
                "description": "x",
                "command_text": "lscpu " + "a" * 520,
                "parser_key": "raw",
                "default_enabled": False,
            },
        )
        self.assertEqual(too_long.status_code, 422)
        control_char = self.client.post(
            "/collect/custom-items",
            json={
                "name": "控制字符命令",
                "category": "other",
                "description": "x",
                "command_text": "lscpu\x00",
                "parser_key": "raw",
                "default_enabled": False,
            },
        )
        self.assertEqual(control_char.status_code, 422)
        updated = self.client.put(
            "/collect/builtin-items/lscpu",
            json={
                "name": "CPU 基础信息（自定义）",
                "category": "cpu",
                "description": "只读 CPU 信息",
                "command_text": "lscpu -J",
                "default_enabled": False,
            },
        )
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertTrue(updated.json()["has_override"])
        self.assertEqual(updated.json()["command_text"], "lscpu -J")
        reset = self.client.delete("/collect/builtin-items/lscpu")
        self.assertEqual(reset.status_code, 200, reset.text)
        self.assertFalse(reset.json()["has_override"])
        self.assertEqual(reset.json()["command_text"], "lscpu")
        complex_command = next(
            command.text
            for command in commands(Settings())
            if command.key == "proc_stat"
        )
        renamed = self.client.put(
            "/collect/builtin-items/proc_stat",
            json={
                "name": "CPU 使用率（已重命名）",
                "category": "cpu",
                "description": "保留内置只读脚本，仅调整名称",
                "command_text": complex_command,
                "default_enabled": True,
            },
        )
        self.assertEqual(renamed.status_code, 200, renamed.text)
        self.assertEqual(renamed.json()["label"], "CPU 使用率（已重命名）")
        self.assertEqual(renamed.json()["command_text"], complex_command)
        self.client.delete("/collect/builtin-items/proc_stat")

        cluster = self.client.post(
            "/clusters",
            json={
                "cluster_code": "region-cluster",
                "name": "区域集群",
                "region": "无锡",
            },
        )
        self.assertEqual(cluster.status_code, 201, cluster.text)
        region_cluster_id = cluster.json()["id"]
        region_pid = self.policy(
            region_cluster_id,
            scope_type="region",
            scope_id=None,
            scope_region="无锡",
        )
        region_node = self.node(region_cluster_id, None, ip="192.0.2.11")
        preview = self.client.get(f"/nodes/{region_node}/collect-preview").json()
        self.assertEqual(preview["policy_id"], region_pid)
        self.assertIn("区域", preview["policy_scope_label"])
        region_payload = {
            "name": "重复区域模板",
            "scope_type": "region",
            "scope_region": "无锡",
            "items_json": {},
        }
        self.assertEqual(
            self.client.post("/collect/policies", json=region_payload).status_code,
            409,
        )
        region_payload["scope_region"] = "不存在的区域"
        self.assertEqual(
            self.client.post("/collect/policies", json=region_payload).status_code,
            422,
        )
        disabled_pid = self.policy(region_cluster_id, enabled=False)
        with self.sessions() as db:
            db.get(Node, region_node).collect_policy_id = disabled_pid
            db.commit()
        rejected = self.client.post(
            "/nodes/batch-update",
            json={"node_ids": [region_node], "collect_policy_id": disabled_pid},
        )
        self.assertEqual(rejected.status_code, 422)
        with self.sessions() as db:
            db.get(Node, region_node).collect_policy_id = None
            db.commit()
        invalid_create = self.client.post(
            "/nodes",
            json={
                "cluster_id": region_cluster_id,
                "hostname": "server-disabled",
                "ip": "192.0.2.12",
                "ssh_user": "root",
                "collect_policy_id": disabled_pid,
                "credential": {"auth_type": "password", "secret": "test-only"},
            },
        )
        self.assertEqual(invalid_create.status_code, 422)

    def test_template_alert_only_new_baseline_and_new_events(self):
        cid = self.cluster()
        rule = {
            "id": "rule-1",
            "name": "系统日志新事件",
            "item_key": "journal_err",
            "min_severity": "P3",
            "keywords": "",
            "only_new": True,
            "enabled": True,
        }
        pid = self.policy(
            cid,
            items={
                command.key: command.key == "journal_err"
                for command in commands(Settings())
            },
            alert_rules_json=[rule],
        )
        node_id = self.node(cid, pid)
        line_a = "Dec 18 10:20:30 host kernel: EXT4-fs error (device sda1): I/O error"
        line_b = "Dec 18 10:21:30 host kernel: soft lockup - CPU#0 stuck for 22s"

        def collect_with(text):
            fake = FakeSSHSession({"journal_err": text})
            with patch("app.services.collection.SSHSession", fake):
                response = self.collect(node_id)
            self.assertEqual(response.status_code, 200, response.text)
            return response.json()

        collect_with(line_a + "\n")
        with self.sessions() as db:
            self.assertEqual(db.scalar(select(func.count(RiskEvent.id))), 0)
            self.assertEqual(db.scalar(select(func.count(RiskRule.id))), 1)
            self.assertEqual(db.scalar(select(func.count(KernelEvent.id))), 1)
        collect_with(line_a + "\n" + line_b + "\n")
        with self.sessions() as db:
            events = db.scalars(select(RiskEvent)).all()
            self.assertEqual(len(events), 1)
            self.assertIn("soft lockup", events[0].evidence_json["event"]["raw_line"])
            rule_row = db.scalar(select(RiskRule))
            self.assertIsNotNone(rule_row)
            self.assertTrue(rule_row.rule_code.startswith("tpl_"))
        collect_with(line_a + "\n" + line_b + "\n")
        with self.sessions() as db:
            self.assertEqual(db.scalar(select(func.count(RiskEvent.id))), 1)
        line_c = "Dec 18 10:22:30 host kernel: Out of memory: Killed process"
        collect_with(line_a + "\n" + line_b + "\n" + line_c + "\n")
        with self.sessions() as db:
            self.assertEqual(db.scalar(select(func.count(RiskEvent.id))), 2)

    def test_policy_scope_and_item_validation(self):
        cid = self.cluster()
        global_policy = self.policy(cid, scope_type="global", scope_id=None)
        node_id = self.node(cid, global_policy)
        wrong_scope = self.policy(cid, scope_type="node", scope_id=999)
        with self.sessions() as db:
            db.get(Node, node_id).collect_policy_id = wrong_scope
            db.commit()
        self.assertEqual(self.collect(node_id).status_code, 422)
        unknown_item = self.policy(cid, items={"reboot": True})
        self.assertEqual(
            self.collect(self.node(cid, unknown_item, ip="192.0.2.2")).status_code, 422
        )
        bad_flag = self.policy(cid, items={"lscpu": 1})
        self.assertEqual(
            self.collect(self.node(cid, bad_flag, ip="192.0.2.3")).status_code, 422
        )
        non_mapping = self.policy(cid, items=["lscpu"])
        self.assertEqual(
            self.collect(self.node(cid, non_mapping, ip="192.0.2.4")).status_code, 422
        )

    def test_ssh_failure_is_redacted_and_run_failed(self):
        cid = self.cluster()
        pid = self.policy(cid, retry_times=0)
        node_id = self.node(cid, pid)
        fake = FakeSSHSession(error=SSHError("token=secret-value host unreachable"))
        with patch("app.services.collection.SSHSession", fake):
            response = self.collect(node_id)
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["status"], "failed")
        self.assertEqual(body["error_code"], "SSH_FAILED")
        self.assertNotIn("secret-value", body["error_msg"])
        self.assertIn("失败项：CPU 基础信息：SSH命令执行失败", body["error_msg"])
        self.assertEqual(
            (body["items_total"], body["items_success"], body["items_failed"]),
            (1, 0, 1),
        )
        self.assertEqual(len(fake.calls), 1)
        with self.sessions() as db:
            item = db.scalar(select(CollectRunItem))
            self.assertEqual(item.parse_status, "failed")
            node = db.get(Node, node_id)
            self.assertEqual(node.last_collect_status, "failed")
            self.assertEqual(node.last_collect_error, body["error_msg"])

    def test_timeout_is_classified_and_redacted(self):
        cid = self.cluster()
        pid = self.policy(cid, retry_times=1)
        node_id = self.node(cid, pid)
        fake = FakeSSHSession(error=SSHTimeoutError("private-password"))
        with patch("app.services.collection.SSHSession", fake):
            response = self.collect(node_id)
        self.assertEqual(response.json()["error_code"], "SSH_TIMEOUT")
        self.assertEqual(response.json()["status"], "failed")
        self.assertNotIn("private-password", response.text)
        self.assertIn("失败项：CPU 基础信息：命令执行超时，单次限时 20 秒", response.json()["error_msg"])
        self.assertEqual(len(fake.calls), 2)

    def test_scheduler_filters_nodes_and_reuses_slot(self):
        cid = self.cluster()
        pid = self.policy(cid)
        self.node(cid, pid)
        self.node(cid, pid, ip="192.0.2.2", monitor_enabled=False)
        disabled = self.policy(cid, enabled=False)
        disabled_node = self.node(cid, pid, ip="192.0.2.3")
        with self.sessions() as db:
            db.get(Node, disabled_node).collect_policy_id = disabled
            db.commit()
        fake = FakeSSHSession({"lscpu": LSCPU})
        with (
            patch("app.tasks.collector.SessionLocal", self.sessions),
            patch(
                "app.tasks.collector._utc_slot",
                return_value=datetime(2026, 1, 1, tzinfo=UTC),
            ),
            patch("app.services.collection.SSHSession", fake),
        ):
            _collect_due_nodes()
            _collect_due_nodes()
        self.assertEqual(len(fake.calls), 1)

    def test_scheduler_logs_are_redacted(self):
        with (
            patch(
                "app.tasks.collector._collect_due_nodes",
                side_effect=RuntimeError("private-password"),
            ),
            self.assertLogs("app.tasks.collector", level="WARNING") as logs,
        ):
            _run_tick()
        self.assertIn("RuntimeError", logs.output[0])
        self.assertNotIn("private-password", logs.output[0])

    def test_missing_credential_and_no_commands(self):
        cid = self.cluster()
        pid = self.policy(cid)
        node_id = self.node(cid, pid, credential=False)
        response = self.collect(node_id)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["error_code"], "SSH_FAILED")
        self.assertEqual(response.json()["items_failed"], 1)
        with self.sessions() as db:
            self.assertEqual(db.scalar(select(func.count(CollectRunItem.id))), 0)
        empty_pid = self.policy(
            cid, items={command.key: False for command in commands(Settings())}
        )
        empty_node = self.node(cid, empty_pid, ip="192.0.2.2")
        fake = FakeSSHSession({"lscpu": LSCPU})
        with patch("app.services.collection.SSHSession", fake):
            response = self.collect(empty_node)
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["status"], "failed")
        self.assertEqual(body["error_code"], "NO_COMMANDS")
        self.assertEqual(body["items_total"], 0)
        self.assertEqual(fake.calls, [])

    def test_parser_failure_marks_item_failed_without_partial_metrics(self):
        cid = self.cluster()
        pid = self.policy(cid, retry_times=0)
        node_id = self.node(cid, pid)
        fake = FakeSSHSession({"lscpu": "not a key value table"})
        with patch("app.services.collection.SSHSession", fake):
            response = self.collect(node_id)
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["status"], "failed")
        self.assertEqual(body["items_failed"], 1)
        with self.sessions() as db:
            self.assertEqual(db.scalar(select(func.count(CpuMetric.id))), 0)
            item = db.scalar(select(CollectRunItem))
            self.assertEqual(item.parse_status, "failed")
            self.assertIsNotNone(item.parse_error)

    def test_scheduled_slot_is_idempotent(self):
        cid = self.cluster()
        pid = self.policy(cid)
        node_id = self.node(cid, pid)
        slot = datetime(2026, 1, 1, tzinfo=UTC)
        fake = FakeSSHSession({"lscpu": LSCPU})
        with patch("app.services.collection.SSHSession", fake):
            with self.sessions() as db:
                first = collect_node(
                    db, node_id, trigger_type="schedule", scheduled_slot=slot
                )
                first_id = first.id
            with self.sessions() as db:
                second = collect_node(
                    db, node_id, trigger_type="schedule", scheduled_slot=slot
                )
                second_id = second.id
        self.assertEqual(first_id, second_id)
        self.assertEqual(len(fake.calls), 1)
        with self.sessions() as db:
            self.assertEqual(db.scalar(select(func.count(CollectRun.id))), 1)

    def test_endpoint_validation_and_missing_node(self):
        self.assertEqual(self.client.post("/nodes/0/collect").status_code, 422)
        self.assertEqual(self.client.post("/nodes/999/collect").status_code, 404)

    def test_registry_is_read_only_and_complete(self):
        settings = Settings(
            interfaces=("eth0",), raid_tools=("storcli", "perccli64", "mvcli")
        )
        registered = commands(settings)
        self.assertEqual(
            {command.key for command in registered},
            {
                "lscpu",
                "proc_stat",
                "free -m",
                "df -h",
                "iostat",
                "dmesg",
                "systemctl",
                "ethtool:eth0",
                "nic_auto",
                "ipmi_sel",
                "memory_edac",
                "smart_health",
                "journal_err",
                "storcli",
                "perccli64",
                "mvcli",
            },
        )
        texts = {command.key: command.text for command in registered}
        self.assertEqual(texts["mvcli"], "mvcli info -o pd")
        self.assertEqual(texts["perccli64"], "perccli64 /call show all J")
        for command in registered:
            self.assertNotIn("LC_ALL=C", command.text)
            self.assertNotIn("|", command.text)
            self.assertNotIn(">", command.text)
            self.assertNotIn("&&", command.text)


if __name__ == "__main__":
    unittest.main()

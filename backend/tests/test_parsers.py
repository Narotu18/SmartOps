import hashlib
import json
import unittest
from decimal import Decimal

from app.collector.adapter import parse_command
from app.collector.registry import Command
from app.collector.parsers import (
    PARSERS,
    ParseError,
    parse_df,
    parse_dmesg,
    parse_ethtool,
    parse_free,
    parse_iostat,
    parse_ipmi_sel,
    parse_lscpu,
    parse_log_events,
    parse_nic_auto,
    parse_proc_stat,
    parse_mvcli,
    parse_output,
    parse_perccli64,
    parse_storcli,
    parse_systemctl,
)
from app.models import metrics

FREE = """              total used free shared buff/cache available
Mem: 8192 2048 1024 32 5120 6000
Swap: 2048 512 1536
"""
DF = """Filesystem Size Used Avail Use% Mounted on
/dev/sda1 10G 2G 8G 20% /
/dev/mapper/long-name
 2T 1T 1T 50% /data mount
"""
IOSTAT = """Linux 6.8 (host) 10/20/2026 _x86_64_ (8 CPU)
avg-cpu: %user %nice %system %iowait %steal %idle
 1.00 0.00 2.00 0.00 0.00 97.00
Device r/s rkB/s w/s wkB/s r_await w_await %util
sda 2.00 128.00 6.00 768.00 4.00 8.00 10.00
"""
ETHTOOL = """Settings for eno1:
 Supported link modes: 1000baseT/Full
                       10000baseT/Full
 Speed: 10000Mb/s
 Duplex: Full
 Link detected: yes
"""
SYSTEMCTL = """Id=sshd.service
Description=OpenSSH server
ActiveState=active
SubState=running
UnitFileState=enabled
MainPID=123
NRestarts=2
MemoryCurrent=1048576
CPUUsageNSec=5000000000
ExecMainStartTimestamp=Tue 2026-10-20 09:00:00 CST
StatusText=ready=a
"""
MVCLI = """Physical Disk Information
----------------------------
Adapter: 2
PD ID: 0
Size: 512 GiB
SMART: supported (on)
model: sample-disk
Serial: sample-serial
Firmware version: 1.0
Adapter: 2
PD ID: 1
Size: 512 GiB
model: sample-disk
Total # of PD: 2
Virtual Disk Information
-------------------------
Adapter: 2
id: 3
name: sample-vd
status: online
Stripe size: 64
RAID mode: RAID1
Cache mode: Off
size: 512 GiB
Total # of VD: 1
"""
MVCLI_PD_ONLY = """Adapter 0 -- Physical Disk Information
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


def storcli_payload():
    return {
        "Controllers": [
            {
                "Command Status": {"Controller": 2, "Status": "Success"},
                "Response Data": {
                    "Basics": {
                        "Controller": 2,
                        "Model": "sample-controller",
                        "Serial Number": "sample",
                    },
                    "Version": {"Firmware Version": "1.0", "Driver Version": "2.0"},
                    "Status": {"Controller Status": "Optimal", "BBU Status": "Optimal"},
                    "VD LIST": [
                        {
                            "DG/VD": "0/3",
                            "TYPE": "RAID1",
                            "State": "Optl",
                            "Size": "1.5 TB",
                            "Name": "data",
                            "Cache": "RWBD",
                        }
                    ],
                    "PD LIST": [
                        {
                            "EID:Slt": "252:0",
                            "DID": 5,
                            "State": "Onln",
                            "Size": "2 TB",
                            "Med": "HDD",
                            "Model": "sample-disk",
                        }
                    ],
                },
            }
        ]
    }


class ParserTests(unittest.TestCase):
    def assert_records_match_models(self, records):
        for name, fields in records:
            model = getattr(metrics, name)
            columns = set(model.__table__.columns.keys())
            for key, value in fields.items():
                if name == "RaidController" and key in {
                    "virtual_disks",
                    "physical_disks",
                }:
                    self.assert_records_match_models(value)
                else:
                    self.assertIn(key, columns, f"{name}.{key}")
                    column = model.__table__.columns[key]
                    self.assertIsInstance(value, column.type.python_type)
                    if isinstance(value, str) and getattr(column.type, "length", None):
                        self.assertLessEqual(len(value), column.type.length)

    def test_model_contract_for_every_parser(self):
        cases = {
            "lscpu": "CPU(s): 8\nOn-line CPU(s) list: 0-3,6-7",
            "free -m": FREE,
            "df -h": DF,
            "iostat": IOSTAT,
            "ethtool": ETHTOOL,
            "dmesg": "<3>[ 1.123456] I/O error",
            "proc_stat": "\n".join(
                [
                    "0.50 0.40 0.30 2/100 1234",
                    "cpu 100 0 50 850 0 0 0 0",
                    "cpu0 50 0 25 425 0 0 0 0",
                    "procs_running 2",
                    "procs_blocked 0",
                    "__SMARTOPS_CPU_SPLIT__",
                    "cpu 120 0 60 1020 0 0 0 0",
                ]
            ),
            "nic_auto": "#IFACE eth0\nup\n1024\n2048\n10\n20\n1\n2\n3\n4",
            "ipmi_sel": "   1 | 12/18/2026 | 10:20:30 | Power Supply #0x65 | Power Supply AC lost | Asserted",
            "log_events": "Dec 18 10:20:30 host kernel: EXT4-fs error (device sda1): I/O error",
            "storcli": json.dumps(storcli_payload()),
            "perccli64": json.dumps(storcli_payload()),
            "mvcli": MVCLI,
            "systemctl": SYSTEMCTL,
        }
        self.assertEqual(set(cases), set(PARSERS))
        for command, output in cases.items():
            with self.subTest(command=command):
                self.assert_records_match_models(parse_output(command, output))

    def test_lscpu_counts_online_not_total(self):
        self.assertEqual(
            parse_lscpu("CPU(s): 16\nOn-line CPU(s) list: 0-3,8,10-11"),
            [("CpuMetric", {"cpu_cores": 7})],
        )

    def test_lscpu_rejects_unknown_or_inconsistent_format(self):
        for text in (
            "CPU(s): 8",
            "CPU(s): 2\nOn-line CPU(s) list: 0-3",
            "On-line CPU(s) list: 3-1",
            "On-line CPU(s) list: 0-2,2",
            "On-line CPU(s) list: 0,x",
            "CPU(s): 1\nCPU(s): 2",
        ):
            with self.subTest(text=text), self.assertRaises(ParseError):
                parse_lscpu(text)

    def test_free_units_and_no_fabricated_cache_split(self):
        fields = parse_free(FREE)[0][1]
        self.assertEqual(fields["mem_total_kb"], 8192 * 1024)
        self.assertEqual(fields["mem_available_kb"], 6000 * 1024)
        self.assertEqual(fields["used_pct"], Decimal(2192) * 100 / 8192)
        self.assertEqual(fields["swap_used_pct"], Decimal(25))
        for field in ("buffers_kb", "cached_kb", "oom_kill_count", "dirty_kb"):
            self.assertNotIn(field, fields)

    def test_free_zero_swap_is_not_zero_percent(self):
        fields = parse_free(FREE.replace("Swap: 2048 512 1536", "Swap: 0 0 0"))[0][1]
        self.assertNotIn("swap_used_pct", fields)
        self.assertEqual(fields["swap_total_kb"], 0)

    def test_free_rejects_human_units_old_headers_and_bad_rows(self):
        for text in (
            FREE.replace("8192", "8G"),
            FREE.replace("available", "cached"),
            FREE.replace("6000", "9000"),
            FREE.replace("512 1536", "4096 1536"),
            FREE.replace("8192", "0"),
            FREE + "warning\n",
        ):
            with self.subTest(text=text), self.assertRaises(ParseError):
                parse_free(text)

    def test_df_binary_units_wrapped_device_and_mount_spaces(self):
        rows = parse_df(DF)
        self.assertEqual(
            rows[0],
            (
                "FsMetric",
                {
                    "device": "/dev/sda1",
                    "mount_point": "/",
                    "total_kb": 10 * 1024**2,
                    "used_kb": 2 * 1024**2,
                    "avail_kb": 8 * 1024**2,
                    "used_pct": Decimal(20),
                },
            ),
        )
        self.assertEqual(rows[1][1]["mount_point"], "/data mount")
        self.assertNotIn("is_readonly", rows[0][1])
        self.assertNotIn("inode_total", rows[0][1])

    def test_df_zero_and_original_percentage(self):
        fields = parse_df(
            "Filesystem Size Used Avail Use% Mounted on\n/dev/a 1G 1G 0 101% /"
        )[0][1]
        self.assertEqual(fields["avail_kb"], 0)
        self.assertEqual(fields["used_pct"], 101)

    def test_df_rejects_decimal_si_headerless_and_truncated(self):
        for text in (
            DF.replace("10G", "10GB"),
            DF.replace("10G", "10"),
            "\n".join(DF.splitlines()[1:]),
            DF + "/dev/truncated\n",
            DF.replace("20%", "20"),
            DF + "/dev/b 1G 0 1G 0% /\n",
        ):
            with self.subTest(text=text), self.assertRaises(ParseError):
                parse_df(text)

    def test_command_exclude_keywords_filters_records_and_raw_lines(self):
        output = (
            "Filesystem Size Used Avail Use% Mounted on\n"
            "/dev/sda1 100G 20G 80G 20% /\n"
            "overlay 100G 30G 70G 30% /var/lib/docker/overlay2/abc/merged\n"
            "tmpfs 1G 0 1G 0% /run\n"
        )
        command = Command(
            "df -h", "df -hP", "filesystem", exclude_keywords=("overlay", "docker")
        )
        rows = parse_command(command, output)
        self.assertEqual([row[1]["mount_point"] for row in rows], ["/", "/run"])
        raw = Command("custom:1", "journalctl -n 5", "other", "raw", "日志", ("noise",))
        records = parse_command(raw, "keep line\nnoise line\nkeep 2\n")
        self.assertEqual(records[0][1]["raw_text"], "keep line\nkeep 2\n")

    def test_iostat_weighted_await_and_no_cumulative_counters(self):
        fields = parse_iostat(IOSTAT)[0][1]
        self.assertEqual(fields["await_ms"], Decimal(7))
        self.assertEqual(fields["read_kbps"], Decimal(128))
        self.assertEqual(fields["util_pct"], Decimal(10))
        self.assertNotIn("reads_completed", fields)
        self.assertNotIn("sample_interval_ms", fields)

    def test_iostat_mib_per_second_and_legacy_await(self):
        text = "Device: r/s w/s rMB/s wMB/s await %util\nsda 1 2 1.5 0.25 3 4"
        fields = parse_iostat(text)[0][1]
        self.assertEqual(fields["read_kbps"], 1536)
        self.assertEqual(fields["write_kbps"], 256)
        self.assertEqual(fields["await_ms"], 3)

    def test_iostat_no_io_does_not_invent_await(self):
        fields = parse_iostat(IOSTAT.replace("2.00 128.00 6.00", "0.00 128.00 0.00"))[
            0
        ][1]
        self.assertNotIn("await_ms", fields)

    def test_iostat_rejects_unknown_units_bad_values_and_multiple_samples(self):
        for text in (
            IOSTAT.replace("rkB/s", "rGB/s"),
            IOSTAT.replace("128.00", "nan"),
            IOSTAT.replace("128.00", "-1"),
            IOSTAT.replace("10.00\n", "101.00\n"),
            IOSTAT + IOSTAT,
            IOSTAT.replace("768.00 4.00", "4.00"),
        ):
            with self.subTest(text=text), self.assertRaises(ParseError):
                parse_iostat(text)

    def test_ethtool_does_not_invent_counters(self):
        self.assertEqual(
            parse_ethtool(ETHTOOL),
            [
                (
                    "NicMetric",
                    {
                        "iface": "eno1",
                        "speed_mbps": 10000,
                        "duplex": "full",
                        "link_state": "up",
                    },
                )
            ],
        )

    def test_ethtool_unknown_speed_and_down(self):
        fields = parse_ethtool(
            ETHTOOL.replace("10000Mb/s", "Unknown!")
            .replace("Full\n Link", "Unknown! (255)\n Link")
            .replace("detected: yes", "detected: no")
        )[0][1]
        self.assertEqual(fields, {"iface": "eno1", "link_state": "down"})

    def test_ethtool_rejects_wrong_units_and_error_outputs(self):
        for text in (
            ETHTOOL.replace("10000Mb/s", "10GB/s"),
            ETHTOOL.replace("detected: yes", "detected: unknown"),
            ETHTOOL + "Speed: 1000Mb/s",
            "Cannot get device settings: Operation not permitted",
        ):
            with self.subTest(text=text), self.assertRaises(ParseError):
                parse_ethtool(text)

    def test_dmesg_keeps_risk_events_and_drops_noise(self):
        message = "Buffer I/O error on dev sda, logical block 1"
        rows = parse_dmesg(f"<3>[ 1.123456] {message}\n<3>[ 2.0] {message}")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0][1]["monotonic_us"], 1123456)
        self.assertEqual(rows[0][1]["level"], "err")
        self.assertEqual(
            rows[0][1]["fingerprint"], hashlib.sha256(message.encode()).hexdigest()
        )
        self.assertEqual(rows[0][1]["fingerprint"], rows[1][1]["fingerprint"])
        self.assertEqual(rows[0][1]["category"], "IO_ERROR")
        self.assertEqual(rows[0][1]["severity"], "P1")
        self.assertEqual(rows[0][1]["normalized_code"], "IO_ERROR_EVENT")
        self.assertNotIn("event_time", rows[0][1])
        self.assertEqual(parse_dmesg("[ 0.1] boot"), [])
        self.assertEqual(parse_dmesg("[ 0.1] eth0: link up"), [])
        self.assertEqual(parse_dmesg(""), [])
        no_level = parse_dmesg("[ 0.1] Buffer I/O error on dev sda")[0][1]
        self.assertNotIn("level", no_level)

    def test_log_events_only_keeps_kernel_risk_lines(self):
        output = "\n".join(
            [
                "2026-12-20T10:00:00+0800 host app[123]: kernel: fake user error",
                "2026-12-20T10:00:01+0800 host app[123]: database connection failed",
                "2026-12-20T10:00:02+0800 host kernel: Buffer I/O error on dev sda",
                "2026-12-20T10:00:03+0800 host kernel: eth0: link up",
                "2026-12-20T10:00:04+0800 host kernel: Out of memory: Killed process 42 (java)",
            ]
        )
        rows = parse_log_events(output)
        self.assertEqual(len(rows), 2)
        fields = [row[1] for row in rows]
        self.assertEqual(
            [item["normalized_code"] for item in fields],
            ["IO_ERROR_EVENT", "OOM_EVENT"],
        )
        self.assertEqual(fields[0]["facility"], "kernel")
        self.assertEqual(fields[0]["event_time"].isoformat(), "2026-12-20T02:00:02+00:00")

    def test_dmesg_classifies_categories_and_severity(self):
        cases = {
            "[ 1.0] mce: [Hardware Error]: Machine check events logged": (
                "MCE",
                "P0",
                "MCE_EVENT",
            ),
            "[ 1.0] Out of memory: Killed process 123 (java)": ("OOM", "P0", "OOM_EVENT"),
            "[ 1.0] EXT4-fs error (device sda1): remounting filesystem read-only": (
                "EXT4",
                "P0",
                "EXT4_EVENT",
            ),
            "[ 1.0] Buffer I/O error on dev sda, logical block 1": (
                "IO_ERROR",
                "P1",
                "IO_ERROR_EVENT",
            ),
            "[ 1.0] ixgbe 0000:01:00.0 eth0: NIC Link is Down": ("NIC", "P2", "NIC_EVENT"),
        }
        for line, expected in cases.items():
            with self.subTest(line=line):
                fields = parse_dmesg(line)[0][1]
                self.assertEqual(
                    (fields["category"], fields["severity"], fields["normalized_code"]),
                    expected,
                )
                self.assertIn("severity", fields)

    def test_proc_stat_computes_cpu_usage_load_and_cores(self):
        output = "\n".join(
            [
                "0.50 0.40 0.30 2/100 1234",
                "cpu 100 0 50 850 0 0 0 0",
                "cpu0 50 0 25 425 0 0 0 0",
                "cpu1 50 0 25 425 0 0 0 0",
                "procs_running 3",
                "procs_blocked 1",
                "__SMARTOPS_CPU_SPLIT__",
                "cpu 120 0 60 1020 0 0 0 0",
            ]
        )
        fields = parse_proc_stat(output)[0][1]
        self.assertEqual(fields["cpu_cores"], 2)
        self.assertEqual(fields["user_pct"], Decimal("10.00"))
        self.assertEqual(fields["sys_pct"], Decimal("5.00"))
        self.assertEqual(fields["idle_pct"], Decimal("85.00"))
        self.assertEqual(fields["load1"], Decimal("0.50"))
        self.assertEqual(fields["load15"], Decimal("0.30"))
        self.assertEqual(fields["procs_running"], 3)
        self.assertEqual(fields["procs_blocked"], 1)
        rollback = output.replace("cpu 120 0 60 1020", "cpu 90 0 60 1020")
        with self.assertRaises(ParseError):
            parse_proc_stat(rollback)

    def test_nic_auto_parses_interfaces_and_skips_loopback(self):
        output = "\n".join(
            [
                "#IFACE lo",
                "unknown",
                "1",
                "1",
                "1",
                "1",
                "0",
                "0",
                "0",
                "0",
                "#IFACE eth0",
                "up",
                "1024",
                "2048",
                "10",
                "20",
                "1",
                "2",
                "3",
                "4",
            ]
        )
        records = parse_nic_auto(output)
        self.assertEqual(len(records), 1)
        fields = records[0][1]
        self.assertEqual(fields["iface"], "eth0")
        self.assertEqual(fields["link_state"], "up")
        self.assertEqual(fields["rx_bytes"], 1024)
        self.assertEqual(fields["tx_errors"], 2)
        self.assertEqual(fields["rx_dropped"], 3)
        filtered = parse_nic_auto(
            "#IFACE tap123\nunknown\n1\n1\n1\n1\n0\n0\n0\n0\n#IFACE eth1\ndown\n2\n2\n2\n2\n0\n0\n0\n0"
        )
        self.assertEqual([record[1]["iface"] for record in filtered], ["eth1"])
        with self.assertRaises(ParseError):
            parse_nic_auto("#IFACE eth0\nup\n1")

    def test_ipmi_sel_classifies_events_and_handles_empty_sel(self):
        self.assertEqual(parse_ipmi_sel("SEL has no entries"), [])
        output = (
            "   1 | 12/18/2026 | 10:20:30 | Power Supply #0x65 | Power Supply AC lost | Asserted\n"
            "   2 | 12/18/2026 | 10:21:00 | Memory #0x12 | Correctable ECC | Asserted"
        )
        records = parse_ipmi_sel(output)
        self.assertEqual(len(records), 2)
        first, second = records[0][1], records[1][1]
        self.assertEqual(first["record_id"], "1")
        self.assertEqual(first["category"], "power")
        self.assertEqual(first["severity"], "P0")
        self.assertEqual(first["event_time_text"], "12/18/2026 10:20:30")
        self.assertEqual(second["category"], "memory")
        self.assertEqual(second["severity"], "P2")
        with self.assertRaises(ParseError):
            parse_ipmi_sel("not a sel row")

    def test_dmesg_rejects_wallclock_precision_and_permission_errors(self):
        for text in (
            "[Tue Oct 20 10:00:00 2026] boot",
            "[0.1234567] boot",
            "<999>[1] boot",
            "dmesg: read kernel buffer failed: Operation not permitted",
        ):
            with self.subTest(text=text), self.assertRaises(ParseError):
                parse_dmesg(text)

    def test_storcli_nests_disks_and_preserves_vendor_states(self):
        fields = parse_storcli(json.dumps(storcli_payload()))[0][1]
        self.assertEqual(fields["controller_index"], 2)
        self.assertEqual(fields["vd_count"], 1)
        self.assertEqual(fields["pd_count"], 1)
        vd = fields["virtual_disks"][0]
        pd = fields["physical_disks"][0]
        self.assertEqual(vd[0], "RaidVd")
        self.assertEqual(vd[1]["capacity_gb"], 1536)
        self.assertEqual(pd[0], "RaidPd")
        self.assertEqual(pd[1]["capacity_gb"], 2048)
        self.assertEqual(pd[1]["enclosure_id"], 252)
        self.assertEqual(pd[1]["state"], "Onln")
        for key in (
            "smart_status",
            "predictive_failure",
            "temperature_c",
            "controller_id",
        ):
            self.assertNotIn(key, pd[1])

    def test_storcli_empty_controller_list_and_missing_disk_lists(self):
        self.assertEqual(parse_storcli('{"Controllers": []}'), [])
        payload = storcli_payload()
        data = payload["Controllers"][0]["Response Data"]
        del data["PD LIST"]
        fields = parse_storcli(json.dumps(payload))[0][1]
        self.assertNotIn("pd_count", fields)
        self.assertEqual(fields["physical_disks"], [])

    def test_storcli_rejects_failed_truncated_duplicate_and_unrecognized(self):
        payload = storcli_payload()
        payload["Controllers"][0]["Command Status"]["Status"] = "Failure"
        for text in (
            json.dumps(payload),
            '{"Controllers":',
            '{"Controllers": [], "Controllers": []}',
            '{"Controllers": [{}]}',
            '{"Controllers": {}}',
            "NaN",
        ):
            with self.subTest(text=text), self.assertRaises(ParseError):
                parse_storcli(text)

    def test_storcli_rejects_duplicate_disks_invalid_identity_and_unit(self):
        for key, value in (("DG/VD", "bad"), ("Size", "10 XB")):
            payload = storcli_payload()
            payload["Controllers"][0]["Response Data"]["VD LIST"][0][key] = value
            with self.subTest(key=key), self.assertRaises(ParseError):
                parse_storcli(json.dumps(payload))
        payload = storcli_payload()
        data = payload["Controllers"][0]["Response Data"]
        data["PD LIST"] *= 2
        with self.assertRaises(ParseError):
            parse_storcli(json.dumps(payload))

    def test_perccli64_uses_same_json_contract_with_own_tool(self):
        fields = parse_perccli64(json.dumps(storcli_payload()))[0][1]
        self.assertEqual(fields["tool"], "perccli64")
        self.assertEqual(fields["controller_index"], 2)
        self.assertEqual(fields["virtual_disks"][0][1]["vd_id"], 3)
        self.assertEqual(fields["physical_disks"][0][1]["pd_id"], 5)
        self.assertEqual(parse_perccli64('{"Controllers": []}'), [])

    def test_perccli64_rejects_non_json_and_failed_status(self):
        payload = storcli_payload()
        payload["Controllers"][0]["Command Status"]["Status"] = "Failure"
        for text in ("not json", json.dumps(payload), '{"Controllers": {}}'):
            with self.subTest(text=text), self.assertRaises(ParseError):
                parse_perccli64(text)

    def test_mvcli_pd_only_output_maps_raid_pd_fields(self):
        fields = parse_mvcli(MVCLI_PD_ONLY)[0][1]
        self.assertEqual(fields["tool"], "mvcli")
        self.assertEqual(fields["controller_index"], 0)
        self.assertEqual(fields["physical_disks"][0][0], "RaidPd")
        pd = fields["physical_disks"][0][1]
        self.assertEqual(pd["pd_id"], 0)
        self.assertEqual(pd["model"], "ST2000NM0001")
        self.assertEqual(pd["serial"], "ABC123")
        self.assertEqual(pd["firmware"], "SN04")
        self.assertEqual(pd["media_type"], "HDD")
        self.assertEqual(pd["state"], "Online")
        self.assertEqual(pd["capacity_gb"], Decimal("1.819") * 1000**4 / 1024**3)
        for key in ("smart_status", "predictive_failure", "slot_id"):
            self.assertNotIn(key, pd)

    def test_mvcli_pd_only_groups_multiple_adapters(self):
        text = MVCLI_PD_ONLY.replace("Adapter: 0", "Adapter: 1").replace(
            "Adapter 0 --", "Adapter 1 --"
        )
        rows = parse_mvcli(MVCLI_PD_ONLY + text)
        self.assertEqual([row[1]["controller_index"] for row in rows], [0, 1])
        self.assertEqual(len(rows[1][1]["physical_disks"]), 1)

    def test_mvcli_pd_only_rejects_duplicate_and_missing_identity(self):
        duplicate = MVCLI_PD_ONLY.replace(
            "Total # of PD: 1", "PD ID: 0\nSize: 1 TiB\nTotal # of PD: 2"
        )
        missing = MVCLI_PD_ONLY.replace("PD ID: 0\n", "")
        bad_unit = MVCLI_PD_ONLY.replace("1.819 TB", "1819 G")
        for text in (duplicate, missing, bad_unit):
            with self.subTest(text=text), self.assertRaises(ParseError):
                parse_mvcli(text)
        with self.assertRaises(ParseError):
            parse_mvcli(MVCLI_PD_ONLY, controller_index=1)

    def test_mvcli_nested_pd_vd_and_no_smart_health_inference(self):
        fields = parse_mvcli(MVCLI)[0][1]
        self.assertEqual(fields["controller_index"], 2)
        self.assertEqual(len(fields["physical_disks"]), 2)
        self.assertEqual(fields["virtual_disks"][0][1]["vd_id"], 3)
        self.assertEqual(fields["physical_disks"][0][1]["capacity_gb"], 512)
        for key in ("smart_status", "slot_id", "predictive_failure"):
            self.assertNotIn(key, fields["physical_disks"][0][1])
        self.assertNotIn("stripe_size_kb", fields["virtual_disks"][0][1])

    def test_mvcli_requires_verified_controller_and_explicit_units(self):
        vd = "Virtual Disk Information\nid: 0\nsize: 1 GiB\nstatus: online"
        with self.assertRaises(ParseError):
            parse_mvcli(vd)
        self.assertEqual(
            parse_mvcli(vd, controller_index=5)[0][1]["controller_index"], 5
        )
        for text in (
            MVCLI.replace("512 GiB", "1907649 M"),
            MVCLI.replace("512 GiB", "1953514584 K"),
            "unrecognized output",
        ):
            with self.subTest(text=text), self.assertRaises(ParseError):
                parse_mvcli(text)
        with self.assertRaises(ParseError):
            parse_mvcli(MVCLI, controller_index=0)

    def test_systemctl_native_units_and_not_execstart(self):
        fields = parse_systemctl(SYSTEMCTL)[0][1]
        self.assertEqual(fields["memory_bytes"], 1048576)
        self.assertEqual(fields["cpu_usage_nsec"], 5000000000)
        self.assertEqual(fields["exec_start"], "Tue 2026-10-20 09:00:00 CST")
        self.assertEqual(fields["status_text"], "ready=a")
        self.assertNotIn("cpu_pct", fields)
        self.assertTrue(fields["is_critical"])

    def test_systemctl_sentinels_and_multiple_units(self):
        text = SYSTEMCTL.replace("1048576", "18446744073709551615")
        text = text.replace("5000000000", "[not set]")
        rows = parse_systemctl(
            text + "\n" + SYSTEMCTL.replace("sshd.service", "worker.service")
        )
        self.assertEqual(len(rows), 2)
        self.assertNotIn("memory_bytes", rows[0][1])
        self.assertNotIn("cpu_usage_nsec", rows[0][1])
        self.assertTrue(rows[0][1]["is_critical"])
        self.assertNotIn("is_critical", rows[1][1])

    def test_systemctl_rejects_status_text_wrong_units_and_duplicate_keys(self):
        for text in (
            "● sshd.service - SSH server\nActive: active (running)",
            SYSTEMCTL.replace("1048576", "1M"),
            SYSTEMCTL + "MainPID=456\n",
            SYSTEMCTL.replace("Id=sshd.service\n", ""),
            SYSTEMCTL.replace("Id=sshd.service", "Id=sshd.timer"),
        ):
            with self.subTest(text=text), self.assertRaises(ParseError):
                parse_systemctl(text)

    def test_dispatch_rejects_arbitrary_commands_and_empty_output(self):
        for key in ("reboot", "free -g", "df -H", "systemctl restart sshd"):
            with self.subTest(key=key), self.assertRaises(ParseError):
                parse_output(key, "anything")
        for key in set(PARSERS) - {"dmesg", "log_events"}:
            with self.subTest(key=key), self.assertRaises(ParseError):
                parse_output(key, " ")


if __name__ == "__main__":
    unittest.main()

import importlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

from fastapi import FastAPI
from sqlalchemy.exc import SQLAlchemyError

from app.collector.config import load_settings
from app.crud.collection import schedulable_nodes
from app.db.session import SessionLocal
from app.models.assets import Node
from app.services.assets import AssetError
from app.services.collection_policy import resolve_effective_policy

logger = logging.getLogger(__name__)


def _utc_slot(now: datetime, interval_sec: int) -> datetime:
    if interval_sec <= 0:
        raise ValueError("Invalid collection interval")
    epoch = int(now.timestamp())
    return datetime.fromtimestamp(epoch - epoch % interval_sec, tz=UTC)


def _collect_due_nodes() -> None:
    from app.services.collection import collect_node

    now = datetime.now(UTC)
    with SessionLocal() as db:
        node_ids = schedulable_nodes(db)
    for node_id in node_ids:
        try:
            with SessionLocal() as db:
                node = db.get(Node, node_id)
                if node is None:
                    continue
                policy = resolve_effective_policy(db, node)
                if policy is not None and not policy.enabled:
                    continue
                interval_sec = (
                    policy.interval_sec if policy is not None else node.collect_interval_sec
                )
                slot = _utc_slot(now, interval_sec)
                collect_node(
                    db,
                    node_id,
                    trigger_type="schedule",
                    scheduled_slot=slot,
                )
        except (AssetError, SQLAlchemyError, ValueError, OSError, RuntimeError) as exc:
            logger.warning(
                "Scheduled collection failed for node_id=%s: %s",
                node_id,
                type(exc).__name__,
            )


def _dispatch_alerts() -> None:
    from app.services.notify import dispatch_pending_alerts

    with SessionLocal() as db:
        dispatch_pending_alerts(db)


def _run_tick() -> None:
    try:
        _collect_due_nodes()
    except (AssetError, SQLAlchemyError, ValueError, OSError, RuntimeError) as exc:
        logger.warning("Collector scheduler tick failed: %s", type(exc).__name__)
    try:
        _dispatch_alerts()
    except (SQLAlchemyError, ValueError, OSError, RuntimeError) as exc:
        logger.warning("Alert dispatch tick failed: %s", type(exc).__name__)


def start_scheduler() -> Any:
    try:
        with SessionLocal() as db:
            settings = load_settings(db)
    except SQLAlchemyError:
        settings = load_settings()
    if not settings.scheduler_enabled:
        return None
    scheduler_type = importlib.import_module(
        "apscheduler.schedulers.background"
    ).BackgroundScheduler
    scheduler = scheduler_type(timezone="UTC")
    scheduler.add_job(
        _run_tick,
        "interval",
        seconds=settings.scheduler_tick_sec,
        id="collector_tick",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=settings.scheduler_tick_sec,
    )
    scheduler.start()
    return scheduler


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    scheduler = start_scheduler()
    try:
        yield
    finally:
        if scheduler is not None:
            scheduler.shutdown(wait=True)

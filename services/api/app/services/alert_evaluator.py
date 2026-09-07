"""Evaluate live Atlas device vitals using CEP v1 rules."""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timezone

from pymongo.errors import PyMongoError

from app.config import Settings, get_settings
from app.realtime.publisher import RealtimePublisher, get_realtime_publisher
from app.repositories.mongo.alerts import MongoAlertRepository
from app.repositories.mongo.cep_rules import MongoCepRuleRepository
from app.repositories.mongo.cep_streaks import MongoCepStreakRepository
from app.repositories.mongo.client import is_mongo_configured
from app.repositories.mongo.reader import MongoTelemetryReader
from app.schemas import (
    AlertOut,
    CepMetric,
    CepOperator,
    CepRuleOut,
    DeviceOut,
)

logger = logging.getLogger("wiot.api.alerts.evaluator")


def _compare(value: float, operator: CepOperator, threshold: float) -> bool:
    if operator == CepOperator.GT:
        return value > threshold
    if operator == CepOperator.GTE:
        return value >= threshold
    if operator == CepOperator.LT:
        return value < threshold
    if operator == CepOperator.LTE:
        return value <= threshold
    if operator == CepOperator.EQ:
        return abs(value - threshold) < 1e-9
    return False


def _metric_value(device: DeviceOut, metric: CepMetric, now: datetime) -> float:
    if metric == CepMetric.CPU_PERCENT:
        return float(device.vitals.cpu_percent)
    if metric == CepMetric.MEMORY_PERCENT:
        return float(device.vitals.memory_percent)
    if metric == CepMetric.OFFLINE_SECONDS:
        last_seen = device.last_seen_at
        if last_seen.tzinfo is None:
            last_seen = last_seen.replace(tzinfo=timezone.utc)
        return max(0.0, (now - last_seen.astimezone(timezone.utc)).total_seconds())
    return 0.0


def _device_display_name(device: DeviceOut) -> str:
    """Prefer portal display name (alias), then agent hostname; skip raw UUIDs."""
    for candidate in (device.name, device.hostname):
        text = (candidate or "").strip()
        if not text:
            continue
        upper = text.upper()
        if upper.startswith("WIOT-"):
            continue
        if len(text) == 36 and text.count("-") == 4:
            continue
        return text
    return "Unnamed device"


def _format_message(device: DeviceOut, rule: CepRuleOut, value: float) -> str:
    label = _device_display_name(device)
    if rule.metric == CepMetric.OFFLINE_SECONDS:
        return (
            f"{label} appears offline "
            f"(last seen age {value:.0f}s; rule {rule.operator.value} {rule.threshold:.0f}s)."
        )
    unit = "%"
    return (
        f"{label} {rule.metric.value} is {value:.1f}{unit} "
        f"(rule {rule.operator.value} {rule.threshold:g}{unit})."
    )


class AlertEvaluator:
    """CEP-driven pass over latest-per-device Mongo telemetry."""

    def __init__(
        self,
        settings: Settings | None = None,
        publisher: RealtimePublisher | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._publisher = publisher or get_realtime_publisher()
        self._devices = MongoTelemetryReader(self._settings)
        self._alerts = MongoAlertRepository(self._settings)
        self._rules = MongoCepRuleRepository(self._settings)
        self._streaks = MongoCepStreakRepository(self._settings)
        # Process-local fallback if streak persistence fails mid-cycle.
        self._streak_fallback: dict[tuple[str, str], int] = {}
        self._logged_no_rules = False

    def _read_streak(self, device_id: str, rule_id: str) -> int:
        key = (device_id, rule_id)
        try:
            return self._streaks.get_streak(device_id, rule_id)
        except PyMongoError:
            return self._streak_fallback.get(key, 0)

    def _write_streak(self, device_id: str, rule_id: str, streak: int) -> None:
        key = (device_id, rule_id)
        self._streak_fallback[key] = streak
        try:
            self._streaks.set_streak(device_id, rule_id, streak)
        except PyMongoError as exc:
            logger.warning("CEP streak persist failed (using memory fallback): %s", exc)

    def evaluate_once(self) -> int:
        """Create missing open alerts. Returns count of newly created alerts."""
        if not is_mongo_configured(self._settings):
            return 0

        try:
            self._rules.ensure_defaults()
            rules = self._rules.list_rules(enabled_only=True)
        except PyMongoError as exc:
            logger.warning("Alert eval skipped (load failed): %s", exc)
            return 0

        if not rules:
            if not self._logged_no_rules:
                logger.info("CEP evaluator idle — no enabled rules")
                self._logged_no_rules = True
            return 0
        self._logged_no_rules = False

        try:
            devices = self._devices.list_devices()
        except PyMongoError as exc:
            logger.warning("Alert eval skipped (load failed): %s", exc)
            return 0

        now = datetime.now(timezone.utc)
        created = 0
        for device in devices:
            created += self._eval_device(device, rules, now)
        if created:
            logger.info("Alert evaluator created %s new alert(s)", created)
        return created

    def _eval_device(
        self,
        device: DeviceOut,
        rules: list[CepRuleOut],
        now: datetime,
    ) -> int:
        created = 0
        for rule in rules:
            value = _metric_value(device, rule.metric, now)
            matched = _compare(value, rule.operator, rule.threshold)
            if not matched:
                if self._read_streak(device.id, rule.id) != 0:
                    self._write_streak(device.id, rule.id, 0)
                continue

            streak = self._read_streak(device.id, rule.id) + 1
            self._write_streak(device.id, rule.id, streak)
            if streak < rule.consecutive_evals:
                continue

            if self._ensure_alert(
                device,
                rule=rule,
                message=_format_message(device, rule, value),
            ):
                created += 1
        return created

    def _ensure_alert(
        self,
        device: DeviceOut,
        *,
        rule: CepRuleOut,
        message: str,
    ) -> bool:
        try:
            existing = self._alerts.find_open_for_rule(device.id, rule.id)
            # Legacy P1 alerts used title-only dedupe (no ruleId yet).
            if existing is None:
                existing = self._alerts.find_open_alert(device.id, rule.name)
        except PyMongoError as exc:
            logger.warning("Alert dedupe lookup failed: %s", exc)
            return False
        if existing is not None:
            # Refresh copy on the open alert instead of creating another card.
            display_name = _device_display_name(device)
            needs_update = (
                existing.message != message
                or existing.device_name != display_name
                or existing.rule_id != rule.id
            )
            if needs_update:
                refreshed = existing.model_copy(
                    update={
                        "message": message,
                        "device_name": display_name,
                        "rule_id": rule.id,
                    }
                )
                try:
                    self._alerts.save_alert(refreshed)
                except PyMongoError as exc:
                    logger.warning("Alert refresh failed: %s", exc)
            return False

        alert = AlertOut(
            id=f"alert-{uuid.uuid4().hex[:12]}",
            deviceId=device.id,
            deviceName=_device_display_name(device),
            severity=rule.severity,
            title=rule.name,
            message=message,
            createdAt=datetime.now(timezone.utc),
            acknowledged=False,
            ruleId=rule.id,
        )
        try:
            saved = self._alerts.save_alert(alert)
        except PyMongoError as exc:
            logger.warning("Alert save failed: %s", exc)
            return False

        self._publisher.publish(
            event="alert.created",
            device_id=saved.device_id,
            payload={"alert": saved.model_dump(by_alias=True, mode="json")},
        )
        return True


async def run_alert_evaluator_loop(
    stop_event: asyncio.Event,
    settings: Settings | None = None,
) -> None:
    cfg = settings or get_settings()
    if not cfg.alert_evaluator_enabled:
        logger.info("Alert evaluator disabled by settings")
        return
    if not is_mongo_configured(cfg):
        logger.info("Alert evaluator idle — Mongo URI not configured")
        return

    evaluator = AlertEvaluator(cfg)
    interval = float(cfg.alert_eval_seconds)
    logger.info(
        "CEP alert evaluator started (every %ss; defaults cpu>=%.0f memory>=%.0f offline>=%ss)",
        interval,
        cfg.alert_cpu_percent,
        cfg.alert_memory_percent,
        cfg.alert_offline_seconds,
    )

    while not stop_event.is_set():
        try:
            await asyncio.to_thread(evaluator.evaluate_once)
        except Exception:  # noqa: BLE001 — keep loop alive
            logger.exception("Alert evaluator tick failed")
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval)
        except TimeoutError:
            continue

    logger.info("Alert evaluator stopped")

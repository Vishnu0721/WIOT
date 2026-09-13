"""Mongo store for CEP v1 threshold rules."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from pymongo import ASCENDING
from pymongo.errors import PyMongoError

from app.config import Settings, get_settings
from app.repositories.mongo.client import get_cep_rules_collection
from app.schemas import (
    AlertSeverity,
    CepMetric,
    CepOperator,
    CepRuleOut,
)

logger = logging.getLogger("wiot.api.mongo.cep")

_indexes_ready = False


def _ensure_indexes(settings: Settings) -> None:
    global _indexes_ready
    if _indexes_ready:
        return
    collection = get_cep_rules_collection(settings)
    try:
        collection.create_index([("id", ASCENDING)], unique=True)
        collection.create_index([("enabled", ASCENDING)])
        _indexes_ready = True
    except PyMongoError as exc:
        logger.warning("Could not ensure CEP rule indexes: %s", exc)


def _doc_to_rule(doc: dict[str, Any]) -> CepRuleOut:
    payload = {k: v for k, v in doc.items() if k != "_id"}
    return CepRuleOut.model_validate(payload)


def default_seed_rules(settings: Settings) -> list[CepRuleOut]:
    now = datetime.now(timezone.utc)
    return [
        CepRuleOut(
            id="rule-cpu",
            name="CPU above threshold",
            metric=CepMetric.CPU_PERCENT,
            operator=CepOperator.GTE,
            threshold=settings.alert_cpu_percent,
            severity=AlertSeverity.CRITICAL,
            enabled=True,
            consecutiveEvals=1,
            createdAt=now,
            updatedAt=now,
        ),
        CepRuleOut(
            id="rule-memory",
            name="Memory above threshold",
            metric=CepMetric.MEMORY_PERCENT,
            operator=CepOperator.GTE,
            threshold=settings.alert_memory_percent,
            severity=AlertSeverity.WARNING,
            enabled=True,
            consecutiveEvals=1,
            createdAt=now,
            updatedAt=now,
        ),
        CepRuleOut(
            id="rule-offline",
            name="Device offline",
            metric=CepMetric.OFFLINE_SECONDS,
            operator=CepOperator.GTE,
            threshold=float(settings.alert_offline_seconds),
            severity=AlertSeverity.WARNING,
            enabled=True,
            consecutiveEvals=1,
            createdAt=now,
            updatedAt=now,
        ),
    ]


class MongoCepRuleRepository:
    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()
        _ensure_indexes(self._settings)

    def ensure_defaults(self) -> int:
        """Insert default rules when the collection is empty. Returns inserted count."""
        collection = get_cep_rules_collection(self._settings)
        try:
            if collection.count_documents({}) > 0:
                return 0
            seeds = default_seed_rules(self._settings)
            for rule in seeds:
                collection.insert_one(rule.model_dump(by_alias=True, mode="json"))
            logger.info("Seeded %s default CEP rules", len(seeds))
            return len(seeds)
        except PyMongoError:
            logger.exception("CEP ensure_defaults failed")
            raise

    def list_rules(self, *, enabled_only: bool = False) -> list[CepRuleOut]:
        collection = get_cep_rules_collection(self._settings)
        query: dict[str, Any] = {"enabled": True} if enabled_only else {}
        try:
            docs = list(collection.find(query).sort("name", ASCENDING))
        except PyMongoError:
            logger.exception("CEP list_rules failed")
            raise
        return [_doc_to_rule(doc) for doc in docs]

    def get_rule(self, rule_id: str) -> CepRuleOut | None:
        collection = get_cep_rules_collection(self._settings)
        try:
            doc = collection.find_one({"id": rule_id})
        except PyMongoError:
            logger.exception("CEP get_rule failed")
            raise
        if doc is None:
            return None
        return _doc_to_rule(doc)

    def save_rule(self, rule: CepRuleOut) -> CepRuleOut:
        collection = get_cep_rules_collection(self._settings)
        payload = rule.model_dump(by_alias=True, mode="json")
        try:
            collection.replace_one({"id": rule.id}, payload, upsert=True)
        except PyMongoError:
            logger.exception("CEP save_rule failed")
            raise
        return rule

    def delete_rule(self, rule_id: str) -> bool:
        collection = get_cep_rules_collection(self._settings)
        try:
            result = collection.delete_one({"id": rule_id})
        except PyMongoError:
            logger.exception("CEP delete_rule failed")
            raise
        return result.deleted_count > 0

"""CEP v1 rule CRUD (admin)."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone

from pymongo.errors import PyMongoError

from app.config import get_settings
from app.errors import AppError
from app.repositories.mongo.cep_rules import MongoCepRuleRepository
from app.repositories.mongo.cep_streaks import MongoCepStreakRepository
from app.repositories.mongo.client import explain_mongo_error, is_mongo_configured
from app.schemas import CepRuleCreateIn, CepRuleDeleteOut, CepRuleOut, CepRulePatchIn

logger = logging.getLogger("wiot.api.cep")


class CepService:
    def __init__(self) -> None:
        self._settings = get_settings()
        if not is_mongo_configured(self._settings):
            raise AppError(
                "MONGO_REQUIRED",
                "CEP rules require MongoDB (set MONGODB_URI / WIOT_MONGODB_URI).",
                status_code=503,
            )
        self._repo = MongoCepRuleRepository(self._settings)

    def list_rules(self) -> list[CepRuleOut]:
        try:
            self._repo.ensure_defaults()
            return self._repo.list_rules()
        except PyMongoError as exc:
            raise AppError(
                "MONGO_UNAVAILABLE",
                f"Could not list CEP rules: {explain_mongo_error(exc)}",
                status_code=503,
            ) from exc

    def create_rule(self, payload: CepRuleCreateIn) -> CepRuleOut:
        now = datetime.now(timezone.utc)
        rule = CepRuleOut(
            id=f"rule-{uuid.uuid4().hex[:10]}",
            name=payload.name.strip(),
            metric=payload.metric,
            operator=payload.operator,
            threshold=payload.threshold,
            severity=payload.severity,
            enabled=payload.enabled,
            consecutiveEvals=payload.consecutive_evals,
            createdAt=now,
            updatedAt=now,
        )
        try:
            self._repo.ensure_defaults()
            return self._repo.save_rule(rule)
        except PyMongoError as exc:
            raise AppError(
                "MONGO_UNAVAILABLE",
                f"Could not create CEP rule: {explain_mongo_error(exc)}",
                status_code=503,
            ) from exc

    def patch_rule(self, rule_id: str, payload: CepRulePatchIn) -> CepRuleOut:
        try:
            existing = self._repo.get_rule(rule_id)
            if existing is None:
                raise AppError(
                    "CEP_RULE_NOT_FOUND",
                    f'CEP rule "{rule_id}" was not found.',
                    status_code=404,
                )

            updates = payload.model_dump(exclude_unset=True, by_alias=False)
            if "name" in updates and isinstance(updates["name"], str):
                updates["name"] = updates["name"].strip()

            updated = existing.model_copy(
                update={
                    **updates,
                    "updated_at": datetime.now(timezone.utc),
                }
            )
            return self._repo.save_rule(updated)
        except AppError:
            raise
        except PyMongoError as exc:
            raise AppError(
                "MONGO_UNAVAILABLE",
                f"Could not update CEP rule: {explain_mongo_error(exc)}",
                status_code=503,
            ) from exc

    def delete_rule(self, rule_id: str) -> CepRuleDeleteOut:
        try:
            existing = self._repo.get_rule(rule_id)
            if existing is None:
                raise AppError(
                    "CEP_RULE_NOT_FOUND",
                    f'CEP rule "{rule_id}" was not found.',
                    status_code=404,
                )
            if not self._repo.delete_rule(rule_id):
                raise AppError(
                    "CEP_RULE_NOT_FOUND",
                    f'CEP rule "{rule_id}" was not found.',
                    status_code=404,
                )
            deleted_streaks = 0
            try:
                deleted_streaks = MongoCepStreakRepository(
                    self._settings
                ).delete_for_rule(rule_id)
            except PyMongoError as streak_exc:
                # Rule is already gone; streak cleanup is best-effort.
                logger.warning(
                    "CEP streak cleanup failed for %s: %s",
                    rule_id,
                    explain_mongo_error(streak_exc),
                )
            return CepRuleDeleteOut(
                id=rule_id,
                deleted=True,
                deletedStreaks=deleted_streaks,
            )
        except AppError:
            raise
        except PyMongoError as exc:
            raise AppError(
                "MONGO_UNAVAILABLE",
                f"Could not delete CEP rule: {explain_mongo_error(exc)}",
                status_code=503,
            ) from exc

"""Portal branding (name + optional logo data URL)."""

from __future__ import annotations

import logging
import threading
from typing import Any

from pymongo.errors import PyMongoError

from app.config import Settings, get_settings
from app.repositories.mongo.client import (
    get_mongo_client,
    is_mongo_configured,
)
from app.schemas import PortalBrandingOut

logger = logging.getLogger("wiot.api.portal_branding")

_DEFAULT_NAME = "wIoT"
_DOC_ID = "portal"
_lock = threading.Lock()
_memory: dict[str, Any] = {
    "portalName": _DEFAULT_NAME,
    "logoDataUrl": None,
}


def _collection(settings: Settings):
    client = get_mongo_client(settings)
    return client[settings.resolved_mongodb_database]["portal_branding"]


def get_branding(settings: Settings | None = None) -> PortalBrandingOut:
    cfg = settings or get_settings()
    if is_mongo_configured(cfg):
        try:
            doc = _collection(cfg).find_one({"_id": _DOC_ID})
            if doc:
                return PortalBrandingOut(
                    portalName=str(doc.get("portalName") or _DEFAULT_NAME).strip()
                    or _DEFAULT_NAME,
                    logoDataUrl=(doc.get("logoDataUrl") or None),
                )
        except PyMongoError:
            logger.exception("Could not read portal branding; using defaults")
    with _lock:
        return PortalBrandingOut(
            portalName=str(_memory.get("portalName") or _DEFAULT_NAME),
            logoDataUrl=_memory.get("logoDataUrl"),
        )


def update_branding(
    *,
    portal_name: str | None,
    logo_data_url: str | None,
    clear_logo: bool = False,
    settings: Settings | None = None,
) -> PortalBrandingOut:
    cfg = settings or get_settings()
    current = get_branding(cfg)
    name = (
        portal_name.strip()
        if isinstance(portal_name, str) and portal_name.strip()
        else current.portal_name
    )
    logo: str | None
    if clear_logo:
        logo = None
    elif logo_data_url is not None:
        logo = logo_data_url.strip() or None
        if logo and not logo.startswith("data:image/"):
            raise ValueError("Logo must be a data:image/... URL")
        if logo and len(logo) > 350_000:
            raise ValueError("Logo is too large (max ~250KB encoded)")
    else:
        logo = current.logo_data_url

    payload = {"portalName": name, "logoDataUrl": logo}
    if is_mongo_configured(cfg):
        try:
            _collection(cfg).update_one(
                {"_id": _DOC_ID},
                {"$set": payload},
                upsert=True,
            )
        except PyMongoError:
            logger.exception("Could not save portal branding")
            raise
    with _lock:
        _memory.update(payload)
    return PortalBrandingOut(portalName=name, logoDataUrl=logo)

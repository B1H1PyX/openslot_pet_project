"""Platform-admin mutation audit (T-Admin-8)."""

from __future__ import annotations

import json
import logging
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AdminAuditEvent

logger = logging.getLogger("app.admin_audit")


async def record_admin_action(
    db: AsyncSession,
    *,
    admin_user_id: int,
    action: str,
    entity_type: str = "",
    entity_id: int | None = None,
    detail: dict[str, Any] | str | None = None,
) -> AdminAuditEvent:
    if isinstance(detail, dict):
        detail_text = json.dumps(detail, ensure_ascii=False, sort_keys=True)
    else:
        detail_text = (detail or "")[:2000]
    row = AdminAuditEvent(
        admin_user_id=admin_user_id,
        action=action[:64],
        entity_type=(entity_type or "")[:32],
        entity_id=entity_id,
        detail=detail_text,
    )
    db.add(row)
    await db.flush()
    logger.info(
        "admin_audit admin_id=%s action=%s entity=%s:%s",
        admin_user_id,
        action,
        entity_type,
        entity_id,
    )
    return row

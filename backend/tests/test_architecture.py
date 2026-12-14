"""Architecture guards: domain helpers stay independent of HTTP routers."""

from __future__ import annotations

import ast
from pathlib import Path

from app.core.access import current_member_role, forbid_unless
from app.db.models import MemberRole
from app.services.crm_board import kanban_columns
from app.services.customers import CRM_STAGES, advance_customer_stage

BACKEND_ROOT = Path(__file__).resolve().parents[1]


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
        elif isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
    return modules


class _Req:
    def __init__(self, role=None):
        self.state = type("S", (), {})()
        self.session = {}
        if role is not None:
            self.state.membership = type("M", (), {"role": role})()


class _Customer:
    def __init__(self, stage="new"):
        self.stage = stage


def test_advance_stage_is_in_customer_domain():
    row = _Customer("new")
    advance_customer_stage(row)
    assert row.stage == "in_progress"
    advance_customer_stage(row)
    assert row.stage == "regular"
    advance_customer_stage(row)
    assert row.stage == "regular"


def test_kanban_columns_group_by_stage():
    columns = kanban_columns(
        [
            {"id": 1, "name": "A", "stage": "new"},
            {"id": 2, "name": "B", "stage": "regular"},
        ]
    )
    by_code = {col["code"]: col for col in columns}
    assert [c["name"] for c in by_code["new"]["customers"]] == ["A"]
    assert [c["name"] for c in by_code["regular"]["customers"]] == ["B"]
    assert {code for code, _ in CRM_STAGES} == set(by_code)


def test_forbid_unless_allows_owner():
    request = _Req(MemberRole.owner)
    assert forbid_unless(request, MemberRole.owner) is None
    assert current_member_role(request) == MemberRole.owner


def test_forbid_unless_blocks_staff():
    request = _Req(MemberRole.staff)
    blocked = forbid_unless(request, MemberRole.owner)
    assert blocked is not None
    assert blocked.status_code == 302


def test_booking_depends_on_customers_not_orders():
    mods = _imported_modules(BACKEND_ROOT / "app/services/booking.py")
    assert "app.services.customers" in mods
    assert "app.services.orders" not in mods


def test_orders_depend_on_customers_not_booking():
    mods = _imported_modules(BACKEND_ROOT / "app/services/orders.py")
    assert "app.services.customers" in mods
    assert "app.services.booking" not in mods


def test_cabinet_http_is_split_by_context():
    from app.api.cabinet import (
        appointments_router,
        billing_router,
        channels_router,
        customers_router,
        growth_router,
        ops_router,
        settings_router,
    )
    from app.api.dashboard import router

    assert appointments_router.routes
    assert customers_router.routes
    assert ops_router.routes
    assert channels_router.routes
    assert settings_router.routes
    assert growth_router.routes
    assert billing_router.routes
    assert any(getattr(route, "path", "") == "/app" for route in router.routes)


def test_cabinet_modules_keep_context_specific_imports():
    cabinet = BACKEND_ROOT / "app/api/cabinet"
    appointments = (cabinet / "appointments.py").read_text(encoding="utf-8")
    channels = (cabinet / "channels.py").read_text(encoding="utf-8")
    growth = (cabinet / "growth.py").read_text(encoding="utf-8")
    assert "rating_summary" not in appointments
    assert "is_hospitality" in channels
    assert "has_text_bot" in channels
    assert "MemberRole" in channels
    assert "from app.services.reviews import rating_summary" in growth

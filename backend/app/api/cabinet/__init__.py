"""Cabinet HTTP routers split by bounded context.

Each module owns one slice of `/app` screens. Shared template context lives in
`app.api.cabinet_ctx`; role/add-on gates live in `app.core.access`.
"""

from app.api.cabinet.appointments import router as appointments_router
from app.api.cabinet.billing import router as billing_router
from app.api.cabinet.builder import router as builder_router
from app.api.cabinet.channels import router as channels_router
from app.api.cabinet.customers import router as customers_router
from app.api.cabinet.growth import router as growth_router
from app.api.cabinet.ops import router as ops_router
from app.api.cabinet.settings import router as settings_router

__all__ = [
    "appointments_router",
    "billing_router",
    "builder_router",
    "channels_router",
    "customers_router",
    "growth_router",
    "ops_router",
    "settings_router",
]

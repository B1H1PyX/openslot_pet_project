"""English text for server-rendered pages, keyed by the Ukrainian source string.

One module per area so translations can be edited side by side without conflicts.
"""

from __future__ import annotations

from app.i18n_en import admin, base, cabinet, cabinet_ops, growth, marketing, public, server

# base comes last: it holds the shared terms and settles words the page groups translated differently.
EN: dict[str, str] = {
    **public.EN,
    **marketing.EN,
    **cabinet.EN,
    **cabinet_ops.EN,
    **growth.EN,
    **admin.EN,
    **server.EN,
    **base.EN,
}

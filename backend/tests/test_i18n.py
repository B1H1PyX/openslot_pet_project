"""Server pages in Ukrainian and English."""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.i18n import get_lang, jinja_gettext, resolve_lang, set_lang, tr
from app.core.i18n_audit import TEMPLATES_DIR, missing_english, template_leftovers
from app.i18n_en import EN
from app.main import create_app


@pytest.mark.parametrize(
    ("cookie", "accept", "expected"),
    [
        ("en", "uk-UA,uk", "en"),
        ("uk", "en-US", "uk"),
        (None, "uk-UA,uk;q=0.9", "uk"),
        (None, "en-GB,en;q=0.9", "en"),
        ("fr", None, "uk"),
        (None, None, "uk"),
    ],
)
def test_resolve_lang(cookie: str | None, accept: str | None, expected: str) -> None:
    assert resolve_lang(cookie, accept) == expected


def test_tr_falls_back_to_source_and_formats() -> None:
    set_lang("en")
    try:
        assert tr("Такого рядка немає в словнику {n}", n=3) == "Такого рядка немає в словнику 3"
        assert jinja_gettext(None) is None
        key = next(iter(EN))
        assert tr(key) == EN[key]
    finally:
        set_lang("uk")
    assert get_lang() == "uk"


def test_every_template_string_is_wrapped() -> None:
    leftovers = [
        f"{item.path.name}:{item.line}: {item.text}"
        for path in sorted(TEMPLATES_DIR.glob("*.html"))
        for item in template_leftovers(path)
    ]
    assert not leftovers, "Ukrainian text outside _():\n" + "\n".join(leftovers[:50])


def test_every_wrapped_string_has_english() -> None:
    missing = missing_english()
    assert not missing, "No English for:\n" + "\n".join(
        f"{path.name}: {key!r}" for key, path in list(missing.items())[:50]
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/", "/pricing", "/about", "/contacts"])
async def test_marketing_pages_follow_language_cookie(path: str) -> None:
    app = create_app()
    transport = ASGITransport(app=app)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            uk = await client.get(path, cookies={"openslot_lang": "uk"})
            en = await client.get(path, cookies={"openslot_lang": "en"})
    assert uk.status_code == en.status_code == 200
    assert '<html lang="uk">' in uk.text
    assert '<html lang="en">' in en.text
    assert "Ціни" in uk.text
    assert "Ціни" not in en.text and "Pricing" in en.text

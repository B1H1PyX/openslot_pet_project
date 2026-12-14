"""Ukrainian/English for server-rendered pages.

Templates and handlers keep the Ukrainian source text and wrap it: `{{ _("Записи") }}` in Jinja,
`tr("Записи")` in Python. With English selected the text is looked up in `app.i18n_en`; a missing
entry falls back to the Ukrainian source, and a test lists every missing entry.

The language comes from the `openslot_lang` cookie (set by the UA/EN switch on every page,
including the React cabinet), else from Accept-Language. A context variable carries it for the
current request, so `tr()` works in services without passing the request around.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextvars import ContextVar
from typing import Any, Literal

from starlette.types import ASGIApp, Receive, Scope, Send

Lang = Literal["uk", "en"]

LANG_COOKIE = "openslot_lang"
DEFAULT_LANG: Lang = "uk"
_current: ContextVar[Lang] = ContextVar("openslot_lang", default=DEFAULT_LANG)


def get_lang() -> Lang:
    return _current.get()


def set_lang(lang: Lang) -> None:
    """For tests and background jobs; requests get their language from LanguageMiddleware."""
    _current.set(lang)


def resolve_lang(cookie: str | None, accept_language: str | None) -> Lang:
    if cookie in ("uk", "en"):
        return cookie  # type: ignore[return-value]
    if not accept_language:
        return DEFAULT_LANG
    # Ukrainian (and Russian) speakers get Ukrainian; any other browser language gets English.
    first = accept_language.split(",")[0].strip().lower()
    return "uk" if first.startswith(("uk", "ru")) else "en"


def _english() -> Mapping[str, str]:
    from app.i18n_en import EN

    return EN


def tr(text: str, /, **values: Any) -> str:
    """Translate Ukrainian source text for the current request; `{name}` gets `values`."""
    if get_lang() == "en" and text:
        text = _english().get(text, text)
    return text.format(**values) if values else text


class TranslatedLabels(Mapping[str, str]):
    """Read-only code-to-label map whose labels follow the current request's language.

    Module-level label dicts are built at import time, before any request, so they keep the
    Ukrainian source and translate on lookup.
    """

    def __init__(self, labels: Mapping[str, str]) -> None:
        self._labels = dict(labels)

    def __getitem__(self, key: str) -> str:
        return tr(self._labels[key])

    def __iter__(self) -> Iterator[str]:
        return iter(self._labels)

    def __len__(self) -> int:
        return len(self._labels)


def jinja_gettext(text: Any, /, **values: Any) -> Any:
    """Jinja `_()`: returns plain text (autoescaped as usual); non-strings pass through."""
    if not isinstance(text, str) or not text:
        return text
    return tr(text, **values)


def _cookie_value(headers: list[tuple[bytes, bytes]]) -> tuple[str | None, str | None]:
    cookie_lang: str | None = None
    accept: str | None = None
    for name, value in headers:
        if name == b"cookie":
            for part in value.decode("latin-1").split(";"):
                key, _, val = part.strip().partition("=")
                if key == LANG_COOKIE:
                    cookie_lang = val
        elif name == b"accept-language":
            accept = value.decode("latin-1")
    return cookie_lang, accept


class LanguageMiddleware:
    """Pure ASGI middleware, so the context variable is visible to the endpoint and templates."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        cookie_lang, accept = _cookie_value(scope.get("headers") or [])
        token = _current.set(resolve_lang(cookie_lang, accept))
        try:
            await self.app(scope, receive, send)
        finally:
            _current.reset(token)


def install_jinja(env: Any) -> None:
    env.globals["_"] = jinja_gettext
    env.globals["current_lang"] = get_lang

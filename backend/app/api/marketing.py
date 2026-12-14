from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app.core.deps import get_current_user
from app.core.i18n import tr
from app.core.templates_ctx import brand_ctx, pop_flash

router = APIRouter(tags=["marketing"])

# Fully disabled verticals (CEO: no «скоро» doors — purge from hub/landing).
DISABLED_VERTICAL_SLUGS = frozenset({"cafes", "restaurants", "shops"})


def _t(request: Request):
    return request.app.state.templates


def _ctx(request: Request, user=None, **extra):
    return {
        "user": user,
        **brand_ctx(),
        **pop_flash(request),
        **extra,
    }


def hospitality_resource_ui_ready() -> bool:
    """Legacy gate — hospitality verticals are fully purged from public hub."""
    return False


# Canon marketing matrix — only masters is public.
VERTICALS: dict[str, dict] = {
    "masters": {
        "slug": "masters",
        "mode": "appointments",
        "title": "Майстри й сервіс",
        "eyebrow": "Запис",
        "meta": "Запис клієнтів для майстрів: бот у Telegram, сторінка запису, нагадування й QR замість Direct і дзвінків.",
        "pain": "Direct і дзвінки гублять записи. Неявки бʼють по графіку.",
        "offer": [
            "Бот у Telegram приймає запис без переписки в Direct",
            "Сторінка запису для Instagram і Google",
            "Нагадування й QR, щоб менше неявок",
        ],
        "cta_label": "Створити запис за 15 хв",
        "cta_ready": True,
        "not_for": "Не склад і каса. Не маркетплейс майстрів.",
        "hub_blurb": "Салони, барбери, манікюр, масаж, репетитори — один графік і слоти без Direct.",
    },
}

HUB_ORDER = ("masters",)

_TEXT_FIELDS = ("title", "eyebrow", "meta", "pain", "cta_label", "not_for", "hub_blurb")


def _localized(vertical: dict) -> dict:
    """Copy of a vertical with its page text in the request language (call time, not import)."""
    data = dict(vertical)
    for key in _TEXT_FIELDS:
        data[key] = tr(vertical[key])
    data["offer"] = [tr(line) for line in vertical["offer"]]
    return data


def _vertical_page_ctx(slug: str) -> dict:
    vertical = VERTICALS.get(slug)
    if not vertical:
        raise HTTPException(status_code=404, detail="Vertical not found")
    data = _localized(vertical)
    data["signup_href"] = "/auth/register"
    return data


@router.get("/about", response_class=HTMLResponse)
async def about_page(request: Request, user=Depends(get_current_user)):
    return _t(request).TemplateResponse(request, "about.html", _ctx(request, user))


@router.get("/use-cases", response_class=HTMLResponse)
async def use_cases_page(request: Request, user=Depends(get_current_user)):
    cards = [_localized(VERTICALS[slug]) for slug in HUB_ORDER]
    return _t(request).TemplateResponse(
        request,
        "use_cases.html",
        _ctx(request, user, vertical_cards=cards),
    )


@router.get("/use-cases/{slug}", response_class=HTMLResponse)
async def use_case_vertical_page(slug: str, request: Request, user=Depends(get_current_user)):
    if slug in DISABLED_VERTICAL_SLUGS:
        return RedirectResponse(url="/use-cases/masters", status_code=307)
    if slug not in VERTICALS:
        raise HTTPException(status_code=404, detail="Vertical not found")
    return _t(request).TemplateResponse(
        request,
        "use_case_vertical.html",
        _ctx(request, user, vertical=_vertical_page_ctx(slug)),
    )


@router.get("/contacts", response_class=HTMLResponse)
async def contacts_page(request: Request, user=Depends(get_current_user)):
    return _t(request).TemplateResponse(request, "contacts.html", _ctx(request, user))


@router.get("/migrate", response_class=HTMLResponse)
async def migrate_page(request: Request, user=Depends(get_current_user)):
    return _t(request).TemplateResponse(request, "migrate.html", _ctx(request, user))


@router.get("/pricing", response_class=HTMLResponse)
async def pricing_page(request: Request, user=Depends(get_current_user)):
    return _t(request).TemplateResponse(request, "pricing.html", _ctx(request, user))

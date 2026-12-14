from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select

from app.core.deps import DbSession, get_current_user
from app.core.i18n import tr
from app.core.ratelimit import login_ip_limiter, login_limiter, register_limiter
from app.core.security import MIN_PASSWORD_LENGTH, hash_password_async, verify_password_async
from app.core.templates_ctx import brand_ctx, pop_flash, set_flash, set_flash_error
from app.core.textutil import normalize_person_name
from app.db.models import User
from app.services.onboarding import create_business_for_user
from app.services.vertical import MODE_CHOICES, coerce_launchable_mode
from app.services.workspace import (
    WorkspaceError,
    accept_invite,
    get_invite_by_token,
    role_label,
)

router = APIRouter(tags=["auth"])


def _templates(request: Request):
    return request.app.state.templates


def _register_ctx(
    request: Request,
    *,
    error=None,
    email="",
    full_name="",
    business_name="",
    business_mode="appointments",
    ref="",
    invite=None,
):
    invite_business = ""
    invite_role = ""
    invite_token = ""
    if invite is not None:
        invite_token = invite.token
        invite_business = invite.business.name if invite.business else ""
        invite_role = role_label(invite.role)
    return {
        "error": error,
        "ref": ref,
        "email": email,
        "full_name": full_name,
        "business_name": business_name,
        "business_mode": business_mode,
        "mode_choices": MODE_CHOICES,
        "invite_token": invite_token,
        "invite_business": invite_business,
        "invite_role": invite_role,
        "user": None,
        **brand_ctx(),
        **pop_flash(request),
    }


@router.get("/auth/register", response_class=HTMLResponse)
async def register_form(request: Request, user=Depends(get_current_user)):
    if user:
        return RedirectResponse("/app", status_code=302)
    qref = (request.query_params.get("ref") or "").strip().upper()
    if qref:
        request.session["referral_code"] = qref
    ref = qref or request.session.get("referral_code")
    return _templates(request).TemplateResponse(
        request,
        "auth_register.html",
        _register_ctx(request, ref=ref or ""),
    )


@router.post("/auth/register")
async def register(
    request: Request,
    db: DbSession,
    email: str = Form(...),
    password: str = Form(...),
    full_name: str = Form(""),
    business_name: str = Form(""),
    referral_code: str = Form(""),
    business_mode: str = Form("appointments"),
    invite_token: str = Form(""),
):
    email = email.strip().lower()
    full_name = normalize_person_name(full_name)
    business_name = business_name.strip()
    ref_raw = (referral_code or request.session.get("referral_code") or "").strip().upper()
    token = (invite_token or request.session.get("invite_token") or "").strip()

    async def error_page(msg: str, status: int = 400, invite=None):
        if invite is None and token:
            invite = await get_invite_by_token(db, token)
        return _templates(request).TemplateResponse(
            request,
            "auth_register.html",
            _register_ctx(
                request,
                error=msg,
                email=email,
                full_name=full_name,
                business_name=business_name,
                business_mode=business_mode,
                ref=ref_raw,
                invite=invite,
            ),
            status_code=status,
        )

    client_ip = request.client.host if request.client else "unknown"
    if not register_limiter.hit(client_ip):
        return await error_page(tr("Забагато реєстрацій. Спробуйте пізніше."), status=429)

    invite = await get_invite_by_token(db, token) if token else None
    if token and not invite:
        return await error_page(tr("Запрошення недійсне або вже використане"))
    if invite and invite.email != email:
        return await error_page(tr("Це запрошення надіслане на іншу пошту"), invite=invite)
    if not invite and not business_name:
        return await error_page(tr("Вкажіть назву бізнесу"))

    existing = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if existing:
        return await error_page(tr("Email уже зареєстрований"), invite=invite)
    if len(password) < MIN_PASSWORD_LENGTH:
        return await error_page(
            tr("Пароль мінімум {n} символів", n=MIN_PASSWORD_LENGTH), invite=invite
        )

    user = User(
        email=email,
        password_hash=await hash_password_async(password),
        full_name=full_name or email.split("@")[0],
    )
    db.add(user)
    await db.flush()
    from app.services.wallet import credit_signup_bonus

    await credit_signup_bonus(db, user.id)

    # Product launch: only appointments; shop/hospitality stay «скоро».
    mode = coerce_launchable_mode(business_mode)
    type_map = {
        "appointments": "beauty",
        "shop": "clothing",
        "hospitality": "cafe",
    }

    if invite:
        try:
            joined = await accept_invite(db, token=invite.token, user=user)
        except WorkspaceError as exc:
            return await error_page(str(exc), invite=invite)
        await db.commit()
        request.session.clear()  # new account: drop any pre-signup session state
        request.session["user_id"] = user.id
        request.session["active_business_id"] = joined.id
        request.session.pop("referral_code", None)
        request.session.pop("invite_token", None)
        request.session["flash"] = tr("Ви в проєкті «{name}». Ласкаво просимо!", name=joined.name)
        return RedirectResponse("/app", status_code=302)

    created = await create_business_for_user(
        db,
        user,
        name=business_name,
        business_type=type_map.get(mode, "beauty"),
        mode=mode,
        referral_code=ref_raw or None,
    )
    await db.commit()

    request.session.clear()  # new account: drop any pre-signup session state
    request.session["user_id"] = user.id
    request.session["active_business_id"] = created.id
    request.session.pop("referral_code", None)
    request.session["flash"] = tr(
        "Акаунт створено. Далі — один крок на головній: до тестового запису."
    )
    return RedirectResponse("/app", status_code=302)


@router.get("/auth/login", response_class=HTMLResponse)
async def login_form(request: Request, user=Depends(get_current_user)):
    if user:
        return RedirectResponse("/app", status_code=302)
    return _templates(request).TemplateResponse(
        request,
        "auth_login.html",
        {"error": None, "email": "", "user": None, **brand_ctx(), **pop_flash(request)},
    )


@router.post("/auth/login")
async def login(
    request: Request,
    db: DbSession,
    email: str = Form(...),
    password: str = Form(...),
):
    email = email.strip().lower()

    def login_error(msg: str, status: int):
        return _templates(request).TemplateResponse(
            request,
            "auth_login.html",
            {
                "error": msg,
                "email": email,
                "user": None,
                **brand_ctx(),
                **pop_flash(request),
            },
            status_code=status,
        )

    client_ip = request.client.host if request.client else "unknown"
    throttle_key = f"{client_ip}:{email}"
    if not login_ip_limiter.hit(client_ip) or not login_limiter.hit(throttle_key):
        return login_error(tr("Забагато спроб входу. Спробуйте ще раз за кілька хвилин."), 429)

    user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    password_ok = await verify_password_async(password, user.password_hash if user else None)
    if not user or not password_ok:
        return login_error(tr("Невірний email або пароль"), 400)
    if not user.is_active:
        return login_error(tr("Акаунт деактивовано. Зверніться до підтримки."), 403)

    login_limiter.reset(throttle_key)
    token = (request.session.get("invite_token") or "").strip()
    # Fresh session on login: nothing from an earlier visitor carries over.
    request.session.clear()
    request.session["user_id"] = user.id
    if token:
        try:
            joined = await accept_invite(db, token=token, user=user)
            await db.commit()
            request.session["active_business_id"] = joined.id
            request.session.pop("invite_token", None)
            request.session["flash"] = tr("Ви в проєкті «{name}»", name=joined.name)
            return RedirectResponse("/app", status_code=302)
        except WorkspaceError:
            pass
    request.session["flash"] = tr("Ви увійшли в кабінет")
    return RedirectResponse("/app", status_code=302)


@router.get("/auth/invite/{token}", response_class=HTMLResponse)
async def invite_landing(
    token: str,
    request: Request,
    db: DbSession,
    user=Depends(get_current_user),
):
    invite = await get_invite_by_token(db, token)
    if not invite:
        set_flash_error(request, tr("Запрошення недійсне або вже використане"))
        return RedirectResponse("/auth/login", status_code=302)
    request.session["invite_token"] = invite.token
    if user:
        try:
            joined = await accept_invite(db, token=invite.token, user=user)
            await db.commit()
        except WorkspaceError as exc:
            set_flash_error(request, str(exc))
            return RedirectResponse("/app", status_code=302)
        request.session["active_business_id"] = joined.id
        request.session.pop("invite_token", None)
        set_flash(request, tr("Ви в проєкті «{name}»", name=joined.name))
        return RedirectResponse("/app", status_code=302)
    return _templates(request).TemplateResponse(
        request,
        "auth_register.html",
        _register_ctx(
            request,
            email=invite.email,
            invite=invite,
        ),
    )


@router.post("/auth/logout")
async def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/", status_code=302)

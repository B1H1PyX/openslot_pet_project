"""JSON auth for React /app strangler (httpOnly cookie session).

Kept separate from HTML auth routes so Jinja forms stay untouched and
parallel HTML edits cannot drop the SPA API.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import select

from app.core.csrf import ensure_csrf_token
from app.core.deps import DbSession, get_current_user
from app.core.ratelimit import login_ip_limiter, login_limiter, register_limiter
from app.core.security import MIN_PASSWORD_LENGTH, hash_password_async, verify_password_async
from app.db.models import User
from app.services.onboarding import create_business_for_user
from app.services.workspace import (
    WorkspaceError,
    accept_invite,
    get_invite_by_token,
    list_memberships,
    project_summaries,
    role_value,
)

router = APIRouter(tags=["spa-auth"])


class LoginBody(BaseModel):
    email: str
    password: str


class RegisterBody(BaseModel):
    email: str
    password: str
    full_name: str = ""
    business_name: str = ""
    referral_code: str = ""
    invite_token: str = ""


def _public_user(user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name or "",
    }


async def _auth_context(request: Request, db: DbSession, user: User) -> dict:
    memberships = await list_memberships(db, user.id)
    active_id = request.session.get("active_business_id")
    businesses = project_summaries(memberships, active_id)
    business_id = None
    role = None
    mode = None
    if memberships:
        chosen = None
        for member, business in memberships:
            if business.id == active_id:
                chosen = (member, business)
                break
        if chosen is None:
            chosen = memberships[0]
        member, business = chosen
        business_id = business.id
        role = role_value(member.role)
        mode = getattr(business, "mode", None) or "appointments"
        request.session["active_business_id"] = business_id
        businesses = project_summaries(memberships, business_id)
    return {
        "business_id": business_id,
        "role": role,
        "mode": mode,
        "businesses": businesses,
    }


@router.get("/api/auth/me")
async def api_me(request: Request, db: DbSession, user=Depends(get_current_user)):
    if not user:
        return {
            "ok": True,
            "authenticated": False,
            "user": None,
            "business_id": None,
            "role": None,
            "mode": None,
            "businesses": [],
            "csrf_token": ensure_csrf_token(request),
        }
    ctx = await _auth_context(request, db, user)
    return {
        "ok": True,
        "authenticated": True,
        "user": _public_user(user),
        "csrf_token": ensure_csrf_token(request),
        **ctx,
    }


@router.post("/api/auth/login")
async def api_login(request: Request, db: DbSession, body: LoginBody):
    email = body.email.strip().lower()
    client_ip = request.client.host if request.client else "unknown"
    throttle_key = f"{client_ip}:{email}"
    if not login_ip_limiter.hit(client_ip) or not login_limiter.hit(throttle_key):
        return JSONResponse(
            {
                "ok": False,
                "error": "Забагато спроб входу. Спробуйте ще раз за кілька хвилин.",
            },
            status_code=429,
        )

    user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    password_ok = await verify_password_async(body.password, user.password_hash if user else None)
    if not user or not password_ok:
        return JSONResponse(
            {"ok": False, "error": "Невірний email або пароль"},
            status_code=400,
        )
    if not user.is_active:
        return JSONResponse(
            {"ok": False, "error": "Акаунт деактивовано. Зверніться до підтримки."},
            status_code=403,
        )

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
        except WorkspaceError:
            pass
    ctx = await _auth_context(request, db, user)
    return {
        "ok": True,
        "authenticated": True,
        "user": _public_user(user),
        "redirect": "/app",
        "csrf_token": ensure_csrf_token(request),
        **ctx,
    }


@router.post("/api/auth/register")
async def api_register(request: Request, db: DbSession, body: RegisterBody):
    """SPA register — appointments-only (shop/HoReCa not offered in React UI)."""
    email = body.email.strip().lower()
    full_name = body.full_name.strip()
    business_name = body.business_name.strip()
    ref_raw = (body.referral_code or request.session.get("referral_code") or "").strip().upper()
    token = (body.invite_token or request.session.get("invite_token") or "").strip()

    client_ip = request.client.host if request.client else "unknown"
    if not register_limiter.hit(client_ip):
        return JSONResponse(
            {"ok": False, "error": "Забагато реєстрацій. Спробуйте пізніше."},
            status_code=429,
        )

    invite = await get_invite_by_token(db, token) if token else None
    if token and not invite:
        return JSONResponse(
            {"ok": False, "error": "Запрошення недійсне або вже використане"},
            status_code=400,
        )
    if invite and invite.email != email:
        return JSONResponse(
            {"ok": False, "error": "Це запрошення надіслане на іншу пошту"},
            status_code=400,
        )
    if not invite and not business_name:
        return JSONResponse(
            {"ok": False, "error": "Вкажіть назву бізнесу"},
            status_code=400,
        )

    existing = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if existing:
        return JSONResponse(
            {"ok": False, "error": "Email уже зареєстрований"},
            status_code=400,
        )
    if len(body.password) < MIN_PASSWORD_LENGTH:
        return JSONResponse(
            {"ok": False, "error": f"Пароль мінімум {MIN_PASSWORD_LENGTH} символів"},
            status_code=400,
        )

    user = User(
        email=email,
        password_hash=await hash_password_async(body.password),
        full_name=full_name or email.split("@")[0],
    )
    db.add(user)
    await db.flush()
    from app.services.wallet import credit_signup_bonus

    await credit_signup_bonus(db, user.id)

    if invite:
        try:
            joined = await accept_invite(db, token=invite.token, user=user)
        except WorkspaceError as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)
        await db.commit()
        request.session.clear()  # new account: drop any pre-signup session state
        request.session["user_id"] = user.id
        request.session["active_business_id"] = joined.id
        request.session.pop("referral_code", None)
        request.session.pop("invite_token", None)
        ctx = await _auth_context(request, db, user)
        return {
            "ok": True,
            "authenticated": True,
            "user": _public_user(user),
            "redirect": "/app",
            "csrf_token": ensure_csrf_token(request),
            **ctx,
        }

    created = await create_business_for_user(
        db,
        user,
        name=business_name,
        business_type="beauty",
        mode="appointments",
        referral_code=ref_raw or None,
    )
    await db.commit()

    request.session.clear()  # new account: drop any pre-signup session state
    request.session["user_id"] = user.id
    request.session["active_business_id"] = created.id
    request.session.pop("referral_code", None)
    ctx = await _auth_context(request, db, user)
    return {
        "ok": True,
        "authenticated": True,
        "user": _public_user(user),
        "redirect": "/app",
        "csrf_token": ensure_csrf_token(request),
        **ctx,
    }


@router.post("/api/auth/logout")
async def api_logout(request: Request):
    request.session.clear()
    return {
        "ok": True,
        "authenticated": False,
        "user": None,
        "business_id": None,
        "role": None,
        "mode": None,
        "businesses": [],
        "csrf_token": None,
    }

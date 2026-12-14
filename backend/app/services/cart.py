"""Session cart shared by the public store and Mini App."""

from __future__ import annotations

from fastapi import Request


def cart_key(business_id: int) -> str:
    return f"cart_{business_id}"


def get_cart(request: Request, business_id: int) -> dict[str, int]:
    raw = request.session.get(cart_key(business_id)) or {}
    out: dict[str, int] = {}
    if isinstance(raw, dict):
        for key, qty in raw.items():
            try:
                parsed = max(0, int(qty))
            except (TypeError, ValueError):
                continue
            if parsed:
                out[str(int(key))] = parsed
    return out


def save_cart(request: Request, business_id: int, cart: dict[str, int]) -> None:
    cleaned = {str(int(key)): max(0, int(qty)) for key, qty in cart.items() if int(qty) > 0}
    request.session[cart_key(business_id)] = cleaned


def add_to_cart(
    request: Request, business_id: int, product_id: int, qty: int = 1
) -> dict[str, int]:
    cart = get_cart(request, business_id)
    key = str(int(product_id))
    cart[key] = cart.get(key, 0) + max(1, int(qty))
    save_cart(request, business_id, cart)
    return cart


def cart_qty(cart: dict[str, int], product_id: int) -> int:
    return int(cart.get(str(int(product_id)), 0) or 0)

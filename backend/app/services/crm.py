"""Outbound CRM events with provider-native payloads."""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from app.db.models import Business
from app.services.net_guard import UnsafeURLError, safe_request

logger = logging.getLogger("app.crm")


@dataclass(frozen=True)
class CrmProvider:
    id: str
    name: str
    group: str
    hint: str
    url_label: str = "URL webhook / endpoint"
    key_label: str = "API-ключ / токен (опційно)"


CRM_PROVIDER_DEFS: tuple[CrmProvider, ...] = (
    CrmProvider(
        "webhook",
        "Універсальний webhook (JSON)",
        "Автоматизація",
        "OpenSlot надішле JSON {event, business, payload}. Підійде для власного бекенду.",
    ),
    CrmProvider(
        "zapier",
        "Zapier Catch Hook",
        "Автоматизація",
        "Вставте Catch Hook URL. Далі з'єднайте з будь-якою CRM у Zapier.",
    ),
    CrmProvider(
        "make",
        "Make (Integromat)",
        "Автоматизація",
        "Custom webhook у сценарії Make. Тіло — JSON події OpenSlot.",
    ),
    CrmProvider(
        "n8n",
        "n8n",
        "Автоматизація",
        "Webhook node у n8n. Можна розкласти подію на Bitrix, Sheets, Notion тощо.",
    ),
    CrmProvider(
        "pabbly",
        "Pabbly Connect",
        "Автоматизація",
        "Webhook URL з Pabbly — далі маршрутизуйте в CRM або таблицю.",
    ),
    CrmProvider(
        "keycrm",
        "KeyCRM",
        "Україна",
        "Incoming webhook або API URL KeyCRM. OpenSlot надішле ліда/замовлення з ім'ям і телефоном.",
    ),
    CrmProvider(
        "keepincrm",
        "KeepinCRM",
        "Україна",
        "Webhook KeepinCRM. Подія стане лідом із контактом клієнта.",
    ),
    CrmProvider(
        "salesdrive",
        "SalesDrive",
        "Україна",
        "Form/webhook SalesDrive. Поля name, phone, comment, products.",
    ),
    CrmProvider(
        "lpcrm",
        "LP-CRM",
        "Україна",
        "URL прийому заявок LP-CRM. OpenSlot відправить ім'я, телефон і коментар.",
    ),
    CrmProvider(
        "salesap",
        "SalesapCRM",
        "Україна",
        "Webhook або inbound API Salesap. Корисний для сервісних компаній.",
    ),
    CrmProvider(
        "onebox",
        "OneBox",
        "Україна",
        "Incoming webhook OneBox. Запис/замовлення стане завданням або угодою.",
    ),
    CrmProvider(
        "wirecrm",
        "WireCRM",
        "Україна",
        "Webhook WireCRM для нових лідів із публічної сторінки або бота.",
    ),
    CrmProvider(
        "alfacrm",
        "AlfaCRM",
        "Україна",
        "Webhook навчальних центрів AlfaCRM: ім'я, телефон, коментар про запис.",
    ),
    CrmProvider(
        "helpcrunch",
        "HelpCrunch",
        "Україна",
        "Incoming webhook HelpCrunch. Зручно, якщо вже ведете листування там.",
    ),
    CrmProvider(
        "sendpulse",
        "SendPulse CRM",
        "Україна",
        "Webhook SendPulse. Контакт потрапить у CRM/розсилки.",
    ),
    CrmProvider(
        "bitrix24",
        "Bitrix24",
        "СНД",
        "Inbound webhook Bitrix24. Якщо URL без методу — OpenSlot викличе crm.lead.add.",
        url_label="Inbound webhook URL",
    ),
    CrmProvider(
        "amocrm",
        "amoCRM / Kommo",
        "СНД",
        "Unsorted / incoming webhook amoCRM або Kommo. Або прокладіть через Zapier.",
    ),
    CrmProvider(
        "creatio",
        "Creatio",
        "СНД",
        "Webhook Creatio. Ліда буде створено з коментарем про запис чи замовлення.",
    ),
    CrmProvider(
        "moysklad",
        "МойСклад",
        "СНД",
        "Webhook або JSON API МойСклад. Для магазинів із обліком залишків.",
    ),
    CrmProvider(
        "dilovod",
        "Dilovod",
        "Україна",
        "Webhook Dilovod для замовлень інтернет-магазину.",
    ),
    CrmProvider(
        "poster",
        "Poster POS",
        "HoReCa",
        "Webhook Poster. Підходить кафе, які вже ведуть меню в Poster.",
    ),
    CrmProvider(
        "iiko",
        "iiko / Syrve",
        "HoReCa",
        "Webhook або middleware iiko. Замовлення зі столика піде як коментар/ліда.",
    ),
    CrmProvider(
        "oneci",
        "1С / BAS",
        "Облік",
        "HTTP-сервіс 1С або BAS. OpenSlot надішле JSON замовлення/запису.",
        url_label="HTTP-сервіс 1С",
    ),
    CrmProvider(
        "hubspot",
        "HubSpot",
        "Міжнародні",
        "Forms API або Incoming webhook. Якщо URL — /crm/v3/objects/contacts, ключ іде як Bearer.",
        key_label="Private app token",
    ),
    CrmProvider(
        "pipedrive",
        "Pipedrive",
        "Міжнародні",
        "API URL осіб/угод Pipedrive. Токен можна додати в URL або в поле ключа.",
        key_label="API token",
    ),
    CrmProvider(
        "zoho",
        "Zoho CRM",
        "Міжнародні",
        "Webhook Zoho CRM. Поля Last_Name, Phone, Description.",
    ),
    CrmProvider(
        "freshsales",
        "Freshsales / Freshworks",
        "Міжнародні",
        "Webhook Freshsales. Контакт + примітка про подію OpenSlot.",
    ),
    CrmProvider(
        "close",
        "Close",
        "Міжнародні",
        "Webhook Close.com. Ліда з телефоном і нотаткою.",
    ),
    CrmProvider(
        "salesforce",
        "Salesforce",
        "Міжнародні",
        "Web-to-Lead або inbound webhook Salesforce.",
    ),
    CrmProvider(
        "notion",
        "Notion",
        "Міжнародні",
        "Через Make/Zapier або власний proxy. JSON події можна писати в базу Notion.",
    ),
    CrmProvider(
        "slack",
        "Slack incoming webhook",
        "Сповіщення",
        "Incoming Webhook Slack: у канал прийде текст про новий запис або замовлення.",
        url_label="Slack webhook URL",
    ),
    CrmProvider(
        "telegram",
        "Telegram-чат / група",
        "Сповіщення",
        "У URL — chat_id (наприклад -100…), у ключі — токен бота. OpenSlot викличе sendMessage.",
        url_label="chat_id",
        key_label="Токен бота",
    ),
    CrmProvider(
        "google_sheets",
        "Google Sheets (Apps Script)",
        "Таблиці",
        "URL вебзастосунку Apps Script doPost. Рядок додасться в таблицю.",
    ),
)

CRM_PROVIDERS = tuple((p.id, p.name) for p in CRM_PROVIDER_DEFS)
CRM_BY_ID = {p.id: p for p in CRM_PROVIDER_DEFS}


def crm_groups() -> list[tuple[str, list[CrmProvider]]]:
    order = (
        "Україна",
        "СНД",
        "HoReCa",
        "Облік",
        "Міжнародні",
        "Автоматизація",
        "Сповіщення",
        "Таблиці",
    )
    grouped: dict[str, list[CrmProvider]] = {name: [] for name in order}
    for provider in CRM_PROVIDER_DEFS:
        grouped.setdefault(provider.group, []).append(provider)
    return [(name, items) for name, items in grouped.items() if items]


def appointment_payload(appointment, *, customer_name: str, service_name: str) -> dict:
    phone = ""
    if getattr(appointment, "customer", None) is not None:
        phone = getattr(appointment.customer, "phone", "") or ""
        customer_name = customer_name or getattr(appointment.customer, "name", "")
    return {
        "id": appointment.id,
        "kind": "appointment",
        "starts_at": appointment.starts_at.isoformat() if appointment.starts_at else "",
        "status": appointment.status.value
        if hasattr(appointment.status, "value")
        else str(appointment.status),
        "customer": customer_name,
        "phone": phone,
        "service": service_name,
        "comment": f"{service_name} · {customer_name}".strip(" ·"),
    }


def order_payload(order) -> dict:
    customer_name = ""
    phone = ""
    if getattr(order, "customer", None) is not None:
        customer_name = order.customer.name or ""
        phone = order.customer.phone or ""
    items = [
        {"name": item.name, "qty": item.qty, "price": str(item.unit_price)}
        for item in (order.items or [])
    ]
    comment = ", ".join(f"{item['name']} ×{item['qty']}" for item in items)
    return {
        "id": order.id,
        "kind": "order",
        "total": str(order.total),
        "status": order.status.value if hasattr(order.status, "value") else str(order.status),
        "fulfillment": order.fulfillment,
        "table": order.table_label,
        "customer": customer_name,
        "phone": phone,
        "comment": comment,
        "items": items,
    }


def build_crm_request(
    business: Business, event: str, payload: dict[str, Any]
) -> tuple[str, dict[str, str], dict[str, Any]]:
    provider = (business.crm_provider or "webhook").strip()
    url = (business.crm_webhook_url or "").strip()
    token = (business.crm_api_key or "").strip()
    envelope = {
        "event": event,
        "provider": provider,
        "business": {
            "id": business.id,
            "name": business.name,
            "slug": business.slug,
            "mode": getattr(business, "mode", "") or business.business_type,
        },
        "payload": payload,
    }
    name = str(payload.get("customer") or payload.get("name") or "Клієнт")
    phone = str(payload.get("phone") or "")
    comment = str(payload.get("comment") or json.dumps(payload, ensure_ascii=False))
    title = f"{business.name}: {event}"
    headers = {"User-Agent": "OpenSlot-CRM/1", "Content-Type": "application/json"}

    if provider == "bitrix24":
        target = url.rstrip("/")
        if "crm.lead" not in target.lower():
            target = f"{target}/crm.lead.add.json"
        fields: dict[str, Any] = {
            "TITLE": title,
            "NAME": name,
            "COMMENTS": comment,
            "SOURCE_ID": "WEB",
        }
        if phone:
            fields["PHONE"] = [{"VALUE": phone, "VALUE_TYPE": "WORK"}]
        return target, headers, {"fields": fields}

    if provider == "hubspot":
        if token:
            headers["Authorization"] = f"Bearer {token}"
        props = {"firstname": name, "message": comment, "phone": phone}
        props = {k: v for k, v in props.items() if v}
        return url, headers, {"properties": props}

    if provider == "pipedrive":
        body = {"name": name, "phone": phone, "visible_to": 3}
        if token and "api_token" not in url:
            sep = "&" if "?" in url else "?"
            url = f"{url}{sep}api_token={token}"
        return url, headers, body

    if provider == "zoho":
        return (
            url,
            headers,
            {
                "data": [
                    {
                        "Last_Name": name,
                        "Phone": phone,
                        "Description": comment,
                    }
                ]
            },
        )

    if provider == "salesdrive":
        products = payload.get("items") or []
        return (
            url,
            headers,
            {
                "form": "openslot",
                "fName": name,
                "phone": phone,
                "comment": comment,
                "products": products,
                "sum": payload.get("total") or "",
            },
        )

    if provider == "lpcrm":
        return (
            url,
            headers,
            {
                "name": name,
                "phone": phone,
                "comment": comment,
                "office": 1,
            },
        )

    if provider in {"keycrm", "keepincrm", "salesap", "onebox", "wirecrm", "alfacrm"}:
        return (
            url,
            _auth_headers(headers, token),
            {
                "title": title,
                "source": "openslot",
                "name": name,
                "phone": phone,
                "comment": comment,
                "total": payload.get("total"),
                "items": payload.get("items") or [],
            },
        )

    if provider == "slack":
        return url, headers, {"text": f"*{title}*\n{name} {phone}\n{comment}".strip()}

    if provider == "telegram":
        chat_id = url
        parsed = urlparse(url)
        if parsed.scheme in {"http", "https"}:
            target = url
            body = {"text": f"{title}\n{name} {phone}\n{comment}".strip()}
            return target, headers, body
        if not token:
            raise ValueError("Для Telegram потрібен токен бота")
        target = f"https://api.telegram.org/bot{token}/sendMessage"
        return (
            target,
            headers,
            {
                "chat_id": chat_id,
                "text": f"{title}\n{name} {phone}\n{comment}".strip(),
            },
        )

    if provider == "google_sheets":
        return url, _auth_headers(headers, token), envelope

    return url, _auth_headers(headers, token), envelope


def _auth_headers(headers: dict[str, str], token: str) -> dict[str, str]:
    out = dict(headers)
    if token:
        out["Authorization"] = f"Bearer {token}"
        out["X-OpenSlot-Key"] = token
    return out


async def push_crm_event(business: Business, event: str, payload: dict[str, Any]) -> bool:
    if not getattr(business, "crm_enabled", False):
        return False
    url = (business.crm_webhook_url or "").strip()
    provider = (business.crm_provider or "webhook").strip()
    if provider != "telegram" and not url.startswith(("http://", "https://")):
        return False
    if provider == "telegram" and not url:
        return False
    try:
        target, headers, body = build_crm_request(business, event, payload)
    except Exception:
        logger.exception("CRM request build failed business_id=%s event=%s", business.id, event)
        return False
    if not target.startswith(("http://", "https://")):
        return False
    business_id = business.id
    # Delivery runs after the response: a slow or dead tenant endpoint must not
    # stall (or fail) the customer's booking request.
    task = asyncio.create_task(_deliver(business_id, event, target, headers, body))
    _pending_deliveries.add(task)
    task.add_done_callback(_pending_deliveries.discard)
    return True


_pending_deliveries: set[asyncio.Task[None]] = set()


async def _deliver(
    business_id: int, event: str, target: str, headers: dict[str, str], body: Any
) -> None:
    try:
        # Tenant-supplied URL: block private networks (SSRF) and cap the reply.
        response, _ = await safe_request(
            "POST", target, max_bytes=64 * 1024, timeout=8.0, json=body, headers=headers
        )
        response.raise_for_status()
    except UnsafeURLError:
        logger.warning("CRM webhook blocked (private address) business_id=%s", business_id)
    except Exception:
        logger.exception("CRM webhook failed business_id=%s event=%s", business_id, event)

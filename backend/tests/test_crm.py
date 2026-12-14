from types import SimpleNamespace

from app.services.crm import CRM_PROVIDERS, build_crm_request, crm_groups


def _biz(**kwargs):
    data = dict(
        id=1,
        name="Бутик Тест",
        slug="boutique",
        mode="shop",
        business_type="clothing",
        crm_provider="webhook",
        crm_webhook_url="https://hooks.example/catch",
        crm_api_key="secret",
        crm_enabled=True,
    )
    data.update(kwargs)
    return SimpleNamespace(**data)


def test_crm_catalog_covers_major_providers():
    ids = {code for code, _ in CRM_PROVIDERS}
    for needed in (
        "keycrm",
        "keepincrm",
        "salesdrive",
        "lpcrm",
        "bitrix24",
        "amocrm",
        "hubspot",
        "pipedrive",
        "zoho",
        "slack",
        "telegram",
        "make",
        "n8n",
        "zapier",
        "poster",
        "iiko",
        "oneci",
        "moysklad",
        "google_sheets",
    ):
        assert needed in ids
    groups = dict(crm_groups())
    assert "Україна" in groups
    assert "Міжнародні" in groups


def test_bitrix_appends_lead_method():
    url, _headers, body = build_crm_request(
        _biz(crm_provider="bitrix24", crm_webhook_url="https://x.bitrix24.ua/rest/1/abc"),
        "order.created",
        {"customer": "Олена", "phone": "+380501112233", "comment": "Кепка"},
    )
    assert url.endswith("/crm.lead.add.json")
    assert body["fields"]["NAME"] == "Олена"
    assert body["fields"]["PHONE"][0]["VALUE"] == "+380501112233"


def test_hubspot_and_telegram_payloads():
    _, headers, body = build_crm_request(
        _biz(
            crm_provider="hubspot", crm_webhook_url="https://api.hubapi.com/crm/v3/objects/contacts"
        ),
        "appointment.created",
        {"customer": "Ігор", "phone": "+38067", "comment": "манікюр"},
    )
    assert headers["Authorization"] == "Bearer secret"
    assert body["properties"]["firstname"] == "Ігор"

    url, _, tg = build_crm_request(
        _biz(crm_provider="telegram", crm_webhook_url="-100123", crm_api_key="123:token"),
        "order.created",
        {"customer": "Олена", "phone": "+38050", "comment": "піца"},
    )
    assert url.startswith("https://api.telegram.org/bot123:token/sendMessage")
    assert tg["chat_id"] == "-100123"
    assert "піца" in tg["text"]

from app.services.vertical_templates import (
    FREE_TEMPLATE_ID,
    NICHE_ORDER,
    SIZE_ORDER,
    build_template_bot_config,
    get_template,
    list_niches,
    list_sizes,
    list_templates,
    list_templates_for_size,
    template_step_overrides,
)


def test_templates_cover_every_niche_and_size():
    templates = list_templates()
    ids = {t.id for t in templates}
    assert len(templates) == len(NICHE_ORDER) * len(SIZE_ORDER)
    for niche in NICHE_ORDER:
        for size in SIZE_ORDER:
            assert f"{niche}_{size}" in ids


def test_templates_are_ordered_size_major():
    ids = [t.id for t in list_templates()]
    small_ids = [i for i in ids if i.endswith("_small")]
    medium_ids = [i for i in ids if i.endswith("_medium")]
    large_ids = [i for i in ids if i.endswith("_large")]
    assert ids == small_ids + medium_ids + large_ids


def test_list_templates_for_size_filters_correctly():
    for size in SIZE_ORDER:
        templates = list_templates_for_size(size)
        assert templates, f"expected templates for size {size}"
        assert all(t.size == size for t in templates)


def test_list_sizes_and_niches_metadata():
    sizes = list_sizes()
    assert [s.id for s in sizes] == list(SIZE_ORDER)
    assert all(s.label and s.sublabel for s in sizes)

    niches = list_niches()
    assert [n["id"] for n in niches] == list(NICHE_ORDER)
    assert all(n["name"] for n in niches)


def test_no_broad_beauty_bucket():
    """Regression: templates must be granular niches, not a mixed 'beauty' bucket."""
    ids = {t.id for t in list_templates()}
    assert not any(i.startswith("beauty") for i in ids)
    # Former "beauty" catch-all is now split into specific niches.
    assert "manicure_small" in ids
    assert "pedicure_small" in ids
    assert "brows_lashes_small" in ids


def test_free_template_is_a_small_solo_niche():
    template = get_template(FREE_TEMPLATE_ID)
    assert template is not None
    assert template.size == "small"


def test_reservation_niches_present_for_every_size():
    ids = [t.id for t in list_templates()]
    for niche in ("cafe", "restaurant", "banquet"):
        for size in SIZE_ORDER:
            assert f"{niche}_{size}" in ids


def test_cafe_bot_ui_ukrainian_reservation_copy():
    template = get_template("cafe_medium")
    assert template is not None
    cfg = build_template_bot_config(template, "Coffee Lab")
    assert cfg["template_id"] == "cafe_medium"
    assert cfg["bot_display_name"] == "Coffee Lab"
    assert "Coffee Lab" in cfg["steps"]["welcome"]["text"]
    assert cfg["steps"]["welcome"]["buttons"][0]["label"] == "Забронювати столик"
    assert cfg["steps"]["services"]["text"] == "Оберіть тип столика:"
    assert "візиту" in cfg["steps"]["date"]["text"]
    assert "бронювання" in cfg["steps"]["contacts"]["text"]
    assert "столика" in cfg["steps"]["confirm"]["text"]
    assert "Столик заброньовано" in cfg["steps"]["success"]["text"]
    assert "столиків" in cfg["steps"]["unavailable"]["text"]
    assert "бронювання столика" in cfg["steps"]["owner_notify"]["text"]
    assert cfg["steps"]["confirm"]["buttons"][0]["label"] == "Підтвердити"


def test_restaurant_and_banquet_overrides_do_not_wipe_unrelated_steps():
    restaurant = get_template("restaurant_medium")
    banquet = get_template("banquet_medium")
    assert restaurant is not None and banquet is not None

    r_over = template_step_overrides(restaurant, "Bistro")
    assert set(r_over) >= {
        "welcome",
        "services",
        "date",
        "time",
        "contacts",
        "confirm",
        "success",
        "unavailable",
        "owner_notify",
    }
    assert r_over["welcome"]["buttons"][0]["label"] == "Забронювати столик"
    assert "ресторані" in r_over["owner_notify"]["text"]

    b_cfg = build_template_bot_config(banquet, "Grand Hall")
    assert b_cfg["steps"]["welcome"]["buttons"][0]["label"] == "Забронювати залу"
    assert "зали" in b_cfg["steps"]["confirm"]["text"]
    assert "Залу заброньовано" in b_cfg["steps"]["success"]["text"]
    assert b_cfg["nav"]["back"] == "Назад"


def test_appointment_templates_keep_default_service_prompt():
    manicure = get_template("manicure_small")
    assert manicure is not None
    over = template_step_overrides(manicure, "Salon")
    assert over["services"]["text"] == "Оберіть послугу:"
    assert "date" not in over
    cfg = build_template_bot_config(manicure, "Salon")
    assert cfg["steps"]["date"]["text"] == "Оберіть дату:"
    assert cfg["steps"]["success"]["text"].startswith("Готово!")


def test_large_template_has_richer_defaults_than_small():
    small = get_template("manicure_small")
    large = get_template("manicure_large")
    assert small is not None and large is not None
    assert len(large.suggested_services) >= len(small.suggested_services)

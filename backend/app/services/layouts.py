"""Mini App / storefront layout presets."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class MiniAppLayout:
    id: str
    name: str
    tagline: str


LAYOUTS: dict[str, MiniAppLayout] = {
    "grid": MiniAppLayout("grid", "Сітка", "Дві картки в ряд — для магазину"),
    "list": MiniAppLayout("list", "Список", "Назва, ціна й кнопка в один рядок"),
    "menu": MiniAppLayout("menu", "Меню", "Групи як у кафе: категорія, далі страви"),
    "tiles": MiniAppLayout("tiles", "Плитки", "Великі фото-картки на всю ширину"),
}

LAYOUT_ORDER = ("grid", "list", "menu", "tiles")


def list_layouts() -> list[MiniAppLayout]:
    return [LAYOUTS[k] for k in LAYOUT_ORDER]


def get_layout(layout_id: str | None) -> MiniAppLayout:
    return LAYOUTS.get(layout_id or "") or LAYOUTS["grid"]

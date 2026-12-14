"""Visual themes for public pages, Mini App, and the bot constructor preview.

OpenSlot chrome stays teal/slate. Storefront themes may shift accent within
warm stone, forest, ink and night so the preview and public page actually
change when the owner picks a palette.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DesignTheme:
    id: str
    name: str
    tagline: str
    preview: str
    vars: dict[str, str]


THEMES: dict[str, DesignTheme] = {
    "teal": DesignTheme(
        id="teal",
        name="Teal",
        tagline="Фірмовий бірюзовий",
        preview="#0f766e",
        vars={
            "--theme-accent": "#0f766e",
            "--theme-accent-hover": "#0d5f59",
            "--theme-accent-ink": "#ffffff",
            "--theme-bg": "#f7f8fa",
            "--theme-card": "#ffffff",
            "--theme-ink": "#0f172a",
            "--theme-muted": "#55647a",
        },
    ),
    "ink": DesignTheme(
        id="ink",
        name="Ink",
        tagline="Сланцева контрастна",
        preview="#1e293b",
        vars={
            "--theme-accent": "#1e293b",
            "--theme-accent-hover": "#0f172a",
            "--theme-accent-ink": "#f8fafc",
            "--theme-bg": "#f1f5f9",
            "--theme-card": "#ffffff",
            "--theme-ink": "#020617",
            "--theme-muted": "#475569",
        },
    ),
    "sand": DesignTheme(
        id="sand",
        name="Sand",
        tagline="Теплий бурштин",
        preview="#b45309",
        vars={
            "--theme-accent": "#b45309",
            "--theme-accent-hover": "#92400e",
            "--theme-accent-ink": "#ffffff",
            "--theme-bg": "#faf6ef",
            "--theme-card": "#fffdf8",
            "--theme-ink": "#1c1917",
            "--theme-muted": "#78716c",
        },
    ),
    "forest": DesignTheme(
        id="forest",
        name="Forest",
        tagline="Глибокий ліс",
        preview="#166534",
        vars={
            "--theme-accent": "#166534",
            "--theme-accent-hover": "#14532d",
            "--theme-accent-ink": "#ffffff",
            "--theme-bg": "#f3faf4",
            "--theme-card": "#ffffff",
            "--theme-ink": "#052e16",
            "--theme-muted": "#3f6212",
        },
    ),
    "mist": DesignTheme(
        id="mist",
        name="Mist",
        tagline="Прохолодний туман",
        preview="#0e7490",
        vars={
            "--theme-accent": "#0e7490",
            "--theme-accent-hover": "#155e75",
            "--theme-accent-ink": "#ffffff",
            "--theme-bg": "#f4fbfd",
            "--theme-card": "#ffffff",
            "--theme-ink": "#164e63",
            "--theme-muted": "#0e7490",
        },
    ),
    "night": DesignTheme(
        id="night",
        name="Night",
        tagline="Темна вітрина",
        preview="#2dd4bf",
        vars={
            "--theme-accent": "#2dd4bf",
            "--theme-accent-hover": "#5eead4",
            "--theme-accent-ink": "#042f2e",
            "--theme-bg": "#0b1220",
            "--theme-card": "#152033",
            "--theme-ink": "#f8fafc",
            "--theme-muted": "#94a3b8",
        },
    ),
    "clay": DesignTheme(
        id="clay",
        name="Clay",
        tagline="Тепла теракота",
        preview="#9a3412",
        vars={
            "--theme-accent": "#9a3412",
            "--theme-accent-hover": "#7c2d12",
            "--theme-accent-ink": "#ffffff",
            "--theme-bg": "#f6efe8",
            "--theme-card": "#fffaf4",
            "--theme-ink": "#1c1917",
            "--theme-muted": "#9a3412",
        },
    ),
    "linen": DesignTheme(
        id="linen",
        name="Linen",
        tagline="Льон і оливка",
        preview="#4d7c0f",
        vars={
            "--theme-accent": "#4d7c0f",
            "--theme-accent-hover": "#3f6212",
            "--theme-accent-ink": "#ffffff",
            "--theme-bg": "#f7f4ee",
            "--theme-card": "#ffffff",
            "--theme-ink": "#1a2e05",
            "--theme-muted": "#4d7c0f",
        },
    ),
}

THEME_ORDER: tuple[str, ...] = (
    "teal",
    "ink",
    "sand",
    "forest",
    "mist",
    "night",
    "clay",
    "linen",
)

_ALIAS_MAP = (
    ("--accent", "--theme-accent"),
    ("--accent-hover", "--theme-accent-hover"),
    ("--accent-ink", "--theme-accent-ink"),
    ("--bg", "--theme-bg"),
    ("--card", "--theme-card"),
    ("--ink", "--theme-ink"),
    ("--muted", "--theme-muted"),
)


def list_themes() -> list[DesignTheme]:
    return [THEMES[k] for k in THEME_ORDER]


def get_theme(theme_id: str | None) -> DesignTheme:
    return THEMES.get(theme_id or "") or THEMES["teal"]


def theme_style_attr(theme_id: str | None) -> str:
    theme = get_theme(theme_id)
    merged = dict(theme.vars)
    for alias, source in _ALIAS_MAP:
        value = theme.vars.get(source)
        if value:
            merged[alias] = value
    return ";".join(f"{k}:{v}" for k, v in merged.items())

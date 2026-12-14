"""UTF-8 display helpers — repair classic double-encoded Cyrillic mojibake."""

from __future__ import annotations

_CYRILLIC_RANGE = range(0x0400, 0x04FF + 1)


def looks_like_utf8_mojibake(value: str) -> bool:
    """True when Latin-1 mistreatment of UTF-8 Cyrillic is likely."""
    if not value:
        return False
    if any(ord(ch) in _CYRILLIC_RANGE for ch in value):
        return False
    # Classic markers: Ð (U+00D0) / Ñ (U+00D1) from leading UTF-8 bytes of Cyrillic.
    return ("Ð" in value or "Ñ" in value) and any(ord(ch) > 127 for ch in value)


def repair_utf8_mojibake(value: str | None) -> str:
    """Undo UTF-8→Latin-1→UTF-8 double encoding when detected; else return as-is."""
    if value is None:
        return ""
    text = str(value)
    if not looks_like_utf8_mojibake(text):
        return text
    try:
        repaired = text.encode("latin-1").decode("utf-8")
    except (UnicodeDecodeError, UnicodeEncodeError):
        return text
    if any(ord(ch) in _CYRILLIC_RANGE for ch in repaired):
        return repaired
    return text


def normalize_person_name(value: str | None, *, max_len: int = 255) -> str:
    """Strip, repair mojibake, collapse whitespace, clamp length for User.full_name."""
    cleaned = repair_utf8_mojibake((value or "").strip())
    cleaned = " ".join(cleaned.split())
    return cleaned[:max_len]

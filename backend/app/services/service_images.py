"""Service image upload helpers."""

from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import UploadFile
from starlette.concurrency import run_in_threadpool

from app.core.config import get_settings

ALLOWED_IMAGE_TYPES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


def uploads_root(kind: str = "services") -> Path:
    return Path(__file__).resolve().parent.parent / "static" / "uploads" / kind


def public_image_url(image_path: str) -> str:
    if not image_path:
        return ""
    if image_path.startswith("http://") or image_path.startswith("https://"):
        return image_path
    return f"/static/{image_path.lstrip('/')}"


async def save_service_image(file: UploadFile, business_id: int, service_id: int) -> str:
    return await _save_image(file, business_id, str(service_id), kind="services")


async def save_portfolio_image(file: UploadFile, business_id: int) -> str:
    return await _save_image(file, business_id, "work", kind="portfolio")


async def save_product_image(file: UploadFile, business_id: int, product_id: int) -> str:
    return await _save_image(file, business_id, str(product_id), kind="products")


def sniff_image_type(data: bytes) -> str | None:
    """Return the extension matching the file's magic bytes, or None."""
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return None


async def _save_image(file: UploadFile, business_id: int, prefix: str, *, kind: str) -> str:
    """Save upload under static/uploads/<kind>/ and return relative path."""
    settings = get_settings()
    content_type = (file.content_type or "").lower()
    raw_name = (file.filename or "").lower()
    ext = Path(raw_name).suffix
    if content_type not in ALLOWED_IMAGE_TYPES and ext not in ALLOWED_EXTENSIONS:
        raise ValueError("Дозволені формати: JPG, PNG, WEBP")
    if ext not in ALLOWED_EXTENSIONS:
        ext = ALLOWED_IMAGE_TYPES.get(content_type, ".jpg")
    if ext == ".jpeg":
        ext = ".jpg"

    max_bytes = settings.max_service_image_mb * 1024 * 1024
    data = await file.read(max_bytes + 1)  # never buffer more than the limit
    if len(data) > max_bytes:
        raise ValueError(f"Файл завеликий (макс. {settings.max_service_image_mb} МБ)")
    if not data:
        raise ValueError("Порожній файл")
    sniffed = sniff_image_type(data)
    if sniffed is None:
        # The browser-supplied name and content type are not evidence of anything.
        raise ValueError("Файл не схожий на зображення JPG, PNG або WEBP")
    ext = sniffed

    dest_dir = uploads_root(kind) / str(business_id)
    dest_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{prefix}_{uuid.uuid4().hex[:10]}{ext}"
    dest = dest_dir / filename
    await run_in_threadpool(dest.write_bytes, data)
    # path relative to /static/
    return f"uploads/{kind}/{business_id}/{filename}"


def delete_service_image_file(image_path: str) -> None:
    if not image_path or image_path.startswith("http"):
        return
    root = Path(__file__).resolve().parent.parent / "static"
    path = root / image_path.lstrip("/")
    try:
        if path.is_file() and "uploads" in path.parts:
            path.unlink()
    except OSError:
        pass

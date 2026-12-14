"""QR codes for the public booking link.

Rendered as inline SVG so the dashboard can show it without an extra request and
the owner can still download the same markup as a printable file.
"""

from __future__ import annotations

import io

import segno


def booking_qr_svg(url: str, *, scale: int = 6, dark: str = "#0f172a") -> str:
    """Return standalone SVG markup encoding `url`."""
    qr = segno.make(url, error="m")
    buf = io.BytesIO()
    qr.save(
        buf,
        kind="svg",
        scale=scale,
        border=2,
        dark=dark,
        light="#ffffff",
        svgclass=None,
        lineclass=None,
        xmldecl=False,
        svgns=True,
    )
    return buf.getvalue().decode("utf-8")

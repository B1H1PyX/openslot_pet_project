"""HTTP helpers shared by cabinet and public routers."""

from __future__ import annotations

from fastapi import Request


def templates_for(request: Request):
    return request.app.state.templates

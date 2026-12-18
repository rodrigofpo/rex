"""Interfaces de usuário (Flet Desktop e Web via CLI) para o REX."""

from typing import Any

__all__ = ["launch_desktop_app", "launch_web_app"]


def __getattr__(name: str) -> Any:
    if name in {"launch_desktop_app", "launch_web_app"}:
        from rex.ui import app

        return getattr(app, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

"""Recursos visuais do REX compartilhados entre desktop e web."""

import shutil
from pathlib import Path

ASSETS = Path(__file__).with_name("assets")
HEADER_ICON = (ASSETS / "rex-128.png").read_bytes()


def stage_web_icons(root: Path) -> None:
    """Usa os nomes de arquivos esperados pelo cliente web do Flet."""
    (root / "icons").mkdir(exist_ok=True)
    for target, source in {
        "favicon.png": "rex-32.png",
        "favicon.ico": "rex.ico",
        "icons/apple-touch-icon-192.png": "rex-192.png",
        "icons/loading-animation.png": "rex-128.png",
        "icons/icon-192.png": "rex-192.png",
        "icons/icon-512.png": "rex-512.png",
        "manifest.json": "manifest.json",
    }.items():
        shutil.copyfile(ASSETS / source, root / target)

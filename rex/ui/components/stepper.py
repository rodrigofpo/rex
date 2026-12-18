"""Cabeçalho institucional e indicador de progresso em 4 etapas do REX."""

from __future__ import annotations

import flet as ft

from rex.ui.state import REXFletController
from rex.ui.theme import COLORS, STEP_CAPTIONS


def build_header(controller: REXFletController) -> ft.Container:
    """Constrói a barra superior com marca REX e badge de estado local."""
    dot_color = "#FFACA5" if controller.is_interrupted else "#70D69B"
    subtitle = (
        "Processamento local no servidor da CLI. Nenhum dado é enviado para fora."
        if controller.is_web
        else "Processamento 100% local. Nenhum arquivo é enviado para a internet."
    )

    return ft.Container(
        bgcolor=COLORS["primary_hover"],
        padding=ft.Padding.symmetric(horizontal=24, vertical=16),
        content=ft.Row(
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Row(
                    spacing=14,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        ft.Container(
                            width=44,
                            height=44,
                            bgcolor=COLORS["surface"],
                            border_radius=10,
                            alignment=ft.Alignment.CENTER,
                            content=ft.Text(
                                "REX",
                                size=16,
                                weight=ft.FontWeight.BOLD,
                                color=COLORS["primary_hover"],
                                font_family="monospace",
                            ),
                        ),
                        ft.Column(
                            spacing=2,
                            controls=[
                                ft.Text(
                                    "MEV/EDS Report Extractor",
                                    size=17,
                                    weight=ft.FontWeight.BOLD,
                                    color=COLORS["surface"],
                                ),
                                ft.Text(
                                    subtitle,
                                    size=12,
                                    color=COLORS["on_header_muted"],
                                ),
                            ],
                        ),
                    ],
                ),
                ft.Container(
                    padding=ft.Padding.symmetric(horizontal=14, vertical=8),
                    border_radius=8,
                    border=ft.Border.all(1, "#5B888B"),
                    content=ft.Row(
                        spacing=8,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[
                            ft.Container(
                                width=8,
                                height=8,
                                border_radius=4,
                                bgcolor=dot_color,
                            ),
                            ft.Text(
                                controller.header_status_text,
                                size=13,
                                weight=ft.FontWeight.W_600,
                                color=COLORS["surface"],
                            ),
                        ],
                    ),
                ),
            ],
        ),
    )


def build_stepper(active_step: int) -> ft.Container:
    """Constrói o stepper horizontal de 4 etapas do fluxo de extração."""
    step_controls: list[ft.Control] = []
    for index, caption in enumerate(STEP_CAPTIONS, start=1):
        is_active = index == active_step
        is_complete = index < active_step

        badge_bg = (
            COLORS["success"]
            if is_complete
            else COLORS["primary"]
            if is_active
            else COLORS["surface_muted"]
        )
        badge_fg = COLORS["surface"] if (is_active or is_complete) else COLORS["muted"]
        tile_bg = COLORS["primary_soft"] if is_active else COLORS["surface"]
        label_color = COLORS["primary_hover"] if is_active else COLORS["muted"]

        step_controls.append(
            ft.Container(
                expand=True,
                bgcolor=tile_bg,
                border_radius=8,
                padding=ft.Padding.symmetric(horizontal=12, vertical=10),
                content=ft.Row(
                    spacing=8,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        ft.Container(
                            width=26,
                            height=26,
                            border_radius=13,
                            bgcolor=badge_bg,
                            alignment=ft.Alignment.CENTER,
                            content=ft.Text(
                                "✓" if is_complete else str(index),
                                size=12,
                                weight=ft.FontWeight.BOLD,
                                color=badge_fg,
                            ),
                        ),
                        ft.Text(
                            caption,
                            size=13,
                            weight=ft.FontWeight.W_600,
                            color=label_color,
                            max_lines=1,
                            overflow=ft.TextOverflow.ELLIPSIS,
                        ),
                    ],
                ),
            )
        )

    return ft.Container(
        bgcolor=COLORS["surface"],
        border_radius=12,
        border=ft.Border.all(1, COLORS["border"]),
        padding=ft.Padding.all(4),
        content=ft.Row(spacing=4, controls=step_controls),
    )

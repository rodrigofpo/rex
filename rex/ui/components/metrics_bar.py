"""Cartões de métricas globais, chips de elementos e ações dos arquivos gerados."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import flet as ft

from rex.services.workflow import ExtractionOutcome
from rex.ui.theme import COLORS


def _metric_card(value: str, caption: str) -> ft.Container:
    return ft.Container(
        expand=True,
        bgcolor=COLORS["surface_tinted"],
        border_radius=10,
        border=ft.Border.all(1, COLORS["border"]),
        padding=ft.Padding.only(left=14, right=14, top=10, bottom=12),
        content=ft.Column(
            spacing=4,
            controls=[
                ft.Container(height=3, bgcolor=COLORS["primary"], border_radius=2),
                ft.Text(
                    value,
                    size=28,
                    weight=ft.FontWeight.BOLD,
                    color=COLORS["primary_hover"],
                    font_family="monospace",
                ),
                ft.Text(
                    caption,
                    size=12,
                    weight=ft.FontWeight.W_600,
                    color=COLORS["muted"],
                ),
            ],
        ),
    )


def build_success_banner(outcome: ExtractionOutcome) -> ft.Container:
    """Constrói o banner verde de conclusão com tempo total decorrido."""
    return ft.Container(
        bgcolor=COLORS["success_soft"],
        border_radius=12,
        padding=ft.Padding.symmetric(horizontal=20, vertical=16),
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
                            border_radius=22,
                            bgcolor=COLORS["success"],
                            alignment=ft.Alignment.CENTER,
                            content=ft.Text(
                                "✓",
                                size=22,
                                weight=ft.FontWeight.BOLD,
                                color=COLORS["surface"],
                            ),
                        ),
                        ft.Column(
                            spacing=2,
                            controls=[
                                ft.Text(
                                    "Extração concluída",
                                    size=22,
                                    weight=ft.FontWeight.BOLD,
                                    color=COLORS["success_text"],
                                ),
                                ft.Text(
                                    "Explore amostras, pontos EDS e abra ou baixe os arquivos gerados.",
                                    size=13,
                                    color=COLORS["success_text"],
                                ),
                            ],
                        ),
                    ],
                ),
                ft.Column(
                    spacing=0,
                    horizontal_alignment=ft.CrossAxisAlignment.END,
                    controls=[
                        ft.Text(
                            f"{outcome.elapsed_seconds:.1f}s",
                            size=22,
                            weight=ft.FontWeight.BOLD,
                            color=COLORS["success_text"],
                            font_family="monospace",
                        ),
                        ft.Text(
                            "tempo decorrido",
                            size=12,
                            color=COLORS["success_text"],
                        ),
                    ],
                ),
            ],
        ),
    )


def build_metrics_grid(outcome: ExtractionOutcome) -> ft.Column:
    """Constrói os 4 cartões de métricas e a lista de chips de elementos químicos."""
    cards = ft.Row(
        spacing=12,
        controls=[
            _metric_card(str(outcome.samples_count), "Amostras detectadas"),
            _metric_card(str(outcome.points_count), "Pontos EDS"),
            _metric_card(str(outcome.rows_count), "Medições químicas"),
            _metric_card(str(len(outcome.elements_detected)), "Elementos encontrados"),
        ],
    )

    chips: list[ft.Control] = [
        ft.Container(
            bgcolor=COLORS["primary_soft"],
            border_radius=6,
            padding=ft.Padding.symmetric(horizontal=10, vertical=5),
            content=ft.Text(
                element,
                size=12,
                weight=ft.FontWeight.BOLD,
                color=COLORS["primary_hover"],
                font_family="monospace",
            ),
        )
        for element in outcome.elements_detected
    ]
    if not chips:
        chips = [
            ft.Text("Nenhum elemento químico detectado.", size=13, color=COLORS["muted"])
        ]

    return ft.Column(
        spacing=12,
        controls=[
            cards,
            ft.Column(
                spacing=6,
                controls=[
                    ft.Text(
                        "Elementos encontrados",
                        size=15,
                        weight=ft.FontWeight.BOLD,
                        color=COLORS["text"],
                    ),
                    ft.Row(wrap=True, spacing=6, run_spacing=6, controls=chips),
                ],
            ),
        ],
    )


def build_exports_section(
    outcome: ExtractionOutcome,
    *,
    is_web: bool,
    on_open_xlsx: Callable[[Any], Any],
    on_open_csv: Callable[[Any], Any],
    on_open_folder: Callable[[Any], Any] | None = None,
) -> ft.Column:
    """Constrói os cartões de acesso aos arquivos XLSX e CSV gerados."""
    action_prefix = "Baixar" if is_web else "Abrir"

    def _file_card(ext: str, title: str, filename: str, handler: Callable[[Any], Any]) -> ft.Container:
        return ft.Container(
            expand=True,
            bgcolor=COLORS["surface"],
            border_radius=10,
            border=ft.Border.all(1, COLORS["border"]),
            padding=ft.Padding.all(12),
            content=ft.Row(
                spacing=12,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Container(
                        width=48,
                        height=44,
                        border_radius=8,
                        bgcolor=COLORS["primary_soft"],
                        alignment=ft.Alignment.CENTER,
                        content=ft.Text(
                            ext,
                            size=12,
                            weight=ft.FontWeight.BOLD,
                            color=COLORS["primary"],
                            font_family="monospace",
                        ),
                    ),
                    ft.Column(
                        expand=True,
                        spacing=2,
                        controls=[
                            ft.Text(
                                title,
                                size=13,
                                weight=ft.FontWeight.BOLD,
                                color=COLORS["text"],
                            ),
                            ft.Text(
                                filename,
                                size=11,
                                color=COLORS["muted"],
                                font_family="monospace",
                                max_lines=2,
                                overflow=ft.TextOverflow.ELLIPSIS,
                            ),
                        ],
                    ),
                    ft.FilledButton(
                        content=f"{action_prefix} {ext}",
                        bgcolor=COLORS["primary"],
                        color=COLORS["surface"],
                        on_click=handler,
                    ),
                ],
            ),
        )

    controls: list[ft.Control] = [
        ft.Row(
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            controls=[
                ft.Text(
                    "Arquivos gerados",
                    size=15,
                    weight=ft.FontWeight.BOLD,
                    color=COLORS["text"],
                ),
                ft.Text(
                    f"Pasta: {outcome.paths.excel.parent}",
                    size=12,
                    color=COLORS["muted"],
                    font_family="monospace",
                ),
            ],
        ),
        ft.Row(
            spacing=12,
            controls=[
                _file_card("XLSX", "Pasta de trabalho Excel", outcome.paths.excel.name, on_open_xlsx),
                _file_card("CSV", "Dados consolidados (UTF-8)", outcome.paths.csv.name, on_open_csv),
            ],
        ),
    ]

    if not is_web and on_open_folder is not None:
        controls.append(
            ft.Row(
                controls=[
                    ft.OutlinedButton(
                        content="Abrir pasta de resultados",
                        icon=ft.Icons.FOLDER_OPEN,
                        on_click=on_open_folder,
                    )
                ]
            )
        )

    return ft.Column(spacing=10, controls=controls)

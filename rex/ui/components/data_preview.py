"""Tabela consolidada filtrável/paginada e visualizador de logs do REX."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import flet as ft

from rex.ui.state import REXFletController
from rex.ui.theme import COLORS, PREVIEW_COLUMNS


def build_data_table_panel(
    controller: REXFletController,
    *,
    on_sample_filter: Callable[[str], Any],
    on_element_filter: Callable[[str], Any],
    on_page_change: Callable[[int], Any],
) -> ft.Container:
    """Constrói a prévia tabular consolidada com filtros e paginação."""
    outcome = controller.outcome
    sample_options = [ft.dropdown.Option(key="ALL", text="Todas as amostras")]
    element_options = [ft.dropdown.Option(key="ALL", text="Todos os elementos")]

    if outcome is not None:
        for sample in outcome.hierarchy:
            sample_options.append(
                ft.dropdown.Option(key=sample.sample_name, text=sample.sample_name)
            )
        for element in outcome.elements_detected:
            element_options.append(ft.dropdown.Option(key=element, text=element))

    rows_data, total_rows, total_pages = controller.filtered_table_page()

    table_rows = [
        ft.DataRow(
            cells=[
                ft.DataCell(
                    ft.Text(
                        record[key],
                        size=12,
                        font_family="monospace"
                        if key in {"Elemento", "PercentualPeso", "SigmaPeso", "PercentualAtomico"}
                        else None,
                    )
                )
                for key, _ in PREVIEW_COLUMNS
            ]
        )
        for record in rows_data
    ]

    data_table = ft.DataTable(
        heading_row_color=COLORS["primary_hover"],
        heading_text_style=ft.TextStyle(color=COLORS["surface"], weight=ft.FontWeight.BOLD, size=12),
        data_row_min_height=34,
        data_row_max_height=42,
        column_spacing=18,
        columns=[ft.DataColumn(ft.Text(label)) for _, label in PREVIEW_COLUMNS],
        rows=table_rows,
    )

    return ft.Container(
        bgcolor=COLORS["surface"],
        border_radius=10,
        border=ft.Border.all(1, COLORS["border"]),
        padding=ft.Padding.all(14),
        content=ft.Column(
            spacing=12,
            controls=[
                ft.Row(
                    wrap=True,
                    spacing=12,
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        ft.Row(
                            spacing=10,
                            controls=[
                                ft.Dropdown(
                                    label="Filtrar por amostra",
                                    width=260,
                                    dense=True,
                                    value=controller.sample_filter,
                                    options=sample_options,
                                    on_select=lambda e: on_sample_filter(e.control.value or "ALL"),
                                ),
                                ft.Dropdown(
                                    label="Elemento",
                                    width=170,
                                    dense=True,
                                    value=controller.element_filter,
                                    options=element_options,
                                    on_select=lambda e: on_element_filter(e.control.value or "ALL"),
                                ),
                            ],
                        ),
                        ft.Text(
                            f"{total_rows} registro(s) encontrado(s)",
                            size=12,
                            color=COLORS["muted"],
                            font_family="monospace",
                        ),
                    ],
                ),
                ft.Row(
                    scroll=ft.ScrollMode.AUTO,
                    controls=[data_table],
                )
                if table_rows
                else ft.Container(
                    padding=ft.Padding.all(20),
                    content=ft.Text(
                        "Nenhuma linha corresponde aos filtros selecionados.",
                        size=13,
                        color=COLORS["muted"],
                    ),
                ),
                ft.Row(
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        ft.Text(
                            f"Página {controller.table_page + 1} de {total_pages}",
                            size=12,
                            color=COLORS["muted"],
                        ),
                        ft.Row(
                            spacing=8,
                            controls=[
                                ft.OutlinedButton(
                                    content="← Anterior",
                                    disabled=controller.table_page <= 0,
                                    on_click=lambda _e: on_page_change(controller.table_page - 1),
                                ),
                                ft.OutlinedButton(
                                    content="Próxima →",
                                    disabled=controller.table_page >= total_pages - 1,
                                    on_click=lambda _e: on_page_change(controller.table_page + 1),
                                ),
                            ],
                        ),
                    ],
                ),
            ],
        ),
    )


def build_logs_panel(logs: list[str]) -> ft.Container:
    """Constrói o painel de log detalhado da execução."""
    log_text = "\n".join(logs) if logs else "Aguardando o início da extração."
    return ft.Container(
        bgcolor=COLORS["surface_tinted"],
        border_radius=10,
        border=ft.Border.all(1, COLORS["border"]),
        padding=ft.Padding.all(14),
        content=ft.Column(
            spacing=8,
            controls=[
                ft.Text(
                    "Histórico do processamento",
                    size=14,
                    weight=ft.FontWeight.BOLD,
                    color=COLORS["text"],
                ),
                ft.Container(
                    bgcolor=COLORS["surface"],
                    border_radius=8,
                    border=ft.Border.all(1, COLORS["border"]),
                    padding=ft.Padding.all(12),
                    height=320,
                    content=ft.Column(
                        scroll=ft.ScrollMode.AUTO,
                        controls=[
                            ft.Text(
                                log_text,
                                size=12,
                                font_family="monospace",
                                selectable=True,
                                color=COLORS["text"],
                            )
                        ],
                    ),
                ),
            ],
        ),
    )

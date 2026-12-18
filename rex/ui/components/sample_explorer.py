"""Explorador Mestre-Detalhe de Amostras, Pontos EDS e Compostos Prováveis."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import flet as ft

from rex.analysis.contracts import PointCompoundAnalysis, SampleCompoundAnalysis
from rex.analysis.hierarchy import EDSPoint, EDSSample
from rex.ui.state import REXFletController
from rex.ui.theme import COLORS, PHASE_ROLE_LABELS


def _build_compounds_panel(
    sample: EDSSample,
    sample_analysis: SampleCompoundAnalysis | None,
    is_placeholder: bool,
) -> ft.Container:
    """Exibe compostos prováveis da amostra ou resumo elementar pronto para o modelo."""
    cluster_badge: list[ft.Control] = []
    if sample_analysis is not None and sample_analysis.cluster_count > 0:
        cluster_badge.append(
            ft.Container(
                bgcolor=COLORS["surface_muted"],
                border_radius=6,
                padding=ft.Padding.symmetric(horizontal=8, vertical=4),
                content=ft.Text(
                    f"{sample_analysis.cluster_count} domínio(s) composicional(is)",
                    size=11,
                    weight=ft.FontWeight.W_600,
                    color=COLORS["text"],
                ),
            )
        )

    body_controls: list[ft.Control] = [
        ft.Row(
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Text(
                    "Compostos mais prováveis da amostra",
                    size=15,
                    weight=ft.FontWeight.BOLD,
                    color=COLORS["text"],
                ),
                ft.Row(
                    spacing=6,
                    controls=[
                        *cluster_badge,
                        ft.Container(
                            bgcolor=COLORS["primary_soft"] if is_placeholder else COLORS["success_soft"],
                            border_radius=6,
                            padding=ft.Padding.symmetric(horizontal=10, vertical=4),
                            content=ft.Text(
                                "Pronto para o modelo de decisão" if is_placeholder else "Inferência ativa",
                                size=11,
                                weight=ft.FontWeight.BOLD,
                                color=COLORS["primary_hover"] if is_placeholder else COLORS["success_text"],
                            ),
                        ),
                    ],
                ),
            ],
        )
    ]

    if sample_analysis is not None and sample_analysis.warnings:
        body_controls.append(
            ft.Container(
                bgcolor=COLORS["warning_soft"],
                border_radius=8,
                border=ft.Border.all(1, COLORS["warning_text"]),
                padding=ft.Padding.all(10),
                content=ft.Column(
                    spacing=4,
                    controls=[
                        ft.Text(
                            f"• {warning}",
                            size=12,
                            color=COLORS["warning_text"],
                        )
                        for warning in sample_analysis.warnings
                    ],
                ),
            )
        )

    if sample_analysis is not None and sample_analysis.probable_compounds:
        for candidate in sample_analysis.probable_compounds:
            role_label = PHASE_ROLE_LABELS.get(candidate.role, candidate.role)
            support_chips = [
                ft.Container(
                    bgcolor=COLORS["surface_muted"],
                    border_radius=4,
                    padding=ft.Padding.symmetric(horizontal=6, vertical=2),
                    content=ft.Text(
                        f"S{series}·P{point}",
                        size=11,
                        font_family="monospace",
                        color=COLORS["text"],
                    ),
                )
                for series, point in candidate.supporting_points
            ]
            body_controls.append(
                ft.Container(
                    bgcolor=COLORS["surface"],
                    border_radius=8,
                    border=ft.Border.all(1, COLORS["border"]),
                    padding=ft.Padding.all(12),
                    content=ft.Column(
                        spacing=6,
                        controls=[
                            ft.Row(
                                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                                controls=[
                                    ft.Row(
                                        spacing=8,
                                        controls=[
                                            ft.Text(
                                                candidate.formula,
                                                size=15,
                                                weight=ft.FontWeight.BOLD,
                                                font_family="monospace",
                                                color=COLORS["primary_hover"],
                                            ),
                                            ft.Text(
                                                candidate.name,
                                                size=14,
                                                weight=ft.FontWeight.W_600,
                                                color=COLORS["text"],
                                            ),
                                        ],
                                    ),
                                    ft.Row(
                                        spacing=8,
                                        controls=[
                                            ft.Container(
                                                bgcolor=COLORS["primary_soft"],
                                                border_radius=6,
                                                padding=ft.Padding.symmetric(horizontal=8, vertical=3),
                                                content=ft.Text(
                                                    role_label,
                                                    size=11,
                                                    weight=ft.FontWeight.BOLD,
                                                    color=COLORS["primary_hover"],
                                                ),
                                            ),
                                            ft.Text(
                                                f"{candidate.probability * 100:.0f}%",
                                                size=14,
                                                weight=ft.FontWeight.BOLD,
                                                font_family="monospace",
                                                color=COLORS["primary"],
                                            ),
                                        ],
                                    ),
                                ],
                            ),
                            ft.ProgressBar(
                                value=max(0.0, min(1.0, candidate.probability)),
                                color=COLORS["primary"],
                                bgcolor=COLORS["surface_muted"],
                                height=6,
                            ),
                            ft.Text(
                                candidate.evidence_summary or "Compatível com a estequiometria dos pontos.",
                                size=12,
                                color=COLORS["muted"],
                            ),
                            ft.Row(wrap=True, spacing=6, controls=support_chips)
                            if support_chips
                            else ft.Container(),
                        ],
                    ),
                )
            )
    else:
        frequencies = sample.element_frequency()
        mean_fractions = sample.mean_atomic_fractions()
        summary_rows = [
            ft.Container(
                bgcolor=COLORS["surface"],
                border_radius=6,
                border=ft.Border.all(1, COLORS["border"]),
                padding=ft.Padding.symmetric(horizontal=10, vertical=6),
                content=ft.Column(
                    spacing=2,
                    controls=[
                        ft.Text(
                            element,
                            size=13,
                            weight=ft.FontWeight.BOLD,
                            font_family="monospace",
                            color=COLORS["primary_hover"],
                        ),
                        ft.Text(
                            f"Presença: {frequencies[element] * 100:.0f}% dos pontos",
                            size=11,
                            color=COLORS["muted"],
                        ),
                        ft.Text(
                            f"x̄ atômica: {mean_fractions[element] * 100:.1f}%",
                            size=11,
                            font_family="monospace",
                            color=COLORS["text"],
                        ),
                    ],
                ),
            )
            for element in sorted(
                frequencies.keys(),
                key=lambda el: (-frequencies[el], -mean_fractions.get(el, 0.0), el),
            )
        ]

        body_controls.extend(
            [
                ft.Text(
                    "Os dados desta amostra já estão estruturados por série e ponto EDS "
                    "(EDSSample / EDSPoint). Assim que o modelo de decisão de compostos "
                    "for conectado, o ranking de fases prováveis aparecerá aqui.",
                    size=12,
                    color=COLORS["muted"],
                ),
                ft.Row(wrap=True, spacing=8, run_spacing=8, controls=summary_rows)
                if summary_rows
                else ft.Text(
                    "Nenhum ponto EDS registrado para esta amostra.",
                    size=12,
                    color=COLORS["muted"],
                ),
            ]
        )

    return ft.Container(
        bgcolor=COLORS["surface_tinted"],
        border_radius=10,
        border=ft.Border.all(1, COLORS["border"]),
        padding=ft.Padding.all(14),
        content=ft.Column(spacing=10, controls=body_controls),
    )


def _build_point_detail_panel(
    sample: EDSSample,
    point: EDSPoint | None,
    point_analysis: PointCompoundAnalysis | None,
    selected_point_idx: int,
    on_select_point: Callable[[int], Any],
) -> ft.Container:
    """Constrói o seletor de pontos EDS da amostra e os detalhes estequiométricos."""
    point_chips: list[ft.Control] = []
    for idx, pt in enumerate(sample.points):
        is_selected = idx == selected_point_idx
        point_chips.append(
            ft.Container(
                bgcolor=COLORS["primary"] if is_selected else COLORS["surface"],
                border_radius=8,
                border=ft.Border.all(1, COLORS["primary"] if is_selected else COLORS["border"]),
                padding=ft.Padding.symmetric(horizontal=10, vertical=6),
                on_click=lambda _e, target_idx=idx: on_select_point(target_idx),
                content=ft.Text(
                    f"{pt.short_code} ({len(pt.measurements)} el.)",
                    size=12,
                    weight=ft.FontWeight.BOLD,
                    font_family="monospace",
                    color=COLORS["surface"] if is_selected else COLORS["text"],
                ),
            )
        )

    controls: list[ft.Control] = [
        ft.Text(
            f"Pontos de análise EDS ({sample.point_count})",
            size=15,
            weight=ft.FontWeight.BOLD,
            color=COLORS["text"],
        ),
        ft.Row(wrap=True, spacing=6, run_spacing=6, controls=point_chips)
        if point_chips
        else ft.Text("Nenhum ponto disponível nesta amostra.", size=12, color=COLORS["muted"]),
    ]

    if point is not None:
        o_cat = point.oxygen_to_cations_ratio
        ratio_text = f"{o_cat:.2f}" if o_cat is not None else "—"
        controls.append(
            ft.Row(
                wrap=True,
                spacing=12,
                controls=[
                    ft.Text(
                        f"{point.label} · {point.micrograph}",
                        size=13,
                        weight=ft.FontWeight.W_600,
                        color=COLORS["primary_hover"],
                    ),
                    ft.Text(
                        f"Σ % peso: {point.total_weight_pct:.2f}%",
                        size=12,
                        font_family="monospace",
                        color=COLORS["muted"],
                    ),
                    ft.Text(
                        f"Σ % atômica: {point.total_atomic_pct:.2f}%",
                        size=12,
                        font_family="monospace",
                        color=COLORS["muted"],
                    ),
                    ft.Text(
                        f"Razão O/Cátions: {ratio_text}",
                        size=12,
                        font_family="monospace",
                        color=COLORS["muted"],
                    ),
                ],
            )
        )

        rows = [
            ft.DataRow(
                cells=[
                    ft.DataCell(
                        ft.Text(
                            m.element,
                            weight=ft.FontWeight.BOLD,
                            font_family="monospace",
                            color=COLORS["primary_hover"],
                        )
                    ),
                    ft.DataCell(ft.Text(m.line_type or "—", size=12)),
                    ft.DataCell(ft.Text(f"{m.weight_pct:.2f}", font_family="monospace")),
                    ft.DataCell(
                        ft.Text(
                            f"{m.sigma_weight:.2f}" if m.sigma_weight is not None else "—",
                            font_family="monospace",
                        )
                    ),
                    ft.DataCell(ft.Text(f"{m.atomic_pct:.2f}", font_family="monospace")),
                    ft.DataCell(ft.Text(f"{m.atomic_fraction:.3f}", font_family="monospace")),
                ]
            )
            for m in point.measurements
        ]

        controls.append(
            ft.Row(
                scroll=ft.ScrollMode.AUTO,
                controls=[
                    ft.DataTable(
                        heading_row_color=COLORS["surface_muted"],
                        data_row_min_height=36,
                        data_row_max_height=44,
                        column_spacing=24,
                        columns=[
                            ft.DataColumn(ft.Text("Elemento", weight=ft.FontWeight.BOLD)),
                            ft.DataColumn(ft.Text("Linha", weight=ft.FontWeight.BOLD)),
                            ft.DataColumn(ft.Text("% Peso", weight=ft.FontWeight.BOLD), numeric=True),
                            ft.DataColumn(ft.Text("Sigma", weight=ft.FontWeight.BOLD), numeric=True),
                            ft.DataColumn(ft.Text("% Atômica", weight=ft.FontWeight.BOLD), numeric=True),
                            ft.DataColumn(ft.Text("Fração xᵢ", weight=ft.FontWeight.BOLD), numeric=True),
                        ],
                        rows=rows,
                    )
                ],
            )
        )

        if point_analysis is not None and point_analysis.candidates:
            header_controls: list[ft.Control] = [
                ft.Text(
                    "Candidatos inferidos neste ponto",
                    size=13,
                    weight=ft.FontWeight.BOLD,
                    color=COLORS["text"],
                )
            ]
            if point_analysis.is_likely_mixture:
                header_controls.append(
                    ft.Container(
                        bgcolor=COLORS["warning_soft"],
                        border_radius=6,
                        padding=ft.Padding.symmetric(horizontal=8, vertical=3),
                        content=ft.Text(
                            "Mistura multifásica provável (NNLS)",
                            size=11,
                            weight=ft.FontWeight.BOLD,
                            color=COLORS["warning_text"],
                        ),
                    )
                )

            candidate_cards: list[ft.Control] = []
            for cand in point_analysis.candidates[:4]:
                frac_badge = (
                    f" · fração ~{cand.estimated_fraction * 100:.0f}%"
                    if cand.estimated_fraction is not None
                    else ""
                )
                candidate_cards.append(
                    ft.Container(
                        bgcolor=COLORS["surface_tinted"],
                        border_radius=8,
                        border=ft.Border.all(1, COLORS["border"]),
                        padding=ft.Padding.symmetric(horizontal=10, vertical=8),
                        content=ft.Column(
                            spacing=2,
                            controls=[
                                ft.Row(
                                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                                    controls=[
                                        ft.Text(
                                            f"{cand.formula} — {cand.name}",
                                            size=12,
                                            weight=ft.FontWeight.BOLD,
                                            color=COLORS["primary_hover"],
                                        ),
                                        ft.Text(
                                            f"Score {cand.score * 100:.0f}%{frac_badge} · resíduo {cand.stoichiometric_residual:.3f}",
                                            size=11,
                                            font_family="monospace",
                                            color=COLORS["text"],
                                        ),
                                    ],
                                ),
                                ft.Text(
                                    cand.rationale or "Compatível com a estequiometria do ponto.",
                                    size=11,
                                    color=COLORS["muted"],
                                ),
                            ],
                        ),
                    )
                )

            controls.append(
                ft.Column(
                    spacing=6,
                    controls=[
                        ft.Row(
                            spacing=8,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                            controls=header_controls,
                        ),
                        *candidate_cards,
                    ],
                )
            )

    return ft.Container(
        bgcolor=COLORS["surface"],
        border_radius=10,
        border=ft.Border.all(1, COLORS["border"]),
        padding=ft.Padding.all(14),
        content=ft.Column(spacing=10, controls=controls),
    )


def build_sample_explorer(
    controller: REXFletController,
    *,
    on_select_sample: Callable[[int], Any],
    on_select_point: Callable[[int], Any],
) -> ft.Control:
    """Constrói o explorador Mestre-Detalhe de amostras e pontos EDS."""
    outcome = controller.outcome
    if outcome is None or not outcome.hierarchy:
        return ft.Container(
            bgcolor=COLORS["surface_tinted"],
            border_radius=10,
            border=ft.Border.all(1, COLORS["border"]),
            padding=ft.Padding.all(24),
            content=ft.Text(
                "Nenhuma amostra estruturada disponível para exploração.",
                size=14,
                color=COLORS["muted"],
            ),
        )

    sample_tiles: list[ft.Control] = []
    for idx, sample in enumerate(outcome.hierarchy):
        is_selected = idx == controller.selected_sample_idx
        sample_tiles.append(
            ft.Container(
                bgcolor=COLORS["primary_soft"] if is_selected else COLORS["surface"],
                border_radius=8,
                border=ft.Border.all(
                    1, COLORS["primary"] if is_selected else COLORS["border"]
                ),
                padding=ft.Padding.all(10),
                on_click=lambda _e, target_idx=idx: on_select_sample(target_idx),
                content=ft.Column(
                    spacing=2,
                    controls=[
                        ft.Text(
                            f"#{sample.sample_index} · {sample.sample_name}",
                            size=13,
                            weight=ft.FontWeight.BOLD,
                            color=COLORS["primary_hover"] if is_selected else COLORS["text"],
                            max_lines=2,
                            overflow=ft.TextOverflow.ELLIPSIS,
                        ),
                        ft.Text(
                            f"{sample.point_count} ponto(s) · {len(sample.series_ids)} série(s) · {len(sample.elements_detected)} el.",
                            size=11,
                            color=COLORS["muted"],
                        ),
                    ],
                ),
            )
        )

    active_sample = controller.current_sample()
    assert active_sample is not None
    detail_column = ft.Column(
        expand=True,
        spacing=12,
        controls=[
            ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                controls=[
                    ft.Text(
                        active_sample.sample_name,
                        size=18,
                        weight=ft.FontWeight.BOLD,
                        color=COLORS["text"],
                    ),
                    ft.Text(
                        active_sample.micrograph,
                        size=12,
                        font_family="monospace",
                        color=COLORS["muted"],
                    ),
                ],
            ),
            _build_compounds_panel(
                active_sample,
                controller.current_sample_analysis(),
                outcome.analysis.is_placeholder,
            ),
            _build_point_detail_panel(
                active_sample,
                controller.current_point(),
                controller.current_point_analysis(),
                controller.selected_point_idx,
                on_select_point,
            ),
        ],
    )

    return ft.Row(
        spacing=14,
        vertical_alignment=ft.CrossAxisAlignment.START,
        controls=[
            ft.Container(
                width=270,
                bgcolor=COLORS["surface_tinted"],
                border_radius=10,
                border=ft.Border.all(1, COLORS["border"]),
                padding=ft.Padding.all(10),
                content=ft.Column(
                    spacing=8,
                    controls=[
                        ft.Text(
                            f"Amostras ({len(outcome.hierarchy)})",
                            size=13,
                            weight=ft.FontWeight.BOLD,
                            color=COLORS["muted"],
                        ),
                        ft.Column(
                            spacing=6,
                            scroll=ft.ScrollMode.AUTO,
                            height=430,
                            controls=sample_tiles,
                        ),
                    ],
                ),
            ),
            ft.Container(expand=True, content=detail_column),
        ],
    )

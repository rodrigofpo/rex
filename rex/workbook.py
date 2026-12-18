"""Geração das pastas de trabalho Excel produzidas pelo REX."""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING

import pandas as pd

if TYPE_CHECKING:
    from rex.analysis.contracts import AnalysisReport

WORKBOOK_MODE_CONSOLIDATED = "consolidated"
WORKBOOK_MODE_PER_SAMPLE = "per-sample"
WORKBOOK_MODES = (WORKBOOK_MODE_CONSOLIDATED, WORKBOOK_MODE_PER_SAMPLE)

_INVALID_SHEET_CHARACTERS = re.compile(r"[\\/*?:\[\]]")
_MAX_SHEET_NAME_LENGTH = 31


def safe_spreadsheet_text(value: object) -> object:
    """Impede que texto de um laudo seja interpretado como fórmula."""
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    if isinstance(value, str) and value.startswith(("\t", "\r", "\n")):
        return "'" + value
    return value


def safe_spreadsheet_frame(frame: pd.DataFrame) -> pd.DataFrame:
    """Prepara valores e cabeçalhos para Excel e CSV sem alterar o DataFrame original."""
    safe_frame = frame.apply(lambda column: column.map(safe_spreadsheet_text))
    safe_frame.columns = [safe_spreadsheet_text(name) for name in frame.columns]
    return safe_frame


def validate_workbook_mode(workbook_mode: str) -> str:
    if workbook_mode not in WORKBOOK_MODES:
        available = ", ".join(WORKBOOK_MODES)
        raise ValueError(f"Modo de pasta de trabalho inválido. Opções: {available}.")
    return workbook_mode


def unique_sheet_name(label: object, used_names: set[str]) -> str:
    """Cria um nome de aba válido, curto e único para o Excel."""
    base_name = _INVALID_SHEET_CHARACTERS.sub("_", str(label)).strip().strip("'")
    base_name = base_name or "Amostra"
    base_name = base_name[:_MAX_SHEET_NAME_LENGTH]

    candidate = base_name
    counter = 2
    while candidate.casefold() in used_names:
        suffix = f"_{counter}"
        candidate = f"{base_name[:_MAX_SHEET_NAME_LENGTH - len(suffix)]}{suffix}"
        counter += 1

    used_names.add(candidate.casefold())
    return candidate


def build_compound_analysis_frames(
    analysis: AnalysisReport,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Constrói DataFrames padronizados para as abas CompostosAmostras e CompostosPorPonto."""
    sample_rows: list[dict[str, object]] = []
    point_rows: list[dict[str, object]] = []

    for sample_analysis in analysis.samples:
        sample_name = sample_analysis.sample.sample_name
        for rank, candidate in enumerate(sample_analysis.probable_compounds, start=1):
            support_str = ", ".join(
                f"S{series}·P{point}" for series, point in candidate.supporting_points
            )
            sample_rows.append(
                {
                    "Amostra": sample_name,
                    "Ordem": rank,
                    "Formula": candidate.formula,
                    "Composto": candidate.name,
                    "ProbabilidadePct": round(candidate.probability * 100.0, 1),
                    "PapelMicroestrutural": candidate.role,
                    "PontosSuporte": support_str,
                    "Evidencia": candidate.evidence_summary,
                }
            )

        for pt_analysis in sample_analysis.point_analyses:
            pt = pt_analysis.point
            for rank, cand in enumerate(pt_analysis.candidates, start=1):
                point_rows.append(
                    {
                        "Amostra": sample_name,
                        "Serie": pt.series_id,
                        "Ponto": pt.point_id,
                        "MisturaProvavel": "Sim" if pt_analysis.is_likely_mixture else "Não",
                        "OrdemCandidato": rank,
                        "Formula": cand.formula,
                        "Composto": cand.name,
                        "ScorePct": round(cand.score * 100.0, 1),
                        "FracaoEstimadaPct": (
                            round(cand.estimated_fraction * 100.0, 1)
                            if cand.estimated_fraction is not None
                            else ""
                        ),
                        "ResiduoEstequiometrico": round(cand.stoichiometric_residual, 4),
                        "ElementosExplicados": ", ".join(sorted(cand.matched_elements)),
                        "ElementosNaoExplicados": ", ".join(sorted(cand.unexplained_elements)),
                        "Justificativa": cand.rationale,
                    }
                )

    sample_columns = [
        "Amostra",
        "Ordem",
        "Formula",
        "Composto",
        "ProbabilidadePct",
        "PapelMicroestrutural",
        "PontosSuporte",
        "Evidencia",
    ]
    point_columns = [
        "Amostra",
        "Serie",
        "Ponto",
        "MisturaProvavel",
        "OrdemCandidato",
        "Formula",
        "Composto",
        "ScorePct",
        "FracaoEstimadaPct",
        "ResiduoEstequiometrico",
        "ElementosExplicados",
        "ElementosNaoExplicados",
        "Justificativa",
    ]

    df_samples = pd.DataFrame(sample_rows, columns=sample_columns)
    df_points = pd.DataFrame(point_rows, columns=point_columns)
    return df_samples, df_points


def write_excel_workbook(
    df_dados: pd.DataFrame,
    df_resumo: pd.DataFrame,
    xlsx_path: str | Path,
    workbook_mode: str = WORKBOOK_MODE_CONSOLIDATED,
    analysis: AnalysisReport | None = None,
) -> Path:
    """Grava o workbook consolidado ou separado em uma aba por amostra."""
    workbook_mode = validate_workbook_mode(workbook_mode)
    df_dados = safe_spreadsheet_frame(df_dados)
    df_resumo = safe_spreadsheet_frame(df_resumo)
    xlsx_path = Path(xlsx_path)
    xlsx_path.parent.mkdir(parents=True, exist_ok=True)

    include_compounds = analysis is not None and not analysis.is_placeholder
    df_comp_samples: pd.DataFrame | None = None
    df_comp_points: pd.DataFrame | None = None
    if include_compounds:
        assert analysis is not None
        raw_samples, raw_points = build_compound_analysis_frames(analysis)
        df_comp_samples = safe_spreadsheet_frame(raw_samples)
        df_comp_points = safe_spreadsheet_frame(raw_points)

    with pd.ExcelWriter(xlsx_path, engine="openpyxl") as writer:
        if workbook_mode == WORKBOOK_MODE_CONSOLIDATED:
            df_dados.to_excel(writer, index=False, sheet_name="DadosCompletos")
            df_resumo.to_excel(writer, index=False, sheet_name="AmostrasDetectadas")
            if include_compounds and df_comp_samples is not None and df_comp_points is not None:
                df_comp_samples.to_excel(writer, index=False, sheet_name="CompostosAmostras")
                df_comp_points.to_excel(writer, index=False, sheet_name="CompostosPorPonto")
        else:
            summary_sheet = "AmostrasDetectadas"
            df_resumo.to_excel(writer, index=False, sheet_name=summary_sheet)
            used_names = {summary_sheet.casefold()}

            if include_compounds and df_comp_samples is not None and df_comp_points is not None:
                comp_samples_sheet = unique_sheet_name("CompostosAmostras", used_names)
                comp_points_sheet = unique_sheet_name("CompostosPorPonto", used_names)
                df_comp_samples.to_excel(writer, index=False, sheet_name=comp_samples_sheet)
                df_comp_points.to_excel(writer, index=False, sheet_name=comp_points_sheet)

            if "Amostra" in df_dados.columns:
                sample_names = []
                if "SampleName" in df_resumo.columns:
                    sample_names.extend(df_resumo["SampleName"].dropna().tolist())
                sample_names.extend(df_dados["Amostra"].dropna().tolist())

                for sample_name in dict.fromkeys(sample_names):
                    sample_rows = df_dados[df_dados["Amostra"] == sample_name]
                    sheet_name = unique_sheet_name(sample_name, used_names)
                    sample_rows.to_excel(writer, index=False, sheet_name=sheet_name)

    return xlsx_path

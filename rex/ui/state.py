"""Controlador puro de estado da interface Flet (testável sem servidor gráfico)."""

from __future__ import annotations

import math
import time
from pathlib import Path
from typing import Literal

import pandas as pd

from rex.analysis.contracts import (
    COATING_PRESETS,
    PointCompoundAnalysis,
    SampleCompoundAnalysis,
)
from rex.analysis.hierarchy import EDSPoint, EDSSample
from rex.services.workflow import (
    ExtractionOutcome,
    ExtractionRequest,
    ExtractionService,
    friendly_error_message,
)
from rex.ui.theme import HEADER_STATUS_CAPTIONS, PREVIEW_COLUMNS
from rex.workbook import WORKBOOK_MODE_CONSOLIDATED, validate_workbook_mode

ResultsView = Literal["explorer", "table", "logs"]


class REXFletController:
    """Mantém o estado completo do fluxo de 4 etapas e do explorador de amostras."""

    def __init__(
        self,
        *,
        is_web: bool = False,
        default_output_dir: Path | None = None,
        service: ExtractionService | None = None,
        page_size: int = 50,
    ) -> None:
        self.is_web = is_web
        self.default_output_dir = (
            Path(default_output_dir).resolve()
            if default_output_dir is not None
            else Path.cwd().resolve()
        )
        self.service = service or ExtractionService()
        self.page_size = max(1, page_size)

        self.step: int = 1
        self.file_name: str | None = None
        self.file_size_bytes: int = 0
        self.source_path: Path | None = None
        self.source_bytes: bytes | None = None
        self.output_dir: Path = self.default_output_dir
        self.workbook_mode: str = WORKBOOK_MODE_CONSOLIDATED
        self.coating_preset: str = "none"

        self.is_processing: bool = False
        self.status_text: str = "Aguardando seleção do laudo."
        self.error_message: str | None = None
        self.logs: list[str] = []

        self.outcome: ExtractionOutcome | None = None
        self.active_results_view: ResultsView = "explorer"
        self.selected_sample_idx: int = 0
        self.selected_point_idx: int = 0

        self.sample_filter: str = "ALL"
        self.element_filter: str = "ALL"
        self.table_page: int = 0

    @property
    def has_file(self) -> bool:
        return self.file_name is not None and (
            self.source_path is not None or self.source_bytes is not None
        )

    @property
    def is_interrupted(self) -> bool:
        return self.error_message is not None and not self.is_processing

    @property
    def header_status_text(self) -> str:
        if self.is_interrupted:
            return "Extração interrompida"
        index = max(0, min(len(HEADER_STATUS_CAPTIONS) - 1, self.step - 1))
        return HEADER_STATUS_CAPTIONS[index]

    @property
    def file_meta_text(self) -> str:
        if not self.has_file:
            return "Localize um arquivo .docx não vazio de até 250 MB."
        size_mb = self.file_size_bytes / (1024 * 1024)
        if self.source_path is not None:
            return f"{size_mb:.1f} MB · {self.source_path.parent}"
        return f"{size_mb:.1f} MB · carregado em memória · saída em {self.output_dir}"

    def select_local_file(self, path: Path | str) -> str | None:
        resolved = Path(path)
        error = self.service.validate_local_file(resolved)
        if error:
            self.reset()
            self.error_message = error
            self.status_text = error
            self.step = 1
            return error

        self.source_path = resolved
        self.source_bytes = None
        self.file_name = resolved.name
        self.file_size_bytes = resolved.stat().st_size
        self.output_dir = resolved.parent
        self.error_message = None
        self.outcome = None
        self.step = 2
        self.status_text = f"Laudo selecionado: {resolved.name}"
        return None

    def select_uploaded_file(self, filename: str, payload: bytes | None) -> str | None:
        error = self.service.validate_uploaded_bytes(filename, payload)
        if error:
            self.reset()
            self.error_message = error
            self.status_text = error
            self.step = 1
            return error

        assert payload is not None
        self.source_path = None
        self.source_bytes = bytes(payload)
        self.file_name = filename
        self.file_size_bytes = len(payload)
        self.output_dir = self.default_output_dir
        self.error_message = None
        self.outcome = None
        self.step = 2
        self.status_text = f"Laudo carregado: {filename}"
        return None

    def set_output_dir(self, path: Path | str) -> None:
        self.output_dir = Path(path).resolve()

    def set_workbook_mode(self, mode: str) -> None:
        self.workbook_mode = validate_workbook_mode(mode)

    def set_coating_preset(self, preset: str) -> None:
        if preset not in COATING_PRESETS:
            available = ", ".join(COATING_PRESETS)
            raise ValueError(f"Preset de recobrimento inválido '{preset}'. Opções: {available}.")
        self.coating_preset = preset

    def build_request(self) -> ExtractionRequest:
        if not self.has_file or self.file_name is None:
            raise ValueError("Selecione um laudo DOCX válido antes de iniciar.")
        return ExtractionRequest(
            source_name=self.file_name,
            output_dir=self.output_dir,
            workbook_mode=self.workbook_mode,
            source_path=self.source_path,
            source_bytes=self.source_bytes,
            coating_preset=self.coating_preset,
        )

    def begin_processing(self) -> None:
        self.is_processing = True
        self.error_message = None
        self.outcome = None
        self.logs = []
        self.step = 3
        self.status_text = f"Processando {self.file_name}…"
        self.append_log("Extração iniciada. Aguarde a resposta do motor do REX.")

    def append_log(self, message: str) -> None:
        timestamp = time.strftime("%H:%M:%S")
        self.logs.append(f"[{timestamp}] {message}")
        self.status_text = message

    def complete_success(self, outcome: ExtractionOutcome) -> None:
        self.is_processing = False
        self.error_message = None
        self.outcome = outcome
        self.step = 4
        self.active_results_view = "explorer"
        self.selected_sample_idx = 0
        self.selected_point_idx = 0
        self.sample_filter = "ALL"
        self.element_filter = "ALL"
        self.table_page = 0
        self.append_log(f"XLSX: {outcome.paths.excel}")
        self.append_log(f"CSV: {outcome.paths.csv}")
        self.status_text = "Extração concluída com sucesso."

    def complete_error(self, error: object) -> None:
        self.is_processing = False
        self.outcome = None
        message = friendly_error_message(error)
        self.error_message = message
        self.step = 3 if self.has_file else 1
        self.append_log(f"Falha: {message}")
        self.status_text = message

    def return_to_setup(self) -> None:
        self.error_message = None
        self.step = 2 if self.has_file else 1

    def reset(self) -> None:
        self.step = 1
        self.file_name = None
        self.file_size_bytes = 0
        self.source_path = None
        self.source_bytes = None
        self.output_dir = self.default_output_dir
        self.workbook_mode = WORKBOOK_MODE_CONSOLIDATED
        self.coating_preset = "none"
        self.is_processing = False
        self.status_text = "Aguardando seleção do laudo."
        self.error_message = None
        self.logs = []
        self.outcome = None
        self.active_results_view = "explorer"
        self.selected_sample_idx = 0
        self.selected_point_idx = 0
        self.sample_filter = "ALL"
        self.element_filter = "ALL"
        self.table_page = 0

    def set_results_view(self, view: ResultsView) -> None:
        self.active_results_view = view

    def select_sample(self, index: int) -> None:
        if self.outcome is None or not self.outcome.hierarchy:
            self.selected_sample_idx = 0
            self.selected_point_idx = 0
            return
        self.selected_sample_idx = max(0, min(len(self.outcome.hierarchy) - 1, index))
        self.selected_point_idx = 0

    def select_point(self, index: int) -> None:
        sample = self.current_sample()
        if sample is None or not sample.points:
            self.selected_point_idx = 0
            return
        self.selected_point_idx = max(0, min(len(sample.points) - 1, index))

    def current_sample(self) -> EDSSample | None:
        if self.outcome is None or not self.outcome.hierarchy:
            return None
        if 0 <= self.selected_sample_idx < len(self.outcome.hierarchy):
            return self.outcome.hierarchy[self.selected_sample_idx]
        return self.outcome.hierarchy[0]

    def current_sample_analysis(self) -> SampleCompoundAnalysis | None:
        sample = self.current_sample()
        if self.outcome is None or sample is None:
            return None
        return self.outcome.analysis.for_sample(sample.sample_name)

    def current_point(self) -> EDSPoint | None:
        sample = self.current_sample()
        if sample is None or not sample.points:
            return None
        if 0 <= self.selected_point_idx < len(sample.points):
            return sample.points[self.selected_point_idx]
        return sample.points[0]

    def current_point_analysis(self) -> PointCompoundAnalysis | None:
        sample_analysis = self.current_sample_analysis()
        point = self.current_point()
        if sample_analysis is None or point is None:
            return None
        for item in sample_analysis.point_analyses:
            if (
                item.point.series_id == point.series_id
                and item.point.point_id == point.point_id
                and item.point.micrograph == point.micrograph
            ):
                return item
        return None

    def set_table_filters(
        self,
        *,
        sample_filter: str | None = None,
        element_filter: str | None = None,
    ) -> None:
        if sample_filter is not None:
            self.sample_filter = sample_filter
        if element_filter is not None:
            self.element_filter = element_filter
        self.table_page = 0

    def set_table_page(self, page_index: int) -> None:
        _, _, total_pages = self.filtered_table_page()
        self.table_page = max(0, min(max(0, total_pages - 1), page_index))

    def filtered_table_page(self) -> tuple[list[dict[str, str]], int, int]:
        """Retorna (linhas_formatadas_da_pagina, total_filtrado, total_paginas)."""
        if self.outcome is None or self.outcome.result.data.empty:
            return [], 0, 1

        frame = self.outcome.result.data
        if self.sample_filter != "ALL" and "Amostra" in frame.columns:
            frame = frame[frame["Amostra"] == self.sample_filter]
        if self.element_filter != "ALL" and "Elemento" in frame.columns:
            frame = frame[frame["Elemento"] == self.element_filter]

        total_rows = len(frame)
        total_pages = max(1, math.ceil(total_rows / self.page_size))
        clamped_page = max(0, min(total_pages - 1, self.table_page))
        self.table_page = clamped_page

        start = clamped_page * self.page_size
        slice_df = frame.iloc[start : start + self.page_size]

        records: list[dict[str, str]] = []
        numeric_cols = {"PercentualPeso", "SigmaPeso", "PercentualAtomico"}
        for _, row in slice_df.iterrows():
            formatted: dict[str, str] = {}
            for column_key, _ in PREVIEW_COLUMNS:
                value = row[column_key] if column_key in slice_df.columns else ""
                if pd.isna(value):
                    formatted[column_key] = "—"
                elif column_key in numeric_cols:
                    try:
                        formatted[column_key] = f"{float(value):.2f}"
                    except (TypeError, ValueError):
                        formatted[column_key] = str(value)
                else:
                    formatted[column_key] = str(value)
            records.append(formatted)

        return records, total_rows, total_pages

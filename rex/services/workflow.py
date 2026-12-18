"""Camada de aplicação desacoplada da interface gráfica para o REX."""

from __future__ import annotations

import os
import platform
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from rex.analysis.contracts import (
    AnalysisConfig,
    AnalysisReport,
    CompoundDecisionModel,
    analyze_hierarchy,
)
from rex.analysis.engine import HybridCompoundDecisionModel
from rex.analysis.hierarchy import EDSSample, build_sample_hierarchy
from rex.core.engine import EDSExtractorEngine
from rex.errors import (
    DocumentLimitError,
    ExportError,
    InvalidDocumentError,
    OCRInitializationError,
    REXError,
)
from rex.exporter import export_result
from rex.models import ExportPaths, ExtractionResult, count_eds_points
from rex.security import DocumentLimits, validate_upload_filename
from rex.workbook import WORKBOOK_MODE_CONSOLIDATED


def open_file_or_folder_in_os(path: Path | str) -> None:
    """Abre um arquivo ou pasta no aplicativo padrão do sistema operacional."""
    target = Path(path)
    if not target.exists():
        raise FileNotFoundError(f"O caminho não existe: {target}")

    current_os = platform.system()
    if current_os == "Windows":
        os.startfile(str(target))  # type: ignore[attr-defined]
    elif current_os == "Darwin":
        subprocess.run(["open", str(target)], check=True)
    else:
        subprocess.run(["xdg-open", str(target)], check=True)


def friendly_error_message(error: object) -> str:
    """Traduz exceções de domínio ou inesperadas em mensagens legíveis para o usuário."""
    if isinstance(error, OCRInitializationError):
        return f"O mecanismo OCR não pôde ser iniciado. {error}"
    if isinstance(error, DocumentLimitError):
        return f"O documento excede os limites de segurança. {error}"
    if isinstance(error, InvalidDocumentError):
        return f"O DOCX não pôde ser processado. {error}"
    if isinstance(error, ExportError):
        return f"Os dados foram processados, mas os arquivos não puderam ser gravados. {error}"
    if isinstance(error, REXError):
        return str(error)
    return f"Ocorreu uma falha inesperada durante a extração: {error}"


@dataclass(frozen=True)
class ExtractionRequest:
    """Solicitação imutável de extração a partir de arquivo local ou buffer em memória."""

    source_name: str
    output_dir: Path
    workbook_mode: str = WORKBOOK_MODE_CONSOLIDATED
    source_path: Path | None = None
    source_bytes: bytes | None = None
    coating_preset: str = "none"
    custom_catalog_path: Path | None = None


@dataclass(frozen=True)
class ExtractionOutcome:
    """Resultado consolidado de extração, hierarquia química, análise e exportação."""

    result: ExtractionResult
    hierarchy: tuple[EDSSample, ...]
    analysis: AnalysisReport
    paths: ExportPaths
    elapsed_seconds: float
    elements_detected: tuple[str, ...]
    points_count: int
    samples_count: int
    rows_count: int


class ExtractionService:
    """Orquestra validação, extração, estruturação hierárquica, análise e exportação."""

    def __init__(
        self,
        engine_factory: Callable[[], EDSExtractorEngine] = EDSExtractorEngine,
        decision_model: CompoundDecisionModel | None = None,
        limits: DocumentLimits | None = None,
    ) -> None:
        self._engine_factory = engine_factory
        self.decision_model = decision_model
        self.limits = limits or DocumentLimits()

    def validate_local_file(self, path: Path) -> str | None:
        """Valida um arquivo .docx local antes de iniciar a extração."""
        if path.name.startswith("~$"):
            return "Arquivos temporários do Microsoft Word (~$) não podem ser processados."
        if path.suffix.lower() != ".docx":
            return "Selecione um arquivo com extensão .docx."
        if not path.is_file():
            return "O arquivo selecionado não está mais disponível."
        try:
            size = path.stat().st_size
        except OSError as exc:
            return f"Não foi possível ler o arquivo: {exc}"
        if size == 0:
            return "O DOCX está vazio. Escolha um laudo que contenha dados."
        if size > self.limits.max_file_bytes:
            limit_mb = self.limits.max_file_bytes / (1024 * 1024)
            return f"O DOCX ultrapassa o limite de {limit_mb:.0f} MB."
        return None

    def validate_uploaded_bytes(self, filename: object, payload: bytes | None) -> str | None:
        """Valida um arquivo .docx carregado em memória (modo Web)."""
        try:
            validate_upload_filename(filename)
        except ValueError as exc:
            return str(exc)
        if not payload:
            return "O DOCX está vazio. Escolha um laudo que contenha dados."
        if len(payload) > self.limits.max_file_bytes:
            limit_mb = self.limits.max_file_bytes / (1024 * 1024)
            return f"O DOCX ultrapassa o limite de {limit_mb:.0f} MB."
        return None

    def execute(
        self,
        request: ExtractionRequest,
        status_callback: Callable[[str], None] | None = None,
    ) -> ExtractionOutcome:
        """Executa o fluxo completo sem dependência de interface gráfica."""
        has_path = request.source_path is not None
        has_bytes = request.source_bytes is not None
        if has_path == has_bytes:
            raise ValueError("Informe exatamente uma fonte: 'source_path' ou 'source_bytes'.")

        started_at = time.perf_counter()
        engine = self._engine_factory()

        if request.source_path is not None:
            result = engine.extract(request.source_path, status_callback=status_callback)
        else:
            assert request.source_bytes is not None
            result = engine.extract_bytes(
                request.source_bytes,
                source_name=request.source_name,
                status_callback=status_callback,
            )

        if status_callback:
            status_callback("Estruturando amostras e pontos EDS…")
        hierarchy = build_sample_hierarchy(result)

        if status_callback:
            status_callback("Inferindo compostos mais prováveis por ponto e amostra…")
        if self.decision_model is not None:
            active_model = self.decision_model
        else:
            config = AnalysisConfig(
                coating_preset=request.coating_preset,
                custom_catalog_path=request.custom_catalog_path,
            )
            active_model = HybridCompoundDecisionModel(config=config)
        analysis = analyze_hierarchy(hierarchy, active_model)

        if status_callback:
            status_callback("Gerando arquivos XLSX e CSV…")
        paths = export_result(
            result,
            output_dir=request.output_dir,
            source_path=request.source_name,
            workbook_mode=request.workbook_mode,
            analysis=analysis,
        )

        elapsed = time.perf_counter() - started_at
        data = result.data
        elements: tuple[str, ...] = ()
        if not data.empty and "Elemento" in data.columns:
            elements = tuple(sorted(str(value) for value in data["Elemento"].dropna().unique()))

        return ExtractionOutcome(
            result=result,
            hierarchy=hierarchy,
            analysis=analysis,
            paths=paths,
            elapsed_seconds=elapsed,
            elements_detected=elements,
            points_count=count_eds_points(data),
            samples_count=len(result.samples) if not result.samples.empty else len(hierarchy),
            rows_count=len(data),
        )

"""Contratos plugáveis para o modelo de decisão de identificação de compostos."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol, runtime_checkable

from rex.analysis.hierarchy import EDSPoint, EDSSample

PhaseRole = Literal[
    "matriz_principal",
    "fase_secundaria",
    "inclusao_localizada",
    "traco",
]

COATING_PRESETS: dict[str, frozenset[str]] = {
    "none": frozenset(),
    "C": frozenset({"C"}),
    "Au": frozenset({"Au"}),
    "Au-Pd": frozenset({"Au", "Pd"}),
    "Pt": frozenset({"Pt"}),
}


@dataclass(frozen=True)
class AnalysisConfig:
    """Parâmetros de inferência de compostos (recobrimento, NNLS e catálogo extra)."""

    coating_preset: str = "none"
    extra_ignored_elements: frozenset[str] = frozenset()
    custom_catalog_path: Path | None = None
    enable_mixture_nnls: bool = True
    min_element_atomic_pct: float = 0.35

    def __post_init__(self) -> None:
        if self.coating_preset not in COATING_PRESETS:
            available = ", ".join(COATING_PRESETS)
            raise ValueError(
                f"Preset de recobrimento inválido '{self.coating_preset}'. Opções: {available}."
            )

    @property
    def ignored_elements(self) -> frozenset[str]:
        return COATING_PRESETS[self.coating_preset] | self.extra_ignored_elements


@dataclass(frozen=True)
class CompoundCandidate:
    """Composto químico candidato inferido para um ponto EDS específico."""

    formula: str
    name: str
    score: float
    stoichiometric_residual: float
    matched_elements: frozenset[str]
    unexplained_elements: frozenset[str]
    rationale: str = ""
    estimated_fraction: float | None = None


@dataclass(frozen=True)
class PointCompoundAnalysis:
    """Resultado da inferência de compostos no nível de um ponto individual."""

    point: EDSPoint
    candidates: tuple[CompoundCandidate, ...] = ()
    is_likely_mixture: bool = False


@dataclass(frozen=True)
class SampleCompoundCandidate:
    """Composto mais provável consolidado a partir do conjunto de pontos da amostra."""

    formula: str
    name: str
    probability: float
    role: PhaseRole
    supporting_points: tuple[tuple[int, int], ...] = ()
    evidence_summary: str = ""


@dataclass(frozen=True)
class SampleCompoundAnalysis:
    """Diagnóstico completo de fases/compostos prováveis para uma amostra."""

    sample: EDSSample
    point_analyses: tuple[PointCompoundAnalysis, ...] = ()
    probable_compounds: tuple[SampleCompoundCandidate, ...] = ()
    warnings: tuple[str, ...] = ()
    cluster_count: int = 0


@dataclass(frozen=True)
class AnalysisReport:
    """Relatório consolidado da execução de um modelo de decisão sobre o laudo."""

    model_name: str
    model_version: str
    is_placeholder: bool
    samples: tuple[SampleCompoundAnalysis, ...]

    def for_sample(self, sample_name: str) -> SampleCompoundAnalysis | None:
        for item in self.samples:
            if item.sample.sample_name == sample_name:
                return item
        return None


@runtime_checkable
class CompoundDecisionModel(Protocol):
    """Interface plugável para modelos de decisão química por ponto e amostra."""

    name: str
    version: str
    is_placeholder: bool

    def analyze_sample(self, sample: EDSSample) -> SampleCompoundAnalysis:
        """Analisa os pontos de uma amostra e retorna compostos prováveis."""
        ...


class NullCompoundAnalyzer:
    """Implementação padrão sem inferência ativa enquanto o modelo não é plugado."""

    name = "NullCompoundAnalyzer"
    version = "0.0.0"
    is_placeholder = True

    def analyze_sample(self, sample: EDSSample) -> SampleCompoundAnalysis:
        point_analyses = tuple(PointCompoundAnalysis(point=point) for point in sample.points)
        return SampleCompoundAnalysis(
            sample=sample,
            point_analyses=point_analyses,
            probable_compounds=(),
            warnings=(),
        )


def analyze_hierarchy(
    samples: Sequence[EDSSample],
    model: CompoundDecisionModel | None = None,
) -> AnalysisReport:
    """Executa o modelo de decisão (ou placeholder) sobre todas as amostras."""
    active_model: CompoundDecisionModel = model if model is not None else NullCompoundAnalyzer()
    analyzed = tuple(active_model.analyze_sample(sample) for sample in samples)
    return AnalysisReport(
        model_name=active_model.name,
        model_version=active_model.version,
        is_placeholder=active_model.is_placeholder,
        samples=analyzed,
    )

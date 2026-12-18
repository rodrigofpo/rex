"""Domínio químico hierárquico e motor de inferência de compostos do REX."""

from rex.analysis.catalog import CompoundCatalog, CompoundEntry
from rex.analysis.contracts import (
    COATING_PRESETS,
    AnalysisConfig,
    AnalysisReport,
    CompoundCandidate,
    CompoundDecisionModel,
    NullCompoundAnalyzer,
    PhaseRole,
    PointCompoundAnalysis,
    SampleCompoundAnalysis,
    SampleCompoundCandidate,
    analyze_hierarchy,
)
from rex.analysis.engine import HybridCompoundDecisionModel
from rex.analysis.hierarchy import (
    EDSPoint,
    EDSSample,
    ElementMeasurement,
    build_sample_hierarchy,
)

__all__ = [
    "AnalysisConfig",
    "AnalysisReport",
    "COATING_PRESETS",
    "CompoundCandidate",
    "CompoundCatalog",
    "CompoundDecisionModel",
    "CompoundEntry",
    "EDSPoint",
    "EDSSample",
    "ElementMeasurement",
    "HybridCompoundDecisionModel",
    "NullCompoundAnalyzer",
    "PhaseRole",
    "PointCompoundAnalysis",
    "SampleCompoundAnalysis",
    "SampleCompoundCandidate",
    "analyze_hierarchy",
    "build_sample_hierarchy",
]

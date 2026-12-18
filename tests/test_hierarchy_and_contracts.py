"""Testes da hierarquia química (Amostra -> Série -> Ponto) e contratos de decisão."""

import pandas as pd
import pytest

from rex.analysis import (
    CompoundCandidate,
    CompoundDecisionModel,
    EDSSample,
    NullCompoundAnalyzer,
    PointCompoundAnalysis,
    SampleCompoundAnalysis,
    SampleCompoundCandidate,
    analyze_hierarchy,
    build_sample_hierarchy,
)
from rex.models import ExtractionResult


def _build_sample_result() -> ExtractionResult:
    data = pd.DataFrame(
        [
            ("A01 externo 071815", "media/image1.png", 1, 1, "O", "K series", 53.3, 0.25, 66.67),
            ("A01 externo 071815", "media/image1.png", 1, 1, "Si", "K series", 46.7, 0.20, 33.33),
            ("A01 externo 071815", "media/image1.png", 2, 1, "O", "K series", 50.0, float("nan"), 60.0),
            ("A01 externo 071815", "media/image1.png", 2, 1, "Fe", "K series", 50.0, 0.30, 40.0),
            ("A02 interno 071816", "media/image2.png", 1, 1, "Al", "K series", 52.9, 0.15, 40.0),
            ("A02 interno 071816", "media/image2.png", 1, 1, "O", "K series", 47.1, 0.18, 60.0),
        ],
        columns=[
            "Amostra",
            "Micrografia",
            "Serie",
            "Ponto",
            "Elemento",
            "TipoLinha",
            "PercentualPeso",
            "SigmaPeso",
            "PercentualAtomico",
        ],
    )
    samples = pd.DataFrame(
        [
            {"SampleIndex": 1, "SampleName": "A01 externo 071815", "ImageFile": "media/image1.png"},
            {"SampleIndex": 2, "SampleName": "A02 interno 071816", "ImageFile": "media/image2.png"},
        ]
    )
    return ExtractionResult(data=data, samples=samples)


def test_build_sample_hierarchy_preserves_series_and_stoichiometry():
    hierarchy = build_sample_hierarchy(_build_sample_result())

    assert len(hierarchy) == 2
    s1, s2 = hierarchy

    assert s1.sample_name == "A01 externo 071815"
    assert s1.point_count == 2
    assert s1.series_ids == (1, 2)
    assert s1.elements_detected == ("Fe", "O", "Si")

    p1, p2 = s1.points
    assert p1.short_code == "S1·P1"
    assert p2.short_code == "S2·P1"
    assert p1.atomic_fraction("O") == pytest.approx(2 / 3, rel=1e-3)
    assert p1.atomic_fraction("Si") == pytest.approx(1 / 3, rel=1e-3)
    assert p1.atomic_ratio("O", "Si") == pytest.approx(2.0, rel=1e-3)
    assert p1.oxygen_to_cations_ratio == pytest.approx(2.0, rel=1e-3)
    assert p2.element_map["O"].sigma_weight is None
    assert p2.oxygen_to_cations_ratio == pytest.approx(1.5, rel=1e-3)

    freqs = s1.element_frequency()
    assert freqs["O"] == pytest.approx(1.0)
    assert freqs["Si"] == pytest.approx(0.5)
    assert freqs["Fe"] == pytest.approx(0.5)

    means = s1.mean_atomic_fractions()
    assert means["O"] == pytest.approx((0.6667 + 0.60) / 2, rel=1e-3)

    assert s2.points[0].atomic_ratio("O", "Al") == pytest.approx(1.5, rel=1e-3)


def test_null_analyzer_produces_structured_placeholder_report():
    hierarchy = build_sample_hierarchy(_build_sample_result())
    report = analyze_hierarchy(hierarchy)

    assert report.is_placeholder is True
    assert report.model_name == NullCompoundAnalyzer.name
    assert len(report.samples) == 2

    sample_analysis = report.for_sample("A01 externo 071815")
    assert sample_analysis is not None
    assert sample_analysis.probable_compounds == ()
    assert len(sample_analysis.point_analyses) == 2


def test_custom_compound_decision_model_plugs_into_protocol():
    class FakeSilicaModel:
        name = "SilicaDemoModel"
        version = "0.1.0"
        is_placeholder = False

        def analyze_sample(self, sample: EDSSample) -> SampleCompoundAnalysis:
            point_results = []
            for point in sample.points:
                if {"Si", "O"}.issubset(point.element_set):
                    cand = CompoundCandidate(
                        formula="SiO2",
                        name="Quartzo / Sílica",
                        score=0.95,
                        stoichiometric_residual=0.01,
                        matched_elements=frozenset({"Si", "O"}),
                        unexplained_elements=frozenset(),
                        rationale="Razão O/Si próxima de 2:1.",
                    )
                    point_results.append(PointCompoundAnalysis(point=point, candidates=(cand,)))
                else:
                    point_results.append(PointCompoundAnalysis(point=point))

            probable = (
                SampleCompoundCandidate(
                    formula="SiO2",
                    name="Quartzo / Sílica",
                    probability=0.88,
                    role="matriz_principal",
                    supporting_points=((1, 1),),
                    evidence_summary="Detectado no ponto S1·P1.",
                ),
            )
            return SampleCompoundAnalysis(
                sample=sample,
                point_analyses=tuple(point_results),
                probable_compounds=probable,
            )

    model = FakeSilicaModel()
    assert isinstance(model, CompoundDecisionModel)

    hierarchy = build_sample_hierarchy(_build_sample_result())
    report = analyze_hierarchy(hierarchy, model=model)

    assert report.is_placeholder is False
    assert report.model_name == "SilicaDemoModel"
    first = report.for_sample("A01 externo 071815")
    assert first is not None
    assert first.probable_compounds[0].formula == "SiO2"
    assert first.point_analyses[0].candidates[0].score == pytest.approx(0.95)

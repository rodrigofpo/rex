"""Testes do motor híbrido de decisão de compostos (Estequiometria + NNLS + Clustering)."""

import pytest

from rex.analysis import (
    AnalysisConfig,
    CompoundDecisionModel,
    EDSPoint,
    EDSSample,
    ElementMeasurement,
    HybridCompoundDecisionModel,
)


def _make_point(
    sample_name: str,
    point_id: int,
    atomic_composition: dict[str, float],
    *,
    series_id: int = 1,
    sigma: float | None = 0.20,
) -> EDSPoint:
    total = sum(atomic_composition.values())
    measurements = tuple(
        ElementMeasurement(
            element=el,
            line_type="K series",
            weight_pct=pct,
            sigma_weight=sigma,
            atomic_pct=pct,
            atomic_fraction=pct / total if total > 0 else 0.0,
        )
        for el, pct in atomic_composition.items()
    )
    return EDSPoint(
        sample_name=sample_name,
        micrograph="media/image1.png",
        series_id=series_id,
        point_id=point_id,
        measurements=measurements,
    )


@pytest.mark.parametrize(
    ("composition", "expected_formula"),
    [
        ({"Si": 33.0, "O": 67.0}, "SiO2"),
        ({"Al": 28.6, "Si": 9.5, "O": 61.9}, "Al6Si2O13"),
        ({"Al": 15.4, "Si": 15.4, "O": 69.2}, "Al2Si2O5(OH)4"),
        ({"Ca": 20.0, "C": 20.0, "O": 60.0}, "CaCO3"),
        ({"Fe": 40.0, "O": 60.0}, "Fe2O3"),
        ({"Fe": 71.0, "Cr": 19.0, "Ni": 10.0}, "Fe-Cr-Ni"),
        ({"Cu": 65.0, "Zn": 35.0}, "Cu-Zn"),
        ({"Na": 50.0, "Cl": 50.0}, "NaCl"),
        ({"Ca": 23.8, "P": 14.3, "O": 61.9}, "Ca5(PO4)3(OH)"),
    ],
)
def test_identifies_pure_compounds_across_domains(composition, expected_formula):
    model = HybridCompoundDecisionModel()
    assert isinstance(model, CompoundDecisionModel)

    sample = EDSSample(
        sample_index=1,
        sample_name="A01 teste",
        micrograph="media/image1.png",
        points=(_make_point("A01 teste", 1, composition),),
    )
    analysis = model.analyze_sample(sample)

    assert len(analysis.point_analyses) == 1
    point_res = analysis.point_analyses[0]
    assert point_res.candidates
    assert point_res.candidates[0].formula == expected_formula
    assert point_res.candidates[0].score >= 0.85
    assert analysis.probable_compounds[0].formula == expected_formula
    assert analysis.probable_compounds[0].role == "matriz_principal"


def test_nnls_decomposes_multiphase_mixture_in_single_point():
    # Mistura sintética: 60% SiO2 (Si: 1/3, O: 2/3) + 40% Fe2O3 (Fe: 0.4, O: 0.6)
    mix_composition = {
        "Si": 0.60 * (100.0 / 3.0),
        "Fe": 0.40 * 40.0,
        "O": 0.60 * (200.0 / 3.0) + 0.40 * 60.0,
    }
    sample = EDSSample(
        sample_index=1,
        sample_name="A02 mistura",
        micrograph="media/image1.png",
        points=(_make_point("A02 mistura", 1, mix_composition),),
    )

    model = HybridCompoundDecisionModel()
    analysis = model.analyze_sample(sample)
    point_res = analysis.point_analyses[0]

    assert point_res.is_likely_mixture is True
    top_formulas = {cand.formula: cand for cand in point_res.candidates[:2]}
    assert set(top_formulas.keys()) == {"SiO2", "Fe2O3"}
    assert top_formulas["SiO2"].estimated_fraction == pytest.approx(0.60, abs=0.06)
    assert top_formulas["Fe2O3"].estimated_fraction == pytest.approx(0.40, abs=0.06)
    assert any("mistura multifásica" in warning for warning in analysis.warnings)


def test_multipoint_sample_distinguishes_matrix_from_localized_inclusion():
    points = (
        _make_point("A03 ceramica", 1, {"Si": 33.2, "O": 66.8}),
        _make_point("A03 ceramica", 2, {"Si": 33.8, "O": 66.2}),
        _make_point("A03 ceramica", 3, {"Si": 32.9, "O": 67.1}),
        _make_point("A03 ceramica", 4, {"Si": 33.5, "O": 66.5}),
        _make_point("A03 ceramica", 5, {"Fe": 33.3, "S": 66.7}),
    )
    sample = EDSSample(
        sample_index=1,
        sample_name="A03 ceramica",
        micrograph="media/image1.png",
        points=points,
    )

    analysis = HybridCompoundDecisionModel().analyze_sample(sample)
    by_formula = {item.formula: item for item in analysis.probable_compounds}

    assert analysis.cluster_count == 2
    assert by_formula["SiO2"].role == "matriz_principal"
    assert len(by_formula["SiO2"].supporting_points) == 4
    assert by_formula["FeS2"].role == "inclusao_localizada"
    assert by_formula["FeS2"].supporting_points == ((1, 5),)


def test_coating_discount_recovers_underlying_phase_and_warns_when_unconfigured():
    gold_coated_quartz = _make_point("A04 metalizada", 1, {"Si": 30.0, "O": 60.0, "Au": 10.0})
    sample = EDSSample(
        sample_index=1,
        sample_name="A04 metalizada",
        micrograph="media/image1.png",
        points=(gold_coated_quartz,),
    )

    no_discount = HybridCompoundDecisionModel(AnalysisConfig(coating_preset="none")).analyze_sample(sample)
    assert any("Au" in w and "metalização" in w for w in no_discount.warnings)

    au_discounted = HybridCompoundDecisionModel(AnalysisConfig(coating_preset="Au")).analyze_sample(sample)
    assert au_discounted.probable_compounds[0].formula == "SiO2"
    assert au_discounted.point_analyses[0].candidates[0].score >= 0.95
    assert any("Recobrimento descontado" in w for w in au_discounted.warnings)

    # Carbono descontado ainda reconhece calcita pela razão Ca:O = 1:3
    c_coated_calcite = _make_point("A05 carbonato", 1, {"Ca": 18.0, "O": 54.0, "C": 28.0})
    calcite_sample = EDSSample(
        sample_index=2,
        sample_name="A05 carbonato",
        micrograph="media/image2.png",
        points=(c_coated_calcite,),
    )
    c_discounted = HybridCompoundDecisionModel(AnalysisConfig(coating_preset="C")).analyze_sample(calcite_sample)
    assert c_discounted.probable_compounds[0].formula == "CaCO3"


def test_edge_cases_empty_sample_missing_sigma_and_exotic_composition():
    model = HybridCompoundDecisionModel()

    empty_sample = EDSSample(sample_index=1, sample_name="Vazia", micrograph="", points=())
    empty_res = model.analyze_sample(empty_sample)
    assert empty_res.probable_compounds == ()
    assert empty_res.cluster_count == 0
    assert empty_res.warnings

    no_sigma_point = _make_point("SemSigma", 1, {"Ti": 33.3, "O": 66.7}, sigma=None)
    res_no_sigma = model.analyze_sample(
        EDSSample(sample_index=2, sample_name="SemSigma", micrograph="", points=(no_sigma_point,))
    )
    assert res_no_sigma.probable_compounds[0].formula == "TiO2"

    exotic_point = _make_point("Exotica", 1, {"Gd": 50.0, "Yb": 50.0})
    res_exotic = model.analyze_sample(
        EDSSample(sample_index=3, sample_name="Exotica", micrograph="", points=(exotic_point,))
    )
    assert any("sem correspondência forte" in w for w in res_exotic.warnings)

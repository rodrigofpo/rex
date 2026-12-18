"""Testes do catálogo multidomínio de compostos químicos de referência."""

import json
from pathlib import Path

import pytest

from rex.analysis.catalog import CompoundCatalog


def test_default_catalog_loads_and_covers_all_material_domains():
    catalog = CompoundCatalog.default()

    assert len(catalog) >= 75
    categories = {entry.category for entry in catalog.entries}
    assert {
        "oxido",
        "hidroxido",
        "silicato",
        "oxido_misto",
        "carbonato",
        "sulfato_fosfato",
        "haleto",
        "metal_liga",
        "sulfeto_carbeto",
    }.issubset(categories)

    for entry in catalog.entries:
        assert "H" not in entry.elements
        assert "He" not in entry.elements
        fractions = entry.atomic_fractions()
        assert sum(fractions.values()) == pytest.approx(1.0, rel=1e-6)

    calcite = catalog.get("calcite")
    assert calcite is not None
    carbon_free = calcite.atomic_fractions(excluded_elements=frozenset({"C"}))
    assert carbon_free["Ca"] == pytest.approx(0.25)
    assert carbon_free["O"] == pytest.approx(0.75)


def test_custom_catalog_json_merges_and_validates(tmp_path: Path):
    custom_path = tmp_path / "custom_compounds.json"
    custom_path.write_text(
        json.dumps(
            {
                "compounds": [
                    {
                        "id": "custom_barium_titanate",
                        "formula": "BaTiO3",
                        "name": "Titanato de Bário",
                        "category": "oxido_misto",
                        "eds_stoichiometry": {"Ba": 1, "Ti": 1, "O": 3},
                    },
                    {
                        "id": "quartz",
                        "formula": "SiO2",
                        "name": "Quartzo Customizado",
                        "category": "oxido",
                        "eds_stoichiometry": {"Si": 1, "O": 2},
                    },
                ]
            }
        ),
        encoding="utf-8",
    )

    custom = CompoundCatalog.from_json_file(custom_path)
    merged = CompoundCatalog.default().merged_with(custom)

    assert merged.get("custom_barium_titanate") is not None
    assert merged.get("quartz").name == "Quartzo Customizado"
    assert len(merged) == len(CompoundCatalog.default()) + 1

    bad_path = tmp_path / "invalid.json"
    bad_path.write_text(
        json.dumps(
            {
                "compounds": [
                    {
                        "id": "bad_h",
                        "formula": "H2O",
                        "name": "Água",
                        "category": "outro",
                        "eds_stoichiometry": {"H": 2, "O": 1},
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="não é detectável por EDS"):
        CompoundCatalog.from_json_file(bad_path)

"""Testes da camada de exportação desacoplada."""

from pathlib import Path

import pandas as pd
import pytest
from openpyxl import load_workbook

import rex.exporter as exporter_module
from rex.errors import ExportError
from rex.exporter import export_result
from rex.models import ExtractionResult
from rex.workbook import WORKBOOK_MODE_PER_SAMPLE


def test_exports_structured_result_without_engine_dependency(tmp_path: Path):
    result = ExtractionResult(
        data=pd.DataFrame(
            [
                {
                    "Amostra": "A01 externo 071815",
                    "Micrografia": "media/image1.png",
                    "Serie": 1,
                    "Ponto": 1,
                    "Elemento": "Si",
                    "TipoLinha": "K series",
                    "PercentualPeso": 59.57,
                    "SigmaPeso": 0.23,
                    "PercentualAtomico": 73.86,
                }
            ]
        ),
        samples=pd.DataFrame(
            [
                {
                    "SampleIndex": 1,
                    "SampleName": "A01 externo 071815",
                    "ImageFile": "media/image1.png",
                }
            ]
        ),
    )

    paths = export_result(result, tmp_path, source_path="Laudo A.docx")

    assert paths.excel.is_file()
    assert paths.excel.name.startswith("Laudo A_REX-")
    assert paths.excel.name.endswith(".xlsx")
    assert paths.csv.is_file()
    assert paths.csv.stem == paths.excel.stem


def test_csv_stays_consolidated_with_per_sample_workbook(tmp_path: Path):
    result = ExtractionResult(
        data=pd.DataFrame(
            {"Amostra": ["A01", "A02"], "Elemento": ["Si", "Al"]}
        ),
        samples=pd.DataFrame({"SampleName": ["A01", "A02"]}),
    )

    paths = export_result(
        result,
        tmp_path,
        source_path="laudo.docx",
        workbook_mode=WORKBOOK_MODE_PER_SAMPLE,
    )

    assert pd.read_csv(paths.csv)["Amostra"].tolist() == ["A01", "A02"]
    workbook = load_workbook(paths.excel, read_only=True)
    try:
        assert workbook.sheetnames == ["AmostrasDetectadas", "A01", "A02"]
    finally:
        workbook.close()


def test_exported_text_is_not_interpreted_as_spreadsheet_formula(tmp_path: Path):
    result = ExtractionResult(
        data=pd.DataFrame({"Amostra": ["=1+1"], "TipoLinha": ["@SUM(A1:A2)"], "Ponto": [2]}),
        samples=pd.DataFrame({"SampleName": ["=1+1"]}),
    )

    paths = export_result(result, tmp_path, source_path="laudo.docx")

    assert result.data.loc[0, "Amostra"] == "=1+1"
    csv_data = pd.read_csv(paths.csv)
    assert csv_data.loc[0, "Amostra"] == "'=1+1"
    assert csv_data.loc[0, "TipoLinha"] == "'@SUM(A1:A2)"
    assert csv_data.loc[0, "Ponto"] == 2

    workbook = load_workbook(paths.excel, read_only=True)
    try:
        data_sheet = workbook["DadosCompletos"]
        assert data_sheet["A2"].value == "'=1+1"
        assert data_sheet["A2"].data_type == "s"
        assert workbook["AmostrasDetectadas"]["A2"].value == "'=1+1"
    finally:
        workbook.close()


def test_failed_export_preserves_previous_files(tmp_path: Path, monkeypatch):
    previous_excel = tmp_path / "laudo_REX-20260923-120000-000000.xlsx"
    previous_csv = tmp_path / "laudo_REX-20260923-120000-000000.csv"
    previous_excel.write_bytes(b"planilha-anterior")
    previous_csv.write_text("csv-anterior", encoding="utf-8")
    result = ExtractionResult(data=pd.DataFrame(), samples=pd.DataFrame())

    def fail_workbook(*args, **kwargs):
        raise OSError("disco indisponível")

    monkeypatch.setattr(exporter_module, "write_excel_workbook", fail_workbook)
    monkeypatch.setattr(exporter_module, "datetime", _fixed_datetime)

    with pytest.raises(ExportError, match="Falha ao exportar"):
        export_result(result, tmp_path, source_path="laudo.docx")

    assert previous_excel.read_bytes() == b"planilha-anterior"
    assert previous_csv.read_text(encoding="utf-8") == "csv-anterior"
    assert not list(tmp_path.glob(".rex-export-*"))


def test_second_replacement_failure_restores_previous_pair(tmp_path: Path, monkeypatch):
    previous_excel = tmp_path / "laudo_REX-20260923-120000-000000.xlsx"
    previous_csv = tmp_path / "laudo_REX-20260923-120000-000000.csv"
    previous_excel.write_bytes(b"planilha-anterior")
    previous_csv.write_text("csv-anterior", encoding="utf-8")
    result = ExtractionResult(data=pd.DataFrame({"Amostra": ["A01"]}), samples=pd.DataFrame())
    real_replace = exporter_module.os.replace

    def fail_csv_replacement(source, destination):
        if Path(destination) == previous_csv:
            raise OSError("falha na substituição do CSV")
        return real_replace(source, destination)

    monkeypatch.setattr(exporter_module.os, "replace", fail_csv_replacement)
    monkeypatch.setattr(exporter_module, "datetime", _fixed_datetime)

    with pytest.raises(ExportError, match="falha na substituição do CSV"):
        export_result(result, tmp_path, source_path="laudo.docx")

    assert previous_excel.read_bytes() == b"planilha-anterior"
    assert previous_csv.read_text(encoding="utf-8") == "csv-anterior"


def test_export_with_coating_analysis_preserves_raw_csv_and_adds_excel_compound_sheets(tmp_path: Path):
    from rex.analysis import (
        AnalysisConfig,
        HybridCompoundDecisionModel,
        analyze_hierarchy,
        build_sample_hierarchy,
    )

    result = ExtractionResult(
        data=pd.DataFrame(
            [
                ("A01", "media/image1.png", 1, 1, "Si", "K series", 40.0, 0.2, 30.0),
                ("A01", "media/image1.png", 1, 1, "O", "K series", 50.0, 0.2, 60.0),
                ("A01", "media/image1.png", 1, 1, "Au", "M series", 10.0, 0.3, 10.0),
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
        ),
        samples=pd.DataFrame([{"SampleIndex": 1, "SampleName": "A01", "ImageFile": "media/image1.png"}]),
    )
    hierarchy = build_sample_hierarchy(result)
    analysis = analyze_hierarchy(hierarchy, HybridCompoundDecisionModel(AnalysisConfig(coating_preset="Au")))

    paths = export_result(result, tmp_path, source_path="laudo.docx", analysis=analysis)

    csv_df = pd.read_csv(paths.csv)
    assert "Au" in csv_df["Elemento"].tolist()  # Dados brutos preservados no CSV

    workbook = load_workbook(paths.excel, read_only=True)
    try:
        assert "CompostosAmostras" in workbook.sheetnames
        assert "CompostosPorPonto" in workbook.sheetnames
        row2 = list(workbook["CompostosAmostras"].iter_rows(min_row=2, max_row=2, values_only=True))[0]
        assert row2[2] == "SiO2"
    finally:
        workbook.close()


class _fixed_datetime:
    @staticmethod
    def now():
        from datetime import datetime

        return datetime(2026, 9, 23, 12, 0, 0)

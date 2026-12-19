"""Testes do controlador Flet, construção de componentes 1.1+ e isolamento de imports."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pandas as pd
import pytest

from rex.analysis import (
    CompoundCandidate,
    PointCompoundAnalysis,
    SampleCompoundAnalysis,
    SampleCompoundCandidate,
    analyze_hierarchy,
    build_sample_hierarchy,
)
from rex.models import ExportPaths, ExtractionResult
from rex.services import ExtractionOutcome
from rex.ui.components.data_preview import build_data_table_panel, build_logs_panel
from rex.ui.components.metrics_bar import (
    build_exports_section,
    build_metrics_grid,
    build_success_banner,
)
from rex.ui.components.sample_explorer import build_sample_explorer
from rex.ui.components.stepper import build_header, build_stepper
from rex.ui.state import REXFletController
from rex.workbook import WORKBOOK_MODE_PER_SAMPLE


def _sample_outcome(tmp_path: Path, *, with_compounds: bool = False) -> ExtractionOutcome:
    data = pd.DataFrame(
        [
            ("A01 externo 071815", "media/image1.png", 1, 1, "O", "K series", 53.3, 0.2, 66.7),
            ("A01 externo 071815", "media/image1.png", 1, 1, "Si", "K series", 46.7, 0.2, 33.3),
            ("A02 interno 071816", "media/image2.png", 1, 1, "Fe", "K series", 70.0, 0.3, 40.0),
            ("A02 interno 071816", "media/image2.png", 1, 1, "O", "K series", 30.0, 0.2, 60.0),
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
    result = ExtractionResult(data=data, samples=samples)
    hierarchy = build_sample_hierarchy(result)

    if with_compounds:
        class MockModel:
            name = "MockDecision"
            version = "1.0.0"
            is_placeholder = False

            def analyze_sample(self, sample):
                p_analysis = tuple(
                    PointCompoundAnalysis(
                        point=pt,
                        candidates=(
                            CompoundCandidate(
                                formula="SiO2",
                                name="Quartzo",
                                score=0.92,
                                stoichiometric_residual=0.02,
                                matched_elements=frozenset({"Si", "O"}),
                                unexplained_elements=frozenset(),
                            ),
                        ),
                    )
                    for pt in sample.points
                )
                return SampleCompoundAnalysis(
                    sample=sample,
                    point_analyses=p_analysis,
                    probable_compounds=(
                        SampleCompoundCandidate(
                            formula="SiO2",
                            name="Quartzo",
                            probability=0.91,
                            role="matriz_principal",
                            supporting_points=((1, 1),),
                            evidence_summary="Estequiometria 1:2 consistente.",
                        ),
                    ),
                )

        analysis = analyze_hierarchy(hierarchy, model=MockModel())
    else:
        analysis = analyze_hierarchy(hierarchy)

    excel = tmp_path / "laudo_REX-teste.xlsx"
    csv = tmp_path / "laudo_REX-teste.csv"
    excel.write_bytes(b"xlsx")
    csv.write_text("csv", encoding="utf-8")

    return ExtractionOutcome(
        result=result,
        hierarchy=hierarchy,
        analysis=analysis,
        paths=ExportPaths(excel=excel, csv=csv),
        elapsed_seconds=1.4,
        elements_detected=("Fe", "O", "Si"),
        points_count=2,
        samples_count=2,
        rows_count=4,
    )


def test_controller_lifecycle_filters_and_master_detail(tmp_path: Path):
    docx = tmp_path / "laudo.docx"
    docx.write_bytes(b"fake-docx")

    controller = REXFletController(is_web=False, default_output_dir=tmp_path, page_size=2)
    assert controller.step == 1
    assert controller.select_local_file(docx) is None
    assert controller.step == 2
    assert controller.has_file

    controller.set_workbook_mode(WORKBOOK_MODE_PER_SAMPLE)
    req = controller.build_request()
    assert req.workbook_mode == WORKBOOK_MODE_PER_SAMPLE
    assert req.source_path == docx

    controller.begin_processing()
    assert controller.step == 3
    assert controller.is_processing

    outcome = _sample_outcome(tmp_path)
    controller.complete_success(outcome)
    assert controller.step == 4
    assert controller.current_sample().sample_name == "A01 externo 071815"

    controller.select_sample(1)
    assert controller.current_sample().sample_name == "A02 interno 071816"
    assert controller.current_point().short_code == "S1·P1"

    rows, total, pages = controller.filtered_table_page()
    assert len(rows) == 2
    assert total == 4
    assert pages == 2

    controller.set_table_filters(element_filter="Fe")
    rows_fe, total_fe, pages_fe = controller.filtered_table_page()
    assert total_fe == 1
    assert pages_fe == 1
    assert rows_fe[0]["Elemento"] == "Fe"

    controller.reset()
    assert controller.step == 1
    assert not controller.has_file


def test_flet_components_build_cleanly_for_placeholder_and_active_compounds(tmp_path: Path):
    for with_compounds in (False, True):
        controller = REXFletController(is_web=False, default_output_dir=tmp_path)
        outcome = _sample_outcome(tmp_path, with_compounds=with_compounds)
        controller.complete_success(outcome)

        assert build_header(controller) is not None
        assert build_stepper(controller.step) is not None
        assert build_success_banner(outcome) is not None
        assert build_metrics_grid(outcome) is not None
        assert (
            build_exports_section(
                outcome,
                is_web=False,
                on_open_xlsx=lambda _e: None,
                on_open_csv=lambda _e: None,
                on_open_folder=lambda _e: None,
            )
            is not None
        )
        assert (
            build_sample_explorer(
                controller,
                on_select_sample=lambda _i: None,
                on_select_point=lambda _i: None,
            )
            is not None
        )
        assert (
            build_data_table_panel(
                controller,
                on_sample_filter=lambda _v: None,
                on_element_filter=lambda _v: None,
                on_page_change=lambda _p: None,
            )
            is not None
        )
        assert build_logs_panel(controller.logs) is not None


def test_lazy_imports_do_not_load_flet_or_ocr_on_cli_or_package_import():
    project_root = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env["PYTHONPATH"] = str(project_root)

    command = (
        "import sys; import rex; import rex.cli; "
        "assert 'flet' not in sys.modules; "
        "assert 'rapidocr_onnxruntime' not in sys.modules; "
        "assert 'onnxruntime' not in sys.modules"
    )
    with tempfile.TemporaryDirectory() as directory:
        subprocess.run([sys.executable, "-c", command], cwd=directory, env=env, check=True)


def test_desktop_entry_self_test_exits_zero():
    project_root = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env["PYTHONPATH"] = str(project_root)

    result = subprocess.run(
        [sys.executable, "-m", "rex.ui.desktop_entry", "--self-test"],
        cwd=project_root,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "REX Desktop OK" in result.stdout
    assert "compostos)" in result.stdout


def test_controller_coating_preset_and_real_hybrid_explorer_rendering(tmp_path: Path):
    from rex.analysis import AnalysisConfig, HybridCompoundDecisionModel

    docx = tmp_path / "laudo_mix.docx"
    docx.write_bytes(b"fake")
    controller = REXFletController(is_web=False, default_output_dir=tmp_path)
    assert controller.select_local_file(docx) is None
    controller.set_coating_preset("Au")
    req = controller.build_request()
    assert req.coating_preset == "Au"

    data = pd.DataFrame(
        [
            ("A01 mistura", "media/image1.png", 1, 1, "Si", "K series", 18.0, 0.2, 18.0),
            ("A01 mistura", "media/image1.png", 1, 1, "Fe", "K series", 14.4, 0.2, 14.4),
            ("A01 mistura", "media/image1.png", 1, 1, "O", "K series", 57.6, 0.2, 57.6),
            ("A01 mistura", "media/image1.png", 1, 1, "Au", "M series", 10.0, 0.3, 10.0),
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
        [{"SampleIndex": 1, "SampleName": "A01 mistura", "ImageFile": "media/image1.png"}]
    )
    result = ExtractionResult(data=data, samples=samples)
    hierarchy = build_sample_hierarchy(result)
    analysis = analyze_hierarchy(
        hierarchy,
        HybridCompoundDecisionModel(AnalysisConfig(coating_preset="Au")),
    )
    assert analysis.samples[0].point_analyses[0].is_likely_mixture is True
    assert analysis.samples[0].warnings

    excel = tmp_path / "m.xlsx"
    csv = tmp_path / "m.csv"
    excel.write_bytes(b"x")
    csv.write_text("c", encoding="utf-8")
    controller.complete_success(
        ExtractionOutcome(
            result=result,
            hierarchy=hierarchy,
            analysis=analysis,
            paths=ExportPaths(excel=excel, csv=csv),
            elapsed_seconds=0.8,
            elements_detected=("Au", "Fe", "O", "Si"),
            points_count=1,
            samples_count=1,
            rows_count=4,
        )
    )

    explorer = build_sample_explorer(
        controller,
        on_select_sample=lambda _i: None,
        on_select_point=lambda _i: None,
    )
    assert explorer is not None


@pytest.mark.parametrize("web", [True, False])
def test_docx_picker_uses_browser_action_or_desktop_path(tmp_path, web):
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, MagicMock, patch

    import flet as ft

    from rex.ui.app import build_flet_app

    page = MagicMock(web=web, services=[])
    with (
        patch.object(ft, "OutlinedButton", wraps=ft.OutlinedButton) as buttons,
        patch.object(ft, "TextButton", wraps=ft.TextButton) as links,
    ):
        controller = build_flet_app(page, default_output_dir=tmp_path)
        picker = next(item for item in page.services if isinstance(item, ft.FilePicker))
        options = next(
            call.kwargs for call in buttons.call_args_list
            if call.kwargs.get("content") == "Localizar arquivo DOCX"
        )
        if web:
            action = options["action"]
            assert isinstance(action, ft.PickFiles)
            assert action.file_picker is picker
            assert action.with_data and action.allowed_extensions == ["docx"]
            assert not action.cancel_upload_on_window_blur
            assert "on_click" not in options
            for name in ("a.docx", "b.docx"):
                file = SimpleNamespace(name=name, bytes=name.encode())
                asyncio.run(picker.on_result(SimpleNamespace(files=[file])))
                assert controller.source_bytes == file.bytes
                assert controller.file_name == name
            asyncio.run(picker.on_result(SimpleNamespace(files=[])))
            assert controller.file_name == "b.docx"
        else:
            assert "action" not in options
            path = tmp_path / "local.docx"
            path.write_bytes(b"test")
            with patch.object(ft.FilePicker, "pick_files", new_callable=AsyncMock) as pick:
                pick.return_value = [SimpleNamespace(path=str(path))]
                asyncio.run(options["on_click"](None))
                assert pick.call_args.kwargs["with_data"] is False
            assert controller.source_path == path
            assert controller.source_bytes is None

        change = next(
            call.kwargs for call in links.call_args_list if call.kwargs.get("content") == "Trocar"
        )
        key = "action" if web else "on_click"
        assert change[key] is options[key]


def test_web_server_accepts_docx_up_to_application_limit(monkeypatch, tmp_path):
    import uvicorn

    from rex.security import DocumentLimits
    from rex.ui.app import launch_web_app

    configs = []
    monkeypatch.setattr(uvicorn.Server, "run", lambda server: configs.append(server.config))
    launch_web_app(port=18085, open_browser=False, target_dir=tmp_path)
    config, = configs
    assert config.host == "127.0.0.1"
    assert config.port == 18085
    assert config.ws_max_size > DocumentLimits().max_file_bytes


def test_rex_icons_and_web_exports(tmp_path):
    import json

    from PIL import Image

    from rex.ui.app import _stage_web_downloads
    from rex.ui.branding import ASSETS, stage_web_icons

    with Image.open(ASSETS / "rex.ico") as icon:
        assert {(n, n) for n in (16, 32, 48, 64, 128, 256)} <= icon.ico.sizes()
    with Image.open(ASSETS / "rex-1024.png") as icon:
        assert icon.size == (1024, 1024)

    root = tmp_path / "web"
    root.mkdir()
    stage_web_icons(root)
    for name in ("first.csv", "second.csv"):
        source = tmp_path / name
        source.write_text("REX", encoding="utf-8")
        _stage_web_downloads(root / "exports", (source,))
    assert list((root / "exports").iterdir()) == [root / "exports" / "second.csv"]
    assert (root / "favicon.png").read_bytes() == (ASSETS / "rex-32.png").read_bytes()
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    for entry in manifest["icons"]:
        with Image.open(root / entry["src"]) as icon:
            assert f"{icon.width}x{icon.height}" == entry["sizes"]
            assert icon.getpixel((0, 0))[-1] == 0

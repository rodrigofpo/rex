"""Testes da camada de serviços desacoplada da interface gráfica."""

import io
import zipfile
from pathlib import Path

from PIL import Image
import pytest

from rex.core.engine import EDSExtractorEngine
from rex.errors import DocumentLimitError, ExportError, InvalidDocumentError, OCRInitializationError
from rex.security import DocumentLimits
from rex.services import (
    ExtractionRequest,
    ExtractionService,
    friendly_error_message,
    open_file_or_folder_in_os,
)
from rex.workbook import WORKBOOK_MODE_PER_SAMPLE


def _make_synthetic_docx_bytes() -> bytes:
    relationships = """<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
      <Relationship Id="rId1" Target="media/image1.png"/>
    </Relationships>"""
    document = """<w:document
      xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
      xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
      xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
      <w:body>
        <w:p><a:blip r:embed="rId1"/></w:p>
        <w:tbl>
          <w:tr><w:tc><w:p><w:r><w:t>1</w:t></w:r></w:p></w:tc></w:tr>
          <w:tr>
            <w:tc><w:p><w:r><w:t>Si</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>K series</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>46.7</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>0.2</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>33.3</w:t></w:r></w:p></w:tc>
          </w:tr>
          <w:tr>
            <w:tc><w:p><w:r><w:t>O</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>K series</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>53.3</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>0.3</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>66.7</w:t></w:r></w:p></w:tc>
          </w:tr>
        </w:tbl>
      </w:body>
    </w:document>"""

    png_buf = io.BytesIO()
    Image.new("RGBA", (1200, 800), (255, 255, 255, 255)).save(png_buf, format="PNG")

    docx_buf = io.BytesIO()
    with zipfile.ZipFile(docx_buf, "w") as archive:
        archive.writestr("word/_rels/document.xml.rels", relationships)
        archive.writestr("word/document.xml", document)
        archive.writestr("word/media/image1.png", png_buf.getvalue())
    return docx_buf.getvalue()


def _fake_engine_factory() -> EDSExtractorEngine:
    fake_ocr = lambda _arr: ([([[0, 0], [1, 0], [1, 1], [0, 1]], "A01 externo 071815", 0.99)], None)
    return EDSExtractorEngine(ocr_factory=lambda: fake_ocr)


def test_extraction_service_executes_from_local_path(tmp_path: Path):
    docx_file = tmp_path / "laudo_local.docx"
    docx_file.write_bytes(_make_synthetic_docx_bytes())
    out_dir = tmp_path / "saida"

    service = ExtractionService(engine_factory=_fake_engine_factory)
    statuses: list[str] = []
    outcome = service.execute(
        ExtractionRequest(
            source_name=docx_file.name,
            source_path=docx_file,
            output_dir=out_dir,
            workbook_mode=WORKBOOK_MODE_PER_SAMPLE,
        ),
        status_callback=statuses.append,
    )

    assert outcome.samples_count == 1
    assert outcome.points_count == 1
    assert outcome.rows_count == 2
    assert outcome.elements_detected == ("O", "Si")
    assert len(outcome.hierarchy) == 1
    assert outcome.analysis.is_placeholder is False
    assert outcome.analysis.samples[0].probable_compounds[0].formula == "SiO2"
    assert outcome.paths.excel.is_file()
    assert outcome.paths.csv.is_file()
    assert any("XLSX" in msg for msg in statuses)

    from openpyxl import load_workbook

    wb = load_workbook(outcome.paths.excel, read_only=True)
    try:
        assert "CompostosAmostras" in wb.sheetnames
        assert "CompostosPorPonto" in wb.sheetnames
    finally:
        wb.close()


def test_extraction_service_executes_from_memory_bytes(tmp_path: Path):
    service = ExtractionService(engine_factory=_fake_engine_factory)
    outcome = service.execute(
        ExtractionRequest(
            source_name="laudo_web.docx",
            source_bytes=_make_synthetic_docx_bytes(),
            output_dir=tmp_path,
        )
    )

    assert outcome.samples_count == 1
    assert outcome.paths.excel.is_file()
    assert outcome.paths.excel.name.startswith("laudo_web_REX-")


def test_service_validates_local_and_uploaded_inputs(tmp_path: Path):
    service = ExtractionService(limits=DocumentLimits(max_file_bytes=10))

    empty_file = tmp_path / "vazio.docx"
    empty_file.write_bytes(b"")
    big_file = tmp_path / "grande.docx"
    big_file.write_bytes(b"0" * 11)
    temp_office = tmp_path / "~$temp.docx"
    temp_office.write_bytes(b"abc")

    assert "vazio" in (service.validate_local_file(empty_file) or "")
    assert "limite" in (service.validate_local_file(big_file) or "")
    assert "temporários" in (service.validate_local_file(temp_office) or "")
    assert "extensão .docx" in (service.validate_local_file(tmp_path / "doc.txt") or "")

    assert "vazio" in (service.validate_uploaded_bytes("a.docx", b"") or "")
    assert "limite" in (service.validate_uploaded_bytes("a.docx", b"0" * 11) or "")
    assert service.validate_uploaded_bytes("../a.docx", b"123") is not None
    assert service.validate_uploaded_bytes("ok.docx", b"123") is None


def test_friendly_error_messages_cover_domain_errors():
    assert "OCR" in friendly_error_message(OCRInitializationError("falha onnx"))
    assert "limites" in friendly_error_message(DocumentLimitError("muito grande"))
    assert "DOCX" in friendly_error_message(InvalidDocumentError("corrompido"))
    assert "gravados" in friendly_error_message(ExportError("sem permissão"))
    assert "inesperada" in friendly_error_message(RuntimeError("boom"))


def test_open_file_or_folder_in_os_dispatches_per_platform(tmp_path: Path, monkeypatch):
    target = tmp_path / "resultado.csv"
    target.write_text("a,b\n1,2\n", encoding="utf-8")
    calls: list[list[str]] = []

    monkeypatch.setattr("rex.services.workflow.platform.system", lambda: "Linux")
    monkeypatch.setattr(
        "rex.services.workflow.subprocess.run",
        lambda cmd, check: calls.append(cmd),
    )
    open_file_or_folder_in_os(target)
    assert calls == [["xdg-open", str(target)]]

    with pytest.raises(FileNotFoundError):
        open_file_or_folder_in_os(tmp_path / "nao_existe.csv")

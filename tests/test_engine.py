"""Testes de fumaça e validação do motor REX."""

import io
import zipfile
from pathlib import Path

from PIL import Image
import pytest

from rex.core.engine import EDSExtractorEngine
from rex.errors import DocumentLimitError, DocumentNotFoundError, InvalidDocumentError
from rex.models import count_eds_points
from rex.security import DocumentLimits


def _make_png_bytes(
    width: int = 1200,
    height: int = 800,
    mode: str = "RGBA",
    color: tuple[int, ...] = (0, 0, 0, 0),
) -> bytes:
    buffer = io.BytesIO()
    image = Image.new(mode, (width, height), color)
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def test_engine_initialization_is_lazy():
    created_engines = []
    fake_ocr = object()
    engine = EDSExtractorEngine(ocr_factory=lambda: created_engines.append(fake_ocr) or fake_ocr)

    assert engine._ocr_engine is None
    assert engine.sample_regex is not None
    assert engine.ocr_engine is fake_ocr
    assert engine.ocr_engine is fake_ocr
    assert created_engines == [fake_ocr]


def test_missing_document_has_domain_error(tmp_path: Path):
    with pytest.raises(DocumentNotFoundError, match="Arquivo não encontrado"):
        EDSExtractorEngine(ocr_factory=lambda: object()).extract(tmp_path / "ausente.docx")


def test_invalid_docx_has_domain_error(tmp_path: Path):
    invalid_docx = tmp_path / "invalido.docx"
    invalid_docx.write_text("não é um arquivo zip", encoding="utf-8")

    with pytest.raises(InvalidDocumentError, match="não é um DOCX válido"):
        EDSExtractorEngine(ocr_factory=lambda: object()).extract(invalid_docx)


def test_rejects_document_above_configured_file_limit(tmp_path: Path):
    oversized = tmp_path / "grande.docx"
    oversized.write_bytes(b"12345")
    limits = DocumentLimits(max_file_bytes=4)

    with pytest.raises(DocumentLimitError, match="o limite é"):
        EDSExtractorEngine(ocr_factory=lambda: object(), limits=limits).extract(oversized)


def test_public_engine_import_remains_compatible():
    from rex import EDSExtractorEngine as PublicEDSExtractorEngine

    assert PublicEDSExtractorEngine is EDSExtractorEngine


def test_rgba_transparency_is_composited_on_white_background():
    captured_arrays = []

    def fake_ocr(img_array):
        captured_arrays.append(img_array)
        return [([[0, 0], [10, 0], [10, 10], [0, 10]], "A01 externo 071815", 0.99)], None

    image = Image.new("RGBA", (1200, 800), (0, 0, 0, 0))
    image.putpixel((1, 0), (0, 0, 0, 255))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")

    engine = EDSExtractorEngine(ocr_factory=lambda: fake_ocr)
    ocr_candidate, label = engine._extract_sample_from_image(buffer.getvalue())

    assert ocr_candidate
    assert label == "A01 externo 071815"
    assert len(captured_arrays) == 1
    assert tuple(captured_arrays[0][0, 0]) == (255, 255, 255)
    assert tuple(captured_arrays[0][0, 1]) == (0, 0, 0)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("A03interno071831", "A03 interno 071831"),
        ("A04externo 071833", "A04 externo 071833"),
        ("A04 interno071837", "A04 interno 071837"),
        ("A03interno", None),
    ],
)
def test_recovers_missing_spaces_in_sample_labels(text, expected):
    def fake_ocr(_image):
        return [(None, text, 0.98)], None

    engine = EDSExtractorEngine(ocr_factory=lambda: fake_ocr)
    assert engine._extract_sample_from_image(_make_png_bytes()) == (True, expected)


def test_custom_pattern_receives_original_ocr_text():
    def fake_ocr(_image):
        return [(None, "A03interno071831", 0.98)], None

    engine = EDSExtractorEngine(sample_regex=r"A03interno\d+", ocr_factory=lambda: fake_ocr)
    assert engine._extract_sample_from_image(_make_png_bytes()) == (True, "A03interno071831")


def test_ignores_small_images_without_initializing_ocr():
    ocr_calls = []
    engine = EDSExtractorEngine(ocr_factory=lambda: ocr_calls.append(True))

    small_png = _make_png_bytes(width=600, height=400)
    assert engine._extract_sample_from_image(small_png) == (False, None)
    assert ocr_calls == []


def test_rejects_image_exceeding_max_image_pixels(monkeypatch):
    limits = DocumentLimits(max_image_pixels=5_000)
    engine = EDSExtractorEngine(ocr_factory=lambda: object(), limits=limits)
    png_bytes = _make_png_bytes(width=100, height=100)

    with pytest.raises(DocumentLimitError, match="pixels e excede o limite seguro"):
        engine._extract_sample_from_image(png_bytes)

    def raise_decompression_bomb(*_args, **_kwargs):
        raise Image.DecompressionBombError("bomb")

    monkeypatch.setattr(Image, "open", raise_decompression_bomb)
    with pytest.raises(DocumentLimitError, match="excede o limite seguro de pixels"):
        engine._extract_sample_from_image(png_bytes)


@pytest.mark.parametrize("image_size", [(400, 300), (2243, 996)])
def test_extracts_openxml_linearly_and_increments_series_on_point_reset(tmp_path: Path, image_size):
    docx_path = tmp_path / "laudo_sintetico.docx"
    rels_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
      <Relationship Id="rId1" Target="media/image1.png"/>
      <Relationship Id="rId2" Target="media/image2.png"/>
    </Relationships>
    """
    document_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <w:document
      xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
      xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
      xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
      <w:body>
        <w:p><a:blip r:embed="rId1"/></w:p>
        <w:p><a:blip r:embed="rId2"/></w:p>
        <w:tbl>
          <w:tr><w:tc><w:p><w:r><w:t>1</w:t></w:r></w:p></w:tc></w:tr>
          <w:tr>
            <w:tc><w:p><w:r><w:t>Element</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>Line Type</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>Wt%</w:t></w:r></w:p></w:tc>
          </w:tr>
          <w:tr>
            <w:tc><w:p><w:r><w:t>Si</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>K series</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>59.57</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>0.23</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>73.86</w:t></w:r></w:p></w:tc>
          </w:tr>
          <w:tr>
            <w:tc><w:p><w:r><w:t>Total</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>100.00</w:t></w:r></w:p></w:tc>
          </w:tr>
        </w:tbl>
        <w:tbl>
          <w:tr><w:tc><w:p><w:r><w:t>2</w:t></w:r></w:p></w:tc></w:tr>
          <w:tr>
            <w:tc><w:p><w:r><w:t>Al</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>K series</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>40.43</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>0.19</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>26.14</w:t></w:r></w:p></w:tc>
          </w:tr>
        </w:tbl>
        <w:tbl>
          <w:tr><w:tc><w:p><w:r><w:t>1</w:t></w:r></w:p></w:tc></w:tr>
          <w:tr>
            <w:tc><w:p><w:r><w:t>Fe</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>K series</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>100.00</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>0.15</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>100.00</w:t></w:r></w:p></w:tc>
          </w:tr>
        </w:tbl>
      </w:body>
    </w:document>
    """
    with zipfile.ZipFile(docx_path, "w") as archive:
        archive.writestr("word/_rels/document.xml.rels", rels_xml)
        archive.writestr("word/document.xml", document_xml)
        archive.writestr("word/media/image1.png", _make_png_bytes(1200, 800))
        archive.writestr("word/media/image2.png", _make_png_bytes(*image_size))

    def ocr_engine(arr):
        texts = ["A01 externo 071815"] if arr.shape[1] == 1200 else ["Si", "cps / eV", "Fe", "keV"]
        return [(None, text, 0.98) for text in texts], None

    engine = EDSExtractorEngine(ocr_factory=lambda: ocr_engine)
    result = engine.extract(docx_path)

    assert len(result.samples) == 1
    assert result.samples.loc[0, "SampleName"] == "A01 externo 071815"
    assert result.samples.loc[0, "ImageFile"] == "media/image1.png"

    assert len(result.data) == 3
    assert result.data["Amostra"].tolist() == ["A01 externo 071815"] * 3
    assert result.data["Micrografia"].tolist() == ["media/image1.png"] * 3
    assert result.data["Serie"].tolist() == [1, 1, 2]
    assert result.data["Ponto"].tolist() == [1, 2, 1]
    assert result.data["Elemento"].tolist() == ["Si", "Al", "Fe"]
    assert result.data["PercentualPeso"].tolist() == pytest.approx([59.57, 40.43, 100.0])
    assert count_eds_points(result.data) == 3


@pytest.mark.parametrize("unrecognized_text", [None, "Texto sem código de amostra", "keV", "cps/eV"])
def test_unrecognized_micrograph_label_stops_export(tmp_path: Path, unrecognized_text):
    docx_path = tmp_path / "laudo_sem_rotulo.docx"
    relationships = """<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
      <Relationship Id="rId1" Target="media/image1.png"/>
      <Relationship Id="rId2" Target="media/image2.png"/>
    </Relationships>"""
    micrograph_with_point = """
      <w:p><a:blip r:embed="rId{image}"/></w:p>
      <w:tbl>
        <w:tr><w:tc><w:p><w:r><w:t>1</w:t></w:r></w:p></w:tc></w:tr>
        <w:tr>
          <w:tc><w:p><w:r><w:t>{element}</w:t></w:r></w:p></w:tc>
          <w:tc><w:p><w:r><w:t>K series</w:t></w:r></w:p></w:tc>
          <w:tc><w:p><w:r><w:t>100.00</w:t></w:r></w:p></w:tc>
        </w:tr>
      </w:tbl>"""
    document = f"""<w:document
      xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
      xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
      xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
      <w:body>
        {micrograph_with_point.format(image=1, element="Si")}
        {micrograph_with_point.format(image=2, element="Fe")}
      </w:body>
    </w:document>"""
    with zipfile.ZipFile(docx_path, "w") as archive:
        archive.writestr("word/_rels/document.xml.rels", relationships)
        archive.writestr("word/document.xml", document)
        archive.writestr("word/media/image1.png", _make_png_bytes())
        archive.writestr("word/media/image2.png", _make_png_bytes(color=(0, 0, 0, 255)))

    labels = iter(("A01 externo 071815", unrecognized_text))

    def fake_ocr(_image):
        label = next(labels)
        if label is None:
            return None, None
        return [([[0, 0], [1, 0], [1, 1], [0, 1]], label, 0.99)], None

    engine = EDSExtractorEngine(ocr_factory=lambda: fake_ocr)
    output_dir = tmp_path / "resultados"
    with pytest.raises(InvalidDocumentError, match=r"rótulo.*media/image2\.png.*ponto 1"):
        engine.process(docx_path, output_dir=output_dir)

    assert engine.last_export_paths is None
    assert list(output_dir.glob("*")) == []


def test_extract_bytes_parses_in_memory_without_disk_file():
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
            <w:tc><w:p><w:r><w:t>O</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>K series</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>53.26</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>0.21</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>66.67</w:t></w:r></w:p></w:tc>
          </w:tr>
          <w:tr>
            <w:tc><w:p><w:r><w:t>Si</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>K series</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>46.74</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>0.18</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>33.33</w:t></w:r></w:p></w:tc>
          </w:tr>
        </w:tbl>
      </w:body>
    </w:document>"""

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/_rels/document.xml.rels", relationships)
        archive.writestr("word/document.xml", document)
        archive.writestr("word/media/image1.png", _make_png_bytes())

    fake_ocr = lambda _arr: ([([[0, 0], [1, 0], [1, 1], [0, 1]], "A02 interno 071816", 0.99)], None)
    engine = EDSExtractorEngine(ocr_factory=lambda: fake_ocr)
    result = engine.extract_bytes(buffer.getvalue(), source_name="laudo_memoria.docx")

    assert len(result.samples) == 1
    assert result.samples.loc[0, "SampleName"] == "A02 interno 071816"
    assert result.data["Elemento"].tolist() == ["O", "Si"]

    with pytest.raises(InvalidDocumentError, match="vazio"):
        engine.extract_bytes(b"", source_name="vazio.docx")

    with pytest.raises(InvalidDocumentError, match="não é um DOCX válido"):
        engine.extract_bytes(b"corrompido", source_name="corrompido.docx")

    with pytest.raises(InvalidDocumentError, match="arquivo .docx válido"):
        engine.extract_bytes(buffer.getvalue(), source_name="../escape.docx")

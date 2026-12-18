"""Testes da CLI (`rex extract`) com inferência de compostos e opção `--coating`."""

import argparse
import io
import zipfile
from pathlib import Path

from openpyxl import load_workbook
from PIL import Image

from rex.cli import run_extract
from rex.core.engine import EDSExtractorEngine


def _write_au_coated_docx(path: Path) -> None:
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
            <w:tc><w:p><w:r><w:t>40.0</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>0.2</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>30.0</w:t></w:r></w:p></w:tc>
          </w:tr>
          <w:tr>
            <w:tc><w:p><w:r><w:t>O</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>K series</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>50.0</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>0.2</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>60.0</w:t></w:r></w:p></w:tc>
          </w:tr>
          <w:tr>
            <w:tc><w:p><w:r><w:t>Au</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>M series</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>10.0</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>0.3</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>10.0</w:t></w:r></w:p></w:tc>
          </w:tr>
        </w:tbl>
      </w:body>
    </w:document>"""

    png_buf = io.BytesIO()
    Image.new("RGBA", (1200, 800), (255, 255, 255, 255)).save(png_buf, format="PNG")
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("word/_rels/document.xml.rels", relationships)
        archive.writestr("word/document.xml", document)
        archive.writestr("word/media/image1.png", png_buf.getvalue())


def test_cli_extract_prints_probable_compounds_and_writes_excel_sheets(tmp_path: Path, monkeypatch, capsys):
    docx_path = tmp_path / "laudo_au.docx"
    out_dir = tmp_path / "resultados"
    _write_au_coated_docx(docx_path)

    fake_ocr = lambda _arr: ([([[0, 0], [1, 0], [1, 1], [0, 1]], "A01 externo 071815", 0.99)], None)
    real_init = EDSExtractorEngine.__init__

    def patched_init(self, *args, **kwargs):
        kwargs["ocr_factory"] = lambda: fake_ocr
        real_init(self, *args, **kwargs)

    monkeypatch.setattr(EDSExtractorEngine, "__init__", patched_init)

    args = argparse.Namespace(
        docx=str(docx_path),
        output=str(out_dir),
        workbook_mode="per-sample",
        coating="Au",
        catalog=None,
    )
    run_extract(args)

    captured = capsys.readouterr().out
    assert "COMPOSTOS MAIS PROVÁVEIS POR AMOSTRA" in captured
    assert "SiO2" in captured
    assert "Recobrimento descontado na inferência: Au" in captured

    xlsx_files = list(out_dir.glob("*.xlsx"))
    assert len(xlsx_files) == 1
    wb = load_workbook(xlsx_files[0], read_only=True)
    try:
        assert "CompostosAmostras" in wb.sheetnames
        assert "CompostosPorPonto" in wb.sheetnames
    finally:
        wb.close()

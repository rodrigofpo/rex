"""Testes dos limites preventivos aplicados a contêineres DOCX."""

import zipfile
from pathlib import Path

import pytest

from rex.errors import DocumentLimitError, InvalidDocumentError
from rex.security import (
    DocumentLimits,
    validate_archive,
    validate_document_bytes,
    validate_upload_filename,
)


def test_rejects_archive_without_minimum_word_structure(tmp_path: Path):
    document = tmp_path / "incompleto.docx"
    with zipfile.ZipFile(document, "w") as archive:
        archive.writestr("outro.txt", "conteúdo")

    with zipfile.ZipFile(document) as archive:
        with pytest.raises(InvalidDocumentError, match="estrutura mínima"):
            validate_archive(archive, DocumentLimits())


def test_rejects_suspicious_compression_ratio(tmp_path: Path):
    document = tmp_path / "compactacao.docx"
    with zipfile.ZipFile(document, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", "A" * 20_000)
        archive.writestr("word/_rels/document.xml.rels", "<Relationships />")

    limits = DocumentLimits(max_compression_ratio=2.0)
    with zipfile.ZipFile(document) as archive:
        with pytest.raises(DocumentLimitError, match="taxa de compactação"):
            validate_archive(archive, limits)


@pytest.mark.parametrize(
    "filename",
    [
        "../outro.docx",
        "pasta/laudo.docx",
        "pasta\\laudo.docx",
        "laudo.txt",
        "~$laudo.docx",
        "",
        "a" * 252 + ".docx",
        "laudo\x00.docx",
    ],
)
def test_validate_upload_filename_rejects_invalid_names(filename):
    with pytest.raises(ValueError):
        validate_upload_filename(filename)


def test_validate_upload_filename_accepts_simple_docx():
    assert validate_upload_filename("Laudo A.docx") == "Laudo A.docx"


def test_validate_document_bytes_rejects_empty_and_oversized():
    limits = DocumentLimits(max_file_bytes=8)

    with pytest.raises(InvalidDocumentError, match="vazio"):
        validate_document_bytes(b"", limits)

    with pytest.raises(DocumentLimitError, match="limite"):
        validate_document_bytes(b"123456789", limits)

    validate_document_bytes(b"12345678", limits)

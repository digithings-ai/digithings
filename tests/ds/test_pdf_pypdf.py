"""Real-extraction tests for the pypdf text path (digithings#149).

``test_pdf_segments.py`` pins segmentation with a stubbed ``_extract_pages``;
these tests exercise the actual pypdf extractor end-to-end on a generated PDF,
so a regression in the extraction call itself (the pdfplumber → pypdf swap) is
caught. pypdf is an optional [ingestion] dep — tests skip when it is absent,
like the rank-bm25 keyword suite.
"""

from __future__ import annotations

import io

import pytest
from digisearch.ingestion.parsers import pdf as pdf_module
from digisearch.ingestion.parsers.pdf import PDFParser


def _pdf_bytes(page_texts: list[str]) -> bytes:
    """Build a small PDF with one Helvetica text line per page ("" = blank page)."""
    import pypdf
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    writer = pypdf.PdfWriter()
    for text in page_texts:
        page = writer.add_blank_page(width=612, height=792)
        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
        )
        if text:
            stream = DecodedStreamObject()
            stream.set_data(f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("latin-1"))
            page[NameObject("/Contents")] = stream
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


@pytest.mark.unit
def test_pypdf_is_the_preferred_impl() -> None:
    pytest.importorskip("pypdf")
    assert pdf_module._PDF_IMPL == "pypdf"
    assert pdf_module._PDF_AVAILABLE is True


@pytest.mark.unit
def test_pdf_parser_extracts_real_pages_via_pypdf() -> None:
    pytest.importorskip("pypdf")
    raw = _pdf_bytes(["alpha page one", "beta page two"])
    doc = PDFParser().parse(raw)
    assert doc.doc_type == "pdf"
    assert [s.label for s in doc.segments] == ["page:1", "page:2"]
    assert "alpha page one" in doc.segments[0].text
    assert "beta page two" in doc.segments[1].text
    assert doc.segments[1].metadata == {"page": 2}


@pytest.mark.unit
def test_extract_pages_pypdf_blank_page_is_empty_string() -> None:
    pytest.importorskip("pypdf")
    pages = pdf_module._extract_pages_pypdf(_pdf_bytes(["", "real text"]))
    assert len(pages) == 2
    assert pages[0].strip() == ""
    assert "real text" in pages[1]


@pytest.mark.unit
def test_pdf_parser_blank_page_yields_no_segment() -> None:
    pytest.importorskip("pypdf")
    raw = _pdf_bytes(["real text", ""])
    doc = PDFParser().parse(raw)
    assert [s.label for s in doc.segments] == ["page:1"]

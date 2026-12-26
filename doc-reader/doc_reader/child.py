"""Reads one file with Docling and writes the result as JSON. Run by reading.py in a fresh process.

    python -I -m doc_reader.child <input file> <output file> <max pages> <checked kind>

Offline only: the models come from DOCLING_ARTIFACTS_PATH and HF_HUB_OFFLINE is set; a missing
model is an error, never a download. Nothing is printed: the caller discards stdout and stderr,
and the result file holds the text, which only goes back to the API.
"""

import json
import sys
from pathlib import Path
from typing import Any


def _blocks(doc: Any) -> list[dict[str, Any]]:
    from docling_core.types.doc import TableItem

    blocks: list[dict[str, Any]] = []
    for item, _level in doc.iterate_items():  # body only: page headers and footers are left out
        if isinstance(item, TableItem):
            text = item.export_to_markdown(doc=doc)
        else:
            text = getattr(item, "text", "") or ""
        text = text.strip()
        if not text:
            continue
        # A paragraph can run over several pages: keep the first and the last.
        pages = [p.page_no for p in getattr(item, "prov", None) or []]
        blocks.append(
            {
                "page": min(pages) if pages else None,
                "to_page": max(pages) if pages and max(pages) != min(pages) else None,
                "text": text,
            }
        )
    return blocks


def read(path: Path, kind: str, max_pages: int) -> dict[str, Any]:
    from docling.datamodel.base_models import ConversionStatus, InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions, RapidOcrOptions
    from docling.document_converter import DocumentConverter, ImageFormatOption, PdfFormatOption

    # Scans are read with the ONNX engine: the PyTorch one needs a model file that PyTorch only
    # loads with weights_only=False, which would let a file run code (decision 0014).
    options = PdfPipelineOptions(
        do_ocr=True,
        ocr_options=RapidOcrOptions(backend="onnxruntime"),
        do_table_structure=True,
        enable_remote_services=False,
        allow_external_plugins=False,
    )
    converter = DocumentConverter(
        allowed_formats=[
            InputFormat.PDF,
            InputFormat.IMAGE,
            InputFormat.DOCX,
            InputFormat.XLSX,
            InputFormat.EMAIL,
        ],
        format_options={
            InputFormat.PDF: PdfFormatOption(pipeline_options=options),
            InputFormat.IMAGE: ImageFormatOption(pipeline_options=options),
        },
    )
    expected = {
        "pdf": InputFormat.PDF,
        "docx": InputFormat.DOCX,
        "xlsx": InputFormat.XLSX,
        "eml": InputFormat.EMAIL,
        "msg": InputFormat.EMAIL,
    }.get(kind, InputFormat.IMAGE)
    result = converter.convert(path, raises_on_error=False, page_range=(1, max_pages))
    if result.status not in (ConversionStatus.SUCCESS, ConversionStatus.PARTIAL_SUCCESS):
        return {"ok": False, "error": "unreadable"}
    if result.input.format != expected:  # Docling goes by content: it must match the checked type
        return {"ok": False, "error": "unreadable"}
    blocks = _blocks(result.document)
    if not blocks:
        return {"ok": False, "error": "no_text"}
    total = result.input.page_count or None
    return {
        "ok": True,
        "pages": total,
        "read_pages": min(total, max_pages) if total else None,
        "truncated": bool(total and total > max_pages),
        "blocks": blocks,
    }


def main() -> None:
    source, target, max_pages = Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3])
    kind = sys.argv[4]
    try:
        answer = read(source, kind, max_pages)
    except Exception:  # noqa: BLE001 - any failure of a document is "unreadable", without detail
        answer = {"ok": False, "error": "unreadable"}
    target.write_text(json.dumps(answer), encoding="utf-8")


if __name__ == "__main__":
    main()

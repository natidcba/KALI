"""Text/metadata extraction. Returns (status, text). Status: ok | none | too_large | error | unsupported:<why>.
No OCR is performed: scanned PDFs and photos of text yield status 'none'. Parsers run in-process on untrusted files."""
from __future__ import annotations

import logging
import os

logging.getLogger("pypdf").setLevel(logging.CRITICAL)  # hostile/odd PDFs are expected; we report status instead

MAX_TEXT_CHARS = 200_000
MAX_FILE_BYTES = 25 * 1024 * 1024
TEXT_EXT = {"txt", "md", "markdown", "csv", "tsv", "log", "json", "xml", "yaml", "yml", "ini", "rst", "tex", "html", "htm"}
CATEGORY = {
    **{e: "text" for e in TEXT_EXT}, "pdf": "pdf", "docx": "document", "doc": "document", "odt": "document", "rtf": "document",
    "xlsx": "spreadsheet", "xls": "spreadsheet", "ods": "spreadsheet", "pptx": "presentation", "ppt": "presentation", "odp": "presentation",
    **{e: "image" for e in ("jpg", "jpeg", "png", "gif", "webp", "bmp", "tif", "tiff", "heic", "svg")},
    **{e: "audio" for e in ("mp3", "wav", "flac", "m4a", "ogg", "aac")},
    **{e: "video" for e in ("mp4", "mkv", "avi", "mov", "webm", "wmv")},
    **{e: "archive" for e in ("zip", "rar", "7z", "tar", "gz")},
}


def categorize(ext: str) -> str:
    return CATEGORY.get(ext.lower(), "other")


def _clip(parts, limit=MAX_TEXT_CHARS) -> str:
    out, n = [], 0
    for p in parts:
        if not p:
            continue
        out.append(p)
        n += len(p) + 1
        if n >= limit:
            break
    return "\n".join(out)[:limit]


def _plain(path: str):
    with open(path, "rb") as f:
        raw = f.read(MAX_TEXT_CHARS * 2)
    if b"\x00" in raw[:2048]:
        return "none", ""
    return "ok", raw.decode("utf-8", errors="replace")[:MAX_TEXT_CHARS]


def _pdf(path: str):
    try:
        from pypdf import PdfReader
    except ImportError:
        return "unsupported:missing_library_pypdf", ""
    r = PdfReader(path)
    if r.is_encrypted:
        return "unsupported:encrypted", ""
    text = _clip(((r.pages[i].extract_text() or "") for i in range(min(len(r.pages), 60))))
    return ("ok", text) if text.strip() else ("none", "")  # no text layer (scan): OCR not implemented


def _docx(path: str):
    try:
        import docx
    except ImportError:
        return "unsupported:missing_library_python-docx", ""
    d = docx.Document(path)
    parts = [p.text for p in d.paragraphs]
    for t in d.tables:
        for row in t.rows:
            parts.append(" | ".join(c.text for c in row.cells))
    text = _clip(parts)
    return ("ok", text) if text.strip() else ("none", "")


def _xlsx(path: str):
    try:
        import openpyxl
    except ImportError:
        return "unsupported:missing_library_openpyxl", ""
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        def cells():
            for ws in wb.worksheets[:10]:
                yield f"[{ws.title}]"
                for n, row in enumerate(ws.iter_rows(values_only=True)):
                    if n > 2000:
                        break
                    yield " ".join(str(c) for c in row if c is not None)
        text = _clip(cells())
    finally:
        wb.close()
    return ("ok", text) if text.strip() else ("none", "")


def _pptx(path: str):
    try:
        from pptx import Presentation
    except ImportError:
        return "unsupported:missing_library_python-pptx", ""
    prs = Presentation(path)
    parts = []
    for slide in prs.slides:
        for shape in slide.shapes:
            if shape.has_text_frame:
                parts.append(shape.text_frame.text)
    text = _clip(parts)
    return ("ok", text) if text.strip() else ("none", "")


def _image(path: str):
    try:
        from PIL import Image
    except ImportError:
        return "unsupported:missing_library_pillow", ""
    with Image.open(path) as im:
        bits = [f"{im.format} {im.width}x{im.height}"]
        try:
            exif = im.getexif()
            for tag, label in ((0x010F, "camera make"), (0x0110, "camera model"), (0x9003, "taken")):
                v = exif.get(tag) or (exif.get_ifd(0x8769).get(tag) if hasattr(exif, "get_ifd") else None)
                if v:
                    bits.append(f"{label}: {v}")  # GPS data is deliberately never read
        except Exception:
            pass
    return "ok", " ; ".join(bits)


_EXTRACTORS = {"pdf": _pdf, "docx": _docx, "xlsx": _xlsx, "pptx": _pptx,
               **{e: _image for e in ("jpg", "jpeg", "png", "gif", "webp", "bmp", "tif", "tiff")},
               **{e: _plain for e in TEXT_EXT}}


def extract(path: str, ext: str, size: int) -> tuple[str, str]:
    fn = _EXTRACTORS.get(ext.lower())
    if fn is None:
        return "none", ""
    if size > MAX_FILE_BYTES:
        return "too_large", ""
    try:
        return fn(path)
    except Exception:  # corrupt/hostile file: never let a parser take the agent down
        return "error", ""

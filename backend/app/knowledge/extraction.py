"""Safe text extraction for PDF, TXT, and Markdown uploads (no OCR, no disk writes)."""

from __future__ import annotations

import hashlib
import io
import re
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import PurePosixPath, PureWindowsPath

from pypdf import PdfReader
from pypdf.errors import PdfReadError

ALLOWED_EXTENSIONS: frozenset[str] = frozenset(
    {".pdf", ".txt", ".md", ".markdown", ".csv", ".json", ".html", ".htm"}
)
_CANONICAL_MIME: dict[str, str] = {
    ".pdf": "application/pdf",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".markdown": "text/markdown",
    ".csv": "text/csv",
    ".json": "application/json",
    ".html": "text/html",
    ".htm": "text/html",
}
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]+")


class DocumentExtractionError(Exception):
    """Sanitized extraction/validation error for uploaded documents."""

    def __init__(self, message: str, *, code: str = "invalid_document") -> None:
        super().__init__(message)
        self.message = message
        self.code = code


@dataclass(frozen=True, slots=True)
class ExtractedSegment:
    """Extracted text segment preserving optional 1-indexed PDF page metadata."""

    text: str
    page_number: int | None = None


@dataclass(frozen=True, slots=True)
class ExtractedDocument:
    """Normalized document extraction result and safe display metadata."""

    display_filename: str
    extension: str
    mime_type: str
    file_size_bytes: int
    checksum_sha256: str
    segments: tuple[ExtractedSegment, ...]
    metadata: dict[str, object]


def sanitize_display_filename(raw_filename: str | None) -> str:
    """Strip directory components and control characters for safe UI display."""
    if not raw_filename:
        return "document"
    # Strip both Windows and POSIX path separators to prevent path traversal.
    name = PureWindowsPath(raw_filename).name
    name = PurePosixPath(name).name
    name = _CONTROL_CHARS.sub("", name).strip()
    name = re.sub(r"\s+", " ", name)
    if not name or name in (".", ".."):
        return "document"
    return name[:255]


def _normalize_text(text: str) -> str:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    normalized = normalized.replace("\x00", "")
    normalized = re.sub(r"[ \t]+", " ", normalized)
    normalized = re.sub(r"\n{3,}", "\n\n", normalized)
    return normalized.strip()


def extract_document(
    *,
    filename: str | None,
    content: bytes,
    max_file_bytes: int,
    max_extracted_chars: int,
) -> ExtractedDocument:
    """Validate and extract text safely from PDF, TXT, or Markdown bytes."""
    display_name = sanitize_display_filename(filename)
    ext = PurePosixPath(display_name.lower()).suffix

    if ext not in ALLOWED_EXTENSIONS:
        raise DocumentExtractionError(
            "Unsupported file type. Allowed formats: PDF, TXT, Markdown, CSV, JSON, HTML.",
            code="unsupported_file_type",
        )

    file_size = len(content)
    if file_size == 0:
        raise DocumentExtractionError("Uploaded file is empty.", code="empty_document")
    if file_size > max_file_bytes:
        raise DocumentExtractionError(
            f"Uploaded file exceeds maximum allowed size ({max_file_bytes} bytes).",
            code="file_too_large",
        )

    checksum = hashlib.sha256(content).hexdigest()
    mime_type = _CANONICAL_MIME[ext]

    if ext == ".pdf":
        segments, metadata = _extract_pdf(content, max_extracted_chars)
    elif ext in (".html", ".htm"):
        segments, metadata = _extract_html_file(content, max_extracted_chars)
    elif ext == ".json":
        segments, metadata = _extract_json_file(content, max_extracted_chars)
    elif ext == ".csv":
        segments, metadata = _extract_csv_file(content, max_extracted_chars)
    else:
        segments, metadata = _extract_text_file(content, max_extracted_chars)

    if not segments:
        raise DocumentExtractionError(
            "Document contains no extractable text (scanned PDFs without text are not supported).",
            code="no_extractable_text",
        )

    return ExtractedDocument(
        display_filename=display_name,
        extension=ext,
        mime_type=mime_type,
        file_size_bytes=file_size,
        checksum_sha256=checksum,
        segments=segments,
        metadata=metadata,
    )


def _extract_pdf(
    content: bytes, max_extracted_chars: int
) -> tuple[tuple[ExtractedSegment, ...], dict[str, object]]:
    if not content.startswith(b"%PDF"):
        raise DocumentExtractionError(
            "File does not appear to be a valid PDF document.",
            code="malformed_document",
        )
    try:
        reader = PdfReader(io.BytesIO(content))
        if reader.is_encrypted:
            raise DocumentExtractionError(
                "Encrypted PDF documents are not supported.",
                code="encrypted_pdf_not_supported",
            )
    except DocumentExtractionError:
        raise
    except (PdfReadError, Exception) as exc:
        raise DocumentExtractionError(
            "Failed to parse PDF document.",
            code="malformed_document",
        ) from exc

    segments: list[ExtractedSegment] = []
    total_chars = 0
    page_count = len(reader.pages)

    for page_idx, page in enumerate(reader.pages, start=1):
        try:
            raw_text = page.extract_text() or ""
        except Exception:
            raw_text = ""
        cleaned = _normalize_text(raw_text)
        if not cleaned:
            continue
        total_chars += len(cleaned)
        if total_chars > max_extracted_chars:
            raise DocumentExtractionError(
                f"Extracted text exceeds maximum allowed length ({max_extracted_chars} chars).",
                code="extracted_text_too_large",
            )
        segments.append(ExtractedSegment(text=cleaned, page_number=page_idx))

    metadata: dict[str, object] = {
        "format": "pdf",
        "page_count": page_count,
        "pages_with_text": len(segments),
        "extracted_chars": total_chars,
    }
    return tuple(segments), metadata


def _extract_text_file(
    content: bytes, max_extracted_chars: int
) -> tuple[tuple[ExtractedSegment, ...], dict[str, object]]:
    try:
        decoded = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise DocumentExtractionError(
            "Text file must be valid UTF-8 encoded content.",
            code="invalid_encoding",
        ) from exc

    cleaned = _normalize_text(decoded)
    if not cleaned:
        return (), {"format": "text", "extracted_chars": 0}

    if len(cleaned) > max_extracted_chars:
        raise DocumentExtractionError(
            f"Extracted text exceeds maximum allowed length ({max_extracted_chars} chars).",
            code="extracted_text_too_large",
        )

    metadata: dict[str, object] = {
        "format": "text",
        "extracted_chars": len(cleaned),
    }
    return (ExtractedSegment(text=cleaned, page_number=None),), metadata


class _SafeHTMLTextExtractor(HTMLParser):
    """Strips markup and skips script/style/noscript blocks safely."""

    _SKIP_TAGS = frozenset({"script", "style", "noscript"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in self._SKIP_TAGS:
            self._skip_depth += 1
        elif tag.lower() in ("p", "br", "div", "li", "h1", "h2", "h3", "h4", "tr"):
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in self._SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            self._parts.append(data)

    def get_text(self) -> str:
        return "".join(self._parts)


def _extract_html_file(
    content: bytes, max_extracted_chars: int
) -> tuple[tuple[ExtractedSegment, ...], dict[str, object]]:
    try:
        decoded = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise DocumentExtractionError(
            "HTML file must be valid UTF-8 encoded content.",
            code="invalid_encoding",
        ) from exc
    parser = _SafeHTMLTextExtractor()
    parser.feed(decoded)
    parser.close()
    cleaned = _normalize_text(parser.get_text())
    if not cleaned:
        return (), {"format": "html", "extracted_chars": 0}
    if len(cleaned) > max_extracted_chars:
        raise DocumentExtractionError(
            f"Extracted text exceeds maximum allowed length ({max_extracted_chars} chars).",
            code="extracted_text_too_large",
        )
    return (ExtractedSegment(text=cleaned, page_number=None),), {
        "format": "html",
        "extracted_chars": len(cleaned),
    }


def _extract_json_file(
    content: bytes, max_extracted_chars: int
) -> tuple[tuple[ExtractedSegment, ...], dict[str, object]]:
    import json

    try:
        decoded = content.decode("utf-8-sig")
        parsed = json.loads(decoded)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DocumentExtractionError(
            "JSON file must be valid UTF-8 encoded JSON.",
            code="malformed_document",
        ) from exc
    cleaned = _normalize_text(json.dumps(parsed, indent=2, ensure_ascii=False))
    if not cleaned:
        return (), {"format": "json", "extracted_chars": 0}
    if len(cleaned) > max_extracted_chars:
        raise DocumentExtractionError(
            f"Extracted text exceeds maximum allowed length ({max_extracted_chars} chars).",
            code="extracted_text_too_large",
        )
    return (ExtractedSegment(text=cleaned, page_number=None),), {
        "format": "json",
        "extracted_chars": len(cleaned),
    }


def _extract_csv_file(
    content: bytes, max_extracted_chars: int
) -> tuple[tuple[ExtractedSegment, ...], dict[str, object]]:
    import csv

    try:
        decoded = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise DocumentExtractionError(
            "CSV file must be valid UTF-8 encoded content.",
            code="invalid_encoding",
        ) from exc
    reader = csv.reader(io.StringIO(decoded))
    rows = [row for row in reader if any(cell.strip() for cell in row)]
    if not rows:
        return (), {"format": "csv", "row_count": 0, "extracted_chars": 0}
    header = [h.strip() for h in rows[0]]
    lines: list[str] = []
    for row in rows[1:] if len(rows) > 1 else rows:
        if len(rows) > 1 and len(header) == len(row):
            lines.append(" | ".join(f"{k}: {v.strip()}" for k, v in zip(header, row, strict=True)))
        else:
            lines.append(" | ".join(cell.strip() for cell in row))
    cleaned = _normalize_text("\n".join(lines))
    if len(cleaned) > max_extracted_chars:
        raise DocumentExtractionError(
            f"Extracted text exceeds maximum allowed length ({max_extracted_chars} chars).",
            code="extracted_text_too_large",
        )
    return (ExtractedSegment(text=cleaned, page_number=None),), {
        "format": "csv",
        "row_count": max(0, len(rows) - 1) if len(rows) > 1 else len(rows),
        "extracted_chars": len(cleaned),
    }

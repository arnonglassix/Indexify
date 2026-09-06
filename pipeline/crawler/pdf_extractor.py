"""PDF Catalog and Brochure Spec Extractor for HolyCrawler."""

import logging
import os
import re
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("holycrawler.pdf_extractor")

try:
    import pypdf
    PYPDF_AVAILABLE = True
except ImportError:
    PYPDF_AVAILABLE = False


def extract_text_from_pdf(pdf_path: str, max_pages: int = 50) -> Dict[str, Any]:
    """Extract text, tables, and product hints from a PDF file."""
    if not os.path.exists(pdf_path):
        return {"ok": False, "error": f"File not found: {pdf_path}"}

    if not PYPDF_AVAILABLE:
        return {"ok": False, "error": "pypdf library not available"}

    pages_text: List[str] = []
    metadata: Dict[str, Any] = {}
    specs: Dict[str, str] = {}
    skus_found: List[str] = []
    standards_found: List[str] = []

    try:
        reader = pypdf.PdfReader(pdf_path)
        metadata = {str(k).strip("/"): str(v) for k, v in (reader.metadata or {}).items()}
        num_pages = len(reader.pages)
        pages_to_read = min(num_pages, max_pages)

        full_text_list = []
        for i in range(pages_to_read):
            page = reader.pages[i]
            text = page.extract_text() or ""
            pages_text.append(text)
            full_text_list.append(text)

        full_text = "\n".join(full_text_list)

        # Extract SKUs / Part Numbers (patterns like SKU: XXX, Part #: XXX, Model: XXX)
        sku_patterns = [
            r"(?:SKU|Part\s*#|Item\s*#|Model|Catalog\s*#)\s*[:\-]\s*([A-Z0-9\-_./]{3,20})",
            r"\b(?:Cat\s*No\.?)\s*([A-Z0-9\-_./]{3,20})",
        ]
        for pat in sku_patterns:
            for match in re.finditer(pat, full_text, re.IGNORECASE):
                sku = match.group(1).strip()
                if sku and sku not in skus_found:
                    skus_found.append(sku)

        # Extract Standards / Certifications (e.g. ANSI Z87.1, EN 388, EN 374, NFPA 70E, CE, OSHA)
        standard_patterns = [
            r"\b(?:EN\s*\d{3,5}(?:-\d+)?(?::\d{4})?)\b",
            r"\b(?:ANSI\s*[A-Z0-9.\-]+)\b",
            r"\b(?:ISO\s*\d{4,5})\b",
            r"\b(?:NFPA\s*\d{2,4})\b",
            r"\b(?:OSHA\s*[0-9.]+)\b",
            r"\b(?:CE\s*(?:CAT\s*[I|II|III]+)?)\b",
        ]
        for pat in standard_patterns:
            for match in re.finditer(pat, full_text, re.IGNORECASE):
                std = match.group(0).strip()
                if std and std not in standards_found:
                    standards_found.append(std)

        # Extract simple key-value table lines (e.g. "Material: Nitrile", "Weight: 120g")
        for line in full_text.splitlines():
            line = line.strip()
            if ":" in line and len(line) < 120:
                parts = line.split(":", 1)
                k = parts[0].strip()
                v = parts[1].strip()
                if 2 < len(k) < 30 and 1 < len(v) < 80:
                    specs[k] = v

        return {
            "ok": True,
            "pdf_path": pdf_path,
            "total_pages": num_pages,
            "pages_read": pages_to_read,
            "metadata": metadata,
            "skus_found": skus_found[:50],
            "standards_found": standards_found[:30],
            "specs": specs,
            "text_sample": full_text[:1000],
            "total_characters": len(full_text),
        }

    except Exception as exc:
        logger.error("Failed to parse PDF %s: %s", pdf_path, exc)
        return {"ok": False, "error": str(exc), "pdf_path": pdf_path}

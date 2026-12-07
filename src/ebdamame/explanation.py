"""
Extracts the free text ("explanation") around an EBD from an EBD .docx file as plain text.

Hyphenation: the text is taken verbatim from python-docx (`paragraph.text` / `cell.text`). Hyphens that are typed in
the document (real ones as well as manual line-break hyphens like "Prozessbeschrei-bungen") are kept; nothing is
joined or repaired, because domain terms are often not in a German dictionary and any heuristic would be wrong.

Lists: nested list levels and list numbering are not preserved; every list paragraph simply gets a "• " prefix.

Normalization: the text is Unicode NFC-normalized, special spaces (no-break, thin, en, …) become plain spaces, runs of
spaces collapse and trailing spaces are removed. Everything else (diacritics, typographic quotes and dashes, symbols,
hyphens) is kept, because it is content (e.g. the diacritics examples in E_0594).
"""

import gc
import re
import unicodedata
from pathlib import Path

from docx.table import Table
from docx.text.paragraph import Paragraph

from ._docx_utils import (
    EBD_KEY_PATTERN,
    get_tables_and_paragraphs,
    table_is_an_ebd_table,
    table_is_first_ebd_table,
)

_HEADING_STYLE_IDS = frozenset({"berschrift1", "berschrift2", "berschrift3", "berschrift4"})
_BULLET_STYLE_IDS = frozenset({"Listenabsatz", "Aufzhlungszeichen"})
_CODE_LIST_PATTERN = re.compile(r"^(S|G|GS)_\d")
_SPACES_PATTERN = re.compile(r"[^\S\n]+")  # any whitespace except line breaks


def _normalize(text: str) -> str:
    """NFC, special spaces -> one plain space, no trailing spaces per line; nothing else is touched."""
    text = unicodedata.normalize("NFC", text)
    return "\n".join(_SPACES_PATTERN.sub(" ", line).rstrip() for line in text.split("\n"))


def _style_id(paragraph: Paragraph) -> str | None:
    style = paragraph.style
    return style.style_id if style is not None else None


def _ends_section(paragraph: Paragraph) -> bool:
    return _style_id(paragraph) in _HEADING_STYLE_IDS or _CODE_LIST_PATTERN.match(paragraph.text.strip()) is not None


def _table_to_lines(table: Table) -> list[str]:
    lines: list[str] = []
    for row in table.rows:
        texts: list[str] = []
        previous_tc = None
        try:
            cells = list(row.cells)
        except IndexError:  # python-docx internals on some malformed rows; skip the row, keep the rest
            continue
        for cell in cells:
            if cell._tc is previous_tc:
                continue  # merged cell, python-docx repeats it
            previous_tc = cell._tc
            texts.append(cell.text.replace("\n", " ").strip())
        line = " | ".join(texts)
        if line.strip(" |") != "":
            lines.append(line)
    return lines


def _collect_lines(docx_file_path: Path, ebd_key: str) -> list[str]:
    from . import get_document  # noqa: PLC0415  # deferred: __init__ imports this module

    lines: list[str] = []
    found = False
    decision_table_seen = False
    for item in get_tables_and_paragraphs(get_document(docx_file_path)):
        if isinstance(item, Paragraph):
            if not found:
                found = item.text.startswith(ebd_key)
                continue
            if _ends_section(item):
                break
            text = item.text.strip()
            if text == "":
                continue
            lines.append(("• " if _style_id(item) in _BULLET_STYLE_IDS else "") + text)
        elif found:
            if decision_table_seen:
                is_decision_table = table_is_an_ebd_table(item)
            else:
                is_decision_table = table_is_first_ebd_table(item)
                decision_table_seen = is_decision_table
            if not is_decision_table:
                lines.extend(_table_to_lines(item))
    return lines


def get_ebd_explanation(docx_file_path: Path, ebd_key: str) -> str | None:
    """
    Returns the plain text around the EBD table of `ebd_key` (paragraphs, bullets and helper tables) or None if there
    is none (or the key does not exist). The decision table(s) themselves are skipped.
    """
    if EBD_KEY_PATTERN.match(ebd_key) is None:
        raise ValueError(f"The ebd_key '{ebd_key}' does not match {EBD_KEY_PATTERN.pattern}")
    try:
        lines = _collect_lines(docx_file_path, ebd_key)
        return _normalize("\n".join(lines)) if lines else None
    finally:
        # python-docx documents are reference cycles whose lxml trees live in C memory; without an explicit collect
        # parsed documents pile up (~6 GB after 80 EBDs vs. ~0.8 GB flat), on every Python version.
        gc.collect()

"""Batches: a list (CSV or vCard) turned into one label request per row."""

from __future__ import annotations

import csv
import re

# Most labels a batch may hold; a stack of envelopes stays far below this.
MAX_ROWS = 500
# {Column}, but not Home Assistant's {{ ... }}.
PLACEHOLDER = re.compile(r"(?<!\{)\{([^{}]+)\}(?!\})")
VCARD_COLUMNS = ("Name", "Street", "City", "Country")


def read_rows(source: str, filename: str = "") -> list[dict]:
    """Rows from a CSV file (first line is the header) or a vCard file (one row per contact)."""
    source = source.lstrip("\ufeff")
    if filename.lower().endswith((".vcf", ".vcard")) or source.lstrip().upper().startswith("BEGIN:VCARD"):
        rows = _vcard_rows(source)
    else:
        rows = _csv_rows(source)
    if not rows:
        raise ValueError("The list has no rows")
    if len(rows) > MAX_ROWS:
        raise ValueError(f"A batch holds at most {MAX_ROWS} labels; this list has {len(rows)}")
    return rows


def _csv_rows(source: str) -> list[dict]:
    try:
        dialect = csv.Sniffer().sniff(source[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    reader = csv.DictReader(source.splitlines(), dialect=dialect)
    if not reader.fieldnames:
        return []
    columns = [name.strip() for name in reader.fieldnames]
    rows = []
    for record in reader:
        row = {column: (record.get(name) or "").strip() for column, name in zip(columns, reader.fieldnames)}
        if any(row.values()):
            rows.append(row)
    return rows


def _unescape(value: str) -> str:
    return re.sub(r"\\(.)", lambda m: "\n" if m.group(1) in "nN" else m.group(1), value)


def _split(value: str, separator: str) -> list[str]:
    """Split on separators that are not escaped, then unescape each part."""
    return [_unescape(part) for part in re.split(r"(?<!\\)" + re.escape(separator), value)]


def _vcard_rows(source: str) -> list[dict]:
    # Folded lines continue with a space or tab (RFC 6350 3.2).
    lines = re.sub(r"\r?\n[ \t]", "", source).splitlines()
    rows, card = [], None
    for line in lines:
        name, _, value = line.partition(":")
        # Apple writes grouped properties such as item1.ADR;type=HOME.
        prop, *params = name.split(";")
        prop = prop.rsplit(".", 1)[-1].upper()
        if prop == "BEGIN":
            card = {"fn": "", "org": "", "adr": []}
        elif card is None:
            continue
        elif prop == "END":
            rows.append(_vcard_row(card))
            card = None
        elif prop == "FN":
            card["fn"] = _unescape(value).strip()
        elif prop == "ORG":
            card["org"] = " ".join(part for part in _split(value, ";") if part).strip()
        elif prop == "ADR":
            home = any("HOME" in param.upper() for param in params)
            card["adr"].insert(0 if home else len(card["adr"]), _split(value, ";"))
    return rows


def _vcard_row(card: dict) -> dict:
    # ADR: post office box; extended; street; locality; region; postal code; country.
    adr = (card["adr"][0] if card["adr"] else []) + [""] * 7
    city = " ".join(part.strip() for part in (adr[5], adr[3]) if part.strip())
    street = "\n".join(part.strip() for part in (adr[2], adr[1]) if part.strip())
    return dict(zip(VCARD_COLUMNS, (card["fn"] or card["org"], street, city, adr[6].strip())))


def _fill(text: str, row: dict) -> tuple[str, bool]:
    """Replace {Column} placeholders; lines left empty by a placeholder are dropped."""
    keys = {key.lower(): value for key, value in row.items()}
    used = False
    lines = []
    for line in text.split("\n"):
        found = [m for m in PLACEHOLDER.finditer(line) if m.group(1).strip().lower() in keys]
        if not found:
            lines.append(line)
            continue
        used = True
        filled = PLACEHOLDER.sub(lambda m: keys.get(m.group(1).strip().lower(), m.group(0)), line)
        if filled.strip():
            lines.append(filled)
    return "\n".join(lines), used


def label_for_row(label: dict, row: dict) -> dict:
    """The label with this row filled in.

    With {Column} placeholders in any field (text, QR code, icon, ...), those are filled; without
    any, the row's values become the text, one per line.
    """
    result = dict(label)
    used = False
    for field, value in label.items():
        if isinstance(value, str):
            result[field], found = _fill(value, row)
            used = used or found
    if not used:
        result["text"] = "\n".join(value for value in row.values() if value)
    return result


def labels(label: dict, source: str, filename: str = "") -> tuple[list[str], list[dict]]:
    """The list's columns and one label request per row."""
    rows = read_rows(source, filename)
    return list(rows[0]), [label_for_row(label, row) for row in rows]

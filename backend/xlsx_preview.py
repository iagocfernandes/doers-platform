"""Safe, bounded XLSX workbook summaries.

This module reads only the OOXML parts needed for a workbook preview.  It does
not extract files to disk, evaluate formulas, load external relationships, or
follow hyperlinks.
"""
from __future__ import annotations

import io
import re
import zipfile
from pathlib import PurePosixPath
from xml.etree import ElementTree as ET


MAX_COMPRESSED_BYTES = 8 * 1024 * 1024
MAX_EXPANDED_BYTES = 24 * 1024 * 1024
MAX_PART_BYTES = 4 * 1024 * 1024
MAX_ARCHIVE_ENTRIES = 512
MAX_XML_ELEMENTS = 200_000
MAX_SHEETS = 100
MAX_SCANNED_CELLS = 200_000
SAMPLE_ROWS = 10
SAMPLE_COLUMNS = 8
MAX_SHARED_STRINGS = 50_000

_CELL_REFERENCE = re.compile(r"^([A-Z]{1,3})([1-9][0-9]*)$")
_REL_WORKSHEET = "/worksheet"


class XlsxPreviewError(ValueError):
    """Raised when a workbook cannot be safely summarized."""


def preview_xlsx(data: bytes, sheet_name: str | None = None) -> dict:
    """Return a bounded summary of every visible sheet (or one named sheet).

    ``complete`` says all cells in the selected sheets were scanned.  ``truncated``
    only means a per-sheet sample omits cells; counts and dimensions remain full.
    Formula text is returned verbatim with an ``=`` prefix and is never evaluated.
    """
    if not isinstance(data, bytes) or not data or len(data) > MAX_COMPRESSED_BYTES:
        raise XlsxPreviewError("invalid_or_oversized_xlsx")
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except (zipfile.BadZipFile, OSError, ValueError) as exc:
        raise XlsxPreviewError("invalid_xlsx") from exc
    with archive:
        entries = _validated_entries(archive)
        workbook = _xml_part(archive, entries, "xl/workbook.xml")
        relationships = _xml_part(archive, entries, "xl/_rels/workbook.xml.rels")
        rels = _worksheet_relationships(relationships)
        sheets = _sheets(workbook, rels, entries)
        if sheet_name is not None:
            if not isinstance(sheet_name, str):
                raise XlsxPreviewError("invalid_sheet_name")
            sheets = [sheet for sheet in sheets if sheet["name"] == sheet_name]
            if not sheets:
                raise XlsxPreviewError("sheet_not_found")
        hidden = sum(sheet["state"] != "visible" for sheet in sheets)
        if sheet_name is None:
            sheets = [sheet for sheet in sheets if sheet["state"] == "visible"]
        if len(sheets) > MAX_SHEETS:
            raise XlsxPreviewError("too_many_sheets")
        shared_strings = _shared_strings(archive, entries)
        summaries = [_summarize_sheet(archive, entries, sheet, shared_strings) for sheet in sheets]
    return {
        "sheets": summaries,
        "complete": True,
        "hidden_sheets": hidden,
        "truncated": any(sheet["sample_truncated"] for sheet in summaries),
    }


def summarize_xlsx(data: bytes, sheet_name: str | None = None) -> dict:
    """Compatibility name for callers that want a workbook summary."""
    return preview_xlsx(data, sheet_name)


def _validated_entries(archive: zipfile.ZipFile) -> set[str]:
    entries = archive.infolist()
    if len(entries) > MAX_ARCHIVE_ENTRIES:
        raise XlsxPreviewError("too_many_archive_entries")
    names: set[str] = set()
    compressed = expanded = 0
    for entry in entries:
        name = entry.filename
        if not _safe_name(name) or name in names or entry.flag_bits & 1:
            raise XlsxPreviewError("unsafe_xlsx_archive")
        if entry.is_dir():
            continue
        if entry.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            raise XlsxPreviewError("unsupported_xlsx_compression")
        if entry.file_size > MAX_PART_BYTES:
            raise XlsxPreviewError("xlsx_part_too_large")
        names.add(name)
        compressed += entry.compress_size
        expanded += entry.file_size
        if compressed > MAX_COMPRESSED_BYTES or expanded > MAX_EXPANDED_BYTES:
            raise XlsxPreviewError("xlsx_size_limit")
    required = {"[Content_Types].xml", "xl/workbook.xml", "xl/_rels/workbook.xml.rels"}
    if not required <= names:
        raise XlsxPreviewError("invalid_xlsx")
    return names


def _safe_name(name: str) -> bool:
    path = PurePosixPath(name)
    return bool(name and "\\" not in name and not path.is_absolute() and ".." not in path.parts and not name.startswith("/"))


def _xml_part(archive: zipfile.ZipFile, entries: set[str], name: str) -> ET.Element:
    if name not in entries:
        raise XlsxPreviewError("missing_xlsx_part")
    try:
        raw = archive.read(name)
    except (KeyError, OSError, RuntimeError, zipfile.BadZipFile) as exc:
        raise XlsxPreviewError("invalid_xlsx") from exc
    if len(raw) > MAX_PART_BYTES:
        raise XlsxPreviewError("unsafe_xlsx_xml")
    try:
        xml = raw.decode("utf-8-sig")
        if "\x00" in xml or "<!DOCTYPE" in xml.upper() or "<!ENTITY" in xml.upper():
            raise XlsxPreviewError("unsafe_xlsx_xml")
        root = ET.fromstring(xml)
    except (ET.ParseError, UnicodeError) as exc:
        raise XlsxPreviewError("invalid_xlsx_xml") from exc
    if sum(1 for _ in root.iter()) > MAX_XML_ELEMENTS:
        raise XlsxPreviewError("xlsx_xml_limit")
    return root


def _worksheet_relationships(root: ET.Element) -> dict[str, str]:
    relationships = {}
    for relation in root:
        if _local(relation.tag) != "Relationship":
            continue
        identifier, target = relation.get("Id"), relation.get("Target")
        if (relation.get("TargetMode") == "External" or not identifier or not target or
                not relation.get("Type", "").endswith(_REL_WORKSHEET)):
            continue
        path = _relationship_target("xl", target)
        relationships[identifier] = path
    return relationships


def _sheets(root: ET.Element, rels: dict[str, str], entries: set[str]) -> list[dict]:
    output = []
    for sheet in root.iter():
        if _local(sheet.tag) != "sheet":
            continue
        name = sheet.get("name")
        relationship = sheet.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
        path = rels.get(relationship)
        if not isinstance(name, str) or not name or len(name) > 100 or path not in entries:
            raise XlsxPreviewError("invalid_xlsx_sheet")
        output.append({"name": name, "state": sheet.get("state", "visible"), "path": path})
    if not output:
        raise XlsxPreviewError("invalid_xlsx")
    return output


def _relationship_target(base: str, target: str) -> str:
    if not target or "\\" in target or ":" in target:
        raise XlsxPreviewError("unsafe_xlsx_relationship")
    path = PurePosixPath(target[1:]) if target.startswith("/") else PurePosixPath(base, target)
    if not path.is_relative_to("xl/worksheets") or ".." in path.parts:
        raise XlsxPreviewError("unsafe_xlsx_relationship")
    return str(path)


def _shared_strings(archive: zipfile.ZipFile, entries: set[str]) -> list[str]:
    if "xl/sharedStrings.xml" not in entries:
        return []
    root = _xml_part(archive, entries, "xl/sharedStrings.xml")
    strings = []
    for item in root:
        if _local(item.tag) == "si":
            strings.append("".join(node.text or "" for node in item.iter() if _local(node.tag) == "t"))
            if len(strings) > MAX_SHARED_STRINGS:
                raise XlsxPreviewError("too_many_shared_strings")
    return strings


def _summarize_sheet(archive: zipfile.ZipFile, entries: set[str], sheet: dict, shared_strings: list[str]) -> dict:
    root = _xml_part(archive, entries, sheet["path"])
    populated_cells = populated_rows = max_row = max_column = 0
    rows_with_cells: set[int] = set()
    sample: dict[int, dict[int, str]] = {}
    for cell in root.iter():
        if _local(cell.tag) != "c":
            continue
        reference = cell.get("r")
        position = _cell_position(reference)
        value = _cell_value(cell, shared_strings)
        if value is None:
            continue
        populated_cells += 1
        if populated_cells > MAX_SCANNED_CELLS:
            raise XlsxPreviewError("xlsx_cell_limit")
        row, column = position
        rows_with_cells.add(row)
        max_row, max_column = max(max_row, row), max(max_column, column)
        if row <= SAMPLE_ROWS and column <= SAMPLE_COLUMNS:
            sample.setdefault(row, {})[column] = value
    populated_rows = len(rows_with_cells)
    sample_rows = []
    for row in range(1, min(max_row, SAMPLE_ROWS) + 1):
        values = sample.get(row, {})
        last_column = max(values, default=0)
        sample_rows.append([values.get(column, "") for column in range(1, last_column + 1)])
    sample_truncated = any(row > SAMPLE_ROWS or column > SAMPLE_COLUMNS for row, column in
                           ((r, c) for r, columns in sample.items() for c in columns))
    # Cells outside the sample were not retained above; use dimensions/counts to
    # establish truncation without weakening the complete workbook scan.
    sample_cell_count = sum(len(columns) for columns in sample.values())
    sample_truncated = sample_truncated or sample_cell_count < populated_cells
    return {
        "name": sheet["name"],
        "populated_rows": populated_rows,
        "populated_cells": populated_cells,
        "max_row": max_row,
        "max_column": max_column,
        "sample_rows": sample_rows,
        "sample_truncated": sample_truncated,
        "complete": True,
    }


def _cell_position(reference: str | None) -> tuple[int, int]:
    if not isinstance(reference, str):
        raise XlsxPreviewError("invalid_xlsx_cell")
    match = _CELL_REFERENCE.fullmatch(reference)
    if match is None:
        raise XlsxPreviewError("invalid_xlsx_cell")
    column = 0
    for letter in match.group(1):
        column = column * 26 + ord(letter) - ord("A") + 1
    return int(match.group(2)), column


def _cell_value(cell: ET.Element, shared_strings: list[str]) -> str | None:
    formula = next((node for node in cell if _local(node.tag) == "f"), None)
    if formula is not None:
        return "=" + (formula.text or "")
    kind = cell.get("t")
    if kind == "inlineStr":
        return "".join(node.text or "" for node in cell.iter() if _local(node.tag) == "t")
    value = next((node.text for node in cell if _local(node.tag) == "v"), None)
    if value is None:
        return None
    if kind == "s":
        try:
            index = int(value)
        except ValueError as exc:
            raise XlsxPreviewError("invalid_shared_string") from exc
        if not 0 <= index < len(shared_strings):
            raise XlsxPreviewError("invalid_shared_string")
        return shared_strings[index]
    if kind == "b":
        return "TRUE" if value == "1" else "FALSE" if value == "0" else value
    return value


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]

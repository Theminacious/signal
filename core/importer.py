"""Bounded, read-only import preserving original headers, values and row numbers."""

import csv
import hashlib
import io
from pathlib import Path
from zipfile import ZipFile

import pandas as pd
from openpyxl import load_workbook

from core.models import DatasetKind, Source

MAX_FILE_BYTES = 12 * 1024 * 1024
MAX_BATCH_BYTES = 30 * 1024 * 1024
MAX_ROWS = 50_000
MAX_BATCH_ROWS = 100_000
MAX_COLUMNS = 100
MAX_SHEETS = 12
MAX_SOURCES = 24
MAX_CELL_LENGTH = 20_000


class ImportProblem(ValueError):
    pass


def _source(name, rows, digest, hint, epoch=None):
    headers, *records = rows
    columns = [str(cell).strip() if cell is not None else "" for cell in headers[1]]
    labels = []
    for position, column in enumerate(columns, 1):
        label = column or f"Column {position}"
        while label in labels or label == "_source_row":
            label += f" [{position}]"
        labels.append(label)
    if len(labels) > MAX_COLUMNS:
        raise ImportProblem(f"A dataset can have up to {MAX_COLUMNS} columns.")
    clean_records, indices = [], []
    for number, row in records:
        if len(row) > len(labels):
            raise ImportProblem(f"Row {number} has more fields than the header. Check delimiters and quoting.")
        if any(c is not None and str(c).strip() for c in row):
            if any(isinstance(c, str) and len(c) > MAX_CELL_LENGTH for c in row):
                raise ImportProblem(f"Row {number} contains a field longer than {MAX_CELL_LENGTH:,} characters.")
            clean_records.append(row + [None] * (len(labels) - len(row)))
            indices.append(number)
    raw = pd.DataFrame(clean_records, columns=labels, index=pd.Index(indices, name="_source_row"), dtype=object)
    key = hashlib.sha256((name + digest).encode()).hexdigest()[:16]
    return Source(key, name, raw, hint, epoch)


def _csv(data):
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252")
    if "\x00" in text:
        raise ImportProblem("This file contains binary or UTF-16 data. Export it as UTF-8 CSV.")
    try:
        dialect = csv.Sniffer().sniff(text[:8192], delimiters=",;\t")
    except csv.Error:
        first_line = text.partition("\n")[0]
        if ";" in first_line and "," not in first_line:
            dialect = csv.excel
            reader = csv.reader(io.StringIO(text, newline=""), dialect, delimiter=";", strict=True)
        elif "\t" in first_line and "," not in first_line:
            reader = csv.reader(io.StringIO(text, newline=""), delimiter="\t", strict=True)
        else:
            reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    else:
        reader = csv.reader(io.StringIO(text, newline=""), dialect, strict=True)
    result = []
    while True:
        number = reader.line_num + 1
        row = next(reader, None)
        if row is None:
            break
        if not result and not any(str(value).strip() for value in row):
            continue
        if len(result) > MAX_ROWS:
            raise ImportProblem(f"Split this CSV into files of up to {MAX_ROWS:,} data rows.")
        result.append((number, row))
    return result or [(1, [])]


def _excel(data):
    stream = io.BytesIO(data)
    with ZipFile(stream) as archive:
        parts = archive.infolist()
        if len(parts) > 500 or sum(part.file_size for part in parts) > 96 * 1024 * 1024:
            raise ImportProblem("The expanded workbook exceeds the processing limit. Save a smaller copy.")
    book = load_workbook(stream, read_only=True, data_only=True, keep_links=False)
    try:
        if len(book.worksheets) > MAX_SHEETS:
            raise ImportProblem(f"Split this workbook into files of up to {MAX_SHEETS} sheets.")
        total_rows = 0
        for sheet in book.worksheets:
            if sheet.max_column and sheet.max_column > MAX_COLUMNS:
                raise ImportProblem(f"Worksheet {sheet.title} exceeds {MAX_COLUMNS} columns. Trim its used range.")
            if sheet.max_row and sheet.max_row > MAX_ROWS + 1:
                raise ImportProblem(f"Worksheet {sheet.title} exceeds {MAX_ROWS:,} data rows. Trim its used range.")
            rows = []
            for number, row in enumerate(sheet.values, 1):
                if len(row) > MAX_COLUMNS or number > MAX_ROWS + 1:
                    raise ImportProblem(f"Worksheet {sheet.title} exceeds the row or column limit.")
                total_rows += 1
                if total_rows > MAX_BATCH_ROWS:
                    raise ImportProblem("This workbook exceeds 100,000 worksheet rows. Split it into smaller imports.")
                if not rows and not any(value is not None and str(value).strip() for value in row):
                    continue
                rows.append((number, list(row)))
            yield sheet.title, rows or [(1, [])], book.epoch
    finally:
        book.close()


def read_file(name: str, data: bytes, hint: DatasetKind | None = None) -> list[Source]:
    if len(data) > MAX_FILE_BYTES:
        raise ImportProblem("Files must be 12 MB or smaller.")
    name = Path(name).name
    suffix = Path(name).suffix.casefold()
    digest = hashlib.sha256(data).hexdigest()
    try:
        if suffix == ".csv":
            return [_source(name, _csv(data), digest, hint)]
        if suffix == ".xlsx":
            return [_source(f"{name} / {sheet}", rows, digest, hint, epoch) for sheet, rows, epoch in _excel(data)]
    except ImportProblem:
        raise
    except (MemoryError, KeyboardInterrupt):
        raise
    except Exception:
        raise ImportProblem("Could not read this file. Check that it opens correctly, then re-export as CSV or XLSX.") from None
    raise ImportProblem("Upload a CSV or XLSX file.")


def read_batch(files: list[tuple[str, bytes]]) -> tuple[list[Source], list[str]]:
    if len(files) > MAX_SHEETS or sum(len(data) for _, data in files) > MAX_BATCH_BYTES:
        return [], ["Import up to 12 files and 30 MB at a time."]
    sources, errors, seen = [], [], set()
    rows = 0
    for name, data in files:
        try:
            loaded = [source for source in read_file(name, data) if source.id not in seen]
            added = sum(len(source.raw) for source in loaded)
            if rows + added > MAX_BATCH_ROWS or len(sources) + len(loaded) > MAX_SOURCES:
                raise ImportProblem("Workspace limit reached. Import up to 100,000 rows and 24 datasets.")
            sources.extend(loaded)
            seen.update(source.id for source in loaded)
            rows += added
        except ImportProblem as error:
            errors.append(f"{Path(name).name} — {error}")
    return sources, errors

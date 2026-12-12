"""Excel (.xlsx) and CSV files: the contractor import template and reading it back."""
import csv
import io

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
CSV = "text/csv; charset=utf-8"

CONTRACTOR_COLUMNS = ["name", "tax_id", "external_id", "contact", "note", "is_active"]
HEADERS = {
    "en": {"name": "Name", "tax_id": None, "external_id": "External ID", "contact": "Contact", "note": "Note",
           "is_active": "Active"},
    "ru": {"name": "Название", "tax_id": None, "external_id": "Внешний ID", "contact": "Контакт",
           "note": "Примечание", "is_active": "Действующий"},
}
EXAMPLE = {"en": ["Northwind Supply LLP", "123456789012", "ERP-0001", "+1 555 0100, sales@example.com", "", "yes"],
           "ru": ["ТОО «Пример Поставка»", "123456789012", "1С-0001", "+7 700 000 00 00", "", "да"]}
YES = {"1", "yes", "y", "true", "да", "д", "+", "x", "active", "действующий"}
NO = {"0", "no", "n", "false", "нет", "н", "-", "inactive", "недействующий"}


def _headers(lang: str, tax_label: str) -> list[str]:
    h = HEADERS["ru" if lang == "ru" else "en"]
    return [h[c] or tax_label for c in CONTRACTOR_COLUMNS]


def contractor_template(fmt: str, lang: str, tax_label: str) -> tuple[bytes, str]:
    head = _headers(lang, tax_label)
    example = EXAMPLE["ru" if lang == "ru" else "en"]
    if fmt == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(head)
        w.writerow(example)
        return ("﻿" + buf.getvalue()).encode("utf-8"), CSV  # BOM: Excel opens UTF-8 CSV correctly
    wb = Workbook()
    ws = wb.active
    ws.title = "Contractors"
    ws.append(head)
    ws.append(example)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for col, width in zip("ABCDEF", (40, 18, 16, 36, 30, 12), strict=True):
        ws.column_dimensions[col].width = width
    ws["B2"].number_format = "@"  # tax ids keep their leading zeros
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue(), XLSX


def _column_of(header: str, tax_label: str) -> str | None:
    h = header.strip().lower()
    for col in CONTRACTOR_COLUMNS:
        names = {col, *(HEADERS[lang][col].lower() for lang in HEADERS if HEADERS[lang][col])}
        if col == "tax_id":
            names |= {tax_label.lower(), "бин", "инн", "иин", "bin", "inn", "vat", "tax id"}
        if h in names:
            return col
    return None


def _cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def read_contractors(raw: bytes, fmt: str, tax_label: str) -> list[tuple[int, dict]]:
    """[(row number in the file, {column: value})]. Columns left out of the file are left out of the dict, so an
    import never blanks a field it does not have. Raises ValueError if the file has no "name" column."""
    try:
        if fmt == "csv":
            text = raw.decode("utf-8-sig")
            dialect = csv.Sniffer().sniff(text[:2048], delimiters=",;\t") if text.strip() else csv.excel
            table = list(csv.reader(io.StringIO(text), dialect))
        else:
            ws = load_workbook(io.BytesIO(raw), read_only=True, data_only=True).active
            table = [list(r) for r in ws.iter_rows(values_only=True)]
    except Exception as e:  # noqa: BLE001 - broken or foreign file
        raise ValueError("unreadable file") from e
    if not table:
        raise ValueError("empty file")
    cols = [_column_of(_cell(h), tax_label) for h in table[0]]
    if "name" not in cols:
        raise ValueError("no name column")
    out = []
    for n, row in enumerate(table[1:], start=2):
        values = [_cell(v) for v in row]
        if not any(values):
            continue
        rec: dict = {}
        for col, v in zip(cols, values, strict=False):
            if not col:
                continue
            if col == "is_active":
                low = v.lower()
                rec[col] = False if low in NO else True if low in YES or not low else True
            elif col in ("tax_id", "external_id"):
                rec[col] = v or None
            else:
                rec[col] = v
        out.append((n, rec))
    return out

"""Strict, side-effect-free interchange for one agreement's entire period."""

import csv
import io
import re
from contextlib import closing
from datetime import date, datetime, time
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

from defusedxml.ElementTree import iterparse
from openpyxl import load_workbook

MAX_SIZE = 5 * 1024**2
MAX_ROWS = 10_000
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_ID = re.compile(r"[a-zA-Z0-9ء-غف-ي][a-zA-Z0-9ء-غف-ي ._:/-]{0,63}")
_MONEY = re.compile(r"([0-9]{1,12}|[1-9][0-9]{0,2}(?:,[0-9]{3}){1,3})(?:\.([0-9]{1,2}))?")
_TOTAL = {"TOTAL", "TOTALS", "SUBTOTAL", "SUB TOTAL", "GRAND TOTAL",
          "الإجمالي", "الاجمالي", "الإجمالي العام", "المجموع", "المجموع الفرعي", "المجموع الكلي"}
_COLUMNS = {
    "supplier": ("رمز المورد", "المورد", "supplier code"),
    "kind": ("نوع الحركة", "النوع", "type"),
    "doc": ("رقم المستند", "رقم الفاتورة", "document"),
    "line": ("رقم السطر", "السطر"),
    "date": ("التاريخ", "تاريخ الإصدار"),
    "sku": ("رمز الصنف", "الصنف"),
    "amount": ("المبلغ قبل الضريبة", "المبلغ", "الإجمالي قبل الضريبة", "amount ex vat"),
    "currency": ("العملة",),
    "original": ("المستند الأصلي", "رقم المستند الأصلي"),
    "original_line": ("السطر الأصلي", "رقم السطر الأصلي"),
}
_REQUIRED = ("supplier", "kind", "doc", "date", "amount", "currency")
_KINDS = {
    "purchase": ("شراء", "فاتورة شراء"),
    "return": ("مرتجع", "مرتجع شراء"),
    "credit": ("إشعار دائن", "دائن"),
    "embedded": ("خصم مدمج", "مدمج"),
    "unknown": ("غير مصنف", "غير معروف"),
}


def _aliases(groups):
    return {alias: key for key, names in groups.items() for alias in (key, *names)}


_HEADERS = _aliases(_COLUMNS)
_TYPES = _aliases(_KINDS)


class ImportProblem(ValueError):
    def __init__(self, en, ar):
        self.en = en
        self.ar = ar
        super().__init__(en)


def _at(row, en, ar):
    return ImportProblem(f"Row {row} — {en}", f"الصف {row} — {ar}")


def code(value: str) -> str:
    value = value.strip(" ").translate(_DIGITS)
    if not _ID.fullmatch(value) or "  " in value:
        raise ImportProblem(
            "Use 1–64 letters or digits, optionally with single spaces or . _ : / - after the first character.",
            "استخدم من ١ إلى ٦٤ حرفًا أو رقمًا، ويمكن إضافة مسافة مفردة أو . _ : / - بعد الحرف الأول.",
        )
    return value.upper()


def money(value: str) -> int:
    """Return integer halalas without converting money through floating point."""
    value = value.strip(" ").translate(_DIGITS)
    match = _MONEY.fullmatch(value.replace("٬", ",").replace("٫", "."))
    if not match or ("," in value and "٬" in value):
        raise ImportProblem(
            "Enter a nonnegative number with up to 12 whole digits and two decimal places.",
            "أدخل عددًا غير سالب بحد أقصى ١٢ رقمًا صحيحًا ومنزلتين عشريتين.",
        )
    whole, fraction = match.groups()
    return int(whole.replace(",", "")) * 100 + int((fraction or "").ljust(2, "0"))


def template(ar: bool) -> bytes:
    headers = [aliases[0] if ar else name for name, aliases in _COLUMNS.items()]
    return (",".join(headers) + "\r\n").encode("utf-8-sig")


def _csv(data):
    try:
        with io.TextIOWrapper(io.BytesIO(data), encoding="utf-8-sig", newline="") as stream:
            for n, line in enumerate(stream, 1):
                if len(line) > 2048 or "\0" in line:
                    raise _at(n, "Remove nulls or shorten the CSV row.", "احذف المحارف الفارغة أو قلل طول الصف.")
                try:
                    yield next(csv.reader([line], strict=True))
                except csv.Error:
                    raise _at(n, "Check CSV quoting. Use one record per line.", "تحقق من علامات الاقتباس واستخدم صفًا لكل حركة.") from None
    except UnicodeDecodeError:
        raise ImportProblem("Save the CSV as UTF-8.", "احفظ الملف بترميز UTF-8.") from None


# Accept only a flat Office workbook. Keep links, tables, macros and other
# nonessential parts outside the parser. Limit decompressed data as well.
_PART = re.compile(
    r"\[Content_Types\]\.xml|_rels/\.rels|docProps/(?:core|app|custom)\.xml|"
    r"xl/(?:workbook\.xml|_rels/workbook\.xml\.rels|styles\.xml|theme/theme1\.xml|"
    r"sharedStrings\.xml|worksheets/sheet[0-9]{1,4}\.xml)"
)
_SHEET = "xl/worksheets/"
_BAD_BOOK = (
    "Use one visible XLSX sheet. Copy values to a new workbook without links, hidden rows, merges or formulas.",
    "استخدم ورقة XLSX ظاهرة واحدة. انسخ القيم إلى ملف جديد دون روابط أو صفوف مخفية أو دمج أو صيغ.",
)


def _inspect_part(source, sheet, numbers):
    row = depth = column = count = 0
    for event, node in iterparse(source, events=("start", "end"), forbid_dtd=True):
        tag = node.tag.rsplit("}", 1)[-1]
        if event == "end":
            depth -= 1
            if sheet and tag == "c" and node.get("t", "n") == "n":
                # Preserve the original numeric text, including any
                # excess precision that float conversion could hide.
                for child in node:
                    if child.tag.endswith("}v") and child.text:
                        if len(child.text) > 64 or (row, column) in numbers:
                            raise ImportProblem(*_BAD_BOOK)
                        numbers[row, column] = child.text
            if tag != "v":
                node.clear()
            continue
        depth += 1
        count += 1
        if depth > 32 or count > (400_000 if sheet else 250_000):
            raise ImportProblem(*_BAD_BOOK)
        if tag in ("f", "formula", "definedName"):
            raise _at(row or 1, "Paste values only. Remove formulas and named ranges.", "الصق القيم فقط واحذف الصيغ والنطاقات المسماة.")
        if (tag == "mergeCell" or node.get("TargetMode") == "External"
                or node.get("hidden", "0") not in ("0", "false")):
            raise ImportProblem(*_BAD_BOOK)
        if tag in ("row", "c") and not sheet:
            raise ImportProblem(*_BAD_BOOK)
        if tag == "row":
            row += 1
            column = 0
            if row > MAX_ROWS + 1 or node.get("r") != str(row):
                raise _at(row, "Use up to 10,000 consecutive data rows.", "استخدم حتى ١٠٬٠٠٠ صف بيانات متتالية.")
        if tag == "c":
            pos = node.get("r", "")
            if (not pos or not "A" <= pos[0] <= "J" or pos[1:] != str(row)
                    or ord(pos[0]) - 64 <= column):
                raise _at(row, "Use the template columns once each, from A through J.", "استخدم أعمدة النموذج مرة واحدة من A إلى J.")
            column = ord(pos[0]) - 64


def _inspect_xlsx(data):
    # Ignore untrusted Excel dimension hints. Verify each cell address before
    # openpyxl could skip duplicates or allocate a large range of empty cells.
    numbers = {}
    with ZipFile(io.BytesIO(data)) as book:
        parts = book.infolist()
        if (len(parts) > 16 or len(set(book.namelist())) != len(parts)
                or sum(p.file_size for p in parts) > 24 * 1024**2
                or sum(p.filename.startswith(_SHEET) for p in parts) != 1):
            raise ImportProblem(*_BAD_BOOK)
        for part in parts:
            name = part.filename
            sheet = name.startswith(_SHEET)
            limit = 16 * 1024**2 if sheet else (MAX_SIZE if name == "xl/sharedStrings.xml" else 256 * 1024)
            if (not _PART.fullmatch(name) or part.file_size > limit or part.flag_bits & 1
                    or part.compress_type not in (ZIP_DEFLATED, ZIP_STORED)):
                raise ImportProblem(*_BAD_BOOK)
            with book.open(part) as source:
                _inspect_part(source, sheet, numbers)
    return numbers


def _cell(cell, row, col, date_col, numbers):
    value = cell.value
    if cell.data_type in ("f", "e", "b"):
        raise _at(row, "Remove formulas, boolean or error cells.", "احذف الصيغ والقيم المنطقية والأخطاء.")
    if value is None:
        return ""
    if isinstance(value, datetime):
        if value.time() != time():
            raise _at(row, "Enter a date without a time.", "أدخل التاريخ دون وقت.")
        value = value.date()
    if isinstance(value, date):
        if col != date_col:
            raise _at(row, "Unexpected date. Save identifiers as text.", "تاريخ في حقل غير متوقع. احفظ المعرّفات كنص.")
        return value.isoformat()
    if cell.data_type == "n":
        return numbers[row, col]
    if not isinstance(value, str) or len(value) > 256:
        raise _at(row, "Check the cell length and format.", "تحقق من تنسيق الخلية وطول النص.")
    return value


def _xlsx(data):
    try:
        numbers = _inspect_xlsx(data)
        with closing(load_workbook(io.BytesIO(data), read_only=True, keep_links=False)) as book:
            if len(book.worksheets) != 1 or book.active is None or book.active.sheet_state != "visible":
                raise ImportProblem(*_BAD_BOOK)
            sheet = book.active
            sheet.reset_dimensions()
            width = 0
            date_col = None
            for n, cells in enumerate(sheet.rows, 1):
                values = [_cell(cell, n, col, date_col, numbers) for col, cell in enumerate(cells, 1)]
                if n == 1:
                    width = len(cells)
                    date_col = _headers(values).index("date") + 1
                yield values + [""] * (width - len(values))
    except ImportProblem:
        raise
    except Exception as exc:
        # Different ZIP, XML and workbook failures must all remain input errors.
        raise ImportProblem(*_BAD_BOOK) from exc


def _headers(cells):
    names = [_HEADERS.get(c.strip(" ").lower()) for c in cells]
    if not cells or None in names or len(names) != len(set(names)):
        raise _at(1, "Use the template headers exactly once. Remove extra columns.", "استخدم عناوين النموذج مرة واحدة واحذف الأعمدة الإضافية.")
    for key in _REQUIRED:
        if key not in names:
            raise _at(1, f"Add the {key} column.", f"أضف عمود {_COLUMNS[key][0]}.")
    return names


def _normalize(n, row):
    def identifier(key, default=None):
        val = row.get(key) or default
        if val == "" and default == "":
            return ""
        try:
            return code(val or "")
        except ImportProblem as exc:
            raise _at(n, f"{key} — {exc.en}", f"{_COLUMNS[key][0]} — {exc.ar}") from None

    if row["doc"].upper() in _TOTAL or row.get("line", "").upper() in _TOTAL:
        raise _at(n, "Remove summary rows.", "احذف صفوف الإجماليات.")
    kind = _TYPES.get(row["kind"].lower())
    if not kind:
        raise _at(n, "Use purchase, return, credit, embedded or unknown.", "استخدم شراء أو مرتجع أو إشعار دائن أو خصم مدمج أو غير مصنف.")
    if row["currency"].upper() != "SAR":
        raise _at(n, "Currency must be SAR.", "يجب أن تكون العملة SAR.")
    day = row["date"].translate(_DIGITS)
    try:
        if date.fromisoformat(day).isoformat() != day:
            raise ValueError
    except ValueError:
        raise _at(n, "Enter a Gregorian date as YYYY-MM-DD.", "أدخل تاريخًا ميلاديًا بصيغة YYYY-MM-DD.") from None
    try:
        amount = money(row["amount"])
    except ImportProblem as exc:
        raise _at(n, exc.en, exc.ar) from None
    if amount == 0:
        raise _at(n, "Amounts must be positive, including returns.", "أدخل مبالغ موجبة حتى للمرتجعات.")
    linked = kind in ("return", "embedded")
    if linked != bool(row.get("original")) or (not linked and row.get("original_line")):
        raise _at(n, "Returns and embedded discounts require a purchase reference. Leave it blank for other kinds.",
                  "أدخل مرجع الشراء الأصلي للمرتجعات والخصومات المدمجة فقط، وهو إلزامي لهما.")
    return dict(
        row=n, supplier=identifier("supplier"), kind=kind, doc=identifier("doc"),
        line=identifier("line", "1"), date=day, sku=identifier("sku", ""),
        amount=amount, currency="SAR", original=identifier("original", ""),
        original_line=identifier("original_line", "1"),
    )


def parse(data: bytes, filename: str) -> list[dict]:
    if not data or len(data) > MAX_SIZE:
        raise ImportProblem("Use a non-empty file up to 5 MiB.", "استخدم ملفًا غير فارغ بحجم لا يتجاوز ٥ ميبيبايت.")
    reader = {".csv": _csv, ".xlsx": _xlsx}
    extension = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if extension not in reader:
        raise ImportProblem("Use a CSV or XLSX file.", "استخدم ملف CSV أو XLSX.")
    rows = []
    with closing(reader[extension](data)) as source:
        names = _headers(next(source, []))
        for n, cells in enumerate(source, 2):
            if n > MAX_ROWS + 1:
                raise _at(n, "Limit the extract to 10,000 data rows.", "الحد الأقصى ١٠٬٠٠٠ صف بيانات.")
            if len(cells) != len(names):
                raise _at(n, "Match the column count in the header.", "طابق عدد الأعمدة مع صف العناوين.")
            rows.append(_normalize(n, dict(zip(names, (c.strip(" ") for c in cells)))))
    if not rows:
        raise _at(2, "Include at least one transaction.", "أضف حركة واحدة على الأقل.")
    return rows

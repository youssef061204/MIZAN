"""Interchange boundary tests. No database or disk fixtures."""

import io
import unittest
from datetime import date, datetime
from zipfile import ZIP_DEFLATED, ZipFile

from openpyxl import Workbook

from ledger.importer import MAX_ROWS, MAX_SIZE, ImportProblem, code, money, parse, template


HEADER = "supplier,kind,doc,date,amount,currency\n"
ENTRY = "S-1,purchase,INV1,2024-02-29,2500.01,SAR\n"


def workbook(data=None, configure=None):
    book = Workbook()
    sheet = book.active
    sheet.append(HEADER.strip().split(","))
    sheet.append(data or ["S-1", "purchase", "INV1", date(2024, 2, 29), 2500.01, "SAR"])
    if configure:
        configure(book)
    raw = io.BytesIO()
    book.save(raw)
    return raw.getvalue()


def replace_part(data, part, change):
    result = io.BytesIO()
    with ZipFile(io.BytesIO(data)) as source, ZipFile(result, "w", ZIP_DEFLATED) as dest:
        for path in source.namelist():
            content = source.read(path)
            dest.writestr(path, change(content) if path == part else content)
    return result.getvalue()


class TestImporter(unittest.TestCase):
    def reject(self, data, row=None, filename="period.csv"):
        with self.assertRaises(ImportProblem) as raised:
            parse(data, filename)
        message = raised.exception
        self.assertTrue(message.ar and message.en and message.ar != message.en)
        if row:
            self.assertIn(f"Row {row} ", message.en)
            self.assertIn(f"الصف {row} ", message.ar)

    def test_money_and_code(self):
        self.assertEqual(code(" r-٧ مورد ۰/001.A "), "R-7 مورد 0/001.A")
        for val in ["", "ß", "a" * 65, "X  y", "–", "@x", "\u200dx", "A\u202eB", "<a>", "\rx", "=1", "+1", "-1"]:
            with self.subTest(val=val), self.assertRaises(ImportProblem):
                code(val)
        for val, expected in [
            ("0", 0), (" 000.10 ", 10), ("1,234.5", 123450), ("١٬٢٣٤٫٥٠", 123450),
            ("۲۵٫۰۱", 2501), ("999,999,999,999.99", 99_999_999_999_999),
        ]:
            self.assertEqual(money(val), expected)
        for val in ["", "12,34", "10,20.55", "1٬500,000", "1.005", "-0.01", "1e7", "NaN", "1000000000000", "1 000"]:
            with self.subTest(val=val), self.assertRaises(ImportProblem):
                money(val)

    def test_csv_defaults_and_reordered_headers(self):
        parsed = parse((HEADER + ENTRY).encode(), "a.CSV")
        self.assertEqual(parsed, [dict(row=2, supplier="S-1", kind="purchase", doc="INV1", line="1",
            sku="", date="2024-02-29", amount=250001, currency="SAR", original="", original_line="1")])
        self.assertEqual(parsed, parse(
            'Date,Currency,Supplier,Kind,Document,Amount ex VAT\n2024-02-29,sar,s-1,purchase,inv1,"2,500.01"\n'.encode(),
            "a.csv"))
        self.assertEqual(parsed, parse(template(False) + b"S-1,purchase,INV1,,2024-02-29,,2500.01,SAR,,\r\n", "period.csv"))

    def test_bilingual_data_and_line_references(self):
        rows = parse(template(True) + (
            "س,شراء,a1,٠٢,٢٠٢٤-٠٢-٢٩,ص,١٢٣٫٤,SAR,,\n"
            "س,مرتجع,r1,,2024-03-01,,10,SAR,A1,02\n"
            "س,خصم مدمج,E1,,2024-03-02,,3.25,SAR,A1,02\n"
            "س,إشعار دائن,C1,,2024-03-03,,2,SAR,,\n"
            "س,غير مصنف,U1,,2024-03-03,,12,SAR,,\n"
        ).encode(), "ملف.csv")
        self.assertEqual(rows[0]["date"], "2024-02-29")
        self.assertEqual(rows[0]["amount"], 12340)
        self.assertEqual(rows[1]["original_line"], rows[0]["line"])
        self.assertEqual(rows[2]["original"], "A1")
        self.assertEqual([r["row"] for r in rows], [2,3,4,5,6])
        self.assertEqual([r["kind"] for r in rows], ["purchase","return","embedded","credit","unknown"])

    def test_malformed_files_and_limits(self):
        self.reject(b"")
        self.reject(b"\xff\xfe")
        self.reject(b"a" * (MAX_SIZE + 1))
        self.reject((HEADER + ENTRY).encode(), filename="test.xlsm")
        self.reject(template(False), 2)
        for header in [HEADER.replace("amount", "gross"), HEADER.replace(",currency",""), HEADER.replace("currency", "currency,العملة")]:
            self.reject((header + ENTRY).encode(), 1)
        for bad in ["\n", "A\0B", '"A,B', "A,B", "A" * 2049]:
            self.reject((HEADER + ENTRY + bad).encode(), 3)
        self.reject((HEADER + ENTRY * (MAX_ROWS + 1)).encode(), MAX_ROWS + 2)

    def test_row_validation(self):
        for before, after in [
            ("INV1","=A1"), ("INV1", "الإجمالي"), ("INV1","Grand Total"), ("INV1", "+cmd"),
            ("INV1", "INV\u202e"), ("INV1", "\tinv1"), ("S-1", ""),
            ("2024-02-29","2023-02-29"), ("2024-02-29", "20240229"),
            ("2500.01","0"), ("2500.01","-50"), ("2500.01","1.009"),
            ("SAR","USD"), ("purchase","receipt"), ("purchase","return"), ("purchase","embedded"),
        ]:
            with self.subTest(after=after):
                self.reject((HEADER + ENTRY + ENTRY.replace(before, after)).encode(), 3)
        for extra in ("INV2,",",2"):
            self.reject(template(False) + f"s,credit,d,,2026-02-17,,5,SAR,{extra}\n".encode(), 2)

    def test_xlsx_native_dates_numeric_and_text(self):
        self.assertEqual(parse(workbook(), "test.xlsx"), parse((HEADER + ENTRY).encode(), "test.csv"))
        data = workbook(["s-1","purchase","001", "2024-02-29","٩٩٩٩٩٩٩٩٩٩٩٩٫٩٩","SAR"])
        row, = parse(data, "test.xlsx")
        self.assertEqual(row["doc"], "001")
        self.assertEqual(row["amount"], 99_999_999_999_999)
        def extend(book):
            s = book.active
            s["G1"] = "sku"
            s["H1"] = "original"
            s.append(["S-1","return","r1","2024-02-29",5,"SAR",None,"INV1"])
        self.assertEqual(parse(workbook(configure=extend), "test.xlsx")[1]["original"], "INV1")

    def test_xlsx_paste_values_only(self):
        self.reject(b"not-a-zip", filename="period.xlsx")
        self.reject(workbook(["S-1","purchase", date(2024,2,29),date(2024,2,29),1,"SAR"]),row=2,filename="period.xlsx")
        for bad in ["=SUM(1,2)", True, "#N/A", datetime(2024,2,29,2)]:
            self.reject(workbook(["S-1","purchase","INV1",bad,1,"SAR"]),filename="period.xlsx")
        for configure in [
            lambda book: book.create_sheet("extra"),
            lambda book: book.active.merge_cells("A2:B2"),
            lambda book: setattr(book.active.row_dimensions[2],"hidden",True),
            lambda book: book.active.cell(MAX_ROWS + 2,1,"x"),
            lambda book: book.active.cell(2,11,"x"),
        ]:
            self.reject(workbook(configure=configure), filename="period.xlsx")

    def test_xlsx_untrusted_dimensions_and_xml(self):
        part = "xl/worksheets/sheet1.xml"
        for path, change in [
            (part, lambda xml: b"<!DOCTYPE worksheet>" + xml),
            (part, lambda xml: xml.replace(b'F2"', b'E2"')),
            (part, lambda xml: xml.replace(b"2500.01<", b"2500.0100000000001<")),
            ("xl/styles.xml", lambda xml: b" " * (256 * 1024 + 1) + xml),
        ]:
            self.reject(replace_part(workbook(), path, change), filename="period.xlsx")
        understated = replace_part(workbook(), part, lambda xml: xml.replace(b'A1:F2', b'A1:A1'))
        self.assertEqual(parse(understated, "period.xlsx")[0]["amount"], 250001)

import datetime
import tempfile
import unittest
from pathlib import Path

import openpyxl

from app.utils.excel_io import read_recipients
from app.utils.template_utils import normalize_mapping, safe_format


class ExcelReadingTests(unittest.TestCase):
    """Values used in personal-PDF filenames must be read exactly as Excel shows them."""

    @classmethod
    def setUpClass(cls):
        cls._dir = tempfile.TemporaryDirectory()
        cls.path = Path(cls._dir.name) / "recipients.xlsx"
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["KODIKOS", "ΑΦΜ", "Α.Φ.Μ.", "afm", "AMOUNT", "WHOLE", "DATE", "NAME", "EMPTY"])
        ws.append(["001", 12345678, 1234567, "012345678", 1234.5, 42.0,
                   datetime.datetime(2026, 1, 5), "NA", None])
        ws.append(["0042", "099999999", None, 98765432, 0.1, 7,
                   datetime.datetime(2026, 2, 1), "Nan", "x"])
        wb.save(cls.path)
        cls.rows = [normalize_mapping(r) for r in read_recipients(str(cls.path)).to_dict("records")]

    @classmethod
    def tearDownClass(cls):
        cls._dir.cleanup()

    def test_text_codes_keep_leading_zeros(self):
        self.assertEqual(self.rows[0]["KODIKOS"], "001")
        self.assertEqual(self.rows[1]["KODIKOS"], "0042")

    def test_afm_padded_to_nine_digits_for_greek_and_latin_headers(self):
        self.assertEqual(self.rows[0]["ΑΦΜ"], "012345678")     # numeric cell lost its zero in Excel
        self.assertEqual(self.rows[0]["Α.Φ.Μ."], "001234567")
        self.assertEqual(self.rows[0]["afm"], "012345678")
        self.assertEqual(self.rows[1]["ΑΦΜ"], "099999999")
        self.assertEqual(self.rows[1]["afm"], "098765432")
        self.assertEqual(self.rows[1]["Α.Φ.Μ."], "")            # empty stays empty, not 000000000

    def test_numbers_have_no_spurious_decimal(self):
        self.assertEqual(self.rows[0]["AMOUNT"], "1234.5")
        self.assertEqual(self.rows[0]["WHOLE"], "42")
        self.assertEqual(self.rows[1]["WHOLE"], "7")

    def test_text_that_looks_like_missing_is_kept(self):
        self.assertEqual(self.rows[0]["NAME"], "NA")
        self.assertEqual(self.rows[1]["NAME"], "Nan")

    def test_empty_cells_are_empty_strings(self):
        self.assertEqual(self.rows[0]["EMPTY"], "")
        self.assertEqual(self.rows[1]["EMPTY"], "x")

    def test_dates_format_unchanged(self):
        self.assertEqual(self.rows[0]["DATE"], "2026-01-05 00:00:00")

    def test_pattern_resolves_to_exact_filename(self):
        self.assertEqual(safe_format("{KODIKOS}.pdf", self.rows[0]), "001.pdf")
        self.assertEqual(safe_format("{ΑΦΜ}.pdf", self.rows[0]), "012345678.pdf")

    def test_column_names_with_accents_or_spaces_are_filled(self):
        row = {"Επώνυμο": "Παπαδοπούλου", "E MAIL": "a@example.com"}
        self.assertEqual(safe_format("{Επώνυμο}, {E MAIL}", row), "Παπαδοπούλου, a@example.com")

    def test_braces_that_are_not_columns_are_left_alone(self):
        css = "<style>p {color: red}</style>{Άγνωστο}"
        self.assertEqual(safe_format(css, {"Επώνυμο": "x"}), css)

    def test_nrows_reads_only_first_row(self):
        df = read_recipients(str(self.path), nrows=1)
        self.assertEqual(len(df), 1)
        self.assertEqual(df.iloc[0]["KODIKOS"], "001")


class NormalizeMappingTests(unittest.TestCase):
    def test_real_nan_becomes_empty_but_text_nan_does_not(self):
        m = normalize_mapping({"a": float("nan"), "b": None, "c": "nan", "d": "  x  "})
        self.assertEqual(m, {"a": "", "b": "", "c": "nan", "d": "x"})

    def test_afm_float_string_is_cleaned(self):
        self.assertEqual(normalize_mapping({"ΑΦΜ": "12345678.0"})["ΑΦΜ"], "012345678")


if __name__ == "__main__":
    unittest.main()

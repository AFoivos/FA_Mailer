from __future__ import annotations

"""
Single place where the recipients Excel is read.

Every cell is read as the text Excel shows, never re-typed by pandas:
  * "001" stays "001" (pandas would turn text that looks numeric into 1),
  * "NA", "null", "Nan" stay as written (pandas would turn them into NaN),
  * empty cells become "".
Values feed filenames of personal attachments, so any silent conversion here
means a recipient's file is not found or, worse, matches someone else's.
"""


def read_recipients(excel_path: str, nrows: int | None = None):
    import pandas as pd

    return pd.read_excel(excel_path, dtype=str, keep_default_na=False, nrows=nrows)

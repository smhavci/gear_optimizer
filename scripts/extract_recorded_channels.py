"""Copies chosen channels of one recorded test from an EPA vehicle test data package to a CSV file.

Run from the repository root with:
    uv run python -m scripts.extract_recorded_channels <package.zip> <member text> <sheet> <output.csv>
        <channel> [<channel> ...]
Values and sampling rate are unchanged; the unit row of the sheet is appended to the column names.
Used for the Mazda6 and Malibu recordings, whose channel names differ from the Camry's
(`scripts/extract_reference_drive.py`). The commands used are listed in data/sources.md, section 3c.
"""
import csv
import io
import sys
import zipfile

from openpyxl import load_workbook

package_path, member_text, sheet, output = sys.argv[1:5]
channels = sys.argv[5:]
with zipfile.ZipFile(package_path) as package:
    members = [n for n in package.namelist() if member_text in n and n.endswith(".xlsx")]
    assert len(members) == 1, members
    content = package.read(members[0])
wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
positions = None
units = None
records = []
for row in wb[sheet].iter_rows(values_only=True):
    if positions is None:
        names = [" ".join(c.split()) if isinstance(c, str) else None for c in row]
        if "Elapsed Time" in names or (names and names[0] == "Time"):
            missing = [c for c in channels if c not in names]
            assert not missing, missing
            positions = [names.index(c) for c in channels]
        continue
    values = [row[p] for p in positions]
    if units is None:
        units = [str(v) for v in values]
        continue
    if all(v is None for v in values):
        continue
    records.append(["" if v is None else v for v in values])
with open(output, "w", newline="", encoding="utf-8") as handle:
    writer = csv.writer(handle)
    writer.writerow([f"{c} [{u}]" for c, u in zip(channels, units)])
    writer.writerows(records)
print("rows", len(records), "->", output)

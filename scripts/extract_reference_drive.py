"""Extracts one recorded chassis-dynamometer test from an EPA vehicle test data package.

The EPA packages hold 10 Hz recordings of complete test runs in very large
Excel files. This script copies the channels the project uses from one run into
a small CSV file, unchanged in value and sampling rate, so the rest of the code
does not have to open the large files.

Run from the repository root with:
    uv run python -m scripts.extract_reference_drive <package.zip> <member text> [<sheet> <output.csv>]
Without sheet and output it lists the sheets of the matching file.
"""

import csv
import io
import sys
import zipfile
from pathlib import Path

from openpyxl import load_workbook

HEADER_MARKER = "Elapsed Time"
CHANNELS = (
    "Elapsed Time",
    "Dyno Roll Speed",
    "Vehicle Speed",
    "Engine Speed",
    "Command Trans Gear",
    "Brake Switch",
    "Engine Decel Fuel Cutoff",
    "GDI Inj Fuel Flow",
    "PFI Inj Fuel Flow",
    "Alt Power",
    "Coolant Temp",
    "Trans Oil Temp",
)


def main(arguments: list[str]) -> int:
    if len(arguments) not in (2, 4):
        print(__doc__, file=sys.stderr)
        return 2
    package_path, member_text = Path(arguments[0]), arguments[1]
    try:
        with zipfile.ZipFile(package_path) as package:
            members = [name for name in package.namelist() if member_text in name and name.endswith(".xlsx")]
            if len(members) != 1:
                print(f"Expected one Excel file containing '{member_text}', found {len(members)}", file=sys.stderr)
                return 1
            content = package.read(members[0])
    except (OSError, zipfile.BadZipFile) as error:
        print(f"Could not open the package: {error}", file=sys.stderr)
        return 1
    workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    try:
        if len(arguments) == 2:
            print(f"{members[0]}\nsheets: {workbook.sheetnames}")
            return 0
        sheet_name, output_path = arguments[2], Path(arguments[3])
        if sheet_name not in workbook.sheetnames:
            print(f"Sheet '{sheet_name}' not found; available: {workbook.sheetnames}", file=sys.stderr)
            return 1
        positions: dict[str, int] | None = None
        units: list[str] = []
        records: list[list[float]] = []
        for row in workbook[sheet_name].iter_rows(values_only=True):
            if positions is None:
                names = [" ".join(cell.split()) if isinstance(cell, str) else None for cell in row]
                if HEADER_MARKER in names:
                    missing = [channel for channel in CHANNELS if channel not in names]
                    if missing:
                        print(f"Channels not found in '{sheet_name}': {missing}", file=sys.stderr)
                        return 1
                    positions = {channel: names.index(channel) for channel in CHANNELS}
                continue
            values = [row[positions[channel]] for channel in CHANNELS]
            if not units:
                units = [str(value) for value in values]
                continue
            if all(value is None for value in values):
                continue
            if not all(isinstance(value, (int, float)) and not isinstance(value, bool) for value in values):
                print(f"Non-numeric value in a data row of '{sheet_name}': {values}", file=sys.stderr)
                return 1
            records.append([float(value) for value in values])
    finally:
        workbook.close()
    if positions is None or not records:
        print(f"No data found in sheet '{sheet_name}'", file=sys.stderr)
        return 1
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow([f"{channel} [{unit}]" for channel, unit in zip(CHANNELS, units)])
        writer.writerows(records)
    print(f"Wrote {len(records)} rows from '{members[0]}' sheet '{sheet_name}' to {output_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

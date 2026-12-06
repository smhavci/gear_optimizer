"""Opens one Excel sheet stored inside an EPA zip package."""

import io
import zipfile
from pathlib import Path

from openpyxl import load_workbook

from gear_optimizer.errors import DataNotFoundError, DataValidationError


class PackageWorkbook:
    """Reads sheet rows from the single package member whose name ends with a given suffix."""

    def __init__(self, package_path: Path) -> None:
        self._package_path = package_path

    def rows(self, member_suffix: str, sheet_name: str) -> list[tuple]:
        where = self._package_path.name
        try:
            with zipfile.ZipFile(self._package_path) as package:
                members = [name for name in package.namelist() if name.endswith(member_suffix)]
                if len(members) != 1:
                    raise DataNotFoundError(f"{where}: expected one '*{member_suffix}', found {len(members)}")
                content = package.read(members[0])
        except zipfile.BadZipFile as error:
            raise DataValidationError(f"{where}: not a valid zip package") from error
        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        try:
            if sheet_name not in workbook.sheetnames:
                raise DataNotFoundError(f"{where}: sheet '{sheet_name}' not found in '*{member_suffix}'")
            return [tuple(row) for row in workbook[sheet_name].iter_rows(values_only=True)]
        finally:
            workbook.close()

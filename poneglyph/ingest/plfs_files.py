"""Where the PLFS API files are: the raw downloads, or the same files in a test fixture folder.

Ingestion code takes a PlfsApiFiles instead of hard-coding data/raw paths, so tests can run it
on tests/fixtures/plfs/ (small slices) and the CLI on data/raw/plfs/ (full files).
"""

from dataclasses import dataclass
from pathlib import Path

RAW_PLFS_DIR = Path("data/raw/plfs")
CODES_FILE_NAME = "plfs_api_filters_lfpr_annual_calendar.json"
INDICATOR_FILE_NAMES = {
    "LFPR": "plfs_2025_annual_lfpr.json",
    "WPR": "plfs_2025_annual_wpr.json",
    "UR": "plfs_2025_annual_ur.json",
}


@dataclass(frozen=True)
class PlfsApiFiles:
    """The API state-code list and one data file per indicator."""

    codes: Path
    indicators: dict[str, Path]

    @classmethod
    def in_folder(cls, folder: Path) -> "PlfsApiFiles":
        """The standard file names inside `folder`."""
        return cls(
            codes=folder / CODES_FILE_NAME,
            indicators={k: folder / name for k, name in INDICATOR_FILE_NAMES.items()},
        )

    @classmethod
    def raw(cls, repo_root: Path) -> "PlfsApiFiles":
        """The downloaded files under data/raw/plfs (gitignored)."""
        return cls.in_folder(repo_root / RAW_PLFS_DIR)

    def all_paths(self) -> list[Path]:
        return [self.codes, *self.indicators.values()]

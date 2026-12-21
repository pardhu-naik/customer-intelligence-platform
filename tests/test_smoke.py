"""Smoke tests verifying the Phase 0 package and repository skeleton."""

import importlib
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]

PACKAGES = [
    "src",
    "src.common",
    "src.ingestion",
    "src.ml",
    "src.api",
    "src.dashboard",
]

EXPECTED_DIRS = [
    "data/raw",
    "db",
    "sql/analysis",
    "models",
    "docs/images",
    "tests",
    ".github/workflows",
]


@pytest.mark.parametrize("package_name", PACKAGES)
def test_package_is_importable(package_name: str) -> None:
    """Confirm each skeleton package can be imported without error."""
    module = importlib.import_module(package_name)
    assert module is not None


@pytest.mark.parametrize("relative_dir", EXPECTED_DIRS)
def test_expected_directory_exists(relative_dir: str) -> None:
    """Confirm required top-level directories exist in the repository."""
    assert (REPO_ROOT / relative_dir).is_dir()

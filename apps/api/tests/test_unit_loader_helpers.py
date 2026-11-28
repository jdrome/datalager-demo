"""Pure checks (no database): the CSV conversion rules shared by the command-line loader and the Import page."""
import datetime as dt
import importlib.util
import pathlib

import pytest

from app import importer
from app.routers import import_data

ROOT = pathlib.Path(__file__).resolve().parents[3]


@pytest.fixture(scope="module")
def ingest():
    spec = importlib.util.spec_from_file_location("ingest_under_test", ROOT / "apps" / "ingest" / "ingest.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_convert_empty_cell_is_none(ingest):
    for kind in ("text", "ref", "ts", "bool", "int"):
        assert ingest.convert("  ", kind) is None


def test_convert_timestamps(ingest):
    assert ingest.convert("2026-03-04 15:20:00", "ts") == dt.datetime(2026, 3, 4, 15, 20)
    assert ingest.convert("2026-03-04", "ts") == dt.datetime(2026, 3, 4)
    with pytest.raises(ValueError):
        ingest.convert("04/03/2026", "ts")


def test_convert_booleans_and_numbers(ingest):
    assert ingest.convert("TRUE", "bool") is True
    assert ingest.convert("no", "bool") is False
    assert ingest.convert("3.0", "int") == 3
    with pytest.raises(ValueError):
        ingest.convert("maybe", "bool")


def test_convert_strips_nul_characters(ingest):
    assert ingest.convert("ab\x00cd", "text") == "abcd"


def test_duplicate_headers_are_numbered(ingest):
    assert ingest.dedupe_headers(["State", "Number", "State", "State"]) == ["State", "Number", "State.1", "State.2"]


@pytest.mark.parametrize("raw,expected", [
    ("Request Completed", "Completed"),
    ("request_approved", "Approved"),
    (None, "Unknown"),
])
def test_stage_group(ingest, raw, expected):
    assert ingest.stage_group(raw) == expected


def test_import_file_types_cover_all_six_files():
    types = {t["id"]: t for t in importer.file_types()}
    assert set(types) == {"incident", "change_request", "request_item", "request_task", "change_approval", "request_item_approval"}
    assert {t["kind"] for t in types.values()} == {"records", "approvals"}


def test_friendly_message_is_short_and_names_the_file_type():
    long = "expected columns not found: " + repr([f"Col{i}" for i in range(40)])
    text = importer._friendly(long, "Incidents")
    assert "Incidents" in text and len(text) < 300 and "Col39" not in text


@pytest.mark.parametrize("raw,expected", [
    ("../../etc/incident.csv", "incident.csv"),
    ("C:\\temp\\file name.csv", "C__temp_file name.csv"),
    ("we<ird>.csv", "we_ird_.csv"),
    (None, "upload.csv"),
])
def test_uploaded_file_name_is_made_safe(raw, expected):
    assert import_data._clean_name(raw) == expected

"""Regression tests: browser sessions must not see each other's data.

Streamlit runs every browser session in one server process, so anything stored at module
level or in ``st.cache_data`` / ``st.cache_resource`` is shared between users. Uploaded
flights, their analyses, CSV previews and generated reports must therefore live only in
``st.session_state``. The only shared objects allowed are the public SYNTHETIC demo flights.

Each ``AppTest`` below is an independent session running in the same process, so shared
caches and module globals really are shared between them, as on the server. Files go
through the real Upload page (format check, import button, parser, ``add_flight``); only
the browser file picker is replaced, because ``AppTest`` cannot drive ``st.file_uploader``.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pandas as pd
import pytest
import streamlit as st

from core.i18n import Translator

ROOT = Path(__file__).resolve().parent.parent
DEMO_IDS = {"demo:A", "demo:B"}
T = Translator("en")


class _PickedFile:
    """Stands in for streamlit's UploadedFile (only what views/upload.py uses)."""

    def __init__(self, name: str, data: bytes) -> None:
        self.name, self._data = name, data

    def getvalue(self) -> bytes:
        return self._data


@pytest.fixture
def picker(monkeypatch):
    """The file the next run's uploader returns; None means an empty uploader."""
    chosen: dict[str, _PickedFile | None] = {"file": None}
    monkeypatch.setattr(st, "file_uploader", lambda *a, **k: chosen["file"])
    return chosen


@pytest.fixture
def datasets(ulog_bytes):
    """Two different user datasets: a PX4 ULog and a CSV (gzip) with other values."""
    csv = (ROOT / "data/sample/SYNTHETIC_flight_B.csv.gz").read_bytes()
    return ("user_one_flight.ulg", ulog_bytes), ("user_two_flight.csv.gz", csv)


def _ok(at) -> None:
    assert not at.exception, [e.message for e in at.exception]


def _session():
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    at.session_state["lang"] = "en"
    at.run()
    _ok(at)
    return at


def _open(at, page: str) -> None:
    at.switch_page(page)
    at.run()
    _ok(at)


def _upload(at, picker, name: str, data: bytes) -> str:
    """Pick a file on the Upload page and press its import button, as a user does."""
    picker["file"] = _PickedFile(name, data)
    _open(at, "views/upload.py")
    label = T("upload.import_ulog") if name.endswith(".ulg") else T("upload.import_csv")
    buttons = [b for b in at.button if b.label == label]
    assert buttons, f"import button for {name} not shown"
    buttons[0].click().run()
    _ok(at)
    picker["file"] = None  # the page gives a fresh (empty) uploader after an import
    at.run()
    _ok(at)
    fid = at.session_state["active"]
    assert at.session_state["flights"][fid]["flight"].name.startswith(name.split(".")[0])
    return fid


def _names(at) -> set[str]:
    return {e["flight"].name for e in at.session_state["flights"].values()}


def _sidebar_options(at) -> list[str]:
    return list(at.sidebar.selectbox(key="active_select").options)


def _frame_hash(flight) -> dict[str, int]:
    return {k: int(pd.util.hash_pandas_object(df, index=True).sum()) for k, df in flight.streams.items()}


def test_uploaded_flights_are_isolated_between_sessions(picker, datasets):
    (n1, d1), (n2, d2) = datasets
    one, two = _session(), _session()
    fid1 = _upload(one, picker, n1, d1)
    fid2 = _upload(two, picker, n2, d2)
    assert fid1 != fid2

    # each session has its own upload, active, and not the other one's
    one.run()
    assert fid1 in one.session_state["flights"] and fid2 not in one.session_state["flights"]
    assert fid2 in two.session_state["flights"] and fid1 not in two.session_state["flights"]
    assert one.session_state["active"] == fid1 and two.session_state["active"] == fid2
    assert any("user_one_flight" in o for o in _sidebar_options(one))
    assert not any("user_two_flight" in o for o in _sidebar_options(one))
    assert any("user_two_flight" in o for o in _sidebar_options(two))
    assert not any("user_one_flight" in o for o in _sidebar_options(two))

    # analysis results are computed per session, for that session's own flight
    _open(one, "views/overview.py")
    _open(two, "views/overview.py")
    assert {k[0] for k in one.session_state["analyses"]} == {fid1}
    assert {k[0] for k in two.session_state["analyses"]} == {fid2}
    a1 = next(iter(one.session_state["analyses"].values()))
    a2 = next(iter(two.session_state["analyses"].values()))
    assert a1.flight.name.startswith("user_one") and a2.flight.name.startswith("user_two")
    assert a1.metrics["energy"].fmt() != a2.metrics["energy"].fmt()

    # a session opened afterwards gets only the public demo flights and no cached results
    fresh = _session()
    assert set(fresh.session_state["flights"]) == DEMO_IDS
    assert fresh.session_state["active"] in DEMO_IDS
    assert not fresh.session_state["analyses"]
    assert not any(k in fresh.session_state for k in ("csv_cache", "report_html", "flash"))
    assert not any("user_" in o for o in _sidebar_options(fresh))


def test_csv_preview_cache_is_per_session(picker, datasets):
    """The raw CSV kept for the column-mapping step must not reach other sessions."""
    _, (n2, d2) = datasets
    one, two = _session(), _session()
    picker["file"] = _PickedFile(n2, d2)
    _open(one, "views/upload.py")  # file picked, mapping shown, not imported yet
    assert len(one.session_state["csv_cache"]) == 1
    picker["file"] = None
    _open(two, "views/upload.py")
    assert "csv_cache" not in two.session_state
    assert not [b for b in two.button if b.label == T("upload.import_csv")]


def test_generated_report_is_per_session(picker, datasets):
    (n1, d1), _ = datasets
    one, other = _session(), _session()
    _upload(one, picker, n1, d1)
    for at in (one, other):
        _open(at, "views/report.py")
        [b for b in at.button if b.label == T("report.generate")][0].click().run()
        _ok(at)
    _, html = one.session_state["report_html"]
    _, other_html = other.session_state["report_html"]
    assert b"user_one_flight" in html
    assert b"user_one_flight" not in other_html and b"SYNTHETIC_flight_A" in other_html


def test_same_file_in_two_sessions_is_two_separate_copies(picker, datasets):
    """Two users upload the same file: each gets their own object; removing it stays local."""
    (n1, d1), _ = datasets
    one, two = _session(), _session()
    fid = _upload(one, picker, n1, d1)
    assert _upload(two, picker, n1, d1) == fid  # same content -> same id ...
    assert one.session_state["flights"][fid]["flight"] is not two.session_state["flights"][fid]["flight"]

    flights = one.session_state["flights"]  # session one drops the upload and demo A
    for k in (fid, "demo:A"):
        flights.pop(k)
    one.session_state["active"] = "demo:B"
    one.run()
    _ok(one)
    two.run()
    _ok(two)
    assert {fid, "demo:A"} <= set(two.session_state["flights"])
    assert two.session_state["active"] == fid
    assert "user_one_flight" in " ".join(_names(two)) and "user_one_flight" not in " ".join(_names(one))


def test_shared_demo_cache_is_not_mutated_by_sessions():
    """The demo FlightLog/analysis objects are shared; no page may change them in place."""
    from components.state import _demo
    from core.demo import load_demo
    before = {k: _frame_hash(_demo(k)) for k in ("A", "B")}
    at = _session()
    for page in ("views/overview.py", "views/telemetry.py", "views/battery.py", "views/anomalies.py",
                 "views/report.py"):
        _open(at, page)
    [b for b in at.button if b.label == T("report.generate")][0].click().run()
    _ok(at)
    other = _session()
    other.session_state["active"] = "demo:B"
    other.run()
    for page in ("views/anomalies.py", "views/comparison.py"):
        _open(other, page)
    for k in ("A", "B"):
        assert _frame_hash(_demo(k)) == before[k] == _frame_hash(load_demo(k))
        assert _demo(k).is_synthetic


def test_only_public_demo_data_is_cached_across_sessions():
    """Static guard: shared caches may wrap only the synthetic demo loaders (and locale files)."""
    allowed = {("components/state.py", "_demo"), ("components/state.py", "_demo_analysis"),
               ("core/i18n.py", "_load")}
    files = [ROOT / "app.py"] + [p for d in ("components", "core", "views") for p in (ROOT / d).rglob("*.py")]
    found = set()
    for path in files:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for dec in node.decorator_list:
                    src = ast.unparse(dec)
                    if any(w in src for w in ("cache_data", "cache_resource", "lru_cache", "functools.cache")) \
                            or src in ("cache", "st.cache"):
                        found.add((path.relative_to(ROOT).as_posix(), node.name))
    assert found == allowed, found


def test_no_module_level_mutable_state_in_pages():
    """Static guard: pages and session helpers keep no data in module-level containers.

    An empty dict/list/set created at import time is shared by every session and is the
    usual way user data leaks between them; constants with fixed contents are fine.
    """
    empty_calls = {"dict", "list", "set", "defaultdict", "OrderedDict", "deque"}
    offenders = []
    for path in [ROOT / "app.py", ROOT / "components/state.py", *(ROOT / "views").glob("*.py")]:
        for node in ast.parse(path.read_text(encoding="utf-8")).body:
            if not isinstance(node, (ast.Assign, ast.AnnAssign)) or node.value is None:
                continue
            v = node.value
            empty_literal = (isinstance(v, ast.Dict) and not v.keys) or \
                            (isinstance(v, (ast.List, ast.Set)) and not v.elts)
            empty_call = isinstance(v, ast.Call) and not v.args and \
                ast.unparse(v.func).split(".")[-1] in empty_calls
            if empty_literal or empty_call:
                offenders.append(f"{path.name}:{node.lineno}")
    assert not offenders, offenders

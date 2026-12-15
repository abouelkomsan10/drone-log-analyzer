"""Regression tests: text from uploaded files must not render as Markdown/HTML.

Found during the final QA review: file names, CSV column names and log-message text were
passed to st.markdown/st.error (Markdown) and to Plotly hover labels (HTML subset).
"""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd
import pytest

from components.ui import md_escape
from core import charts
from tests.conftest import make_flight

ROOT = Path(__file__).resolve().parent.parent
EVIL = "![x](http://example.invalid/t.png) [click](http://example.invalid) $x^2$ <b>bold</b>"


def evil_flight():
    msgs = pd.DataFrame({"t": [5.0], "level": [4], "level_name": ["WARNING"], "text": [EVIL]})
    t = list(range(0, 60))
    return make_flight({"position": {"t": t, "alt_rel_m": [min(i, 10) for i in t]},
                        "battery": {"t": t, "voltage_v": [16.0] * 60, "current_a": [10.0] * 60}},
                       name=f"{EVIL}.csv", messages=msgs)


@pytest.mark.parametrize("raw", [EVIL, "a_b*c`d|e#f", "1.5 m", ""])
def test_md_escape_neutralises_markdown(raw):
    out = md_escape(raw)
    assert not re.search(r"(?<!\\)!\[|(?<!\\)\]\(|(?<!\\)\$|(?<!\\)<", out)
    assert out.replace("\\", "") == raw  # same visible text


def test_plotly_hover_text_is_escaped():
    f = evil_flight()
    fig = charts.stacked_signals(f, [["alt_rel_m"]], "dark", labels={}, messages_label="warnings")
    hover = [t for tr in fig.data if tr.text is not None for t in tr.text]
    assert hover and all("<b>" not in h and "&lt;b&gt;" in h for h in hover)


def _markdown_sources(at) -> list[str]:
    out = [m.value for m in at.markdown] + [c.value for c in at.caption]
    out += [e.value for e in at.error] + [e.label for e in at.expander]
    return out


@pytest.mark.parametrize("page", ["views/overview.py", "views/anomalies.py", "views/battery.py"])
def test_file_derived_text_not_rendered_as_markdown(page):
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    at.session_state["flights"] = {"evil": {"flight": evil_flight(), "demo_key": None}}
    at.session_state["active"] = "evil"
    at.session_state["demo_loaded_once"] = True
    at.run()
    at.switch_page(page)
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    if page.endswith("anomalies.py"):
        for exp in at.expander:
            pass  # expanders are rendered; their bodies are included in at.markdown
    sources = _markdown_sources(at)
    joined = "\n".join(sources)
    assert "example.invalid" in joined or page.endswith("battery.py")  # the text is shown ...
    for s in sources:  # ... but never as an active Markdown image/link/formula or raw HTML
        assert not re.search(r"(?<!\\)!\[x\]\(http", s), s
        assert not re.search(r"(?<!\\)\[click\]\(http", s), s
        assert "<b>bold</b>" not in s, s

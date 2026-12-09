"""The Streamlit app loads and converts pasted text without errors."""
from pathlib import Path

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def test_app_converts_text(tmp_path, monkeypatch):
    monkeypatch.setenv("JD2CSV_MODEL_DIR", str(tmp_path))
    at = AppTest.from_file(str(ROOT / "app" / "streamlit_app.py"), default_timeout=120)
    at.run()
    assert not at.exception
    at.text_area[0].input((ROOT / "tests" / "fixtures" / "08_plain.txt").read_text())
    at.run()
    next(b for b in at.button if b.label == "Convert text").click()
    at.run()
    assert not at.exception
    assert at.subheader[0].value == "Result: 1 JD(s)"
    assert at.table[0].value.loc["job_title", "value"] == "Junior Python Developer"

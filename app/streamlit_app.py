"""jd2csv web app: upload JDs (or paste text) -> preview -> download flat CSVs. The model learns as you go.

Run:  streamlit run app/streamlit_app.py
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))  # works even without `pip install -e .`

from jd2csv import ITEM_COLUMNS, JD_COLUMNS  # noqa: E402
from jd2csv import learning  # noqa: E402
from jd2csv.pipeline import convert_file, convert_text, get_learner  # noqa: E402

MODEL_DIR = Path(os.environ.get("JD2CSV_MODEL_DIR", ROOT / "model"))

st.set_page_config(page_title="jd2csv: job descriptions to CSV", page_icon="📄", layout="wide")


@st.cache_resource
def learner(model_dir: str) -> learning.Learner:
    return get_learner(model_dir)


def to_csv(df: pd.DataFrame) -> bytes:
    return df.to_csv(index=False).encode("utf-8-sig")


lr = learner(str(MODEL_DIR))
learning.ACTIVE = lr

# ------------------------------------------------------------------ sidebar
with st.sidebar:
    st.header("Model")
    learn = st.toggle("Learn from these JDs", value=True,
                      help="Each new JD trains the section model and can teach it new skills, headings and labels.")
    ocr = st.selectbox("OCR", ["auto", "force", "off"], help="auto: only scanned pages and big images are OCR'd")
    info = lr.info()
    st.metric("JDs learned from", info["documents_learned_from"])
    c1, c2 = st.columns(2)
    c1.metric("Skills learned", info["learned_skills"])
    c2.metric("Headings learned", info["learned_headings"])
    c1.metric("Labels learned", info["learned_labels"])
    c2.metric("Places learned", info["learned_locations"])
    with st.expander("What it has learned"):
        st.json({k: lr.memory[k] for k in ("skills", "headings", "labels", "locations", "companies")})
    st.caption(f"Model folder: `{MODEL_DIR}`")

st.title("jd2csv")
st.write("Convert job descriptions (PDF, Word, text, scans, images) into a flat, structured CSV.")

tab_files, tab_text, tab_teach = st.tabs(["Upload files", "Paste text", "Correct & teach"])

# ------------------------------------------------------------------ convert
results: list[dict] = []
items: list[dict] = []

with tab_files:
    files = st.file_uploader(
        "Drop one or more JDs", accept_multiple_files=True,
        type=["pdf", "docx", "txt", "md", "png", "jpg", "jpeg", "tif", "tiff", "bmp", "webp"],
    )
    if files and st.button("Convert files", type="primary"):
        with tempfile.TemporaryDirectory() as tmp, st.spinner("Reading, cleaning layout, extracting…"):
            for f in files:
                p = Path(tmp) / Path(f.name).name
                p.write_bytes(f.getvalue())
                try:
                    row, its = convert_file(p, ocr=ocr, learn=learn)
                except Exception as e:  # show the error in the table, keep going
                    row, its = {"source_file": f.name, "warnings": f"failed: {e}"}, []
                results.append(row)
                items += its
        st.session_state["results"], st.session_state["items"] = results, items

with tab_text:
    text = st.text_area("Paste a job description", height=280)
    name = st.text_input("Name for this JD", value="pasted_jd")
    if text.strip() and st.button("Convert text", type="primary"):
        row, its = convert_text(text, name, learn=learn)
        st.session_state["results"], st.session_state["items"] = [row], its

# ------------------------------------------------------------------ results
if st.session_state.get("results"):
    df = pd.DataFrame(st.session_state["results"]).reindex(columns=JD_COLUMNS).fillna("")
    di = pd.DataFrame(st.session_state["items"]).reindex(columns=ITEM_COLUMNS).fillna("")
    st.subheader(f"Result: {len(df)} JD(s)")
    d1, d2 = st.columns(2)
    d1.download_button("⬇ jobs.csv (one row per JD)", to_csv(df), "jobs.csv", "text/csv", type="primary")
    d2.download_button("⬇ jobs_items.csv (one row per line)", to_csv(di), "jobs_items.csv", "text/csv")

    for _, r in df.iterrows():
        with st.expander(f"{r['source_file']}  •  {r['job_title'] or '?'}  @  {r['company_name'] or '?'}"
                         f"  •  confidence {r['extraction_confidence']}", expanded=len(df) == 1):
            key = ["job_title", "company_name", "location", "work_mode", "employment_type", "seniority_level",
                   "exp_min_years", "exp_max_years", "salary_min", "salary_max", "salary_currency", "salary_period",
                   "education", "deadline", "contact_email", "apply_url"]
            st.table(pd.DataFrame({"field": key, "value": [r[k] for k in key]}).set_index("field"))
            for col in ("required_skills", "preferred_skills"):
                if r[col]:
                    st.markdown(f"**{col.replace('_', ' ').title()}:** " + ", ".join(r[col].split(" | ")))
            for col in ("responsibilities", "requirements", "preferred_qualifications", "benefits"):
                if r[col]:
                    st.markdown(f"**{col.replace('_', ' ').title()}**")
                    st.markdown("\n".join(f"- {x}" for x in r[col].split(" | ")))
            if r["warnings"]:
                st.warning(r["warnings"])
    with st.expander("Full CSV preview"):
        st.dataframe(df, width="stretch")

# ------------------------------------------------------------------ teach
with tab_teach:
    st.markdown(
        "**Fix mistakes and the model learns from them.** Download `jobs_items.csv`, change the `section` of any "
        "misplaced line (summary, responsibilities, requirements, skills, preferred, benefits, about_company, "
        "application, other), then upload it here. You can also upload a corrected `jobs.csv` to teach new skills, "
        "companies and locations."
    )
    fixed_items = st.file_uploader("Corrected jobs_items.csv", type=["csv"], key="fi")
    fixed_jobs = st.file_uploader("Corrected jobs.csv", type=["csv"], key="fj")
    if st.button("Learn from corrections") and (fixed_items or fixed_jobs):
        with tempfile.TemporaryDirectory() as tmp:
            if fixed_items:
                p = Path(tmp) / "items.csv"
                p.write_bytes(fixed_items.getvalue())
                st.success(f"Learned from items: {lr.learn_items_csv(p)}")
            if fixed_jobs:
                p = Path(tmp) / "jobs.csv"
                p.write_bytes(fixed_jobs.getvalue())
                st.success(f"Learned from jobs: {lr.learn_jobs_csv(p)}")
    st.divider()
    st.markdown("**Teach one fact**")
    c1, c2, c3 = st.columns([1, 2, 2])
    kind = c1.selectbox("Type", ["skill", "heading", "label", "location", "company"])
    key = c2.text_input("Text", placeholder="e.g. Your toolkit / Base / Temporal")
    value = ""
    if kind == "heading":
        value = c3.selectbox("Means section", learning.SECTION_CLASSES)
    elif kind == "label":
        value = c3.selectbox("Means field", ["job_title", "company_name", "location", "work_mode",
                                             "employment_type", "department", "experience", "education", "salary",
                                             "skills", "deadline", "posting_date", "apply_url", "contact_email"])
    if st.button("Teach") and key.strip():
        lr.teach(kind, key.strip(), value)
        st.success(f"Learned {kind}: {key}" + (f" → {value}" if value else ""))

st.caption("Runs fully offline • rules + spaCy NER + skills dictionary + an online classifier that keeps learning")

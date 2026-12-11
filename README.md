# jd2csv

[![CI](https://github.com/urvadm282082/jd2csv/actions/workflows/ci.yml/badge.svg)](https://github.com/urvadm282082/jd2csv/actions/workflows/ci.yml)
[![Convert JDs](https://github.com/urvadm282082/jd2csv/actions/workflows/convert.yml/badge.svg)](https://github.com/urvadm282082/jd2csv/actions/workflows/convert.yml)
[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/urvadm282082/jd2csv)

Convert job descriptions in **PDF, DOCX, TXT/Markdown, pasted text or images (scans)** into **flat,
well-structured CSV**. It **learns from every JD it reads**.

```
jd2csv convert my_jds/ -o jobs.csv
→ jobs.csv         one row per JD, 35 fixed columns (title, company, skills, salary, experience…)
→ jobs_items.csv   one row per line or bullet, tagged with its section
```

* **Flat output.** There is no nested JSON or merged cells, and no line breaks inside a cell. Lists sit in
  one cell joined with ` | `. The file is UTF-8 with a BOM, so Excel shows ₹ / € / £ correctly.
* **Messy files are handled.** This covers multi-column layouts and sidebars, and text in hidden layers
  (invisible OCR layers, white text, keyword stuffing, duplicated "fake bold" text, diagonal watermarks).
  It also covers repeated headers and footers, tables, scanned pages, and images of text.
* **Offline and free.** It needs no API keys and no GPU.
* **Continual learning.** Lines are sorted into sections by a model that keeps training. New skills,
  section headings and field labels are learned automatically, and your corrections always win.

## Quick start: three ways to run it

### 1. On GitHub, with nothing to install
1. Open the **`jds/`** folder in this repo, then click **Add file → Upload files** and drop in your JDs.
2. Commit. The **Convert JDs** Action starts automatically (see the **Actions** tab, about 2 minutes).
3. Open the run to see a summary table. The full CSVs are committed to **`output/`** and attached to the
   run as an artifact. The model in **`model/`** is updated and committed too, so every run builds on the
   last one.

You can also re-run it any time from **Actions → Convert JDs → Run workflow**.

### 2. In your browser, with the web app (GitHub Codespaces)
Click **Code → Codespaces → Create codespace on main**, or use the badge above. The first build takes
3–4 minutes. The **jd2csv app** then opens in a preview tab, where you can:
* upload JDs or paste text, check the extracted fields and download `jobs.csv` / `jobs_items.csv`;
* see what the model has learned (sidebar);
* upload corrected CSVs or teach single facts in **Correct & teach**.

If the preview doesn't open, open the **Ports** tab and click the globe icon next to port 8501. If the app isn't
running (for example because setup hit a network timeout), run this in the Codespace terminal. It installs
anything missing, then starts the app:

```bash
bash .devcontainer/start.sh
```

### 3. On your own computer
```bash
# system dependency for scanned PDFs / images
sudo apt-get install tesseract-ocr        # macOS: brew install tesseract   Windows: UB-Mannheim installer

git clone https://github.com/urvadm282082/jd2csv && cd jd2csv
pip install -e ".[app]"
python -m spacy download en_core_web_sm

jd2csv convert jds -o jobs.csv            # command line
streamlit run app/streamlit_app.py        # web app at http://localhost:8501
```

Or use Docker:

```bash
docker build -t jd2csv .
docker run --rm -v "$PWD:/data" -v jd2csv-model:/model jd2csv convert /data/jds -o /data/jobs.csv
docker run --rm -p 8501:8501 -v jd2csv-model:/model --entrypoint streamlit jd2csv \
    run app/streamlit_app.py --server.address 0.0.0.0
```

The repo also has `requirements.txt` and `packages.txt`, so it can be deployed as is on
[Streamlit Community Cloud](https://share.streamlit.io). Set the main file to `app/streamlit_app.py`.
There, the learned model resets whenever the app restarts.

## Repository layout

```
src/jd2csv/          the package: ingest → ocr → layout → sections → extract → writer, plus learning.py
src/jd2csv/data/     skills dictionary, cities, seed training lines
app/                 Streamlit web app
jds/                 drop JDs here (the Convert JDs Action runs on them)
output/              CSVs written by the Action
model/               the learned model (memory.json + section_clf.joblib), committed by the Action
tests/               22 tests + 9 synthetic fixture JDs
scripts/             make_fixtures.py, evaluate.py
.github/workflows/   ci.yml (lint + tests), convert.yml (converts jds/)
.devcontainer/       Codespaces setup (Tesseract, spaCy, the app on port 8501)
```

## Usage

```bash
jd2csv convert jd.pdf -o jobs.csv              # one file
jd2csv convert my_jds/ -o jobs.csv             # a whole folder (pdf, docx, txt, md, png, jpg, tif)
pbpaste | jd2csv convert - -o jobs.csv         # pasted text from stdin
jd2csv convert scan.pdf --ocr force            # always OCR (auto | force | off)
jd2csv convert my_jds/ --no-learn              # use the model but do not learn from these files
jd2csv convert my_jds/ --no-model              # rules only
```

Python:

```python
from jd2csv import convert, convert_text
rows, items = convert("my_jds/", "jobs.csv", "jobs_items.csv")
row, items = convert_text("Senior Data Engineer\nAcme Corp\nLocation: Pune ...")
```

## Output columns (`jobs.csv`)

| column | example |
|---|---|
| source_file, page_count, ocr_used | `jd.pdf`, `2`, `no` |
| job_title, company_name, department | `Senior Backend Engineer`, `Acme Technologies Pvt. Ltd.` |
| location, work_mode | `Pune, Maharashtra`, `Hybrid` (Remote / Hybrid / On-site) |
| employment_type, seniority_level | `Full-time`, `Senior` |
| exp_min_years, exp_max_years | `5`, `8` |
| education | `Bachelor's degree in Computer Science or a related field` |
| salary_min, salary_max, salary_currency, salary_period | `1800000`, `2500000`, `INR`, `year` (from "₹18-25 LPA") |
| required_skills, preferred_skills | `Python \| Go \| PostgreSQL \| Kafka` |
| responsibilities, requirements, preferred_qualifications, benefits | bullets joined with ` \| ` |
| summary, about_company, application, other_text | paragraphs |
| contact_email, contact_phone, apply_url | |
| posting_date, deadline | ISO dates; `05-01-2027` is read day-first |
| openings | `12` |
| extraction_confidence | 0–1: how sure the core fields are |
| warnings | e.g. `low OCR confidence on page 2`, `company_name not found` |

`jobs_items.csv` has these columns: `source_file, item_no, page, section, heading, item_type, source, text`.
`section` is one of: header, summary, responsibilities, requirements, skills, preferred, benefits,
about_company, application, other.

## How it works

```
file ──► 1 ingest ──► 2 OCR ──► 3 layout ──► 4 sections ──► 5 extract ──► 6 flat CSV
                                                   ▲              │
                                                   └── learning ◄─┘   (+ your corrections)
```

1. **Ingest** (`ingest.py`): reads text lines together with their position, font size, boldness,
   opacity and colour. It uses PyMuPDF for PDFs, python-docx for Word files (headings, list styles,
   tables, embedded images) and plain reading for text. The file type is detected from its first bytes.
2. **OCR** (`ocr.py`): pages with fewer than 30 characters of real text, and embedded pictures larger
   than 15 % of the page, are rendered at 300 DPI. They are straightened (projection-profile deskew),
   cleaned up and read with Tesseract. Words with confidence below 50 are dropped. Logos are skipped.
3. **Layout** (`layout.py`): rebuilds a single reading order.
   * Hidden layers are removed: invisible text (alpha 0), white text on a white page, overlapping
     duplicate text, rotated watermarks.
   * Headers and footers repeated across pages, and page numbers, are removed.
   * Columns are found from white-space gutters. The column holding most of the text is the main
     column; the others are treated as sidebars. Lines that span both columns separate the bands.
   * Wrapped lines are joined into paragraphs and bullets, and bullets and hyphenation are normalised.
   * Tables (pdfplumber) become `Key: value` rows.
4. **Sections** (`sections.py`):
   * Each line gets a heading score from size, boldness, capitals, a trailing colon and the heading style.
   * More than 150 heading phrasings ("What you'll do", "Desired candidate profile", …) are matched with
     RapidFuzz. Inline headings such as "Responsibilities: …" are recognised too.
   * The main column and sidebars keep separate section state.
   * JDs with no headings fall back to the learned classifier, then to keyword rules.
5. **Extract** (`extract.py`): a hybrid of several methods.
   * `Label: value` pairs, with fuzzy label matching.
   * Regex parsers for salary (LPA, lakh, crore, k, ranges, currency and period), experience, dates,
     email, phone and URLs.
   * spaCy NER for company and place names, plus a city gazetteer.
   * A skills gazetteer of about 190 skills with aliases. Short or ambiguous names such as "Go", "R" and
     "C" only count when they appear in a list.
   * Seniority is inferred from the title or the years of experience.

### Learning: how it improves with every JD

| what | learned automatically when… | learned from you |
|---|---|---|
| **section classifier** | lines sit under a recognised heading | `jd2csv learn --items fixed_items.csv` |
| **new skills** | an unknown item appears in a Skills list in ≥ 2 JDs | `learn --jobs fixed_jobs.csv` or `teach skill "Temporal"` |
| **new headings** | the model confidently labels the lines under an unknown heading, in ≥ 2 JDs | `teach heading "Your toolkit" requirements` |
| **field labels** | `Base: Pune` has a value that is clearly a location, salary, experience or email, in ≥ 2 JDs | `teach label "Base" location` |
| **locations / companies** | they come from an explicit `Location:` / `Company:` label | corrected `jobs.csv` |

The algorithm is an online linear classifier. Word 1–2-gram and character 3–5-gram features are
hashed, and an SGD logistic-regression model is trained with `partial_fit`.

* **Why this one:** hashing needs no vocabulary, so the model keeps learning without being retrained
  from scratch. It updates in milliseconds on a CPU, and it works from day one because it starts from a
  small seed set of labelled lines.
* **Why not a transformer:** a fine-tuned transformer needs hundreds of labelled JDs and a GPU before it
  beats this approach.
* **Safety rules:** an automatic sighting must recur in 2 different JDs before it is trusted, and the
  same JD is never learned from twice. Corrections are trained with 4× weight.

The CLI stores the model in `~/.jd2csv/`, and the web app and the Action use `model/` in the repo. You can
change this with `--model-dir` or `JD2CSV_MODEL_DIR`.

```bash
jd2csv model-info        # what it has learned so far
jd2csv reset-model       # back to the seed model
```

**Correction workflow**

1. Open `jobs_items.csv` and change the `section` of any misplaced line.
2. Optionally, fix skills, company or location cells in `jobs.csv`.
3. Run `jd2csv learn --items jobs_items.csv --jobs jobs.csv`.

## Measuring accuracy on your own JDs

```bash
jd2csv convert my_jds/ -o predicted.csv --no-learn
cp predicted.csv truth.csv        # fix every wrong cell by hand
python scripts/evaluate.py predicted.csv truth.csv
```

## Extending

* Skills: `src/jd2csv/data/skills.txt`, one per line: `Canonical | alias | alias`.
* Cities: `src/jd2csv/data/locations.txt`.
* Heading phrasings: `SECTION_SYNONYMS` in `sections.py`. Field labels: `LABELS` in `extract.py`.
* Seed training lines: `src/jd2csv/data/seed_sections.csv`.

## Development

```bash
python scripts/make_fixtures.py   # regenerate the 9 synthetic test JDs
pytest -q                         # 22 tests: fixtures end to end, units, learning, web app
ruff check src tests scripts
```

The fixtures are synthetic, so no copyrighted data is included:

1. a single-column PDF
2. a 2-column PDF with a sidebar and repeated header and footer
3. a tilted, noisy scan
4. a PDF with an invisible OCR layer, keyword stuffing, white text and a watermark
5. a table PDF
6. a PDF with a logo and an image of the benefits text
7. a DOCX
8. plain text with no headings
9. Markdown

## Limitations

* OCR quality limits scanned documents. The ₹ sign is often misread; a known "₹→7" confusion in
  salaries is repaired, but low-confidence pages are flagged in `warnings`.
* Dates such as `05-01-2027` are read day-first (DMY).
* One file is treated as one JD. A PDF containing several JDs needs splitting first.
* English only for now.

## License

MIT

## Publishing your own copy

1. Create an **empty** repository on GitHub.
2. Run `bash scripts/publish_to_github.sh yourname/jd2csv`. It points the badges at your repo and pushes.
3. If the **Convert JDs** Action fails at its push step, go to **Settings → Actions → General → Workflow
   permissions** and choose **Read and write permissions**.

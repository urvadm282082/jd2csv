"""Command line interface.

  jd2csv convert INPUT -o jobs.csv          convert a file / folder (learns from each JD)
  jd2csv learn --items jobs_items.csv       learn from your corrections
  jd2csv teach heading "Your toolkit" skills
  jd2csv model-info                         what the model has learned so far
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Optional

import typer

from . import learning
from .pipeline import convert, convert_text, get_learner
from .writer import ITEM_COLUMNS, JD_COLUMNS, write_csv

app = typer.Typer(add_completion=False, no_args_is_help=True,
                  help="Convert job descriptions (PDF, DOCX, TXT, images) into flat CSV - and learn from each one.")

MODEL_OPT = typer.Option(None, "--model-dir", help="Where the learned model lives (default ~/.jd2csv "
                         "or $JD2CSV_MODEL_DIR)")


@app.command("convert")
def convert_cmd(
    input_path: str = typer.Argument(..., help="File, folder, or '-' to read pasted text from stdin"),
    output: Path = typer.Option(Path("jobs.csv"), "-o", "--output", help="Main CSV: one row per JD"),
    items: Optional[Path] = typer.Option(None, "--items", help="Items CSV: one row per line/bullet "
                                         "(default: <output>_items.csv)"),
    no_items: bool = typer.Option(False, "--no-items", help="Do not write the items CSV"),
    ocr: str = typer.Option("auto", "--ocr", help="auto | force | off"),
    no_learn: bool = typer.Option(False, "--no-learn", help="Use the model but do not learn from these files"),
    no_model: bool = typer.Option(False, "--no-model", help="Rules only: do not use the learned model"),
    model_dir: Optional[Path] = MODEL_OPT,
) -> None:
    """Convert JDs to CSV."""
    if ocr not in ("auto", "force", "off"):
        raise typer.BadParameter("--ocr must be auto, force or off")
    items_path = None if no_items else (items or output.with_name(output.stem + "_items.csv"))
    learn = not (no_learn or no_model)

    if input_path == "-":
        if not no_model:
            get_learner(model_dir)
        row, its = convert_text(sys.stdin.read(), learn=learn)
        rows = [row]
        write_csv(rows, output, JD_COLUMNS)
        if items_path:
            write_csv(its, items_path, ITEM_COLUMNS)
    else:
        if not Path(input_path).exists():
            raise typer.BadParameter(f"{input_path} does not exist")
        rows, _ = convert(input_path, output, items_path, ocr, learn=learn, model_dir=model_dir,
                          use_model=not no_model)

    ok = sum(1 for r in rows if not str(r.get("warnings", "")).startswith("failed"))
    typer.echo(f"Converted {ok}/{len(rows)} document(s) -> {output}" + (f" and {items_path}" if items_path else ""))


@app.command("learn")
def learn_cmd(
    items: Optional[Path] = typer.Option(None, "--items", help="Corrected items CSV (fix the 'section' column)"),
    jobs: Optional[Path] = typer.Option(None, "--jobs", help="Corrected main CSV (fix skills, company, location)"),
    model_dir: Optional[Path] = MODEL_OPT,
) -> None:
    """Learn from your corrections. Corrections override anything learned automatically."""
    if not items and not jobs:
        raise typer.BadParameter("give --items and/or --jobs")
    lr = get_learner(model_dir)
    if items:
        typer.echo(json.dumps({"items": lr.learn_items_csv(items)}, indent=2, ensure_ascii=False))
    if jobs:
        typer.echo(json.dumps({"jobs": lr.learn_jobs_csv(jobs)}, indent=2, ensure_ascii=False))


@app.command("teach")
def teach_cmd(
    kind: str = typer.Argument(..., help="heading | label | skill | location | company"),
    key: str = typer.Argument(..., help="e.g. 'Your toolkit', 'Base', 'Temporal'"),
    value: str = typer.Argument("", help="section for a heading (e.g. skills) or field for a label (e.g. location)"),
    model_dir: Optional[Path] = MODEL_OPT,
) -> None:
    """Teach one fact directly, e.g.  jd2csv teach label "Base" location"""
    if kind in ("heading", "label") and not value:
        raise typer.BadParameter(f"'{kind}' needs a value, e.g. jd2csv teach {kind} \"{key}\" "
                                 + ("skills" if kind == "heading" else "location"))
    get_learner(model_dir).teach(kind, key, value)
    typer.echo(f"learned {kind}: {key}" + (f" -> {value}" if value else ""))


@app.command("model-info")
def info_cmd(model_dir: Optional[Path] = MODEL_OPT) -> None:
    """Show what the model has learned so far."""
    typer.echo(json.dumps(get_learner(model_dir).info(), indent=2))


@app.command("reset-model")
def reset_cmd(model_dir: Optional[Path] = MODEL_OPT, yes: bool = typer.Option(False, "--yes")) -> None:
    """Forget everything learned and start again from the seed model."""
    d = Path(model_dir) if model_dir else learning.DEFAULT_DIR
    if not yes:
        typer.confirm(f"Delete the learned model in {d}?", abort=True)
    for f in ("memory.json", "section_clf.joblib"):
        (d / f).unlink(missing_ok=True)
    typer.echo("model reset")


if __name__ == "__main__":
    app()

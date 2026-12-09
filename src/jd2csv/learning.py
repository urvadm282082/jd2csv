"""Continual learning: jd2csv gets better with every JD it sees.

Two learning signals ("both" mode):
  * automatic  - after each conversion, lines that sit under a recognised heading are fed to an online
                 classifier; new skills, headings, field labels and locations are promoted only after they
                 have been seen in at least ``PROMOTE_AFTER`` different documents (limits drift).
  * corrections - you edit the CSVs and run ``jd2csv learn``; corrections are applied immediately, with a
                 higher training weight, and always override what was learned automatically.

Algorithm: hashed word (1-2 gram) + character (3-5 gram) features feeding an SGD logistic-regression
classifier trained with ``partial_fit``. Hashing needs no vocabulary, so the model can keep learning forever
without retraining from scratch; it updates in milliseconds on a CPU.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import re
from importlib import resources
from pathlib import Path

import numpy as np

SECTION_CLASSES = ["summary", "responsibilities", "requirements", "skills", "preferred", "benefits",
                   "about_company", "application", "other"]
PROMOTE_AFTER = 2          # auto-learned items must appear in this many different JDs
AUTO_WEIGHT = 1.0
CORRECTION_WEIGHT = 4.0
MIN_PROBA = 0.55           # below this the keyword rules decide instead of the model
DEFAULT_DIR = Path(os.environ.get("JD2CSV_MODEL_DIR", Path.home() / ".jd2csv"))

ACTIVE: "Learner | None" = None  # set by the pipeline; read by sections.py / extract.py


def _norm(s: str) -> str:
    s = s.lower().replace("’", "'")
    s = re.sub(r"[^\w&'+#./ ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


class Learner:
    def __init__(self, model_dir: str | Path | None = None):
        self.dir = Path(model_dir) if model_dir else DEFAULT_DIR
        self.dir.mkdir(parents=True, exist_ok=True)
        self.mem_path = self.dir / "memory.json"
        self.clf_path = self.dir / "section_clf.joblib"
        self.memory = self._load_memory()
        self._vec = None
        self.clf = self._load_clf()

    # ------------------------------------------------------------------ persistence
    def _load_memory(self) -> dict:
        base = {"skills": [], "skill_candidates": {}, "headings": {}, "heading_candidates": {},
                "labels": {}, "label_candidates": {}, "companies": [], "locations": [],
                "trained_docs": [], "stats": {"auto_docs": 0, "auto_samples": 0, "correction_samples": 0}}
        if self.mem_path.exists():
            base.update(json.loads(self.mem_path.read_text(encoding="utf-8")))
        return base

    def save(self) -> None:
        import joblib

        self.mem_path.write_text(json.dumps(self.memory, indent=2, ensure_ascii=False), encoding="utf-8")
        joblib.dump(self.clf, self.clf_path, compress=3)  # ~0.5 MB instead of ~37 MB

    @property
    def vec(self):
        if self._vec is None:
            from sklearn.feature_extraction.text import HashingVectorizer
            from sklearn.pipeline import FeatureUnion

            self._vec = FeatureUnion([
                ("word", HashingVectorizer(analyzer="word", ngram_range=(1, 2), n_features=2 ** 18,
                                           alternate_sign=False, lowercase=True)),
                ("char", HashingVectorizer(analyzer="char_wb", ngram_range=(3, 5), n_features=2 ** 18,
                                           alternate_sign=False, lowercase=True)),
            ])
        return self._vec

    def _load_clf(self):
        if self.clf_path.exists():
            import joblib

            return joblib.load(self.clf_path)
        from sklearn.linear_model import SGDClassifier

        clf = SGDClassifier(loss="log_loss", alpha=1e-5, random_state=0)
        seed = resources.files("jd2csv.data").joinpath("seed_sections.csv").read_text(encoding="utf-8")
        rows = list(csv.DictReader(seed.splitlines()))
        X = self.vec.transform([r["text"] for r in rows])
        y = np.array([r["section"] for r in rows])
        for _ in range(15):  # a few passes over the seed so the model is usable from day one
            clf.partial_fit(X, y, classes=SECTION_CLASSES)
        self.clf = clf
        self.save()
        return clf

    # ------------------------------------------------------------------ prediction
    def predict(self, texts: list[str]) -> list[tuple[str, float]]:
        if not texts:
            return []
        proba = self.clf.predict_proba(self.vec.transform(texts))
        classes = self.clf.classes_
        return [(str(classes[i]), float(p[i])) for p, i in zip(proba, proba.argmax(axis=1))]

    def heading_section(self, heading: str) -> str | None:
        return self.memory["headings"].get(_norm(heading))

    def label_field(self, label: str) -> str | None:
        return self.memory["labels"].get(_norm(label))

    @property
    def skills(self) -> list[str]:
        return self.memory["skills"]

    @property
    def locations(self) -> list[str]:
        return self.memory["locations"]

    @property
    def companies(self) -> list[str]:
        return self.memory["companies"]

    # ------------------------------------------------------------------ training
    def train(self, texts: list[str], labels: list[str], weight: float) -> int:
        pairs = [(t, l) for t, l in zip(texts, labels) if l in SECTION_CLASSES and len(t.split()) >= 1]
        if not pairs:
            return 0
        X = self.vec.transform([t for t, _ in pairs])
        y = np.array([l for _, l in pairs])
        self.clf.partial_fit(X, y, classes=SECTION_CLASSES, sample_weight=np.full(len(pairs), weight))
        return len(pairs)

    def _candidate(self, bucket: str, key: str, value: str, doc_id: str) -> bool:
        """Record that ``key`` -> ``value`` was seen in ``doc_id``; True once it should be promoted."""
        cands = self.memory[bucket].setdefault(key, {})
        docs = cands.setdefault(value, [])
        if doc_id not in docs:
            docs.append(doc_id)
        return len(docs) >= PROMOTE_AFTER

    def _add_unique(self, key: str, value: str) -> bool:
        value = value.strip()
        if value and value.lower() not in {v.lower() for v in self.memory[key]}:
            self.memory[key].append(value)
            return True
        return False

    # ------------------------------------------------------------------ automatic learning
    def learn_from_document(self, doc, row: dict, kv: dict[str, str], unknown_labels: dict[str, str]) -> dict:
        """Called by the pipeline after each JD. Returns a summary of what was learned."""
        from .extract import find_skills, parse_experience, parse_salary, load_locations, EMAIL_RE

        text = "\n".join(b.text for b in doc.all_blocks())
        doc_id = hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]
        learned = {"samples": 0, "skills": [], "headings": [], "labels": [], "locations": [], "companies": []}
        if doc_id in self.memory["trained_docs"]:
            return learned  # never train twice on the same JD

        headed = not any("no section headings" in w for w in doc.warnings)
        blocks = [b for b in doc.all_blocks() if b.block_type != "heading"]

        # 1. section classifier: only lines whose section came from a recognised heading
        if headed:
            sample = [(b.text, b.section) for b in blocks
                      if b.section in SECTION_CLASSES and b.section != "other" and b.assigned_by in ("heading", "inline")]
            learned["samples"] = self.train([t for t, _ in sample], [s for _, s in sample], AUTO_WEIGHT)

        # 2. headings the rules did not know: learn them if their lines are confidently one section
        for h in {b.heading for b in blocks if b.assigned_by == "model" and b.heading}:
            lines = [b.text for b in blocks if b.heading == h]
            preds = self.predict(lines)
            if len(preds) >= 2:
                top = max({p for p, _ in preds}, key=lambda s: sum(1 for p, _ in preds if p == s))
                conf = np.mean([c for p, c in preds if p == top])
                share = sum(1 for p, _ in preds if p == top) / len(preds)
                if top != "other" and conf >= 0.6 and share >= 0.75:
                    if self._candidate("heading_candidates", _norm(h), top, doc_id):
                        self.memory["headings"][_norm(h)] = top
                        learned["headings"].append(f"{h} -> {top}")

        # 3. new skills listed in a skills section / "Skills:" label but missing from the dictionary
        listed: list[str] = []
        from .extract import split_list

        for b in blocks:
            if b.section == "skills":
                listed += split_list(b.text)
        if "skills" in kv:
            listed += split_list(kv["skills"])
        for s in listed:
            if 1 <= len(s.split()) <= 3 and not find_skills(s) and re.search(r"[A-Za-z]", s):
                if self._candidate("skill_candidates", _norm(s), s, doc_id) and self._add_unique("skills", s):
                    learned["skills"].append(s)

        # 4. unknown "Label: value" pairs whose value clearly looks like a known field
        known_locs = {l.lower() for l in load_locations() + self.locations}
        known_locs.discard("")
        for label, value in unknown_labels.items():
            field = None
            if any(re.search(rf"\b{re.escape(l)}\b", value.lower()) for l in known_locs):
                field = "location"
            elif parse_salary(value) and re.search(r"\d", value) and re.search(r"[₹$€£]|inr|usd|lpa|k\b", value, re.I):
                field = "salary"
            elif parse_experience(value)[0] is not None and re.search(r"year|yr", value, re.I):
                field = "experience"
            elif EMAIL_RE.fullmatch(value.strip()):
                field = "contact_email"
            if field and self._candidate("label_candidates", _norm(label), field, doc_id):
                if _norm(label) not in self.memory["labels"]:
                    self.memory["labels"][_norm(label)] = field
                    learned["labels"].append(f"{label} -> {field}")

        # 5. explicit metadata is trustworthy: remember locations and companies from labelled fields
        if "location" in kv:
            city = re.split(r"[,(/|]", kv["location"])[0].strip()
            if (city and len(city.split()) <= 3 and city.lower() not in known_locs and city[:1].isupper()
                    and not re.search(r"remote|hybrid|on[- ]?site|wfh|home|office|anywhere|multiple|various|tbd|"
                                      r"pan india|any", city, re.I)):
                if self._add_unique("locations", city):
                    learned["locations"].append(city)
        comp = row.get("company_name", "")
        if comp and "company_name" in kv and self._add_unique("companies", comp):
            learned["companies"].append(comp)

        self.memory["trained_docs"].append(doc_id)
        self.memory["stats"]["auto_docs"] += 1
        self.memory["stats"]["auto_samples"] += learned["samples"]
        self.save()
        return learned

    # ------------------------------------------------------------------ corrections
    def learn_items_csv(self, path: str | Path) -> dict:
        """Corrected items CSV (one row per line). Every row's ``section`` is trusted as ground truth."""
        rows = list(csv.DictReader(open(path, encoding="utf-8-sig")))
        texts, labels, headings = [], [], []
        for r in rows:
            sec = (r.get("section") or "").strip().lower()
            text = (r.get("text") or "").strip()
            if not text or sec not in SECTION_CLASSES:
                continue
            if (r.get("item_type") or "") == "heading":
                self.memory["headings"][_norm(text)] = sec
                headings.append(f"{text} -> {sec}")
            else:
                texts.append(text)
                labels.append(sec)
        n = 0
        for _ in range(3):  # a few passes so a correction actually moves the decision boundary
            n = self.train(texts, labels, CORRECTION_WEIGHT)
        self.memory["stats"]["correction_samples"] += n
        self.save()
        return {"samples": n, "headings": headings}

    def learn_jobs_csv(self, path: str | Path) -> dict:
        """Corrected main CSV: new skills, companies and locations are added straight away."""
        from .extract import find_skills

        out = {"skills": [], "companies": [], "locations": []}
        for r in csv.DictReader(open(path, encoding="utf-8-sig")):
            for col in ("required_skills", "preferred_skills"):
                for s in (r.get(col) or "").split("|"):
                    s = s.strip()
                    if s and not find_skills(s) and self._add_unique("skills", s):
                        out["skills"].append(s)
            if (r.get("company_name") or "").strip() and self._add_unique("companies", r["company_name"]):
                out["companies"].append(r["company_name"].strip())
            loc = re.split(r"[,(/|]", r.get("location") or "")[0].strip()
            if loc and self._add_unique("locations", loc):
                out["locations"].append(loc)
        self.save()
        return out

    def teach(self, kind: str, key: str, value: str = "") -> None:
        if kind == "heading":
            if value not in SECTION_CLASSES:
                raise ValueError(f"section must be one of {SECTION_CLASSES}")
            self.memory["headings"][_norm(key)] = value
        elif kind == "label":
            self.memory["labels"][_norm(key)] = value
        elif kind == "skill":
            self._add_unique("skills", key)
        elif kind == "location":
            self._add_unique("locations", key)
        elif kind == "company":
            self._add_unique("companies", key)
        else:
            raise ValueError(kind)
        self.save()

    def info(self) -> dict:
        m = self.memory
        return {
            "model_dir": str(self.dir),
            "documents_learned_from": m["stats"]["auto_docs"],
            "auto_training_lines": m["stats"]["auto_samples"],
            "correction_training_lines": m["stats"]["correction_samples"],
            "learned_skills": len(m["skills"]),
            "learned_headings": len(m["headings"]),
            "learned_labels": len(m["labels"]),
            "learned_locations": len(m["locations"]),
            "learned_companies": len(m["companies"]),
            "pending_candidates": sum(len(v) for v in m["skill_candidates"].values())
            + sum(len(v) for v in m["heading_candidates"].values()) + sum(len(v) for v in m["label_candidates"].values()),
        }

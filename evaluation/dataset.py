"""Evaluation dataset: small Python repositories with one seeded bug each."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from causelyx.localize.retriever import extract_units_from_text, read_text
from causelyx.models import PatchRecord
from causelyx.repair.applier import PatchApplier

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CASES_DIR = os.path.join(HERE, "cases")


@dataclass
class Case:
    id: str
    title: str
    category: str
    difficulty: str
    tags: List[str]
    bug_report: str
    faulty: List[Dict[str, str]]
    reference_fix: Dict[str, str]
    path: str                                # folder with meta.json
    source_files: List[str] = field(default_factory=list)
    env: Dict = field(default_factory=dict)       # per-case run settings (real-world bugs)

    @property
    def repo(self) -> str:
        return os.path.join(self.path, "repo")

    def config_for(self, cfg):
        """Apply per-case settings (python interpreter, test targets, acceptance rule)."""
        from dataclasses import replace
        from causelyx.config import Config
        allowed = set(Config.__dataclass_fields__)
        return replace(cfg, **{k: v for k, v in self.env.items() if k in allowed})

    def is_fault(self, unit_file: str, unit_name: str) -> bool:
        return any(f["file"] == unit_file and f["function"] == unit_name for f in self.faulty)

    def brief(self) -> Dict:
        return {"id": self.id, "title": self.title, "category": self.category,
                "difficulty": self.difficulty, "tags": self.tags,
                "bug_report": self.bug_report, "multi_file": len(self.source_files) > 1}


def load_cases(cases_dir: Optional[str] = None, only: Optional[List[str]] = None) -> List[Case]:
    base = cases_dir or DEFAULT_CASES_DIR
    out: List[Case] = []
    if not os.path.isdir(base):
        return out
    for name in sorted(os.listdir(base)):
        meta_path = os.path.join(base, name, "meta.json")
        if not os.path.isfile(meta_path):
            continue
        if only and name not in only:
            continue
        with open(meta_path, encoding="utf-8") as fh:
            m = json.load(fh)
        out.append(Case(id=m["id"], title=m["title"], category=m["category"],
                        difficulty=m["difficulty"], tags=m.get("tags", []),
                        bug_report=m["bug_report"], faulty=m["faulty"],
                        reference_fix=m["reference_fix"], path=os.path.join(base, name),
                        source_files=m.get("source_files", []), env=m.get("env", {})))
    return out


def case_files(case: Case) -> Dict[str, str]:
    """All repository files (sources + tests) for display in the dashboard."""
    files: Dict[str, str] = {}
    for dirpath, dirnames, filenames in os.walk(case.repo):
        dirnames[:] = sorted(d for d in dirnames if d != "__pycache__")
        for fn in sorted(filenames):
            if fn.endswith(".py"):
                full = os.path.join(dirpath, fn)
                files[os.path.relpath(full, case.repo).replace(os.sep, "/")] = read_text(full)
    return files


def apply_reference_fix(repo_dir: str, case: Case) -> None:
    """Replace the faulty function with the reference solution (used to validate the dataset)."""
    fix = case.reference_fix
    text = read_text(os.path.join(repo_dir, fix["file"]))
    units = extract_units_from_text(text, fix["file"])
    target = next(u for u in units if u.qualname == fix["function"])
    applier = PatchApplier(repo_dir)
    try:
        applier.apply(PatchRecord(file=target.file, original=target.source,
                                  replacement=fix["source"], start=target.start, end=target.end))
        applier.discard()
    finally:
        applier.close()

"""Patch Applier (spec element 124).

* refuses to write if the targeted lines changed since localization (S222/S223)
* keeps a backup *outside* the repository so no residue is ever left behind
* restores the original file after any unsuccessful attempt (S232)
* discards the backup once a replacement has been accepted (S230)
"""
from __future__ import annotations

import os
import shutil
import tempfile
from typing import Dict

from ..localize.retriever import split_lines
from ..models import PatchRecord


class PatchConflict(RuntimeError):
    """The file no longer matches the code the model was shown."""


def _read(path: str) -> str:
    with open(path, "r", encoding="utf-8", errors="surrogateescape", newline="") as fh:
        return fh.read()


def _write(path: str, text: str) -> None:
    with open(path, "w", encoding="utf-8", errors="surrogateescape", newline="") as fh:
        fh.write(text)


class PatchApplier:
    def __init__(self, root: str) -> None:
        self.root = root
        self._dir = tempfile.mkdtemp(prefix="causelyx-bak-")
        self._backups: Dict[str, str] = {}

    def _path(self, rel: str) -> str:
        full = os.path.realpath(os.path.join(self.root, rel.replace("/", os.sep)))
        if not full.startswith(os.path.realpath(self.root) + os.sep):
            raise PatchConflict(f"refusing to touch a path outside the repository: {rel}")
        return full

    def apply(self, patch: PatchRecord) -> None:
        path = self._path(patch.file)
        text = _read(path)
        lines = split_lines(text)
        current = "".join(lines[patch.start - 1:patch.end]).rstrip("\r\n")
        if current.replace("\r\n", "\n") != patch.original.replace("\r\n", "\n"):
            raise PatchConflict(
                f"{patch.file} lines {patch.start}-{patch.end} changed since localization; nothing was written")
        backup = os.path.join(self._dir, f"{len(self._backups)}-{os.path.basename(path)}.bak")
        shutil.copy2(path, backup)
        self._backups[path] = backup
        nl = "\r\n" if "\r\n" in text else "\n"
        had_newline = lines[patch.end - 1].endswith(("\n", "\r"))
        repl = patch.replacement.replace("\r\n", "\n").replace("\n", nl)
        new_text = "".join(lines[:patch.start - 1]) + repl + (nl if had_newline else "") \
            + "".join(lines[patch.end:])
        _write(path, new_text)

    def restore(self) -> None:
        for path, backup in list(self._backups.items()):
            if os.path.exists(backup):
                shutil.copy2(backup, path)
        self._backups.clear()

    def discard(self) -> None:
        self._backups.clear()
        shutil.rmtree(self._dir, ignore_errors=True)

    def close(self) -> None:
        shutil.rmtree(self._dir, ignore_errors=True)

"""Store a task's plan, progress and evidence as one local JSON record."""

import json
import os
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any


_TRANSITIONS = {
    "pending": {"in_progress", "skipped"},
    "in_progress": {"completed", "failed", "skipped"},
    "completed": set(),
    "failed": set(),
    "skipped": set(),
}


class TaskTracker:
    """Persist each transition. A task record belongs to one workflow writer."""

    def __init__(self, path: Path, record: dict[str, Any]) -> None:
        self._path = path.resolve()
        self._record = record

    @classmethod
    def create(
        cls,
        path: Path,
        *,
        task_id: str,
        request: str,
        steps: Sequence[tuple[str, str]],
    ) -> "TaskTracker":
        """Create a new pending plan without replacing an existing record."""
        record = {
            "task_id": task_id,
            "request": request,
            "steps": [
                {"id": step_id, "title": title, "status": "pending", "evidence": ""}
                for step_id, title in steps
            ],
            "history": [],
        }
        _validate_record(record)
        tracker = cls(path, record)
        tracker._save(record, create=True)
        return tracker

    @classmethod
    def load(cls, path: Path) -> "TaskTracker":
        """Open an existing plan and its recorded progress."""
        record = json.loads(path.read_text(encoding="utf-8"))
        _validate_record(record)
        return cls(path, record)

    def snapshot(self) -> dict[str, Any]:
        """Return the stored plan and its history without sharing mutable state."""
        return deepcopy(self._record)

    def update(self, step_id: str, status: str, *, evidence: str = "") -> None:
        """Apply a valid step transition and store the evidence for it."""
        if not isinstance(evidence, str):
            raise ValueError("Transition evidence must be a string.")
        record = self.snapshot()
        step = next((step for step in record["steps"] if step["id"] == step_id), None)
        if step is None:
            raise KeyError(step_id)
        previous_status = step["status"]
        if previous_status == status and step["evidence"] == evidence:
            return
        if status not in _TRANSITIONS[previous_status]:
            raise ValueError(f"Step {step_id!r} cannot change from {previous_status!r} to {status!r}.")

        step.update(status=status, evidence=evidence)
        record["history"].append({
            "step_id": step_id,
            "from_status": previous_status,
            "to_status": status,
            "evidence": evidence,
            "timestamp": datetime.now(UTC).isoformat(),
        })
        self._save(record)
        self._record = record

    @contextmanager
    def step(self, step_id: str) -> Iterator[None]:
        """Record the start of a step and preserve the plan if it raises."""
        self.update(step_id, "in_progress")
        try:
            yield
        except Exception as error:
            self.update(step_id, "failed", evidence=type(error).__name__)
            for step in self.snapshot()["steps"]:
                if step["status"] == "pending":
                    self.update(step["id"], "skipped", evidence=f"Stopped after {step_id} failed.")
            raise

    def _save(self, record: dict[str, Any], *, create: bool = False) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = None
        try:
            with NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=self._path.parent, suffix=".tmp", delete=False
            ) as file:
                temporary_path = Path(file.name)
                json.dump(record, file, ensure_ascii=False, indent=2)
                file.write("\n")
            if create and os.name == "nt":
                # Windows rename fails if the destination already exists.
                temporary_path.rename(self._path)
            elif create:
                # On POSIX, publish only if the destination is free.
                os.link(temporary_path, self._path)
            else:
                temporary_path.replace(self._path)
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)


def _validate_record(record: Any) -> None:
    if not isinstance(record, dict):
        raise ValueError("A task record must be a JSON object.")
    if not all(_has_text(record.get(field)) for field in ("task_id", "request")):
        raise ValueError("A task requires a nonempty ID and request.")
    steps = record.get("steps")
    if not isinstance(steps, list) or not steps or not isinstance(record.get("history"), list):
        raise ValueError("A task requires a nonempty step list and a history list.")

    seen_ids = set()
    for step in steps:
        if not isinstance(step, dict) or not all(_has_text(step.get(field)) for field in ("id", "title", "status")):
            raise ValueError("Each step requires a nonempty ID, title and status.")
        if step["id"] in seen_ids:
            raise ValueError(f"Duplicate step ID {step['id']!r}.")
        if step["status"] not in _TRANSITIONS or not isinstance(step.get("evidence"), str):
            raise ValueError(f"Invalid status or evidence for step {step['id']!r}.")
        seen_ids.add(step["id"])


def _has_text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())

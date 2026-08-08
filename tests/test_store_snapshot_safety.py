from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src.store.ids import safe_path_component
from src.store.models import (
    NormalizedNotebookSnapshot,
    NotebookRecord,
    SourceRecord,
    SyncRunRecord,
    utc_now_iso,
)
from src.store.settings import StorePaths
from src.store.snapshots import SnapshotWriter


def make_paths(base_dir: str) -> StorePaths:
    root = Path(base_dir) / "data"
    return StorePaths(
        data_dir=root,
        db_path=root / "db" / "notebook_mcp.sqlite3",
        snapshots_dir=root / "snapshots",
    )


def make_snapshot(raw_notebook_id: str, raw_source_id: str) -> NormalizedNotebookSnapshot:
    notebook = NotebookRecord(
        id=f"nlm:notebook:{raw_notebook_id}",
        origin="notebooklm",
        raw_id=raw_notebook_id,
        title="Traversal Probe",
        url="https://notebooklm.google.com/notebook/x",
    )
    source = SourceRecord(
        id=f"nlm:source:{raw_notebook_id}:{raw_source_id}",
        notebook_id=notebook.id,
        origin="notebooklm",
        raw_id=raw_source_id,
        title="Probe source",
        url="https://example.com/probe",
        source_type="web",
    )
    return NormalizedNotebookSnapshot(
        notebook=notebook,
        sources=(source,),
        artifacts=(),
        documents=(),
    )


class SnapshotPathSafetyTests(unittest.TestCase):
    def test_safe_path_component_neutralizes_traversal(self) -> None:
        self.assertNotIn("/", safe_path_component("../../etc/passwd"))
        self.assertNotIn("\\", safe_path_component("..\\..\\evil"))
        self.assertEqual(safe_path_component(""), "_empty_")

    def test_hostile_raw_ids_cannot_escape_snapshots_dir(self) -> None:
        with tempfile.TemporaryDirectory() as base_dir:
            paths = make_paths(base_dir)
            paths.ensure_directories()

            outside_marker = Path(base_dir) / "outside-marker.json"
            outside_marker.write_text("{}", encoding="utf-8")

            snapshot = make_snapshot("../../../outside", "../outside-marker")
            run = SyncRunRecord(id="sync:test", status="success", started_at=utc_now_iso())

            notebook_dir = SnapshotWriter(paths).write_snapshot(snapshot, run)

            self.assertTrue(outside_marker.exists(), "snapshot write escaped the snapshots dir")
            self.assertIn(
                paths.snapshots_dir.resolve(),
                notebook_dir.resolve().parents,
                "notebook snapshot dir must live under the snapshots dir",
            )
            escaped = [
                path
                for path in Path(base_dir).rglob("*")
                if paths.snapshots_dir.resolve() not in path.resolve().parents
                and path.resolve() != paths.snapshots_dir.resolve()
                and path.is_file()
                and path.suffix == ".json"
                and path != outside_marker
                and paths.data_dir.resolve() not in (path.resolve(), *path.resolve().parents)
            ]
            self.assertEqual(escaped, [], f"files written outside the data dir: {escaped}")


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src.notebooklm_client.models import RawNotebook, RawNotebookBundle, RawSource
from src.store import StorePaths
from src.sync import NotebookSyncService
from src.sync.__main__ import resolve_notebook_ids


def make_notebook(raw_id: str) -> RawNotebook:
    return RawNotebook(
        entity_key=raw_id,
        raw_id=raw_id,
        title=f"Notebook {raw_id}",
        url=f"https://notebooklm.google.com/notebook/{raw_id}",
        source_count=1,
        artifact_count=0,
        raw_payload={},
    )


class ListingConnector:
    """Shaped like the real connectors: list_notebooks plus fetch_notebook_bundle."""

    def __init__(self, notebook_ids: list[str]) -> None:
        self._notebook_ids = notebook_ids

    def list_notebooks(self) -> list[RawNotebook]:
        return [make_notebook(raw_id) for raw_id in self._notebook_ids]

    def fetch_notebook_bundle(self, notebook_id: str) -> RawNotebookBundle:
        source = RawSource(
            entity_key=f"{notebook_id}-src1",
            notebook_key=notebook_id,
            raw_id=f"{notebook_id}-src1",
            title="Source",
            url="https://example.com/source",
            source_type="web",
            summary_text="Summary text.",
            raw_payload={},
        )
        return RawNotebookBundle(
            notebook=make_notebook(notebook_id), sources=(source,), artifacts=()
        )


class ResolveNotebookIdsTests(unittest.TestCase):
    def test_explicit_id_passes_through(self) -> None:
        self.assertEqual(
            resolve_notebook_ids(ListingConnector(["nb1"]), "nb9", sync_all=False),
            ["nb9"],
        )

    def test_sync_all_uses_connector_listing(self) -> None:
        self.assertEqual(
            resolve_notebook_ids(ListingConnector(["nb1", "nb2"]), None, sync_all=True),
            ["nb1", "nb2"],
        )

    def test_missing_id_without_sync_all_raises(self) -> None:
        with self.assertRaises(ValueError):
            resolve_notebook_ids(ListingConnector([]), None, sync_all=False)


class SyncAllNotebooksTests(unittest.TestCase):
    def test_each_listed_notebook_syncs_into_the_store(self) -> None:
        connector = ListingConnector(["nb1", "nb2"])
        with tempfile.TemporaryDirectory() as base_dir:
            root = Path(base_dir) / "data"
            paths = StorePaths(
                data_dir=root,
                db_path=root / "db" / "notebook_mcp.sqlite3",
                snapshots_dir=root / "snapshots",
            )
            service = NotebookSyncService(paths=paths)

            outcomes = [
                service.sync_notebook(connector, notebook_id)
                for notebook_id in resolve_notebook_ids(connector, None, sync_all=True)
            ]

            self.assertEqual([outcome.run.status for outcome in outcomes], ["success", "success"])
            self.assertEqual(
                [outcome.run.notebook_id for outcome in outcomes],
                ["nlm:notebook:nb1", "nlm:notebook:nb2"],
            )


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src.notebooklm_client.models import RawArtifact, RawNotebook, RawNotebookBundle, RawSource
from src.store import StorePaths
from src.sync import NotebookSyncService, bundle_to_mapping


def make_bundle() -> RawNotebookBundle:
    notebook = RawNotebook(
        entity_key="nb123",
        raw_id="nb123",
        title="Seam Notebook",
        url="https://notebooklm.google.com/notebook/nb123",
        source_count=1,
        artifact_count=1,
        raw_payload={"shareMode": "private"},
    )
    source = RawSource(
        entity_key="src1",
        notebook_key="nb123",
        raw_id="src1",
        title="Seam Source",
        url="https://example.com/source",
        source_type="web",
        summary_text="A summary produced by NotebookLM.",
        raw_payload={"wordCount": 1200},
    )
    artifact = RawArtifact(
        entity_key="art1",
        notebook_key="nb123",
        raw_id="art1",
        artifact_kind="briefing_doc",
        title="Seam Briefing",
        url="https://notebooklm.google.com/notebook/nb123/artifact/art1",
        text="Briefing text.",
        mime_type="text/markdown",
        raw_payload={},
    )
    return RawNotebookBundle(notebook=notebook, sources=(source,), artifacts=(artifact,))


class BundleConnector:
    """Shaped like the real Terminal 2 connectors: only fetch_notebook_bundle."""

    def fetch_notebook_bundle(self, notebook_id: str) -> RawNotebookBundle:
        return make_bundle()


class ConnectorSeamTests(unittest.TestCase):
    def test_bundle_to_mapping_preserves_canonical_fields_and_payload(self) -> None:
        mapping = bundle_to_mapping(make_bundle())

        self.assertEqual(mapping["id"], "nb123")
        self.assertEqual(mapping["title"], "Seam Notebook")
        self.assertEqual(mapping["shareMode"], "private")
        self.assertEqual(mapping["sources"][0]["summary_text"], "A summary produced by NotebookLM.")
        self.assertEqual(mapping["artifacts"][0]["artifact_kind"], "briefing_doc")

    def test_sync_service_accepts_real_connector_shape(self) -> None:
        with tempfile.TemporaryDirectory() as base_dir:
            root = Path(base_dir) / "data"
            paths = StorePaths(
                data_dir=root,
                db_path=root / "db" / "notebook_mcp.sqlite3",
                snapshots_dir=root / "snapshots",
            )
            outcome = NotebookSyncService(paths=paths).sync_notebook(BundleConnector(), "nb123")

            self.assertEqual(outcome.run.status, "success", outcome.run.summary)
            self.assertIsNotNone(outcome.snapshot)
            self.assertEqual(outcome.run.source_count, 1)
            self.assertEqual(outcome.run.artifact_count, 1)
            self.assertEqual(outcome.run.document_count, 2)


if __name__ == "__main__":
    unittest.main()

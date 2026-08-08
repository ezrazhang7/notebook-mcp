from __future__ import annotations

from typing import Any, Mapping

from src.notebooklm_client.models import RawArtifact, RawNotebookBundle, RawSource


def bundle_to_mapping(bundle: RawNotebookBundle) -> dict[str, Any]:
    """Convert a connector RawNotebookBundle into the mapping shape sync normalization expects.

    The connector layer (Terminal 2) returns frozen dataclasses, while
    normalize_notebook_bundle consumes plain mappings. This adapter is the
    single seam between the two so neither side needs to know about the other's
    types. raw_payload keys are preserved so provenance metadata survives, with
    canonical fields taking precedence over whatever the raw payload contained.
    """
    notebook = bundle.notebook
    mapping: dict[str, Any] = dict(notebook.raw_payload)
    mapping.update(
        {
            "id": notebook.raw_id,
            "title": notebook.title,
            "url": notebook.url,
            "sources": [_source_to_mapping(source) for source in bundle.sources],
            "artifacts": [_artifact_to_mapping(artifact) for artifact in bundle.artifacts],
        }
    )
    return mapping


def _source_to_mapping(source: RawSource) -> dict[str, Any]:
    mapping: dict[str, Any] = dict(source.raw_payload)
    mapping.update(
        {
            "id": source.raw_id,
            "title": source.title,
            "url": source.url,
            "source_type": source.source_type,
            "summary_text": source.summary_text,
        }
    )
    return mapping


def _artifact_to_mapping(artifact: RawArtifact) -> dict[str, Any]:
    mapping: dict[str, Any] = dict(artifact.raw_payload)
    mapping.update(
        {
            "id": artifact.raw_id,
            "title": artifact.title,
            "artifact_kind": artifact.artifact_kind,
            "url": artifact.url,
            "text": artifact.text,
            "mime_type": artifact.mime_type,
        }
    )
    return mapping


def fetch_notebook_mapping(connector: Any, notebook_id: str) -> Mapping[str, Any]:
    """Fetch one notebook as a normalization-ready mapping from either connector shape.

    Supports both the sync-native protocol (fetch_notebook -> mapping) and the
    NotebookLM connector protocol (fetch_notebook_bundle -> RawNotebookBundle).
    """
    if hasattr(connector, "fetch_notebook"):
        return connector.fetch_notebook(notebook_id)
    if hasattr(connector, "fetch_notebook_bundle"):
        return bundle_to_mapping(connector.fetch_notebook_bundle(notebook_id))
    raise TypeError(
        "Connector must expose fetch_notebook(notebook_id) or fetch_notebook_bundle(notebook_id)."
    )

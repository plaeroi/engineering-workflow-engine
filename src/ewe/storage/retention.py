"""Workspace storage inspection and conservative garbage collection."""

from __future__ import annotations

from typing import Any

from ewe.diagnostics.models import ErrorCode
from ewe.exceptions import EweError
from ewe.storage.workspace import Workspace


def storage_summary(workspace: Workspace) -> dict[str, Any]:
    """Compute workspace storage usage, referenced vs unreferenced artifacts, and counts."""
    ref_rows = workspace.db.query_all("SELECT DISTINCT content_digest, byte_size FROM artifacts")
    ref_digests = {str(r["content_digest"]): int(r["byte_size"]) for r in ref_rows}
    on_disk = set(workspace.store.list_digests())
    unreferenced = sorted(on_disk - set(ref_digests))

    unref_bytes = 0
    for d in unreferenced:
        p = workspace.store.path_for_digest(d)
        if p.is_file():
            unref_bytes += p.stat().st_size

    run_cnt = workspace.db.query_one("SELECT COUNT(*) AS cnt FROM runs")
    cache_cnt = workspace.db.query_one("SELECT COUNT(*) AS cnt FROM cache_entries")
    exp_cnt = workspace.db.query_one("SELECT COUNT(*) AS cnt FROM experiments")

    return {
        "workspace_id": workspace.manifest.workspace_id,
        "referenced_artifacts": len(ref_digests),
        "referenced_bytes": sum(ref_digests.values()),
        "unreferenced_artifacts": len(unreferenced),
        "unreferenced_bytes": unref_bytes,
        "staging_files": len(workspace.store.list_staging_files()),
        "run_count": int(run_cnt["cnt"]) if run_cnt else 0,
        "cache_entries": int(cache_cnt["cnt"]) if cache_cnt else 0,
        "experiment_count": int(exp_cnt["cnt"]) if exp_cnt else 0,
    }


def garbage_collect(
    workspace: Workspace,
    *,
    dry_run: bool = True,
    confirm: bool = False,
) -> dict[str, Any]:
    """Conservatively remove unreferenced CAS artifacts and staging files.

    Preserves all artifacts referenced by runs, checkpoints, experiment cases,
    workflow revisions, and cache entries. Destructive cleanup requires
    dry_run=False and confirm=True.
    """
    if not dry_run and not confirm:
        raise EweError(
            "Destructive garbage collection requires explicit confirm=True.",
            code=ErrorCode.INVALID_WORKFLOW,
        )

    ref_rows = workspace.db.query_all("SELECT DISTINCT content_digest FROM artifacts")
    referenced = {str(r["content_digest"]) for r in ref_rows}
    on_disk = set(workspace.store.list_digests())
    unreferenced = sorted(on_disk - referenced)
    staging = list(workspace.store.list_staging_files())

    deleted_digests: list[str] = []
    deleted_staging: list[str] = []
    if not dry_run:
        for d in unreferenced:
            if workspace.store.delete_unreferenced_digest(d):
                deleted_digests.append(d)
        for st in staging:
            if st.is_file() and not st.is_symlink():
                st.unlink()
                deleted_staging.append(st.name)

    return {
        "dry_run": dry_run,
        "unreferenced_artifact_count": len(unreferenced),
        "staging_file_count": len(staging),
        "deleted_artifacts": len(deleted_digests),
        "deleted_staging_files": len(deleted_staging),
    }

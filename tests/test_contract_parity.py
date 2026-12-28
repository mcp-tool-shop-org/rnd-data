"""Cross-repo contract parity tests between `mcptoolshop-rnd` and `rnd-data`.

Runs in CI using the `verify` dependency group (which installs `mcptoolshop-rnd`).
Verifies:
1. Vendored `run-v1.schema.json` in `mcptoolshop_rnd` matches `rnd-data/src/rnd_data/schemas/run-v1.schema.json`
   byte for byte.
2. Fresh `rawdata.ingest_tree()` outputs pass `rnd_data.schema.validate_document()` and `rawdata.verify()`.
3. `rawdata._is_safe_relpath()` and `rnd_data.schema.is_safe_rel_posix_path()` return identical results across
   shared path vectors.
4. `rawdata.blob_rel()` and `rnd_data.store.blob_rel()` agree on valid and invalid SHA-256 digests.
5. Both verifiers return identical accept/reject results on shared schema test vectors, including legacy
   `rnd-watch` manifests and redacted private-hash errors.
"""

from __future__ import annotations

import importlib.resources
import json
import os
import shutil
import stat
from pathlib import Path
from unittest import mock

import pytest

from rnd_data import (
    RUN_SCHEMA,
    STORE_SCHEMA,
    RndDataError,
    Store,
    blob_rel,
    is_safe_rel_posix_path,
    validate_document,
    validate_file,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
CANONICAL_RUN_SCHEMA_PATH = REPO_ROOT / "src" / "rnd_data" / "schemas" / "run-v1.schema.json"
TEST_COMMIT = "abcdef1234567890abcdef1234567890abcdef12"


def _import_rawdata():
    try:
        from mcptoolshop_rnd import rawdata
    except ImportError:
        if os.environ.get("RND_PARITY_REQUIRED") == "1" or os.environ.get("CI"):
            pytest.fail(
                "mcptoolshop_rnd is required for contract parity tests "
                "(install with `uv sync --locked --extra dev --group verify`)"
            )
        pytest.skip("mcptoolshop_rnd not installed (install the `verify` dependency group to run parity tests)")
    return rawdata


def _rmtree_force(path: Path) -> None:
    def _unlock(func, p, _exc):
        os.chmod(p, stat.S_IWRITE)
        func(p)

    if path.exists():
        shutil.rmtree(path, onerror=_unlock)


def _make_valid_store_json() -> dict:
    return {
        "schema": STORE_SCHEMA,
        "stores": {
            "rnd-data": {"about": "public git repository", "kind": "git"},
            "d": {"about": "blob store", "kind": "blobs", "root_from": ["$RND_DATA_STORE_D"]},
        },
        "small_file_limit": 262144,
        "blob_layout": "blobs/<sha256[0:2]>/<sha256>",
        "public_blobs": "a Hugging Face dataset, at P4",
    }


def test_vendored_run_schema_matches_canonical_byte_for_byte() -> None:
    """Vendored `mcptoolshop_rnd/schemas/run-v1.schema.json` must equal canonical `run-v1.schema.json` byte-for-byte."""
    _import_rawdata()
    canonical_bytes = CANONICAL_RUN_SCHEMA_PATH.read_bytes()
    vendored_resource = importlib.resources.files("mcptoolshop_rnd").joinpath("schemas", "run-v1.schema.json")
    assert vendored_resource.is_file(), (
        "mcptoolshop_rnd is missing vendored schemas/run-v1.schema.json"
    )
    vendored_bytes = vendored_resource.read_bytes()
    assert vendored_bytes == canonical_bytes, (
        "vendored mcptoolshop_rnd/schemas/run-v1.schema.json differs from "
        "rnd-data/src/rnd_data/schemas/run-v1.schema.json"
    )


def test_fresh_ingest_tree_outputs_validate_under_both_verifiers(tmp_path: Path) -> None:
    """Every manifest emitted by `rawdata.ingest_tree()` passes both `validate_document()` and `rawdata.verify()`."""
    rawdata = _import_rawdata()
    work = tmp_path / "parity"
    public = work / "rnd-data"
    private = work / "rnd-data-private"
    blobs = work / "blobs"
    src = work / "src"
    public.mkdir(parents=True)
    private.mkdir(parents=True)
    blobs.mkdir(parents=True)

    (public / "store.json").write_text(json.dumps(_make_valid_store_json(), indent=1) + "\n", encoding="utf-8")
    (private / "README.md").write_text("# private\n", encoding="utf-8")

    # Run with small public file, large public blob, identity-private file, and content-private file
    (src / "window1").mkdir(parents=True)
    (src / "window1" / "outcome.json").write_text('{"ok": true}\n', encoding="utf-8")
    (src / "window1" / "launch.sh").write_text("#!/bin/sh\necho hi\n", encoding="utf-8")
    (src / "window1" / "big.bin").write_bytes(b"x" * (rawdata.SMALL_LIMIT + 1))
    (src / "window1" / "launch.out").write_text("identity-flagged\n", encoding="utf-8")
    (src / "window1" / "blind_key.json").write_text("{}\n", encoding="utf-8")
    # Collection without outcome.json
    (src / "notes").mkdir(parents=True)
    (src / "notes" / "summary.txt").write_text("collection note\n", encoding="utf-8")

    def classify(rel: str) -> str | None:
        if rel.endswith("launch.out"):
            return "identity"
        if "blind" in rel:
            return "blind"
        return None

    def licence_for(rel: str) -> str:
        return "MIT" if rel.endswith(".sh") else "CC-BY-4.0"

    try:
        with mock.patch.dict(os.environ, {"RND_DATA_STORE_D": str(blobs)}):
            stats = rawdata.ingest_tree(
                src,
                public,
                private,
                "parity",
                classify,
                link=False,
                commit=TEST_COMMIT,
                licence_for=licence_for,
            )
            assert stats["runs"] == 2
            assert rawdata.verify(public, private, deep=True) == []
            assert rawdata.verify(public, public_only=True) == []

        manifest_paths = sorted((public / "runs").glob("*/manifest.json"))
        assert len(manifest_paths) == 2
        store = Store(public)
        for mp in manifest_paths:
            doc = json.loads(mp.read_text(encoding="utf-8"))
            assert validate_document(doc) == [], f"{mp.name}: {validate_document(doc)}"
            schema_id, probs = validate_file(mp)
            assert schema_id == RUN_SCHEMA
            assert probs == []
            loaded = store.manifest(mp.parent.name)
            assert loaded["id"] == mp.parent.name
    finally:
        _rmtree_force(work)


def test_path_safety_helpers_agree_on_shared_vectors() -> None:
    """`rawdata._is_safe_relpath()` and `rnd_data.schema.is_safe_rel_posix_path()` return identical results."""
    rawdata = _import_rawdata()
    vectors: list[tuple[object, bool]] = [
        # Valid paths
        ("outcome.json", True),
        ("sub/dir/file.txt", True),
        ("a-b_c.1/x.y", True),
        ("..file", True),
        ("file..txt", True),
        (".hidden", True),
        ("sub/.hidden", True),
        # Invalid paths
        ("", False),
        (None, False),
        (123, False),
        ("/", False),
        ("/etc/passwd", False),
        ("a/", False),
        ("a//b", False),
        ("sub\\file.txt", False),
        ("\\\\" + "server\\share", False),
        ("C" + ":/folder/file.txt", False),
        ("C" + ":file.txt", False),
        ("c" + ":/a/b", False),
        ("a:b", False),
        ("sub/file:1.txt", False),
        (":leading", False),
        (".", False),
        ("./a", False),
        ("a/./b", False),
        ("a/.", False),
        ("..", False),
        ("../a", False),
        ("a/../b", False),
        ("a/..", False),
        ("outcome.json\n", False),
        ("foo\nbar", False),
        ("foo\rbar", False),
        ("foo\x00bar", False),
    ]
    for candidate, expected in vectors:
        got_rnd = rawdata._is_safe_relpath(candidate)
        got_data = is_safe_rel_posix_path(candidate)
        assert got_rnd is expected, f"rnd._is_safe_relpath({candidate!r}) = {got_rnd}, expected {expected}"
        assert got_data is expected, f"rnd_data.is_safe_rel_posix_path({candidate!r}) = {got_data}, expected {expected}"
        assert got_rnd == got_data, f"divergence on {candidate!r}: rnd={got_rnd}, rnd_data={got_data}"


def test_blob_rel_agrees_on_valid_and_invalid_digests() -> None:
    """`rawdata.blob_rel()` and `rnd_data.store.blob_rel()` agree on valid and invalid SHA-256 digests."""
    rawdata = _import_rawdata()
    valid_sha = "0123456789abcdef" * 4
    assert rawdata.blob_rel(valid_sha) == blob_rel(valid_sha) == f"blobs/01/{valid_sha}"

    invalid_digests: list[object] = [
        "",
        "abc",
        "a" * 63,
        "a" * 65,
        "A" * 64,
        "g" * 64,
        valid_sha + "\n",
        None,
        123,
    ]
    for bad in invalid_digests:
        with pytest.raises(rawdata.RawError):
            rawdata.blob_rel(bad)  # type: ignore[arg-type]
        with pytest.raises(RndDataError):
            blob_rel(bad)  # type: ignore[arg-type]


def test_verifiers_agree_on_shared_schema_vectors(tmp_path: Path) -> None:
    """Both verifiers return identical accept/reject verdicts on shared manifest test vectors."""
    rawdata = _import_rawdata()
    public = tmp_path / "store"
    public.mkdir()
    (public / "store.json").write_text(json.dumps(_make_valid_store_json(), indent=1) + "\n", encoding="utf-8")

    def write_run(run_dir_name: str, manifest: dict, file_bytes: bytes | None = b"ok\n") -> Path:
        rdir = public / "runs" / run_dir_name
        if rdir.exists():
            shutil.rmtree(rdir)
        rdir.mkdir(parents=True)
        if file_bytes is not None:
            fdir = rdir / "files"
            fdir.mkdir()
            (fdir / "outcome.json").write_bytes(file_bytes)
        mp = rdir / "manifest.json"
        mp.write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
        return mp

    payload = b"ok\n"
    sha = rawdata.sha256_file(write_run("_seed", {}, payload).parent / "files" / "outcome.json")
    shutil.rmtree(public / "runs" / "_seed")

    def base_manifest(run_id: str = "vec-run", *, include_kind: bool = True) -> dict:
        doc = {
            "schema": RUN_SCHEMA,
            "id": run_id,
            "source": "receipts/vec",
            "models": [],
            "licence_note": "test",
            "files": [
                {
                    "path": "outcome.json",
                    "sha256": sha,
                    "bytes": len(payload),
                    "tier": "T4",
                    "licence": "CC-BY-4.0",
                    "visibility": "public",
                }
            ],
            "copies": [
                {
                    "sha256": sha,
                    "store": "rnd-data",
                    "location": f"runs/{run_id}/files/outcome.json",
                }
            ],
            "private_files": {},
            "ingested": "2026-10-19",
            "rnd_commit": TEST_COMMIT,
        }
        if include_kind:
            doc["kind"] = "run"
        return doc

    # 1. Valid standard run -> accepted by both
    m_ok = base_manifest("vec-ok")
    write_run("vec-ok", m_ok, payload)
    assert validate_document(m_ok) == []
    assert rawdata.verify(public, run="vec-ok", public_only=True) == []

    # 2. Legacy rnd-watch without kind -> accepted by both
    m_legacy = base_manifest("rnd-watch", include_kind=False)
    write_run("rnd-watch", m_legacy, payload)
    assert validate_document(m_legacy) == []
    assert rawdata.verify(public, run="rnd-watch", public_only=True) == []

    # 3. Invalid schema constant -> rejected by both
    m_bad_schema = base_manifest("vec-bad-schema")
    m_bad_schema["schema"] = "rnd-data-run/v99"
    write_run("vec-bad-schema", m_bad_schema, payload)
    assert validate_document(m_bad_schema) != []
    assert rawdata.verify(public, run="vec-bad-schema", public_only=True) != []

    # 4. Directory-to-id mismatch -> rejected by both Store.manifest() and rawdata.verify()
    m_mismatch = base_manifest("other-id")
    write_run("vec-mismatch", m_mismatch, payload)
    with pytest.raises(RndDataError) as exc_info:
        Store(public).manifest("vec-mismatch")
    assert exc_info.value.code == "MANIFEST_ID_MISMATCH"
    assert rawdata.verify(public, run="vec-mismatch", public_only=True) != []

    # 5. Null public licence -> rejected by both
    m_null_lic = base_manifest("vec-null-lic")
    m_null_lic["files"][0]["licence"] = None
    write_run("vec-null-lic", m_null_lic, payload)
    assert validate_document(m_null_lic) != []
    assert rawdata.verify(public, run="vec-null-lic", public_only=True) != []

    # 6. Invalid private_why -> rejected by both
    m_bad_why = base_manifest("vec-bad-why")
    m_bad_why["files"].append(
        {
            "path": "launch.out",
            "sha256": None,
            "bytes": 10,
            "tier": "T4",
            "licence": None,
            "visibility": "private",
            "private_why": "unapproved",
        }
    )
    write_run("vec-bad-why", m_bad_why, payload)
    assert validate_document(m_bad_why) != []
    assert rawdata.verify(public, run="vec-bad-why", public_only=True) != []

    # 7. Private hash published -> rejected by both AND hash is never echoed
    secret_sha = "deadbeef" * 8
    m_priv_hash = base_manifest("vec-priv-hash")
    m_priv_hash["files"].append(
        {
            "path": "secret.log",
            "sha256": secret_sha,
            "bytes": 10,
            "tier": "T4",
            "licence": None,
            "visibility": "private",
            "private_why": "identity",
        }
    )
    write_run("vec-priv-hash", m_priv_hash, payload)
    probs_data = validate_document(m_priv_hash)
    probs_rnd = rawdata.verify(public, run="vec-priv-hash", public_only=True)
    assert probs_data != []
    assert probs_rnd != []
    assert secret_sha not in " ".join(probs_data)
    assert secret_sha not in " ".join(probs_rnd)

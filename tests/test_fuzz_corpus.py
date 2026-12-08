"""Deterministic cross-platform corpus tests exercising the Atheris fuzz target."""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fuzz.fuzz_rnd_data import TestOneInput  # noqa: E402
from rnd_data import (  # noqa: E402
    RUN_SCHEMA,
    STORE_SCHEMA,
    RndDataError,
    blob_rel,
    is_legacy_rnd_watch_id,
    is_safe_rel_posix_path,
    validate_document,
    validate_file,
)
from rnd_data.cli import main as cli_main  # noqa: E402

_SHA = "a" * 64

_CORPUS_SEEDS: tuple[bytes, ...] = (
    b"",
    b"\x00",
    b"\xff\xfe\xfd\x80",
    b"\xef\xbb\xbf{}\r\n",
    b"{}",
    b"[]",
    b"null",
    b"12345",
    b'"just a string"',
    b"{not valid json",
    b"outcome.json\n",
    b"../escape.txt",
    b"C" + b":/folder/file.txt",
    b"/etc/passwd",
    b"sub\\file.txt",
    b"rnd-watch\n",
    b"a" * 64 + b"\n",
    (ROOT / "store.json").read_bytes(),
    json.dumps({"schema": STORE_SCHEMA, "stores": {}, "small_file_limit": 0}).encode("utf-8"),
    json.dumps(
        {
            "schema": RUN_SCHEMA,
            "id": "run-fuzz",
            "kind": "run",
            "source": "receipts/fuzz",
            "models": [],
            "licence_note": "none",
            "files": [
                {
                    "path": "secret.log",
                    "sha256": _SHA,
                    "bytes": 12,
                    "tier": "T4",
                    "licence": None,
                    "visibility": "private",
                    "private_why": "identity",
                }
            ],
            "copies": [{"sha256": _SHA, "store": "rnd-data-private", "location": "runs/run-fuzz/files/secret.log"}],
            "private_files": {"unknown": True},
            "ingested": "2026-10-19\n",
            "rnd_commit": "1234567\n",
        }
    ).encode("utf-8"),
    b"--version\n",
    b"schema\n",
    b"ls --kind invalid\n",
    b"A" * 70_000,
)


def test_fuzz_corpus_seeds() -> None:
    for seed in _CORPUS_SEEDS:
        TestOneInput(seed)


def test_fuzz_corpus_deterministic_random_bytes() -> None:
    rng = random.Random(20261208)
    for i in range(250):
        size = i % 512
        payload = rng.randbytes(size)
        TestOneInput(payload)


def test_fuzz_regression_guards(tmp_path: Path) -> None:
    # 1. Invalid UTF-8 in validate_file returns schema problem instead of UnicodeDecodeError
    bad_utf8 = tmp_path / "bad_utf8.json"
    bad_utf8.write_bytes(b"\xff\xfe\xfd\x80")
    schema_id, problems = validate_file(bad_utf8)
    assert schema_id is None
    assert problems == ["not valid UTF-8"]

    # CLI `schema --check` on invalid UTF-8 exits 1 with SCHEMA_INVALID, not 70 INTERNAL
    assert cli_main(["schema", "--check", str(bad_utf8)]) == 1

    # 2. Control characters and trailing newlines must not bypass path/regex guards
    assert is_safe_rel_posix_path("outcome.json\n") is False
    assert is_safe_rel_posix_path("foo\n../../etc/passwd") is False
    assert is_safe_rel_posix_path("foo\rbar") is False
    assert is_safe_rel_posix_path("foo\x00bar") is False
    assert is_legacy_rnd_watch_id("rnd-watch\n") is False
    with pytest.raises(RndDataError) as exc_info:
        blob_rel(_SHA + "\n")
    assert exc_info.value.code == "BAD_SHA256"

    doc_with_nl = {
        "schema": RUN_SCHEMA,
        "id": "run-nl",
        "kind": "run",
        "source": "receipts/nl",
        "models": [],
        "licence_note": "note",
        "files": [
            {
                "path": "outcome.json\n",
                "sha256": _SHA + "\n",
                "bytes": 10,
                "tier": "T4",
                "licence": "CC-BY-4.0",
                "visibility": "public",
            }
        ],
        "copies": [],
        "private_files": {},
        "ingested": "2026-10-19\n",
        "rnd_commit": "abcdef1\n",
    }
    probs = validate_document(doc_with_nl)
    assert any("files[0].path: unsafe path" in p for p in probs)
    assert any("files[0].sha256:" in p for p in probs)
    assert any("ingested:" in p for p in probs)
    assert any("rnd_commit:" in p for p in probs)

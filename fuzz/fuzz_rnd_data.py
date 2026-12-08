"""Atheris fuzzing harness for rnd-data manifest, schema, path, and CLI parsers.

Exercises CPU-only entrypoints with zero network, GPU, or external store access:
- Path, run-id, SHA-256, and licence helpers (`is_safe_rel_posix_path`,
  `is_legacy_rnd_watch_id`, `leading_licence_id`, `blob_rel`)
- Stdlib JSON-Schema manifest validator and redaction invariants
  (`validate_document`, `validate_file`, `Store.schema`)
- Read-only store reader (`Store`, `runs`, `manifest`, `where`, `licence_identifiers`)
- CLI argument parser and command dispatch (`rnd_data.cli.main`)
"""

from __future__ import annotations

import contextlib
import io
import json
import shlex
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

try:
    import atheris
except ImportError:  # pragma: no cover - native atheris wheel runs on Linux fuzzers
    atheris = None  # type: ignore[assignment]

if atheris is not None:  # pragma: no cover
    with atheris.instrument_imports():
        from rnd_data import (
            RndDataError,
            Store,
            blob_rel,
            is_legacy_rnd_watch_id,
            is_safe_rel_posix_path,
            leading_licence_id,
            validate_document,
            validate_file,
        )
        from rnd_data.cli import build_parser
        from rnd_data.cli import main as cli_main
else:
    from rnd_data import (
        RndDataError,
        Store,
        blob_rel,
        is_legacy_rnd_watch_id,
        is_safe_rel_posix_path,
        leading_licence_id,
        validate_document,
        validate_file,
    )
    from rnd_data.cli import build_parser
    from rnd_data.cli import main as cli_main

_MAX_INPUT_BYTES = 65_536
_CLI_PARSER = build_parser()


def _exercise_helpers(text: str) -> None:
    line = text.splitlines()[0][:256] if text else ""
    for candidate in (text[:512], line):
        safe = is_safe_rel_posix_path(candidate)
        if safe:
            if (
                not candidate
                or candidate.startswith("/")
                or "\\" in candidate
                or "\n" in candidate
                or "\r" in candidate
                or "\x00" in candidate
                or ".." in candidate.split("/")
            ):
                raise RuntimeError(f"is_safe_rel_posix_path accepted unsafe path: {candidate!r}")

        is_legacy_rnd_watch_id(candidate)
        leading_licence_id(candidate)

        try:
            rel = blob_rel(candidate)
        except RndDataError:
            rel = None
        if rel is not None:
            if not rel.startswith("blobs/") or "\n" in rel or len(rel) != 73:
                raise RuntimeError(f"blob_rel returned invalid path: {rel!r}")


def _exercise_json_and_schema(text: str) -> None:
    # Single JSON document and JSONL lines
    candidates = [text]
    lines = text.splitlines()
    if len(lines) > 1:
        candidates.extend(lines[:8])

    for chunk in candidates:
        try:
            parsed: Any = json.loads(chunk)
        except ValueError:
            continue

        problems = validate_document(parsed)
        if not isinstance(problems, list) or not all(isinstance(p, str) for p in problems):
            raise RuntimeError("validate_document must return list[str]")

        # Check redaction invariant on synthetic private hash / unsafe path if manifest-like
        if isinstance(parsed, dict) and isinstance(parsed.get("files"), list):
            for entry in parsed["files"]:
                if isinstance(entry, dict) and entry.get("visibility") == "private":
                    sha = entry.get("sha256")
                    if isinstance(sha, str) and len(sha) >= 16 and sha in "\n".join(problems):
                        raise RuntimeError("validate_document leaked private sha256 in problems")


def _exercise_disk_and_store(data: bytes, text: str) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        raw_file = base / "candidate.json"
        raw_file.write_bytes(data)

        schema_id, problems = validate_file(raw_file)
        if schema_id is not None and not isinstance(schema_id, str):
            raise RuntimeError("validate_file returned non-str schema_id")
        if not isinstance(problems, list):
            raise RuntimeError("validate_file returned non-list problems")

        # Exercise Store on raw bytes as store.json and runs/<id>/manifest.json
        store_dir = base / "store"
        run_dir = store_dir / "runs" / "fuzz-run"
        run_dir.mkdir(parents=True, exist_ok=True)
        (store_dir / "store.json").write_bytes(data)
        (run_dir / "manifest.json").write_bytes(data)

        try:
            store = Store(store_dir)
            store.store_manifest()
            store.manifest_ids()
            store.runs()
            store.licence_identifiers()
            store.where(text[:64] if text else "outcome.json")
            store.manifest("fuzz-run")
        except RndDataError:
            pass


def _exercise_cli(text: str) -> None:
    line = text.splitlines()[0][:256] if text else ""
    try:
        tokens = shlex.split(line)[:6]
    except ValueError:
        return

    out_buf = io.StringIO()
    err_buf = io.StringIO()
    with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
        try:
            _CLI_PARSER.parse_args(tokens)
        except SystemExit:
            pass
        code = cli_main(tokens)
    if not isinstance(code, int):
        raise RuntimeError(f"cli_main returned non-int exit code: {code!r}")
    if "Traceback" in out_buf.getvalue() or "Traceback" in err_buf.getvalue():
        raise RuntimeError("cli_main emitted an unhandled traceback")


def TestOneInput(data: bytes) -> None:
    """Single-input Atheris fuzz target for rnd-data."""
    if not data or len(data) > _MAX_INPUT_BYTES:
        return

    text = data.decode("utf-8", errors="replace")
    _exercise_helpers(text)
    _exercise_json_and_schema(text)
    _exercise_disk_and_store(data, text)
    _exercise_cli(text)


def main(argv: list[str] | None = None) -> int:  # pragma: no cover
    if atheris is None:
        raise RuntimeError("atheris is required to run the continuous fuzzer (Linux/libFuzzer).")
    atheris.Setup(sys.argv if argv is None else argv, TestOneInput)
    atheris.Fuzz()
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

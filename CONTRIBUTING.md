# Contributing to rnd-data

Thank you for contributing to **rnd-data** (`mcp-tool-shop-org/rnd-data`).

## Development Setup

`rnd-data` requires Python 3.10+ (with Python 3.12+ in CI) and uses
[uv](https://docs.astral.sh/uv/) with a committed `uv.lock`:

```bash
git clone https://github.com/mcp-tool-shop-org/rnd-data.git
cd rnd-data
uv sync --locked --extra dev --group verify
```

For the Astro/Starlight landing and handbook site under `site/` (Node.js 22+):

```bash
cd site
npm ci
npm run build
```

## Running Tests & Verification

Run the CPU-only test suite with warnings treated as errors (90% line+branch coverage floor):

```bash
uv run --no-sync pytest -W error --cov=rnd_data --cov-report=term-missing --cov-fail-under=90
```

Run the public manifest and private-file verification script:

```bash
uv run --no-sync bash verify.sh
```

## Linting, Dependency Audits, and Repository Map

Run Ruff, OSV vulnerability audits, and the Atlas repository map check before opening a pull request:

```bash
uv run --no-sync ruff check src tests fuzz
uv run --no-sync pip-audit -s osv --strict --progress-spinner off .
uv run --no-sync pip-audit -s osv --skip-editable --progress-spinner off
cd site && npm audit --audit-level=high
```

Whenever tracked directories or top-level files are added, renamed, or removed,
update and verify the committed Atlas repository map:

```bash
npx --yes @dogfood-lab/atlas@1.28.0 map
npx --yes @dogfood-lab/atlas@1.28.0 check
```

## Fuzzing

An Atheris fuzz harness lives at `fuzz/fuzz_rnd_data.py`, exercising JSONL/JSON
parsing, `validate_document`, `validate_file`, `is_safe_rel_posix_path`,
`is_legacy_rnd_watch_id`, `leading_licence_id`, `blob_rel`, `Store` manifest/query
methods, and CLI argument parsing without network or GPU access.

A deterministic seed, malformed-input, and random-byte corpus runs under `pytest`
on every platform without requiring a native `atheris` wheel:

```bash
uv run --no-sync pytest tests/test_fuzz_corpus.py --no-cov -W error
```

On Linux with `atheris` installed, run continuous coverage-guided fuzzing directly:

```bash
python fuzz/fuzz_rnd_data.py -max_total_time=60
```

## Pull Request Workflow

1. Create a focused branch from `main`.
2. Never commit private files, private file hashes, credentials, tokens, or home/machine paths.
3. Keep every GitHub Actions `uses:` reference pinned to a 40-character commit SHA with a `# vX.Y.Z` comment.
4. Ensure `ruff check src tests fuzz`, `pytest -W error`, `bash verify.sh`, and `npx --yes @dogfood-lab/atlas@1.28.0 check` all pass.
5. Open a pull request against `main` with a clear summary of what changed and why.

For security vulnerabilities, do **not** open a public issue; follow the private
disclosure instructions in [SECURITY.md](SECURITY.md).

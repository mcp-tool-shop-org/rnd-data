# rnd-data: how it works

Mapped at 2026-12-29 from commit e167a01 by Atlas 1.28.0.

## What this is

The raw data behind the studio's research: every run's receipts and outputs, with a manifest per run (rnd-data-run/v1) that pins each file by SHA-256, plus its MIT read-only Python package under src/. (written by a person)

7 parts, in shell (81 files), Python (76 files), Astro (2 files), CSS (2 files), JavaScript (2 files), TypeScript (2 files) and Rust (1 file). Work enters through 6 doors; CI and Release each reach 4 parts, and CI is followed because a pull request goes through it. It publishes to PyPI. It deploys a site to GitHub Pages. People run rnd-data.

## What changed since 2026-12-29 (478db09)

- CI now also runs tests/test_contract_parity.py.
- 1 file added and 5 changed content, across 4 parts.

## What comes in

1. **CI.** On a pull request to main; on a push to main touching 16 paths; or by hand. Runs src/rnd_data/cli.py, tests/ and verify.sh; checks fuzz/ and src/.
2. **Release.** When a tag matching `v*` is pushed; or by hand. Runs src/rnd_data/__init__.py, tests/ and verify.sh; checks fuzz/ and src/.
3. **Deploy site to GitHub Pages.** On a pull request to main touching 2 paths; on a push to main touching 2 paths; or by hand. Runs site/scripts/verify-site.mjs, site/astro.config.mjs and site/src/.
4. **OpenSSF Scorecard.** On a `branch_protection_rule` event; on a schedule (`23 1 * * 1`), Monday at 01:23 UTC; or by hand. Runs no file this map can see.
5. **Verifier Freshness.** On a schedule (`17 3 * * 1`), Monday at 03:17 UTC; or by hand. Runs no file this map can see.
6. **rnd-data** (a command people run). Runs src/rnd_data/cli.py.

## What happens through CI

1. The workflow runs verify.sh in the repository root, src/rnd_data/cli.py in src and tests/ in tests; it checks fuzz/ in fuzz and src/ in src.
   1. Inside tests/test_contract_parity.py, `test_fresh_ingest_tree_outputs_validate_under_both_verifiers` does, in order: `Store` (src), `validate_document`, `validate_file` and `manifest` (Store).

## Who reads the results

CI writes nothing this map can see.

## The other doors

**Release** runs src/rnd_data/__init__.py, tests/ and verify.sh, checks fuzz/ and src/, publishes to PyPI, creates a GitHub release, and uploads release-assets/* and files named at run time to the release.

**Deploy site to GitHub Pages** runs site/scripts/verify-site.mjs, site/astro.config.mjs and site/src/, and deploys the site on a push to main or by hand.

**OpenSSF Scorecard** runs no file this map can see and uploads a SARIF report to code scanning.

**Verifier Freshness** runs no file this map can see.

**rnd-data** (a command people run) runs src/rnd_data/cli.py.

## What breaks what

- **src** is imported by 1 part (fuzz), and by 1 more only from tests; it sits on the path of 3 doors.
- **fuzz** is imported only from tests, by 1 part (tests), and sits on the path of 2 doors.
- **the repository root** is imported by no other part and sits on the path of 2 doors.
- **tests** is imported by no other part and sits on the path of 2 doors.

## What tends to change together

- **src/rnd_data/schema.py** and **src/rnd_data/store.py** changed together in 5 of 6 commits, inside the src part.

Confidence is low: fewer than 25 source files reach 10 revisions in the window.

Window: 180 days; a pair counts from 3 shared commits, since 1 source file reaches 10 revisions; the floor rises to 10 when 25 do.

## What no test touches

Every code part is imported by at least one test.

## Written but never read

No place this map can see is written, so none goes unread.

## Helpers that look duplicated

No two parts export a helper that looks alike.

## Generated, never hand-edited

Nothing in this repository writes to a tracked place this map can see.

## Hand-authored

People write .github/, the repository root and site/. The data in runs/ is written by no code this map names; 84 writes with paths built at run time may land here.

## Where to start

.github/workflows/ci.yml → src/rnd_data/cli.py → src/rnd_data/__init__.py → src/rnd_data/store.py → src/rnd_data/schema.py

Read those in order to follow one pull request end to end.

## What this map cannot see

- 14 imports could not be resolved: `runs/receipts--colab--rung-prestep-muse-20261019--try5/files/prestep_fit_tokenizer.py` imports `pin_window`, which is no module on its import path and no declared dependency; `runs/receipts--colab--rung-prestep-muse-20261019--try5/files/rung_prestep_muse.py` imports `pin_window`, which is no module on its import path and no declared dependency; `runs/receipts--colab--rung-prestep-muse-20261019/files/derive_allow.py` imports `pin_window`, which is no module on its import path and no declared dependency; and 11 more.
- 84 writes and 144 reads use paths built at run time and are not named here.
- 8 writes and 105 reads go to a path their caller passes, not to this repository.
- 2 reads go to the directory the command is run in or a path their caller passes, not to this repository.
- 1 read goes to the directory the command is run in (store.json), not to this repository.
- Statistics confidence is low: fewer than 25 source files reach 10 revisions in the window.

Regenerate with `npx --yes @dogfood-lab/atlas map`.

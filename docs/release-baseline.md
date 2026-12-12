# Release verification

## December 12, 2026

The running package matches the sources captured in `e37d326`. This is a retrospective
source match. The VPS marker `37a624a` predates the deployed code. The running package
and the new development candidate both expect `0023_ticket_prices`.

| Role | Git source | SHA-256 of wheel |
|---|---|---|
| Running package and rollback copy | `e37d326533633672b30da0c675e2a885c9dc0196` | `ec5f4bdaed50bc0c006adf452c9927aa8f9f53d1b5bba61f3a911751da3b163b` |
| Development candidate | `2f41032c34c6059d21428b9df5d2c4b9517b4e48` | `69f557121d73a9d1ea085dc67e81795ecad306d3e901b9e6ba1796fdec2ff118` |

Both wheels are called `warsaw_cinema_aggregator-0.1.0-py3-none-any.whl`.
Use the digest to select an artifact. The existing local wheel in `dist/` is older.
The verified original is retained locally under `artifacts/rollback/ec5f4bdaed50/`.
The candidate and manifest are under `artifacts/candidates/2f41032/`. These are
ignored files. A fresh clone contains the sources and this digest record.

### Evidence

- The original wheel digest matched the installed distribution's recorded digest.
  All 113 application files matched the installed package and the baseline rebuild
  after normalizing Python line endings. The rebuilt archive differed in line
  endings and generated RECORD entries. Of 27 deployed unit files compared with
  the initial workspace, 26 matched after line-ending normalization and the offsite
  backup service differed only in trailing whitespace. This comparison excludes
  systemd drop-ins and private runtime configuration.
- The candidate separates the film payload helper from the group loop, cleans up
  imports and formatting, and pins LF for packaged Python. Migration statements
  have identical parsed Python syntax trees. Two fresh candidate builds produced
  the same digest. The manifest tool rejected the original wheel against the new ref.
- Windows Python 3.13 clean checkout at `9e95c3e` passed 705 offline tests, both
  Ruff checks and strict mypy on 82 files. The subsequent packaging commit added
  the wheel verification step and left application source unchanged. The clean
  candidate installed outside the checkout and migrated a new database. A separate
  empty 0017 database upgraded to 0023 twice with integrity OK and no foreign key
  violations. No live database migration or production rollback was performed.
- Current source scan passed. A separate offline scan covered 440 changed blobs
  from the previously unpushed history. These scans do not verify historical
  credential rotation. See [repository preparation](repository-preparation.md).
- The [first hosted run](https://github.com/kszat99/warsaw-cinema-aggregator/actions/runs/49032092292)
  caught an import failure with the pytest console entry point on Linux. It was
  reproduced locally and fixed in `7cf810c` by setting the pytest search path.
  All 18 tests in the affected file passed via that entry point in a fresh checkout.
  Check the [branch runs](https://github.com/kszat99/warsaw-cinema-aggregator/actions/workflows/ci.yml?query=branch%3Acodex%2Fserver-app)
  for Linux 3.12/3.13, Windows 3.13, secrets and dependency advisories.

### Before a production rollout

The candidate lock updates certifi 2026.7.22 to 2026.11.20 and soupsieve 2.10 to
4.1.5. The repeated hash-checked audit including optional transport reported no
known findings. The VPS still runs the earlier versions. The guarded updater uses
`--no-deps`, so a wheel-only deployment would leave those packages unchanged.
Stage and verify the locked environment separately, preserving the existing optional
transport choice, before scheduling a production change. Retain the previous
environment, wheel and consistent database backup together for rollback.

Track the Pydantic class configuration and JSON encoder deprecations and the
Starlette test client transport transition. The socket-blocking warning comes from
the intentional network isolation test.

## Repeat for each candidate

Use a clean checkout with both Git revisions available, the pinned uv version
and the reviewed previous wheel. Run the normal CI checks and then run these
commands from the repository root. Supply the previous ref and wheel as
PowerShell variables. Use a new output directory for each build.

```powershell
uv sync --locked
uv run --locked python scripts/check_wheel.py
$commit = git rev-parse HEAD
$out = "artifacts/candidates/$commit"
uv build --wheel --out-dir $out
$wheel = (Get-Item "$out/*.whl").FullName
$record = uv run --locked python scripts/release_manifest.py --ref $commit --wheel $wheel --rollback-ref $previousRef --rollback-wheel $previousWheel
if ($LASTEXITCODE -ne 0) { throw "Release verification failed" }
$record | Set-Content "$out/manifest.json" -Encoding utf8
```

Stop on any failed check. Retain the manifest and exact wheels in durable release
storage. The manifest records source equality, schema, lock and file hashes.
Verify installed dependencies separately. Record the actual deployment outcome,
rollback snapshot and readiness evidence after a successful rollout.

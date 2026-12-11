# mock-harbor-harbor-task

A local, self-contained mock of a Harbour task repository for a Payments +
GST invoicing and accounting feature. It is meant to be rehearsed end to end
before applying the same workflow to a private repository.

The seeded task is realistic rather than empty: invoices, GST, partial
payments, idempotency, refunds, gateway fees, allocation, double-entry
posting, and batch reconciliation already work. One blocker remains: an
unbacked payment surplus is silently accepted. The task is to reject it
without breaking anything else, in both the API/service path and the batch/CLI
path.

## Layout

```text
app/                                  working copy of the simulated codebase
task/
  instruction.md                      teammate-style request
  task.toml                           Harbour metadata
  environment/
    Dockerfile                        python:3.12-slim image, pytest + ruff
    GUIDELINES.md                     copied to /app/GUIDELINES.md
    repo/                             pristine baseline copied to /app
  solution/                           reference fix + regression tests
  solution_alt/                       different internal approach, still valid
  solution_wrong/wrong_overpayment/   tolerance bug lets 0.05 surplus through
  solution_wrong/wrong_batch_gap/     service fixed, batch still lenient
  tests/
    rubric.toml                       8 blocker criteria
    baseline.toml / baseline.json     expected 7 pass / 1 fail
    helpers.py                        shared scenario helpers
    criteria/test_s01..test_s08.py    one criterion per file
run_local_harbor_sim.py               Docker/Harbour-style verification workflow
run_8_scenarios.sh                    thin wrapper around the simulator
```

## What passes

| Agent | Expected result |
| --- | --- |
| `baseline` / `nop` | 7 of 8, `s08_overpayment_guard` fails |
| `oracle` | 8 of 8, score `1.000` |
| `solution_alt` | 8 of 8, score `1.000` |
| `wrong_overpayment` | `s08_overpayment_guard` fails |
| `wrong_batch_gap` | `s08_overpayment_guard` fails |

The baseline failure is deliberate: without a credit policy, settling `110.05`
against a `110.00` invoice must raise or be rejected, and must leave no
payment, allocation, or journal entry behind.

## Run locally (no Harbour, no Docker)

```bash
python run_local_harbor_sim.py
```

That copies the pristine repository to a scratch directory, runs the eight
criteria, and prints a scenario table. To check every variant:

```bash
python run_local_harbor_sim.py --all
python run_local_harbor_sim.py --check-patches
```

With the shell wrapper:

```bash
./run_8_scenarios.sh
./run_8_scenarios.sh --all
```

On Windows PowerShell:

```powershell
py run_local_harbor_sim.py
py run_local_harbor_sim.py --all
```

### Direct pytest run against the working copy

```bash
MOCK_REPO_ROOT="$PWD/app" python -m pytest task/tests/criteria -v
```

PowerShell:

```powershell
$env:MOCK_REPO_ROOT = (Resolve-Path app).Path
py -m pytest task\tests\criteria -v
```

The baseline reports `7 passed, 1 failed` with the failure in
`test_s08_overpayment_guard.py`.

## Run the eight scenarios in a fresh Docker container

Build the task image from the environment context:

```bash
docker build -t mock-task task/environment
```

Run the suite inside a fresh container, mounting only the verifier tests at
runtime (they are never copied into the image):

```bash
docker run --rm \
  -v "$PWD/task/tests:/tests:ro" \
  -e PYTHONDONTWRITEBYTECODE=1 \
  mock-task \
  python -m pytest /tests/criteria -v -p no:cacheprovider
```

The container reports the same `7 passed, 1 failed` baseline result.

To run a variant inside Docker through the simulator:

```bash
python run_local_harbor_sim.py --mode docker --agent oracle
python run_local_harbor_sim.py --mode docker --all
```

PowerShell mount syntax:

```powershell
docker run --rm -v "${PWD}\task\tests:/tests:ro" `
  -e PYTHONDONTWRITEBYTECODE=1 mock-task `
  python -m pytest /tests/criteria -v -p no:cacheprovider
```

## Harbour commands

When the Harbour CLI is installed and `task/` is the task directory:

```bash
harbor run --local -e docker -p task --agent oracle
harbor run --local -e docker -p task --agent nop
```

Expected: `oracle` scores `1.0`; `nop` leaves the seeded blocker failing.

## Apply a solution by hand

Every patch applies to a clean copy of `task/environment/repo` with `git apply`
and creates no conflict or backup files:

```bash
cd task/environment/repo
git apply --check ../../solution/change.patch
git apply ../../solution/change.patch
```

Inside the task image the solve scripts use `TARGET_DIR=/app` by default:

```bash
TARGET_DIR=/app bash /task/solution/solve.sh
```

## Notes

- Money is `Decimal` throughout; GST is 10% by default and rounded per line.
- Payment allocation order is due date, then issue date, then invoice id.
- Gateway arithmetic is `gross = net + fee`, and every journal entry balances.
- The batch and CLI paths call the same service as the API; they do not own
  separate accounting rules.
- Patches include regression tests, so the solved project test suite grows
  from 21 to 23-24 passing tests depending on the variant.

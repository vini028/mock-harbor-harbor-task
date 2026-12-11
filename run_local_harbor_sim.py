#!/usr/bin/env python3
"""Local Harbour-style runner for the GST payment hardening task.

The script reproduces the workflow a Harbour verifier performs:

1. copy the pristine environment repository to a scratch directory,
2. apply the selected solution patch with ``git apply``,
3. run the eight rubric criteria against that scratch copy,
4. score the rubric and compare the outcome with the expected baseline.

It needs no Harbour installation and no Docker by default. Pass ``--mode
docker`` to build the task image and run the same criteria inside a fresh
container.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = ROOT / "task" / "environment" / "repo"
TESTS = ROOT / "task" / "tests"
RUBRIC = TESTS / "rubric.toml"
BASELINE_JSON = TESTS / "baseline.json"
DOCKER_IMAGE = "mock-harbor-task"

VARIANTS = {
    "baseline": None,
    "nop": None,
    "oracle": ROOT / "task" / "solution" / "change.patch",
    "solution_alt": ROOT / "task" / "solution_alt" / "change.patch",
    "wrong_overpayment": ROOT
    / "task"
    / "solution_wrong"
    / "wrong_overpayment"
    / "change.patch",
    "wrong_batch_gap": ROOT
    / "task"
    / "solution_wrong"
    / "wrong_batch_gap"
    / "change.patch",
}

EXPECTED = {
    "baseline": {"passing": 7, "failing": {"s08_overpayment_guard"}},
    "nop": {"passing": 7, "failing": {"s08_overpayment_guard"}},
    "oracle": {"passing": 8, "failing": set()},
    "solution_alt": {"passing": 8, "failing": set()},
    "wrong_overpayment": {"passing": 7, "failing": {"s08_overpayment_guard"}},
    "wrong_batch_gap": {"passing": 7, "failing": {"s08_overpayment_guard"}},
}


@dataclass
class Criterion:
    id: str
    scenario: int
    title: str
    test: str
    blocker: bool
    weight: float

    @property
    def stem(self) -> str:
        return Path(self.test).stem


@dataclass
class RunResult:
    agent: str
    outcomes: dict[str, bool]
    stdout: str
    score: float

    @property
    def passed(self) -> int:
        return sum(1 for value in self.outcomes.values() if value)

    @property
    def failed(self) -> int:
        return len(self.outcomes) - self.passed


def load_criteria() -> list[Criterion]:
    data = tomllib.loads(RUBRIC.read_text(encoding="utf-8"))
    return [
        Criterion(
            id=item["id"],
            scenario=int(item["scenario"]),
            title=item["title"],
            test=item["test"],
            blocker=bool(item["blocker"]),
            weight=float(item["weight"]),
        )
        for item in data["criteria"]
    ]


def copy_repo(destination: Path) -> None:
    ignore = shutil.ignore_patterns(
        "__pycache__",
        "*.pyc",
        ".pytest_cache",
        ".ruff_cache",
        "*.egg-info",
    )
    shutil.copytree(REPO, destination, ignore=ignore)


def apply_patch(repo: Path, patch: Path) -> None:
    check = subprocess.run(
        ["git", "apply", "--check", "--whitespace=nowarn", str(patch)],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )
    if check.returncode != 0:
        raise RuntimeError(f"{patch.name} does not apply cleanly:\n{check.stderr}")
    applied = subprocess.run(
        ["git", "apply", "--whitespace=nowarn", str(patch)],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )
    if applied.returncode != 0:
        raise RuntimeError(f"{patch.name} failed to apply:\n{applied.stderr}")
    leftovers = [
        path
        for path in repo.rglob("*")
        if path.is_file() and path.suffix in {".rej", ".orig"}
    ]
    if leftovers:
        raise RuntimeError(f"patch left conflict files behind: {leftovers}")


def parse_junit(xml_path: Path) -> dict[str, bool]:
    tree = ET.parse(xml_path)
    outcomes: dict[str, bool] = {}
    for case in tree.getroot().iter("testcase"):
        file_name = case.get("file") or ""
        stem = Path(file_name).stem if file_name else ""
        if not stem:
            classname = (case.get("classname") or "").split(".")[-1]
            stem = classname
        failed = any(child.tag in {"failure", "error"} for child in case)
        outcomes[stem] = not failed
    return outcomes


def run_local(agent: str, *, keep: bool = False) -> RunResult:
    workdir = Path(tempfile.mkdtemp(prefix=f"harbor-sim-{agent}-"))
    repo = workdir / "repo"
    copy_repo(repo)
    patch = VARIANTS[agent]
    if patch is not None:
        apply_patch(repo, patch)

    xml_path = workdir / "results.xml"
    env = os.environ.copy()
    env["MOCK_REPO_ROOT"] = str(repo)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONPYCACHEPREFIX"] = str(workdir / "pycache")
    command = [
        sys.executable,
        "-m",
        "pytest",
        str(TESTS / "criteria"),
        "-q",
        "--tb=short",
        "-p",
        "no:cacheprovider",
        "--junitxml",
        str(xml_path),
    ]
    completed = subprocess.run(
        command,
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    if not xml_path.exists():
        raise RuntimeError(
            f"pytest did not produce results for {agent}:\n{completed.stdout}\n{completed.stderr}"
        )

    criteria = load_criteria()
    outcomes = parse_junit(xml_path)
    ordered = {item.id: outcomes.get(item.stem, False) for item in criteria}
    score = sum(item.weight for item in criteria if ordered[item.id]) / sum(
        item.weight for item in criteria
    )

    if not keep:
        shutil.rmtree(workdir, ignore_errors=True)
    else:
        print(f"kept scratch directory: {workdir}")

    return RunResult(
        agent=agent, outcomes=ordered, stdout=completed.stdout, score=score
    )


def run_docker(agent: str, *, keep: bool = False) -> RunResult:
    workdir = Path(tempfile.mkdtemp(prefix=f"harbor-docker-{agent}-"))
    repo = workdir / "repo"
    out = workdir / "out"
    out.mkdir()
    copy_repo(repo)
    patch = VARIANTS[agent]
    if patch is not None:
        apply_patch(repo, patch)

    build = subprocess.run(
        ["docker", "build", "-t", DOCKER_IMAGE, str(ROOT / "task" / "environment")],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if build.returncode != 0:
        raise RuntimeError(f"docker build failed:\n{build.stderr}")

    run = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--mount",
            f"type=bind,source={repo},target=/app",
            "--mount",
            f"type=bind,source={TESTS},target=/tests,readonly",
            "--mount",
            f"type=bind,source={out},target=/out",
            "-e",
            "PYTHONDONTWRITEBYTECODE=1",
            "-w",
            "/app",
            DOCKER_IMAGE,
            "python",
            "-m",
            "pytest",
            "/tests/criteria",
            "-q",
            "--tb=short",
            "-p",
            "no:cacheprovider",
            "--junitxml",
            "/out/results.xml",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )

    xml_path = out / "results.xml"
    if not xml_path.exists():
        raise RuntimeError(
            f"container produced no results:\n{run.stdout}\n{run.stderr}"
        )

    criteria = load_criteria()
    outcomes = parse_junit(xml_path)
    ordered = {item.id: outcomes.get(item.stem, False) for item in criteria}
    score = sum(item.weight for item in criteria if ordered[item.id]) / sum(
        item.weight for item in criteria
    )

    if not keep:
        shutil.rmtree(workdir, ignore_errors=True)
    else:
        print(f"kept scratch directory: {workdir}")

    return RunResult(agent=agent, outcomes=ordered, stdout=run.stdout, score=score)


def print_report(result: RunResult, criteria: list[Criterion]) -> None:
    print()
    print(f"Agent: {result.agent}")
    print("-" * 78)
    print(f"{'#':>2}  {'Criterion':<32} {'Result':<8} Title")
    print("-" * 78)
    for item in sorted(criteria, key=lambda criterion: criterion.scenario):
        status = "PASS" if result.outcomes[item.id] else "FAIL"
        print(f"{item.scenario:>2}  {item.id:<32} {status:<8} {item.title}")
    print("-" * 78)
    print(
        f"Summary: {result.passed} passed, {result.failed} failed, "
        f"score={result.score:.3f}"
    )


def verify_expectation(result: RunResult) -> bool:
    expected = EXPECTED[result.agent]
    actual_failing = {key for key, passed in result.outcomes.items() if not passed}
    return (
        result.passed == expected["passing"] and actual_failing == expected["failing"]
    )


def check_patches(criteria: list[Criterion]) -> bool:
    """Check every patch applies to a pristine copy without conflict files."""

    ok = True
    for agent, patch in VARIANTS.items():
        if patch is None:
            continue
        workdir = Path(tempfile.mkdtemp(prefix=f"harbor-patch-{agent}-"))
        repo = workdir / "repo"
        try:
            copy_repo(repo)
            for command in (
                ["git", "init", "-q"],
                ["git", "add", "-A"],
                [
                    "git",
                    "-c",
                    "user.email=verifier@example.com",
                    "-c",
                    "user.name=Verifier",
                    "commit",
                    "-qm",
                    "baseline",
                ],
            ):
                subprocess.run(
                    command,
                    cwd=repo,
                    capture_output=True,
                    text=True,
                    check=True,
                )
            apply_patch(repo, patch)
            changed = subprocess.run(
                ["git", "status", "--porcelain"],
                cwd=repo,
                capture_output=True,
                text=True,
                check=False,
            )
            changed_text = changed.stdout.strip()
            leftovers = [
                str(path.relative_to(repo))
                for path in repo.rglob("*")
                if path.is_file() and path.suffix in {".rej", ".orig"}
            ]
            if leftovers:
                raise RuntimeError(f"conflict files: {leftovers}")
            print(
                f"patch {agent:<18} applies cleanly "
                f"({len(changed_text.splitlines())} changed paths)"
            )
        except Exception as exc:  # noqa: BLE001 - report and continue
            ok = False
            print(f"patch {agent:<18} FAILED: {exc}")
        finally:
            shutil.rmtree(workdir, ignore_errors=True)
    return ok


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--agent",
        choices=sorted(VARIANTS),
        default="baseline",
        help="solution variant to run (default: baseline)",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="run every variant and verify the expected outcomes",
    )
    parser.add_argument(
        "--mode",
        choices=["local", "docker"],
        default="local",
        help="run against the host Python or a fresh Docker container",
    )
    parser.add_argument(
        "--keep",
        action="store_true",
        help="keep the scratch directory for inspection",
    )
    parser.add_argument(
        "--check-patches",
        action="store_true",
        help="only verify that every patch applies cleanly",
    )
    args = parser.parse_args(argv)

    criteria = load_criteria()
    if args.check_patches:
        return 0 if check_patches(criteria) else 1

    agents = sorted(VARIANTS) if args.all else [args.agent]
    results: list[RunResult] = []
    for agent in agents:
        runner = run_docker if args.mode == "docker" else run_local
        result = runner(agent, keep=args.keep)
        print_report(result, criteria)
        if args.all:
            verdict = "OK" if verify_expectation(result) else "MISMATCH"
            print(f"expectation: {verdict}")
        results.append(result)

    if args.all:
        mismatches = [
            result.agent for result in results if not verify_expectation(result)
        ]
        if mismatches:
            print(f"\nFAILED expectations: {', '.join(mismatches)}")
            return 1
        print("\nAll variant expectations matched.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

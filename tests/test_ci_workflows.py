"""Regression tests for fail-closed artifact publication in CI workflows.

These tests read the real workflow files, extract the actual step ``if:``
expressions and evaluate them for publication scenarios. They do not re-encode
the workflow decision in a separate helper.
"""

from __future__ import annotations

import re
import subprocess
from os import environ
from pathlib import Path
from textwrap import dedent

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
WORKFLOW_DIR = REPO_ROOT / ".github" / "workflows"


def load_workflow(name: str) -> str:
    return (WORKFLOW_DIR / name).read_text(encoding="utf-8")


def parse_steps(text: str) -> dict[str, list[dict[str, str]]]:
    """Extract job steps (name/if/id/uses/run/with.*) from a workflow file."""
    jobs: dict[str, list[dict[str, str]]] = {}
    in_jobs = False
    current_job: str | None = None
    current_steps: list[dict[str, str]] | None = None
    in_with = False
    block_indent: int | None = None
    block_step: dict[str, str] | None = None
    block_lines: list[str] = []

    for raw in text.splitlines():
        indent = len(raw) - len(raw.lstrip(" "))
        if block_indent is not None:
            if not raw.strip() or indent > block_indent:
                if raw.strip():
                    block_lines.append(raw)
                continue
            assert block_step is not None
            block_step["run"] = "\n".join(block_lines)
            block_indent = None
            block_step = None
            block_lines = []

        if not raw.strip() or raw.lstrip().startswith("#"):
            continue

        stripped = raw.strip()
        if indent == 0:
            in_jobs = stripped == "jobs:"
            current_job = None
            current_steps = None
            in_with = False
            continue
        if not in_jobs:
            continue
        if indent == 2 and stripped.endswith(":"):
            current_job = stripped[:-1]
            current_steps = None
            in_with = False
            continue
        if current_job is not None and indent == 4 and stripped == "steps:":
            current_steps = []
            jobs[current_job] = current_steps
            continue
        if current_steps is None:
            continue
        if indent == 6 and stripped.startswith("- "):
            current_steps.append({})
            in_with = False
            item = stripped[2:]
            key, sep, value = item.partition(":")
            if sep:
                current_steps[-1][key.strip()] = value.strip()
            continue
        if indent == 8 and current_steps:
            key, sep, value = stripped.partition(":")
            if not sep:
                continue
            key = key.strip()
            value = value.strip()
            current_steps[-1][key] = value
            in_with = key == "with" and not value
            if value in {"|", ">", "|-", ">-"}:
                block_indent = indent
                block_step = current_steps[-1]
                block_lines = []
            continue
        if indent == 10 and current_steps and in_with:
            key, sep, value = stripped.partition(":")
            if sep:
                current_steps[-1][f"with.{key.strip()}"] = value.strip()

    if block_indent is not None and block_step is not None:
        block_step["run"] = "\n".join(block_lines)
    return jobs


TOKEN_RE = re.compile(
    r"\s*(?:(?P<string>'[^']*'|\"[^\"]*\")"
    r"|(?P<number>\d+)"
    r"|(?P<op>==|!=|&&|\|\||!|\(|\)|,)"
    r"|(?P<name>[A-Za-z_][A-Za-z0-9_-]*(?:\.[A-Za-z_][A-Za-z0-9_-]*)*))"
)


def tokenize(expression: str) -> list[tuple[str, object]]:
    tokens: list[tuple[str, object]] = []
    pos = 0
    while pos < len(expression):
        match = TOKEN_RE.match(expression, pos)
        if match is None:
            raise ValueError(f"unsupported expression near {expression[pos:]!r}")
        pos = match.end()
        if match.group("string") is not None:
            tokens.append(("string", match.group("string")[1:-1]))
        elif match.group("number") is not None:
            tokens.append(("number", int(match.group("number"))))
        elif match.group("op") is not None:
            tokens.append(("op", match.group("op")))
        else:
            tokens.append(("name", match.group("name")))
    return tokens


class Expression:
    """Evaluate the GitHub expression subset used by the workflow gates."""

    def __init__(self, tokens: list[tuple[str, object]], context: dict[str, object]):
        self.tokens = tokens
        self.pos = 0
        self.context = context

    def parse(self) -> object:
        value = self.parse_or()
        if self.pos != len(self.tokens):
            raise ValueError("trailing tokens")
        return value

    def peek(self) -> tuple[str | None, object]:
        if self.pos < len(self.tokens):
            return self.tokens[self.pos]
        return (None, None)

    def take(self) -> tuple[str | None, object]:
        token = self.peek()
        self.pos += 1
        return token

    def expect_op(self, op: str) -> None:
        kind, value = self.take()
        if kind != "op" or value != op:
            raise ValueError(f"expected {op}")

    def parse_or(self) -> object:
        value = self.parse_and()
        while self.peek() == ("op", "||"):
            self.take()
            right = self.parse_and()
            value = bool(value) or bool(right)
        return value

    def parse_and(self) -> object:
        value = self.parse_comparison()
        while self.peek() == ("op", "&&"):
            self.take()
            right = self.parse_comparison()
            value = bool(value) and bool(right)
        return value

    def parse_comparison(self) -> object:
        left = self.parse_unary()
        if self.peek() in (("op", "=="), ("op", "!=")):
            op = self.take()[1]
            right = self.parse_unary()
            return left == right if op == "==" else left != right
        return left

    def parse_unary(self) -> object:
        if self.peek() == ("op", "!"):
            self.take()
            return not self.parse_unary()
        return self.parse_primary()

    def parse_primary(self) -> object:
        kind, value = self.take()
        if kind == "op" and value == "(":
            result = self.parse_or()
            self.expect_op(")")
            return result
        if kind in {"string", "number"}:
            return value
        if kind == "name":
            name = str(value)
            if self.peek() == ("op", "("):
                self.take()
                args = []
                if self.peek() != ("op", ")"):
                    args.append(self.parse_or())
                    while self.peek() == ("op", ","):
                        self.take()
                        args.append(self.parse_or())
                self.expect_op(")")
                return self.call(name, args)
            return self.lookup(name)
        raise ValueError(f"unexpected token {kind}:{value}")

    def call(self, name: str, args: list[object]) -> object:
        if name == "always":
            return True
        if name == "success":
            return bool(self.context.get("success", False))
        if name == "failure":
            return bool(self.context.get("failure", False))
        if name == "cancelled":
            return bool(self.context.get("cancelled", False))
        raise ValueError(f"unsupported function {name}")

    def lookup(self, name: str) -> object:
        parts = name.split(".")
        if len(parts) == 3 and parts[0] == "steps" and parts[2] in {"outcome", "conclusion"}:
            steps = self.context.get("steps", {})
            assert isinstance(steps, dict)
            step = steps.get(parts[1], {})
            assert isinstance(step, dict)
            return step.get(parts[2], "")
        raise ValueError(f"unsupported context value {name}")


def evaluate(expression: str, **context: object) -> object:
    return Expression(tokenize(expression), context).parse()


GATE_RE = re.compile(r"steps\.([A-Za-z0-9_-]+)\.outcome\s*==\s*'success'")


def upload_step(workflow: str, artifact: str) -> tuple[list[dict[str, str]], dict[str, str]]:
    for steps in parse_steps(load_workflow(workflow)).values():
        for step in steps:
            if (
                step.get("uses") == "actions/upload-artifact@v4"
                and step.get("with.name") == artifact
            ):
                return steps, step
    raise AssertionError(f"upload step for {artifact!r} not found in {workflow}")


def audit_step(steps: list[dict[str, str]], upload: dict[str, str]) -> dict[str, str]:
    match = GATE_RE.search(upload.get("if", ""))
    assert match, f"upload condition has no explicit audit gate: {upload.get('if')!r}"
    matches = [step for step in steps if step.get("id") == match.group(1)]
    assert len(matches) == 1, f"expected one audit step with id {match.group(1)!r}"
    return matches[0]


def audited_path(step: dict[str, str]) -> str:
    match = re.search(r"--path\s+(\S+)", step.get("run", ""))
    assert match, "audit step does not name an explicit path"
    return match.group(1)


UPLOADS = [
    ("dataset-revalidation.yml", "dataset-revalidation"),
]


@pytest.mark.parametrize(("workflow", "artifact"), UPLOADS)
def test_upload_requires_explicit_successful_audit(workflow: str, artifact: str) -> None:
    _, upload = upload_step(workflow, artifact)
    condition = upload["if"]
    assert "always()" in condition
    assert "!cancelled()" in condition
    assert GATE_RE.search(condition)


@pytest.mark.parametrize(("workflow", "artifact"), UPLOADS)
def test_audit_targets_exact_upload_path(workflow: str, artifact: str) -> None:
    steps, upload = upload_step(workflow, artifact)
    audit = audit_step(steps, upload)
    assert audited_path(audit) == upload["with.path"]
    assert audit.get("if") == "always()"


@pytest.mark.parametrize(("workflow", "artifact"), UPLOADS)
def test_audit_immediately_precedes_upload(workflow: str, artifact: str) -> None:
    steps, upload = upload_step(workflow, artifact)
    audit = audit_step(steps, upload)
    upload_index = next(index for index, step in enumerate(steps) if step is upload)
    audit_index = next(index for index, step in enumerate(steps) if step is audit)
    assert upload_index == audit_index + 1


def test_gate_c_upload_is_xml_free_and_strictly_audited() -> None:
    workflow = load_workflow("dataset-revalidation.yml")
    assert ".xml" not in workflow.lower()
    steps, upload = upload_step("dataset-revalidation.yml", "dataset-revalidation")
    audit = audit_step(steps, upload)
    assert "--publication" in audit["run"]
    assert audited_path(audit) == upload["with.path"]
    assert upload["with.path"] == "reports/r1-dataset-revalidation"


def test_ordinary_ci_does_not_publish_junit_or_raw_pytest_logs() -> None:
    workflow = load_workflow("ci.yml")
    assert "junit" not in workflow.lower()
    assert "sanitize_ci_artifact.py" not in workflow
    assert "actions/upload-artifact@" not in workflow
    assert "cat /tmp/project-pytest.log" not in workflow
    assert "cat /tmp/resource-guard-pytest.log" not in workflow


def test_ordinary_ci_preserves_required_checks_and_failure_propagation() -> None:
    steps = parse_steps(load_workflow("ci.yml"))["test"]
    ruff = next(step for step in steps if step.get("name") == "Ruff")
    project = next(step for step in steps if step.get("name") == "Project pytest suite")
    resource_guard = next(step for step in steps if step.get("id") == "resource-guard-tests")
    assert ruff["run"] == "uv run ruff check ."
    assert project["if"] == "always() && !cancelled()"
    assert "uv run pytest -q" in project["run"]
    assert "> /tmp/project-pytest.log 2>&1" in project["run"]
    assert "--junitxml" not in project["run"]
    assert resource_guard["if"] == "always() && !cancelled()"
    assert "PYTHONPATH=tools/resource-guard uv run pytest -q tools/resource-guard/tests" in (
        resource_guard["run"]
    )
    assert "> /tmp/resource-guard-pytest.log 2>&1" in resource_guard["run"]
    assert "--junitxml" not in resource_guard["run"]
    assert "|| true" not in project["run"] + resource_guard["run"]
    assert next(
        step
        for step in steps
        if "generate --family all --profile smoke" in step.get("run", "")
    )
    assert next(
        step
        for step in steps
        if "validate --input reports/r1-t4/dataset" in step.get("run", "")
    )
    assert next(step for step in steps if "privacy_audit.py --tracked" in step.get("run", ""))


@pytest.mark.parametrize(
    ("step_name", "log_path"),
    [
        ("Project pytest suite", "/tmp/project-pytest.log"),
        ("Resource Guard tests (separate suite)", "/tmp/resource-guard-pytest.log"),
    ],
)
def test_pytest_failure_propagates_without_exposing_raw_output(
    tmp_path: Path, step_name: str, log_path: str
) -> None:
    steps = parse_steps(load_workflow("ci.yml"))["test"]
    step = next(step for step in steps if step.get("name") == step_name)
    executable_dir = tmp_path / "bin"
    executable_dir.mkdir()
    fake_uv = executable_dir / "uv"
    fake_uv.write_text(
        "#!/bin/sh\n"
        "printf 'synthetic private diagnostic\\n'\n"
        "printf 'synthetic private stderr\\n' >&2\n"
        "exit 17\n",
        encoding="utf-8",
    )
    fake_uv.chmod(0o755)
    log_file = tmp_path / "pytest.log"
    command = step["run"].replace(log_path, str(log_file))
    result = subprocess.run(
        ["bash", "-e", "-c", dedent(command)],
        env={**environ, "PATH": f"{executable_dir}:{environ.get('PATH', '')}"},
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )
    assert result.returncode == 17
    assert result.stdout == result.stderr == ""
    logged = log_file.read_text(encoding="utf-8")
    assert "synthetic private diagnostic" in logged
    assert "synthetic private stderr" in logged


def test_resource_guard_annotation_uses_only_fixed_failure_message(tmp_path: Path) -> None:
    steps = parse_steps(load_workflow("ci.yml"))["test"]
    summary = tmp_path / "summary"
    summary.touch()

    test_step = next(step for step in steps if step.get("id") == "resource-guard-tests")
    assert test_step["run"].strip().endswith("> /tmp/resource-guard-pytest.log 2>&1")
    assert "--junitxml" not in test_step["run"]
    annotation = next(
        step for step in steps if step.get("name") == "Annotate Resource Guard failure"
    )
    assert steps.index(test_step) < steps.index(annotation)
    for outcome in ("failure", "success", "skipped", "cancelled"):
        assert evaluate(annotation["if"], steps={test_step["id"]: {"outcome": outcome}}) is (
            outcome == "failure"
        )

    result = subprocess.run(
        ["bash", "-e", "-c", dedent(annotation["run"])],
        cwd=tmp_path,
        env={**environ, "GITHUB_STEP_SUMMARY": str(summary)},
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )
    fixed = "::error title=Resource Guard tests::One or more tests failed; details withheld.\n"
    if result.returncode or result.stdout != fixed or result.stderr or summary.stat().st_size:
        pytest.fail("Resource Guard annotation produced unexpected output", pytrace=False)
    assert "/tmp/resource-guard-pytest.log" not in annotation["run"]


@pytest.mark.parametrize("workflow", ["ci.yml", "dataset-revalidation.yml"])
def test_workflows_do_not_use_continue_on_error(workflow: str) -> None:
    assert "continue-on-error" not in load_workflow(workflow)


@pytest.mark.parametrize(("workflow", "artifact"), UPLOADS)
def test_generation_failure_still_allows_safe_diagnostics(workflow: str, artifact: str) -> None:
    steps, upload = upload_step(workflow, artifact)
    gate = audit_step(steps, upload)["id"]
    allowed = evaluate(
        upload["if"],
        steps={gate: {"outcome": "success"}},
        success=False,
        failure=True,
    )
    assert allowed is True


@pytest.mark.parametrize(("workflow", "artifact"), UPLOADS)
@pytest.mark.parametrize(
    ("audit_outcome", "expected"),
    [
        ("success", True),
        ("failure", False),
        ("skipped", False),
        ("cancelled", False),
    ],
)
def test_audit_outcome_controls_publication(
    workflow: str, artifact: str, audit_outcome: str, expected: bool
) -> None:
    steps, upload = upload_step(workflow, artifact)
    gate = audit_step(steps, upload)["id"]
    allowed = evaluate(
        upload["if"],
        steps={gate: {"outcome": audit_outcome}},
        success=True,
    )
    assert allowed is expected


@pytest.mark.parametrize(("workflow", "artifact"), UPLOADS)
def test_missing_audit_outcome_blocks_publication(workflow: str, artifact: str) -> None:
    _, upload = upload_step(workflow, artifact)
    assert evaluate(upload["if"], steps={}, success=True) is False


@pytest.mark.parametrize(("workflow", "artifact"), UPLOADS)
def test_generation_and_audit_outcome_matrix(workflow: str, artifact: str) -> None:
    steps, upload = upload_step(workflow, artifact)
    gate = audit_step(steps, upload)["id"]

    def allowed(generation: str, audit: str) -> bool:
        return bool(
            evaluate(
                upload["if"],
                steps={gate: {"outcome": audit}},
                success=generation == "success",
                failure=generation != "success",
            )
        )

    assert allowed("success", "success") is True
    assert allowed("failure", "success") is True
    assert allowed("success", "failure") is False
    assert allowed("failure", "failure") is False


def test_condition_evaluator_catches_removed_gate() -> None:
    """Mutation check: the tests fail if the audit gate is weakened to always()."""
    steps, upload = upload_step("dataset-revalidation.yml", "dataset-revalidation")
    gate = audit_step(steps, upload)["id"]
    weakened = dict(upload, **{"if": "always()"})
    assert evaluate(weakened["if"], steps={gate: {"outcome": "failure"}}) is True
    assert evaluate(upload["if"], steps={gate: {"outcome": "failure"}}) is False


def test_resource_guard_diagnostics_publish_no_runner_identifiers() -> None:
    steps = parse_steps(load_workflow("ci.yml"))["test"]
    matches = [
        step for step in steps if step.get("name") == "Resource Guard environment diagnostics"
    ]
    assert len(matches) == 1
    run = matches[0].get("run", "")
    assert "scripts/ci_diagnostics.py" in run
    assert "$GITHUB_STEP_SUMMARY" in run
    for forbidden in (
        "id -u",
        "XDG_RUNTIME_DIR",
        "DBUS_SESSION_BUS_ADDRESS",
        "/run/user",
        "systemd-run",
        "systemctl",
        "ls /run/user",
        "printenv",
        "env |",
        "$GITHUB_ENV",
    ):
        assert forbidden not in run, forbidden

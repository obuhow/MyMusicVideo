"""Tests for scripts/ci_diagnostics.py (privacy-safe Resource Guard diagnostics)."""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "scripts" / "ci_diagnostics.py"


def load_module():
    spec = importlib.util.spec_from_file_location("ci_diagnostics", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


diag = load_module()


def _fake_cgroup_tree(tmp_path: Path) -> Path:
    root = tmp_path / "home" / "alice" / "cgroup"
    user_slice = root / "user.slice" / f"user-{os.getuid()}.slice"
    user_slice.mkdir(parents=True)
    (root / "cgroup.controllers").write_text("cpu memory pids\n", encoding="utf-8")
    (user_slice / "cgroup.controllers").write_text("memory pids\n", encoding="utf-8")
    return root


def test_read_controllers_filters_paths_and_identifiers(tmp_path: Path) -> None:
    path = tmp_path / "cgroup.controllers"
    path.write_text(
        "cpu memory " + "/home/" + "alice/secret user-" + "1000 " + "a" * 64 + "\n",
        encoding="utf-8",
    )
    assert diag.read_controllers(path) == ["cpu", "memory"]


def test_read_controllers_missing_file_is_unavailable(tmp_path: Path) -> None:
    assert diag.read_controllers(tmp_path / "missing") is None


def test_cgroup2_root_parses_mounts_without_publishing_path(tmp_path: Path) -> None:
    assert diag.cgroup2_root(tmp_path / "missing") is None
    plain = tmp_path / "plain"
    plain.write_text("ext4 /tmp ext4 rw 0 0\n", encoding="utf-8")
    assert diag.cgroup2_root(plain) is None
    fake_root = tmp_path / "cgroup"
    mounts = tmp_path / "mounts"
    mounts.write_text(f"cgroup2 {fake_root} cgroup2 rw 0 0\n", encoding="utf-8")
    assert diag.cgroup2_root(mounts) == fake_root


def test_collect_and_render_publish_only_safe_fields(tmp_path: Path) -> None:
    root = _fake_cgroup_tree(tmp_path)
    mounts = tmp_path / "mounts"
    mounts.write_text(f"cgroup2 {root} cgroup2 rw 0 0\n", encoding="utf-8")
    runtime_dir = "/run/user/" + str(os.getuid())

    fields = diag.collect(
        proc_mounts=mounts,
        runtime_dir=runtime_dir,
        uid=os.getuid(),
        systemd_run=False,
        manager_state="running",
    )
    output = "\n".join(diag.render(fields))

    assert "cgroup2 available: yes" in output
    assert "root controllers: cpu memory pids" in output
    assert "user slice controllers: memory pids" in output
    assert "cpu controller: available" in output
    assert "memory controller: available" in output
    assert "pids controller: available" in output
    assert "systemd-run available: no" in output
    assert "runtime directory set: yes" in output
    assert "user manager: running" in output

    assert str(root) not in output
    assert "/run/user/" not in output
    assert f"user-{os.getuid()}" not in output
    assert str(os.getuid()) not in output


def test_render_without_cgroup2_is_safe(tmp_path: Path) -> None:
    fields = diag.collect(
        proc_mounts=tmp_path / "missing",
        runtime_dir=None,
        uid=1234,
        systemd_run=False,
        manager_state="unavailable",
    )
    output = "\n".join(diag.render(fields))
    assert "cgroup2 available: no" in output
    assert "root controllers: unavailable" in output
    assert "memory controller: unavailable" in output
    assert "runtime directory set: no" in output
    assert "session bus socket: unavailable" in output
    assert str(tmp_path) not in output


def test_main_does_not_publish_environment_values(tmp_path, monkeypatch, capsys) -> None:
    root = _fake_cgroup_tree(tmp_path)
    mounts = tmp_path / "mounts"
    mounts.write_text(f"cgroup2 {root} cgroup2 rw 0 0\n", encoding="utf-8")
    monkeypatch.setenv("XDG_RUNTIME_DIR", "/run/user/4242")
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "unix:path=/run/user/4242/bus")
    monkeypatch.setattr(diag, "user_manager_state", lambda: "offline")
    monkeypatch.setattr(diag.shutil, "which", lambda _name: None)

    assert diag.main(["--proc-mounts", str(mounts)]) == 0
    output = capsys.readouterr().out

    assert "runtime directory set: yes" in output
    assert "session bus socket: unavailable" in output
    assert "user manager: offline" in output
    assert "4242" not in output
    assert "/run/user/" not in output
    assert "unix:path" not in output
    assert str(root) not in output


def test_user_manager_state_only_returns_allowlisted_values(monkeypatch) -> None:
    class Completed:
        def __init__(self, stdout: str = "", stderr: str = "") -> None:
            self.stdout = stdout
            self.stderr = stderr
            self.returncode = 1

    monkeypatch.setattr(diag.subprocess, "run", lambda *a, **k: Completed("running\n"))
    assert diag.user_manager_state() == "running"

    raw = "hostname " + "app-" + "ai " + "bus unix:path=/run/user/1000/bus\n"
    monkeypatch.setattr(diag.subprocess, "run", lambda *a, **k: Completed(raw))
    assert diag.user_manager_state() == "unknown"

    monkeypatch.setattr(diag.subprocess, "run", lambda *a, **k: Completed(stderr="Failed\n"))
    assert diag.user_manager_state() == "unknown"

    def raise_timeout(*args, **kwargs):
        raise diag.subprocess.TimeoutExpired("systemctl", 10)

    monkeypatch.setattr(diag.subprocess, "run", raise_timeout)
    assert diag.user_manager_state() == "unavailable"

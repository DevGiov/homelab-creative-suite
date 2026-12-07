import subprocess
from pathlib import Path

import pytest

import server


class Recorder:
    """Stands in for subprocess.run and records every call."""

    def __init__(self, returncode=0, stdout="", stderr=""):
        self.calls = []
        self.result = (returncode, stdout, stderr)

    def __call__(self, args, **kwargs):
        self.calls.append((args, kwargs))
        code, out, err = self.result
        return subprocess.CompletedProcess(args, code, out, err)


@pytest.fixture
def recorder(monkeypatch):
    rec = Recorder(stdout="ok")
    monkeypatch.setattr(server.subprocess, "run", rec)
    return rec


def assert_no_shell(rec):
    assert rec.calls, "expected at least one subprocess call"
    for args, kwargs in rec.calls:
        assert isinstance(args, list)
        assert not kwargs.get("shell")


def test_unknown_app_is_rejected(recorder):
    result = server.app_cli("photoshop", "info")
    assert result["ok"] is False
    assert "unknown app" in result["error"]
    assert recorder.calls == []


def test_cli_action_outside_allowlist_is_rejected(recorder):
    result = server.app_cli("deckcraft", "mcp")
    assert result["ok"] is False
    assert "not allowed" in result["error"]
    assert recorder.calls == []


def test_cli_runs_binary_with_confined_args(recorder, workspace):
    result = server.app_cli("wordcraft", "convert", ["docs/a.docx", "docs/a.pdf"])
    assert result["ok"] is True
    args, kwargs = recorder.calls[0]
    assert args == [str(server.BIN_DIR / "wordcraft-cli"), "convert",
                    str(workspace / "docs" / "a.docx"), "docs/a.pdf"]
    assert kwargs["cwd"] == workspace
    assert_no_shell(recorder)


def test_cli_rejects_escaping_args_before_running(recorder, workspace):
    result = server.app_cli("gridcraft", "cat", ["/etc/shadow"])
    assert result["ok"] is False
    assert recorder.calls == []


def test_cli_timeout_is_reported(monkeypatch, workspace):
    def boom(args, **kwargs):
        raise subprocess.TimeoutExpired(args, 60)

    monkeypatch.setattr(server.subprocess, "run", boom)
    result = server.app_cli("deckcraft", "info", ["docs/a.docx"])
    assert result == {"ok": False, "error": "command timed out after 60s"}


def test_launch_rejects_file_outside_workspace_before_starting(recorder, workspace):
    result = server.session_launch("deckcraft", "/etc/passwd")
    assert result["ok"] is False
    assert recorder.calls == []


def test_launch_uses_systemd_without_shell(recorder, workspace, monkeypatch, tmp_path):
    from dataclasses import replace

    monkeypatch.setattr(server, "BIN_DIR", tmp_path)
    (tmp_path / "deckcraft").write_text("")
    tok = tmp_path / "deckcraft.token"
    tok.write_text("ab" * 32)
    monkeypatch.setitem(server.APPS, "deckcraft", replace(server.APPS["deckcraft"], token_file=tok))
    ports = iter([False, True])
    monkeypatch.setattr(server, "is_port_open", lambda port, host="127.0.0.1": next(ports, True))
    result = server.session_launch("deckcraft")
    assert result == {"ok": True, "app": "deckcraft", "port": 7979, "raised": True}
    assert recorder.calls[0][0] == ["systemctl", "start", "creative-app@deckcraft.service"]
    assert recorder.calls[1][0][:3] == ["xdotool", "search", "--class"]
    assert_no_shell(recorder)


def test_disabled_launch_starts_the_unit_and_waits_for_its_window(recorder, monkeypatch, tmp_path):
    monkeypatch.setattr(server, "BIN_DIR", tmp_path)
    (tmp_path / "sculptforge").write_text("")
    monkeypatch.setattr(server, "unit_state", lambda spec: "inactive")
    seen = {}

    def spy(spec, timeout=5.0):
        seen["timeout"] = timeout
        seen["cls"] = spec.window_class
        return True

    monkeypatch.setattr(server, "raise_window", spy)
    result = server.session_launch("sculptforge")
    assert result == {"ok": True, "app": "sculptforge", "port": None, "raised": True}
    assert [c[0] for c in recorder.calls] == [["systemctl", "start", "creative-app@sculptforge.service"]]
    assert seen == {"timeout": server.LAUNCH_TIMEOUT, "cls": "sculptforge"}
    assert_no_shell(recorder)


def test_disabled_launch_does_not_restart_an_active_unit(recorder, monkeypatch, tmp_path):
    monkeypatch.setattr(server, "BIN_DIR", tmp_path)
    (tmp_path / "sculptforge").write_text("")
    monkeypatch.setattr(server, "unit_state", lambda spec: "active")
    monkeypatch.setattr(server, "raise_window", lambda spec, timeout=5.0: True)
    result = server.session_launch("sculptforge")
    assert result == {"ok": True, "app": "sculptforge", "port": None, "raised": True}
    assert recorder.calls == []


def test_disabled_launch_fails_when_the_window_never_appears(recorder, monkeypatch, tmp_path):
    monkeypatch.setattr(server, "BIN_DIR", tmp_path)
    (tmp_path / "sculptforge").write_text("")
    monkeypatch.setattr(server, "unit_state", lambda spec: "inactive")
    monkeypatch.setattr(server, "raise_window", lambda spec, timeout=5.0: False)
    result = server.session_launch("sculptforge")
    assert result == {"ok": False, "error": "sculptforge started but no window appeared"}
    assert recorder.calls[0][0] == ["systemctl", "start", "creative-app@sculptforge.service"]


def test_disabled_launch_refuses_a_file_over_the_control_channel(recorder, monkeypatch, tmp_path, workspace):
    monkeypatch.setattr(server, "BIN_DIR", tmp_path)
    (tmp_path / "sculptforge").write_text("")
    result = server.session_launch("sculptforge", "docs/a.docx")
    assert result == {"ok": False, "error": "sculptforge does not support opening files over the control channel"}
    assert recorder.calls == []


def test_disabled_app_has_no_json_lines_control_channel(recorder):
    result = server.app_command("sculptforge", "doc.open")
    assert result == {
        "ok": False,
        "error": "sculptforge has no JSON-lines control channel; use app_cli('sculptforge', ...) or its native MCP",
    }
    assert server.app_control("sculptforge", "app.open")["error"] == result["error"]
    assert recorder.calls == []


def test_sculptforge_cli_runs_an_allowed_flag(recorder, workspace):
    result = server.app_cli("sculptforge", "--schema")
    assert result["ok"] is True
    assert recorder.calls[0][0][:2] == [str(server.BIN_DIR / "sculptforge-cli"), "--schema"]
    assert_no_shell(recorder)


def test_launch_of_missing_binary_fails(recorder, workspace, monkeypatch, tmp_path):
    monkeypatch.setattr(server, "BIN_DIR", tmp_path)
    result = server.session_launch("gridcraft")
    assert result["ok"] is False
    assert "not installed" in result["error"]
    assert recorder.calls == []


def test_launch_opens_file_with_declared_method(recorder, workspace, monkeypatch, tmp_path):
    monkeypatch.setattr(server, "BIN_DIR", tmp_path)
    (tmp_path / "wordcraft").write_text("")
    monkeypatch.setattr(server, "app_endpoint", lambda spec: (7981, "token"))
    monkeypatch.setattr(server, "is_port_open", lambda port, host="127.0.0.1": True)
    sent = []
    monkeypatch.setattr(server, "control_call", lambda spec, method, params=None, timeout=0: sent.append((method, params)) or {"ok": True})
    result = server.session_launch("wordcraft", "docs/a.docx")
    assert result["ok"] is True
    assert sent == [("engine.execute", {"command": "file.open", "params": {"path": str(workspace / "docs" / "a.docx")}})]


def test_stop_uses_systemd(recorder):
    server.session_stop("gridcraft")
    assert recorder.calls[0][0] == ["systemctl", "stop", "creative-app@gridcraft.service"]
    assert_no_shell(recorder)


def test_screenshot_keeps_only_basename_and_uses_display_size(monkeypatch, workspace):
    calls = []

    def fake_run(args, **kwargs):
        calls.append(args)
        if args[0] == "xdpyinfo":
            return subprocess.CompletedProcess(args, 0, "  dimensions:    2560x1440 pixels (677x381 millimeters)\n", "")
        out = args[-1]
        Path(out).write_bytes(b"png")
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(server.subprocess, "run", fake_run)
    result = server.screenshot("../../etc/evil")
    assert result["ok"] is True
    assert result["file_path"] == str(workspace / "screenshots" / "evil.png")
    assert result["resolution"] == "2560x1440"
    assert "2560x1440" in calls[1]


def test_raise_window_activates_the_first_window_of_the_app(monkeypatch):
    calls = []

    def fake_run(args, **kwargs):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, "4194306\n8388610\n" if args[1] == "search" else "", "")

    monkeypatch.setattr(server.subprocess, "run", fake_run)
    assert server.raise_window(server.APPS["deckcraft"]) is True
    assert calls == [["xdotool", "search", "--class", "ai.storyteller.deckcraft"], ["xdotool", "windowactivate", "4194306"]]


def test_raise_window_gives_up_when_the_app_has_no_window(monkeypatch):
    monkeypatch.setattr(server.subprocess, "run", lambda args, **kw: subprocess.CompletedProcess(args, 1, "", ""))
    assert server.raise_window(server.APPS["deckcraft"], timeout=0.3) is False


def test_raise_window_survives_a_missing_xdotool(monkeypatch):
    def missing(args, **kwargs):
        raise FileNotFoundError("xdotool")

    monkeypatch.setattr(server.subprocess, "run", missing)
    assert server.raise_window(server.APPS["deckcraft"], timeout=0.3) is False

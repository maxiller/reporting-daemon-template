from __future__ import annotations

from pathlib import Path

import pytest
import responses

from mydaemon.cli import main
from mydaemon.config import ConfigError, load_config

SOURCE = "https://source.example.com"
SINK = "https://sink.example.com/hook"


def write_config(tmp_path: Path, body: str | None = None) -> Path:
    path = tmp_path / "config.yaml"
    path.write_text(
        body
        or f"""
source:
  url: {SOURCE}
  token: t0k3n
sink:
  url: {SINK}
state_dir: {tmp_path / "state"}
""",
        encoding="utf-8",
    )
    return path


def test_missing_values_are_reported_together(tmp_path):
    path = write_config(tmp_path, "source: {}\n")
    with pytest.raises(ConfigError) as exc:
        load_config(path)
    assert "source.url" in str(exc.value) and "sink.url" in str(exc.value)


def test_config_error_exit_code(tmp_path):
    assert main(["--config", str(tmp_path / "nope.yaml")]) == 2


@responses.activate
def test_run_delivers_and_writes_state(tmp_path):
    responses.get(f"{SOURCE}/items", json={"items": [{"title": "first"}, {"id": 2}]})
    responses.post(SINK, json={"ok": True})
    assert main(["--config", str(write_config(tmp_path))]) == 0
    assert b"first" in responses.calls[1].request.body
    assert (tmp_path / "state" / "state.json").is_file()


@responses.activate
def test_dry_run_does_not_deliver(tmp_path, capsys):
    responses.get(f"{SOURCE}/items", json=[{"title": "only"}])
    assert main(["--config", str(write_config(tmp_path)), "--dry-run"]) == 0
    assert "only" in capsys.readouterr().out
    assert len(responses.calls) == 1


@responses.activate
def test_check_fails_on_rejected_token(tmp_path):
    responses.get(f"{SOURCE}/items", status=401)
    assert main(["--config", str(write_config(tmp_path)), "--check"]) == 1

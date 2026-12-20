"""One iteration: collect -> process -> render -> deliver.

Replace the bodies of collect/process/deliver with the real integration.
Keep the shape: each step is a plain function, all HTTP goes through
``mydaemon.http.request``, scheduling is left to the systemd timer.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from importlib import resources
from typing import Any

import requests
from jinja2 import Environment, StrictUndefined

from .config import AppConfig
from .http import json_body, request

log = logging.getLogger(__name__)


@dataclass
class RunResult:
    item_count: int
    message: str
    delivered: bool


def _session(token: str) -> requests.Session:
    session = requests.Session()
    if token:
        session.headers["Authorization"] = f"Bearer {token}"
    session.headers["Accept"] = "application/json"
    return session


def collect(cfg: AppConfig, session: requests.Session) -> list[dict[str, Any]]:
    """Fetch input items from the source API."""
    response = request(session, "GET", f"{cfg.source.url}/items", timeout=cfg.source.timeout)
    data = json_body(response)
    items = data.get("items", data) if isinstance(data, dict) else data
    if not isinstance(items, list):
        raise ValueError("source returned an unexpected payload (expected a list of items)")
    return items


def process(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Business logic (filtering, enrichment, LLM analysis, ...)."""
    return [{"title": str(item.get("title") or item.get("id") or "?")} for item in items]


def render(cfg: AppConfig, rows: list[dict[str, Any]]) -> str:
    if cfg.template_file:
        source = cfg.template_file.read_text(encoding="utf-8")
    else:
        source = resources.files("mydaemon").joinpath("templates/message.md.j2").read_text("utf-8")
    env = Environment(undefined=StrictUndefined, keep_trailing_newline=True, autoescape=False)
    return env.from_string(source).render(
        rows=rows, generated_at=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    )


def deliver(cfg: AppConfig, message: str) -> None:
    """Send the result to the sink (chat webhook, wiki page, ...)."""
    session = _session(cfg.sink.token)
    request(session, "POST", cfg.sink.url, json={"text": message})


def _save_state(cfg: AppConfig, result: RunResult) -> None:
    try:
        cfg.state_dir.mkdir(parents=True, exist_ok=True)
        state = {"last_run": datetime.now(timezone.utc).isoformat(), "items": result.item_count}
        (cfg.state_dir / "state.json").write_text(json.dumps(state), encoding="utf-8")
    except OSError as exc:  # state is best-effort
        log.warning("could not write state to %s: %s", cfg.state_dir, exc)


def run_once(cfg: AppConfig, *, dry_run: bool = False) -> RunResult:
    items = collect(cfg, _session(cfg.source.token))
    rows = process(items)
    message = render(cfg, rows)
    if not dry_run:
        deliver(cfg, message)
    result = RunResult(item_count=len(items), message=message, delivered=not dry_run)
    if not dry_run:
        _save_state(cfg, result)
    log.info("run done: items=%d delivered=%s", result.item_count, result.delivered)
    return result


def check(cfg: AppConfig) -> list[str]:
    """Validate config, template and credentials without side effects.

    Returns a list of problems; empty list means OK. Used by ``--check`` and
    by the deploy workflow before the units are installed.
    """
    problems: list[str] = []
    try:
        render(cfg, [])
    except Exception as exc:  # noqa: BLE001 - report any template problem
        problems.append(f"template: {exc}")
    try:
        collect(cfg, _session(cfg.source.token))
    except Exception as exc:  # noqa: BLE001
        problems.append(f"source {cfg.source.url}: {exc}")
    return problems

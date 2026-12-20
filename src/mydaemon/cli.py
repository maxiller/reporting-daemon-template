"""Command-line entry point.

Exit codes: 0 ok, 1 run failed, 2 configuration error.
"""

from __future__ import annotations

import argparse
import logging
import signal
import sys
import threading
from collections.abc import Sequence

from .config import ConfigError, load_config, resolve_config_path
from .http import HttpError
from .pipeline import check, run_once

log = logging.getLogger("mydaemon")
_EXPECTED_ERRORS = (HttpError, ValueError, OSError)


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="mydaemon", description="collect -> process -> deliver")
    p.add_argument("--config", help="path to config.yaml (default: $MYDAEMON_CONFIG or ./config.yaml)")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="validate config and credentials, change nothing")
    mode.add_argument("--loop", action="store_true", help="run forever, sleeping interval_seconds")
    p.add_argument("--dry-run", action="store_true", help="print the result instead of delivering it")
    p.add_argument("--log-level", choices=("DEBUG", "INFO", "WARNING", "ERROR"))
    return p


def _configure_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
    )


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        cfg = load_config(resolve_config_path(args.config))
    except ConfigError as exc:
        print(f"configuration error: {exc}", file=sys.stderr)
        return 2
    _configure_logging(args.log_level or cfg.log_level)

    if args.check:
        problems = check(cfg)
        for problem in problems:
            log.error("check: %s", problem)
        if not problems:
            log.info("check: OK")
        return 1 if problems else 0

    if args.loop:
        stop = threading.Event()
        for sig in (signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, lambda *_: stop.set())
        while not stop.is_set():
            try:
                run_once(cfg, dry_run=args.dry_run)
            except _EXPECTED_ERRORS as exc:
                log.error("iteration failed: %s", exc)
            stop.wait(cfg.interval_seconds)
        return 0

    try:
        result = run_once(cfg, dry_run=args.dry_run)
    except _EXPECTED_ERRORS as exc:
        log.error("run failed: %s", exc)
        log.debug("traceback", exc_info=True)
        return 1
    if args.dry_run:
        print(result.message)
    return 0

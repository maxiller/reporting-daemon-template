# Project Context

## Purpose

<!-- Одним абзацем: что собирает демон, что с этим делает и куда доставляет. -->
mydaemon fetches items from a source API, processes them, renders a message
from a Jinja2 template and delivers it to a sink. It runs unattended as a
one-shot podman container scheduled by a systemd timer.

## Tech Stack

- Python 3.11+ (3.13 in the container image)
- `requests` for all HTTP; no vendor SDKs
- Jinja2 for output templates, PyYAML for configuration
- pytest + responses for tests
- podman + quadlet + systemd user timer for deployment
- GitHub Actions: build on `ubuntu-latest` → GHCR, deploy from the self-hosted
  runner over SSH

## Project Conventions

- Configuration comes from a single YAML file; secrets are never committed.
  `config.yaml` is git-ignored and `config.example.yaml` documents every setting.
- HTTP calls go through `mydaemon.http.request` (retries on 429/5xx/connection
  errors, 401/403 → `AuthError`).
- External APIs are mocked in tests with recorded JSON shapes.
- One run = one iteration; scheduling belongs to the timer.
- `--check` validates config, templates and credentials without side effects;
  the deploy workflow refuses to install units when it fails.

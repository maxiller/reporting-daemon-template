# daemon Specification

## Purpose

Baseline behaviour every daemon built from this template keeps: configuration,
CLI contract and unattended deployment. Domain capabilities get their own
`openspec/specs/<capability>/spec.md`.

## Requirements

### Requirement: YAML-based configuration
The system SHALL read its configuration from one YAML file resolved from
`--config`, then `$MYDAEMON_CONFIG`, then `./config.yaml`, and SHALL report
every missing required value in a single error.

#### Scenario: Required values are missing
- **WHEN** the process starts without `source.url`, `source.token` or `sink.url`
- **THEN** it exits with code `2` and lists every missing key

#### Scenario: Config file is missing or invalid
- **WHEN** the file does not exist, is not valid YAML, or its top level is not a mapping
- **THEN** it exits with code `2` with an error naming the file

### Requirement: Pre-flight check
The system SHALL provide `--check`, which validates configuration, templates and
credentials without delivering anything.

#### Scenario: Credentials are rejected
- **WHEN** `--check` runs and the source answers HTTP 401/403
- **THEN** it logs the problem and exits with code `1`

#### Scenario: Everything is valid
- **WHEN** `--check` runs with valid configuration and credentials
- **THEN** it logs `check: OK` and exits with code `0`

### Requirement: Single iteration per run
The system SHALL perform exactly one collect → process → render → deliver
iteration per invocation unless `--loop` is given.

#### Scenario: Dry run
- **WHEN** the process runs with `--dry-run`
- **THEN** the rendered message is printed to stdout and nothing is delivered

#### Scenario: Normal run
- **WHEN** the process runs without flags and the iteration succeeds
- **THEN** the message is delivered, the state file is updated and the exit code is `0`

### Requirement: Unattended deployment
The deployment SHALL build the image in CI, push it to GHCR and install quadlet
units on the deploy host only after `--check` passes against the operator's
host configuration.

#### Scenario: Operator config is absent
- **WHEN** `~/.config/<app>/config.yaml` does not exist on the deploy host
- **THEN** the deploy job fails before installing or restarting any unit

#### Scenario: Operator files are preserved
- **WHEN** a deploy runs and operator-managed files (config, templates) exist
- **THEN** they are left unchanged

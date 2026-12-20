#!/usr/bin/env bash
# Push host-access credentials into repository secrets.
#
# The deploy workflow (.github/workflows/deploy.yml) connects to the deploy
# host over SSH and pulls the image from the private ghcr.io registry on the
# host using its own short-lived GITHUB_TOKEN, so no registry secret is
# needed. Application configuration is NOT stored in
# GitHub: the operator creates ~/.config/<app>/config.yaml on the host
# itself (see deploy/README.md).
#
# Usage:
#   ./scripts/set-secrets.sh --host HOST --user USER --key PRIVATE_KEY_FILE \
#       [--port N] [--known-hosts FILE] [--base64]
#   ./scripts/set-secrets.sh --list
#
# Values fall back to the environment: DEPLOY_HOST, DEPLOY_USER, DEPLOY_PORT;
# command-line flags win. Requires the gh CLI authenticated with a token that
# has admin access to the repository. Override the repo with GH_REPO.
#
# With --base64 every provided value (flags, env fallbacks and the contents
# of the --key / --known-hosts files) is decoded from base64 before storing,
# so the repository secrets themselves always hold plain values. In this
# mode --key accepts the base64-encoded key itself instead of a file path.
set -euo pipefail

# Repository: $GH_REPO, else the current checkout's origin.
REPO="${GH_REPO:-$(gh repo view --json nameWithOwner --jq .nameWithOwner 2>/dev/null || true)}"
if [[ -z "$REPO" ]]; then
  echo "error: cannot detect the repository - run inside a checkout or set GH_REPO=owner/repo" >&2
  exit 1
fi
RUNNER_LABEL="${DEPLOY_RUNNER:-uveon}"

usage() {
  cat <<'EOF'
usage: ./scripts/set-secrets.sh --host HOST --user USER --key PRIVATE_KEY_FILE [--port N] [--known-hosts FILE] [--base64]
       ./scripts/set-secrets.sh --list

Pushes host-access secrets only: DEPLOY_HOST, DEPLOY_USER, DEPLOY_SSH_KEY and
optional DEPLOY_PORT, DEPLOY_KNOWN_HOSTS. The container configuration stays on
the deploy host: ~/.config/<app>/config.yaml, created by the operator.

--base64 decodes every provided value (flags, env fallbacks and the
contents of the --key / --known-hosts files) from base64 before storing.
In this mode --key may be the base64-encoded key itself, not only a path.
EOF
}

# GNU base64 decodes with -d; older BSD/macOS builds only know -D.
if printf '' | base64 -d >/dev/null 2>&1; then
  b64_flag="-d"
else
  b64_flag="-D"
fi

# decode_value NAME VALUE - decode a base64-encoded value or abort. Never
# prints the value itself so secrets can not leak into error output.
decode_value() {
  local name="$1" value="$2" decoded
  if ! decoded="$(printf '%s' "$value" | base64 "$b64_flag" 2>/dev/null)"; then
    echo "error: --base64: $name is not valid base64" >&2
    exit 1
  fi
  printf '%s' "$decoded"
}

if ! command -v gh >/dev/null 2>&1; then
  echo "error: gh CLI is required (https://cli.github.com/)" >&2
  exit 1
fi

host="${DEPLOY_HOST:-}"
user="${DEPLOY_USER:-}"
port="${DEPLOY_PORT:-}"
key_file=""
known_hosts_file=""
base64_mode=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --host|--user|--port|--key|--known-hosts)
      if [[ $# -lt 2 ]]; then
        echo "error: $1 requires a value" >&2
        usage >&2
        exit 1
      fi
      value="$2"
      case "$1" in
        --host) host="$value" ;;
        --user) user="$value" ;;
        --port) port="$value" ;;
        --key) key_file="$value" ;;
        --known-hosts) known_hosts_file="$value" ;;
      esac
      shift 2
      ;;
    --base64) base64_mode=1; shift ;;
    --list) exec gh secret list --repo "$REPO" ;;
    -h|--help) usage; exit 0 ;;
    *) echo "error: unknown argument: $1" >&2; usage >&2; exit 1 ;;
  esac
done

missing=()
[[ -n "$host" ]] || missing+=("--host (or DEPLOY_HOST)")
[[ -n "$user" ]] || missing+=("--user (or DEPLOY_USER)")
[[ -n "$key_file" ]] || missing+=("--key")
if (( ${#missing[@]} )); then
  echo "error: missing required values: ${missing[*]}" >&2
  usage >&2
  exit 1
fi

if [[ $base64_mode -eq 1 ]]; then
  echo "Decoding provided values from base64..."
  host="$(decode_value DEPLOY_HOST "$host")"
  user="$(decode_value DEPLOY_USER "$user")"
  if [[ -n "$port" ]]; then
    port="$(decode_value DEPLOY_PORT "$port")"
  fi
fi

if [[ -f "$key_file" ]]; then
  key_label="$key_file"
  key_content="$(cat "$key_file")"
elif [[ $base64_mode -eq 1 ]]; then
  # With --base64 the value may be the encoded key itself, not a path.
  key_label="inline base64 value"
  key_content="$key_file"
else
  echo "error: private key file not found: $key_file" >&2
  echo "hint: pass a path to the key file, or the base64-encoded key itself with --base64" >&2
  exit 1
fi
if [[ $base64_mode -eq 1 ]]; then
  key_content="$(decode_value DEPLOY_SSH_KEY "$key_content")"
fi
if ! printf '%s\n' "$key_content" | head -n 1 | grep -q "PRIVATE KEY"; then
  if [[ $base64_mode -eq 1 ]]; then
    echo "warning: decoded $key_label does not look like a private key" >&2
  else
    echo "warning: $key_label does not look like a private key" >&2
  fi
fi
if [[ -n "$port" && ! "$port" =~ ^[0-9]+$ ]]; then
  echo "error: port must be numeric: $port" >&2
  exit 1
fi
if [[ -n "$known_hosts_file" && ! -f "$known_hosts_file" ]]; then
  echo "error: known_hosts file not found: $known_hosts_file" >&2
  exit 1
fi

check_runner() {
  echo "Checking runners on $REPO for label '$RUNNER_LABEL' (override with DEPLOY_RUNNER)..."
  local labels
  if ! labels="$(gh api "repos/$REPO/actions/runners" --jq '.runners[] | "\(.name) | \([.labels[].name] | join(","))"' 2>/dev/null)"; then
    echo "warning: could not list runners (token needs admin:repo access)" >&2
    return
  fi
  if [[ -z "$labels" ]]; then
    echo "warning: no self-hosted runners registered on $REPO" >&2
    return
  fi
  echo "$labels" | sed 's/^/  runner: /'
  if ! gh api "repos/$REPO/actions/runners" --jq ".runners[].labels[].name" 2>/dev/null | grep -qx "$RUNNER_LABEL"; then
    echo "warning: no runner with label '$RUNNER_LABEL' - deploy.yml will not find one" >&2
  fi
}

set_secret() {
  gh secret set "$1" --repo "$REPO" --body "$2"
  echo "  set: $1 (${#2} chars)"
}

check_runner

echo "Setting host-access secrets on $REPO..."
set_secret DEPLOY_HOST "$host"
set_secret DEPLOY_USER "$user"
set_secret DEPLOY_SSH_KEY "$key_content"
if [[ -n "$port" ]]; then
  set_secret DEPLOY_PORT "$port"
fi
if [[ -n "$known_hosts_file" ]]; then
  known_hosts_content="$(cat "$known_hosts_file")"
  if [[ $base64_mode -eq 1 ]]; then
    known_hosts_content="$(decode_value DEPLOY_KNOWN_HOSTS "$known_hosts_content")"
  fi
  set_secret DEPLOY_KNOWN_HOSTS "$known_hosts_content"
fi

echo "Done. Secrets on $REPO (application config lives on the deploy host, not here):"
gh secret list --repo "$REPO"

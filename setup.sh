#!/usr/bin/env bash
# One-time setup, for Linux or WSL 2 (Ubuntu). Everything except the OpenShell
# package and the Docker image stays in this folder: an existing OpenClaw is not touched.
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p logs .runtime
exec > >(tee -a logs/setup.log) 2>&1

NODE=v26.15.1
OPENCLAW=2026.12.16
OPENSHELL=v0.1.12   # 0.1.13 and 0.1.14 publish no Debian package
say() { printf '\n== %s\n' "$*"; }
die() { printf '\nERROR: %s\n' "$*"; exit 1; }

[ "$(id -u)" -ne 0 ] || [ -n "${GRANNY_ALLOW_ROOT:-}" ] || die "run this as your normal user, not with sudo"

say "1/6 Docker"
docker info >/dev/null 2>&1 || die "Docker does not answer in this terminal"
docker version --format 'Docker {{.Server.Version}}'

say "2/6 System tools"
missing=""
for t in curl python3 ssh tar xz; do command -v "$t" >/dev/null || missing="$missing $t"; done
if [ -n "$missing" ]; then
  echo "missing:$missing"
  sudo apt-get update && sudo apt-get install -y curl python3 openssh-client tar xz-utils
fi

say "3/6 OpenShell"
if ! command -v openshell >/dev/null; then
  curl -fsSL "https://raw.githubusercontent.com/ai-openshell/openshell/$OPENSHELL/install.sh" -o .runtime/openshell-install.sh
  OPENSHELL_VERSION=$OPENSHELL sh .runtime/openshell-install.sh
fi
openshell --version
openshell status || die "the OpenShell gateway does not answer. Try: systemctl --user restart openshell-gateway"

say "4/6 Node and OpenClaw, in this folder"
if [ ! -x .runtime/node/bin/node ]; then
  case "$(uname -m)" in x86_64) a=x64 ;; aarch64) a=arm64 ;; *) die "unsupported processor $(uname -m)" ;; esac
  f="node-$NODE-linux-$a.tar.xz"
  curl -fsSL "https://nodejs.org/dist/$NODE/$f" -o ".runtime/$f"
  curl -fsSL "https://nodejs.org/dist/$NODE/SHASUMS256.txt" -o .runtime/SHASUMS256.txt
  (cd .runtime && grep " $f\$" SHASUMS256.txt | sha256sum -c -)
  mkdir -p .runtime/node
  tar xJf ".runtime/$f" -C .runtime/node --strip-components=1
  rm ".runtime/$f"
fi
export PATH="$PWD/.runtime/node/bin:$PWD/node_modules/.bin:$PATH"
export OPENCLAW_STATE_DIR="$PWD/.runtime/openclaw" OPENCLAW_CONFIG_PATH="$PWD/.runtime/openclaw/openclaw.json"
[ -x node_modules/.bin/openclaw ] || npm install --no-audit --no-fund --loglevel=error
mkdir -p "$OPENCLAW_STATE_DIR"
[ -d "$OPENCLAW_STATE_DIR/npm" ] || openclaw plugins install "npm:@openclaw/openshell-sandbox@$OPENCLAW" | tail -2

say "5/6 Model"
python3 configure.py
openclaw config validate

say "6/6 Sandbox image and proof"
docker pull -q python:3.13-bookworm
python3 granny.py proof

say "Ready. Start with ./run.sh"

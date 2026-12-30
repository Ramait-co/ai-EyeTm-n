#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT_DIR="${1:-$ROOT/dist}"
STAMP="$(date +%Y%m%d)"
NAME="ai-itman-factory-${STAMP}"
STAGE="$(mktemp -d)"

mkdir -p "$OUT_DIR"
mkdir -p "$STAGE/$NAME"

tar -C "$ROOT" \
  --exclude='.git' \
  --exclude='.venv' \
  --exclude='venv' \
  --exclude='__pycache__' \
  --exclude='.pytest_cache' \
  --exclude='node_modules' \
  --exclude='.next' \
  --exclude='.pglite' \
  --exclude='dist' \
  --exclude='data/*.db' \
  --exclude='.env' \
  --exclude='certs' \
  -cf - . | tar -C "$STAGE/$NAME" -xf -

tar -C "$STAGE" -czf "$OUT_DIR/${NAME}.tar.gz" "$NAME"
rm -rf "$STAGE"

echo "$OUT_DIR/${NAME}.tar.gz"

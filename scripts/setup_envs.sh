#!/usr/bin/env bash
# Create one uv environment per adapter and install the pinned framework versions.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENVS="$ROOT/.envs"
mkdir -p "$ENVS"

make_env() {
  local name="$1"; shift
  rm -rf "$ENVS/$name"
  uv venv --python 3.12 "$ENVS/$name" -q
  uv pip install --python "$ENVS/$name/bin/python" -q "$@"
}

make_env pydantic_ai "pydantic-ai==2.83.0"
make_env openai_agents "openai-agents==0.28.0"
make_env langgraph "langgraph==1.3.5"
make_env giskard "giskard-agents==1.0.7"

echo "Environments ready under $ENVS"

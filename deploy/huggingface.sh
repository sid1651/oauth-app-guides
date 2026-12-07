#!/usr/bin/env bash
# Deploy the full app (library + live research) to a Hugging Face Docker Space.
#
#   uvx --from huggingface_hub hf auth login     # once, with a token that has write access
#   deploy/huggingface.sh [owner/space-name]     # default: <your-username>/oauth-app-guides
#
# Only committed files are uploaded (git archive HEAD), so .env and local data never leave this machine.
# Then add GEMINI_API_KEY and COMPOSIO_API_KEY as secrets in the Space's Settings.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
HF="uvx --from huggingface_hub hf"

user=$($HF auth whoami --format json | python3 -c 'import json,sys; d = json.load(sys.stdin); print(d.get("user") or d["name"])')
space="${1:-$user/oauth-app-guides}"
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT

git archive HEAD | tar -x -C "$tmp"
# Spaces read their settings from front matter at the top of README.md
{ cat <<'YAML'
---
title: OAuth App Guides
emoji: 🔑
colorFrom: indigo
colorTo: gray
sdk: docker
app_port: 8080
pinned: false
short_description: How hard and how long to get an OAuth app approved
---

YAML
  cat README.md; } > "$tmp/README.md"

$HF repos create "$space" --type space --sdk docker --exist-ok >/dev/null
$HF upload "$space" "$tmp" . --repo-type space --commit-message "Deploy $(git rev-parse --short HEAD)"
echo "Space: https://huggingface.co/spaces/$space"
echo "App:   https://$(echo "$space" | tr '/' '-' | tr '[:upper:]_.' '[:lower:]--').hf.space"

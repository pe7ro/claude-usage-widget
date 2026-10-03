#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 pe7ro
# SPDX-License-Identifier: MIT
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
mkdir -p "$HOME/.local/bin"
install -m 755 "$here/codex_usage.py" "$HOME/.local/bin/codex-usage"
echo "Installed ~/.local/bin/codex-usage (Codex CLI sign-in required)."

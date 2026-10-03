#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 pe7ro
# SPDX-License-Identifier: MIT
# Undo install.sh. Leave the Codex CLI, sign-in, and both widgets untouched.
set -euo pipefail

bin="$HOME/.local/bin/codex-usage"
if [ -e "$bin" ] || [ -L "$bin" ]; then
    rm -- "$bin"
    echo "removed $bin"
else
    echo "codex-usage is not installed at $bin"
fi

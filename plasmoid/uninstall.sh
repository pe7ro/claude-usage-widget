#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 pe7ro
# SPDX-License-Identifier: MIT
#
# Remove the Plasma widget. The Claude and Codex helpers stay; remove them with their respective
# uninstall.sh scripts. Claude Code settings also stay until claude-usage/uninstall.sh runs.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
id="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["KPlugin"]["Id"])' \
      "$here/package/metadata.json")"
pkg="${XDG_DATA_HOME:-$HOME/.local/share}/plasma/plasmoids/$id"

if [ -d "$pkg" ]; then
    kpackagetool6 -t Plasma/Applet -r "$id"
else
    echo "the widget is not installed ($pkg)"
fi

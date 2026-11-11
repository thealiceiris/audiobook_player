#!/bin/zsh
# Double-click to open the Audiobook Converter window.
cd "${0:A:h}" || exit 1
export PATH="/opt/homebrew/bin:$PATH"
exec uv run --quiet audiobook-gui

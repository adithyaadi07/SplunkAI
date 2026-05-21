#!/usr/bin/env bash
# install_packages.sh — Linux / macOS
# Run from the splunk_chatbot/ directory before restarting Splunk

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LIB_DIR="$SCRIPT_DIR/lib"

SPLUNK_PYTHON="${SPLUNK_HOME:-/opt/splunk}/bin/python3"
if [ ! -x "$SPLUNK_PYTHON" ]; then
    SPLUNK_PYTHON="$(command -v python3)"
fi

echo "Installing into: $LIB_DIR"
"$SPLUNK_PYTHON" -m pip install \
    --target "$LIB_DIR" \
    --no-deps \
    openai httpx anyio sniffio pydantic pydantic-core distro typing_extensions

echo ""
echo "Done. Run:  \$SPLUNK_HOME/bin/splunk restart"

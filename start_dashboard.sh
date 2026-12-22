#!/usr/bin/env bash
# Starts the Causelyx dashboard and opens the browser.
cd "$(dirname "$0")"
python3 -m causelyx serve "$@"

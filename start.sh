#!/usr/bin/env bash
# Start Bill Decoder. Or: ./start.sh batch | ./start.sh zip
cd "$(dirname "$0")"
exec python3 run.py "$@"

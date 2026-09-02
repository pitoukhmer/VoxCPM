#!/bin/bash
# VoxCPM Admin Hub Launcher (Port 8809)

cd "$(dirname "$0")"

PORT=${1:-8809}

if [ -f ".venv/bin/python" ]; then
    PYTHON_BIN=".venv/bin/python"
else
    PYTHON_BIN="python3"
fi

echo "======================================================="
echo "⚡ Starting VoxCPM Admin Hub on port $PORT"
echo "👉 Web Dashboard: http://localhost:$PORT/"
echo "👉 Quick Start:   http://localhost:$PORT/start"
echo "======================================================="

exec $PYTHON_BIN admin_server.py --port "$PORT"

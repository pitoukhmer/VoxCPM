#!/bin/zsh
# ============================================================================
#  VoxCPM Auto-Starter: Admin Hub (8809) + Core Engine & UI (8000)
# ============================================================================

cd "$(dirname "$0")" || { print "VoxCPM directory not found"; exit 1 }

if [ -f ".venv/bin/python" ]; then
    PYTHON_BIN=".venv/bin/python"
else
    PYTHON_BIN="python3"
fi

export PYTORCH_ENABLE_MPS_FALLBACK=1
export PYTORCH_MPS_HIGH_WATERMARK_RATIO=0.0
export TOKENIZERS_PARALLELISM=false

PORT="${1:-8809}"

print "\n======================================================="
print " 🎛️  Starting VoxCPM Admin Hub with Auto-Engine Launch"
print " 🌐 Admin Dashboard:  http://localhost:${PORT}/"
print " 🎨 VoxCPM Web & API: http://localhost:8000/"
print "=======================================================\n"

lsof -ti:${PORT} | xargs kill -9 2>/dev/null

$PYTHON_BIN admin_server.py --port "${PORT}" --auto-start

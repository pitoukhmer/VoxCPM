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

# Build the website, studio and admin pages when they are missing or out of date.
if [ ! -f web/dist/index.html ] || [ -n "$(find web/src web/public web/*.html web/package.json -newer web/dist/index.html -print -quit)" ]; then
    print "Building the web app..."
    (cd web && { [ -d node_modules ] || npm ci --no-fund --no-audit; } && npm run build) || { print "Web app build failed"; exit 1 }
fi

lsof -ti:${PORT} -sTCP:LISTEN | xargs kill -9 2>/dev/null

$PYTHON_BIN admin_server.py --port "${PORT}" --auto-start

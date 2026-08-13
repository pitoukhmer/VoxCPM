"""Production entry point: FastAPI + Gradio in one process, one port (8000).

Usage:
  python server.py                    # default port 8000
  python server.py --port 8000
  python server.py --device mps       # Apple Silicon
  docker run -p 8000:8000 voxcpm

UI:       http://localhost:8000/
API docs: http://localhost:8000/docs
Health:   http://localhost:8000/health
"""
import argparse
import sys
import os

import uvicorn
import gradio as gr

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))

from api import api, set_demo
from app import VoxCPMDemo, create_demo_interface, I18N


def main():
    parser = argparse.ArgumentParser(description="VoxCPM TTS Server")
    parser.add_argument("--model-id", default="openbmb/VoxCPM2")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--device", default="auto")
    args = parser.parse_args()

    demo_instance = VoxCPMDemo(model_id=args.model_id, device=args.device)
    set_demo(demo_instance)

    gradio_app = create_demo_interface(demo_instance)
    gradio_app.queue(max_size=10, default_concurrency_limit=1)

    app_with_ui = gr.mount_gradio_app(api, gradio_app, path="/")

    print(f"\n🚀 VoxCPM Server starting on http://{args.host}:{args.port}")
    print(f"   UI:  http://localhost:{args.port}/")
    print(f"   API: http://localhost:{args.port}/docs\n")

    uvicorn.run(app_with_ui, host=args.host, port=args.port)


if __name__ == "__main__":
    main()

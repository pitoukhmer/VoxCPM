"""Production entry point: API + Koda Voice website and studio, one port (8000).

The old Gradio screen is no longer served here, because it has no login.
For private use, run it by itself:  python app.py --host 127.0.0.1

Usage:
  python server.py                    # default port 8000, test tones only
  TTS_BACKEND=voxcpm python server.py # the real voice on this computer
  python server.py --port 8000
  TTS_BACKEND=voxcpm python server.py --device mps   # Apple Silicon
  docker run -p 8000:8000 voxcpm

UI:       http://localhost:8000/
API docs: http://localhost:8000/docs
Health:   http://localhost:8000/health
"""
import argparse
import sys
import os

import uvicorn

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))

from api import api, set_demo
from studio_api import router as studio_router
from web_app import SITE_PATHS, mount_web

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))
from voxcpm.service import get_config


def main():
    cfg = get_config()
    parser = argparse.ArgumentParser(description="VoxCPM TTS Server")
    parser.add_argument("--model-id", default=cfg.model)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--device", default=cfg.device)
    # Public share is OFF by default (safe). Opt in with --share or VOXCPM_ENABLE_SHARE=true.
    parser.add_argument(
        "--share",
        action="store_true",
        default=cfg.enable_share,
        help="Create a dynamic public URL (default: off; also enabled by VOXCPM_ENABLE_SHARE=true)",
    )
    parser.add_argument("--no-share", dest="share", action="store_false", help="Disable public share link")
    args = parser.parse_args()

    from voxcpm.service import get_provider

    if cfg.effective_provider() == "voxcpm":
        from app import VoxCPMDemo

        demo_instance = VoxCPMDemo(model_id=args.model_id, device=args.device)
        set_demo(demo_instance)
        active_device = demo_instance.device
    else:
        # Mock tones or a GPU worker: nothing heavy is loaded here.
        provider = get_provider()
        active_device = provider.device
        if not provider.is_ready:
            print("⚠️  GPU worker is not configured: set GPU_WORKER_URL and GPU_WORKER_API_KEY. No audio can be made.")

    api.include_router(studio_router)
    mount_web(api, "index.html", SITE_PATHS)

    summary = cfg.safe_summary()
    print(f"\n🚀 Koda Voice server v{api.version} starting on http://{args.host}:{args.port}")
    print(f"   provider={summary['provider']} device={active_device} model={summary['model']}")
    print(f"   require_auth={summary['require_auth']} public_share={args.share}")
    print(f"   UI:  http://localhost:{args.port}/")
    print(f"   API: http://localhost:{args.port}/docs")
    print(f"   Health: /health   Ready: /ready\n")

    if args.share:
        import secrets
        import threading
        import time
        from pathlib import Path

        import gradio as gr

        pub_file = Path("data/public_share_url.txt")
        pub_file.parent.mkdir(parents=True, exist_ok=True)
        pub_file.unlink(missing_ok=True)

        def _launch_tunnel():
            time.sleep(2.0)  # Wait for uvicorn to bind port
            try:
                token = secrets.token_hex(16)
                share_url = gr.networking.setup_tunnel("127.0.0.1", args.port, token, None, None)
                pub_file.write_text(share_url.strip())
                print(f"\n=======================================================", flush=True)
                print(f"🌍 PUBLIC DYNAMIC SHARE LINK (ACCESSIBLE FROM ANYWHERE):", flush=True)
                print(f"👉 {share_url}", flush=True)
                print(f"=======================================================\n", flush=True)
            except Exception as e:
                print(f"⚠️ Failed to setup public share tunnel: {e}", flush=True)

        threading.Thread(target=_launch_tunnel, daemon=True).start()

    uvicorn.run(api, host=args.host, port=args.port)


if __name__ == "__main__":
    main()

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

    if cfg.effective_provider() == "mock":
        # Mock mode: keep Gradio UI shell lazy (no model load) and wire MockTTSProvider for API.
        demo_instance = VoxCPMDemo(model_id=args.model_id, device="cpu")
        provider = get_provider()
        active_device = provider.health().device
    else:
        demo_instance = VoxCPMDemo(model_id=args.model_id, device=args.device)
        set_demo(demo_instance)
        active_device = demo_instance.device

    gradio_app = create_demo_interface(demo_instance)
    gradio_app.queue(max_size=10, default_concurrency_limit=1)

    from pathlib import Path

    app_with_ui = gr.mount_gradio_app(
        api,
        gradio_app,
        path="/",
        i18n=I18N,
        allowed_paths=[str(Path("data").resolve())],
    )

    summary = cfg.safe_summary()
    print(f"\n🚀 VoxCPM Server v{api.version} starting on http://{args.host}:{args.port}")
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

    uvicorn.run(app_with_ui, host=args.host, port=args.port)


if __name__ == "__main__":
    main()

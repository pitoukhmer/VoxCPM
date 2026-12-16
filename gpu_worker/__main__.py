"""Start the worker:  python -m gpu_worker          Check it:  python -m gpu_worker --check"""

from __future__ import annotations

import json
import logging
import os
import sys
import urllib.request

from .config import ConfigError, WorkerConfig, load_config


def check(config: WorkerConfig) -> int:
    """Used by the container health check. Exit code 0 when the model is loaded."""
    host = config.bind_host if config.bind_host not in {"0.0.0.0", "::"} else "127.0.0.1"
    request = urllib.request.Request(
        f"http://{host}:{config.bind_port}/ready", headers={"Authorization": f"Bearer {config.auth_token}"}
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as res:
            return 0 if json.load(res).get("ready") is True else 1
    except Exception:
        return 1


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        config = load_config()
    except ConfigError as exc:
        print(f"GPU worker not started: {exc}", file=sys.stderr)
        return 2
    if "--check" in sys.argv[1:]:
        return check(config)

    import uvicorn

    from .app import create_app

    os.environ.setdefault("TQDM_DISABLE", "1")  # a progress bar per sentence would fill the log
    print(f"GPU worker mode={config.mode} device={config.device} address={config.bind_host}:{config.bind_port}")
    if config.mode == "mock":
        print("GPU worker is in mock mode: it makes test tones, not speech.")
    uvicorn.run(
        create_app(config),
        host=config.bind_host,
        port=config.bind_port,
        access_log=False,
        server_header=False,
        timeout_graceful_shutdown=10,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())

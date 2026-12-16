"""VoxCPM Admin Interface & Process Manager (FastAPI + Modern Dashboard)

Runs an administrative control hub on port 8809 (or custom port).
Enables one-click starting, stopping, restarting, log viewing, and health monitoring
of VoxCPM backend and frontend services (server.py, app.py, lora_ft_webui.py).

Usage:
  python admin_server.py
  python admin_server.py --port 8809
  ./start_admin.sh
"""

import os
import re
import sys
import time
import socket
import signal
import platform
import logging
import argparse
import subprocess
from pathlib import Path
from typing import Dict, Optional, List, Any

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, Field

try:
    import psutil
except ImportError:
    psutil = None

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("VoxCPM-Admin")

WORKSPACE_DIR = Path(__file__).resolve().parent
LOGS_DIR = WORKSPACE_DIR / "data" / "admin_logs"
LOGS_DIR.mkdir(parents=True, exist_ok=True)

PYTHON_EXE = (
    str(WORKSPACE_DIR / ".venv" / "bin" / "python")
    if (WORKSPACE_DIR / ".venv" / "bin" / "python").exists()
    else sys.executable
)

sys.path.insert(0, str(WORKSPACE_DIR / "src"))
from voxcpm.activity import get_activity_store
from voxcpm.api_keys import get_api_key_store
from voxcpm.site_settings import load_site, save_site
from voxcpm.storage import get_profile_store
from web_app import mount_web

OWN_SCRIPTS = ("server.py", "app.py", "lora_ft_webui.py")


def kill_process_on_port(port: int):
    """Clear a stale VoxCPM process from the port. Never touches other programs."""
    try:
        if sys.platform != "win32":
            res = subprocess.run(["lsof", "-ti", f"tcp:{port}", "-sTCP:LISTEN"], capture_output=True, text=True)
            pids = res.stdout.strip().split()
            for pid_str in pids:
                try:
                    p = int(pid_str)
                    cmd = subprocess.run(["ps", "-o", "command=", "-p", str(p)], capture_output=True, text=True).stdout
                    if p != os.getpid() and any(script in cmd for script in OWN_SCRIPTS):
                        os.kill(p, signal.SIGKILL)
                        logger.info(f"Cleaned up stale process {p} on port {port}")
                except Exception:
                    pass
    except Exception:
        pass


def get_system_hardware_info() -> Dict[str, Any]:
    device = "cpu"
    device_name = "CPU Standard"

    if sys.platform == "darwin":
        if platform.machine() in ("arm64", "aarch64") or platform.processor() == "arm":
            device = "mps"
            device_name = "Apple Silicon (MPS Accelerator)"
    else:
        try:
            res = subprocess.run(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"], capture_output=True, text=True, timeout=1)
            if res.returncode == 0 and res.stdout.strip():
                device = "cuda"
                device_name = f"NVIDIA GPU ({res.stdout.strip().splitlines()[0]})"
        except Exception:
            pass

    sys_cpu = 0.0
    mem_used = 0.0
    mem_total = 0.0
    mem_pct = 0.0

    if psutil:
        try:
            mem = psutil.virtual_memory()
            mem_used = round(mem.used / (1024**3), 2)
            mem_total = round(mem.total / (1024**3), 2)
            mem_pct = mem.percent
        except Exception:
            pass

    return {
        "python_executable": PYTHON_EXE,
        "workspace_dir": str(WORKSPACE_DIR),
        "detected_device": device,
        "device_name": device_name,
        "system_cpu_percent": sys_cpu,
        "system_memory_used_gb": mem_used,
        "system_memory_total_gb": mem_total,
        "system_memory_percent": mem_pct,
    }


class ManagedService:
    def __init__(
        self,
        service_id: str,
        name: str,
        description: str,
        script_path: str,
        default_port: int,
        default_device: str = "auto",
        default_model: str = "openbmb/VoxCPM2",
        url_path: str = "/",
        docs_path: Optional[str] = None,
    ):
        self.service_id = service_id
        self.name = name
        self.description = description
        self.script_path = script_path
        self.default_port = default_port
        self.port = default_port
        self.device = default_device
        self.model_id = default_model
        self.url_path = url_path
        self.docs_path = docs_path

        self.process: Optional[subprocess.Popen] = None
        self.pid: Optional[int] = None
        self.start_time: Optional[float] = None
        self.log_file_path = LOGS_DIR / f"{service_id}.log"
        self.log_file_handle = None

    def is_alive(self) -> bool:
        if self.pid is None:
            return False
        try:
            os.kill(self.pid, 0)
            if self.process and self.process.poll() is not None:
                self.pid = None
                return False
            return True
        except (ProcessLookupError, OSError):
            self.pid = None
            return False

    def is_port_ready(self) -> bool:
        if not self.is_alive():
            return False
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.settimeout(0.1)
                return s.connect_ex(("127.0.0.1", self.port)) == 0
        except Exception:
            return False

    def append_log_line(self, line: str):
        try:
            ts = time.strftime("%H:%M:%S")
            with open(self.log_file_path, "a", encoding="utf-8") as f:
                f.write(f"[{ts}] {line}\n")
        except Exception:
            pass

    def get_logs(self, limit: int = 250) -> List[str]:
        if not self.log_file_path.exists():
            return []
        try:
            file_size = self.log_file_path.stat().st_size
            chunk_size = min(file_size, 128 * 1024)  # Read at most 128KB from the end
            with open(self.log_file_path, "r", encoding="utf-8", errors="replace") as f:
                if file_size > chunk_size:
                    f.seek(file_size - chunk_size)
                    # Discard first incomplete line if we seeked into middle of file
                    f.readline()
                lines = f.readlines()
                return [line.rstrip("\r\n") for line in lines[-limit:]]
        except Exception as e:
            return [f"Error reading log file: {e}"]

    def clear_logs(self):
        try:
            with open(self.log_file_path, "w", encoding="utf-8") as f:
                f.write("")
        except Exception:
            pass

    def get_status_dict(self) -> Dict[str, Any]:
        alive = self.is_alive()
        port_ready = self.is_port_ready() if alive else False
        
        if alive:
            status = "RUNNING" if port_ready else "STARTING"
        else:
            status = "STOPPED"

        uptime = int(time.time() - self.start_time) if (alive and self.start_time) else 0

        cpu_pct, mem_mb = 0.0, 0.0
        if psutil and self.pid and alive:
            try:
                p = psutil.Process(self.pid)
                mem_mb = round(p.memory_info().rss / (1024 * 1024), 1)
            except Exception:
                pass

        public_url = None
        if self.service_id in ("server", "app") and alive:
            for log_line in reversed(self.get_logs(limit=100)):
                match = re.search(r"https://[a-zA-Z0-9\-]+\.gradio\.live", log_line)
                if match:
                    public_url = match.group(0)
                    break

        return {
            "id": self.service_id,
            "name": self.name,
            "description": self.description,
            "status": status,
            "pid": self.pid if alive else None,
            "port": self.port,
            "device": self.device,
            "model_id": self.model_id,
            "uptime_seconds": uptime,
            "url": f"http://localhost:{self.port}{self.url_path}",
            "docs_url": f"http://localhost:{self.port}{self.docs_path}" if self.docs_path else None,
            "public_url": public_url,
            "port_ready": port_ready,
            "cpu_percent": cpu_pct,
            "memory_mb": mem_mb,
        }

    def start(self, port: Optional[int] = None, device: Optional[str] = None, model_id: Optional[str] = None):
        if self.is_alive():
            raise RuntimeError(f"Service '{self.name}' is already running with PID {self.pid}")

        if port:
            self.port = port
        if device:
            self.device = device
        if model_id:
            self.model_id = model_id

        # Clean up any stale process occupying this port
        kill_process_on_port(self.port)
        time.sleep(0.15)
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            if probe.connect_ex(("127.0.0.1", self.port)) == 0:
                raise RuntimeError(f"Port {self.port} is used by another program. Choose a different port.")

        cmd = [PYTHON_EXE, self.script_path, "--port", str(self.port)]
        if self.service_id in ("server", "app"):
            cmd.extend(["--device", self.device, "--model-id", self.model_id])
        if self.service_id == "app":
            cmd.extend(["--host", "127.0.0.1"])  # the classic screen has no login
        
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        # This hub runs on a computer that has the model, so it starts the real voice unless told otherwise.
        if not env.get("TTS_BACKEND") and not env.get("TTS_PROVIDER"):
            env["TTS_BACKEND"] = "voxcpm"
        env["GRADIO_SERVER_PORT"] = str(self.port)

        self.append_log_line(f"🚀 Launching {self.name}...")
        self.append_log_line(f"   Command: {' '.join(cmd)}")
        self.append_log_line("   Note: Initial model loading takes ~15–30s on Apple Silicon / GPU.")

        try:
            if self.log_file_handle and not self.log_file_handle.closed:
                self.log_file_handle.close()

            self.log_file_handle = open(self.log_file_path, "a", buffering=1, encoding="utf-8")

            self.process = subprocess.Popen(
                cmd,
                cwd=str(WORKSPACE_DIR),
                stdout=self.log_file_handle,
                stderr=subprocess.STDOUT,
                env=env,
                preexec_fn=os.setsid if hasattr(os, "setsid") else None,
            )
            self.pid = self.process.pid
            self.start_time = time.time()
            self.append_log_line(f"✅ Process started with PID {self.pid}")

        except Exception as e:
            self.append_log_line(f"❌ Failed to spawn process: {e}")
            self.process = None
            self.pid = None
            raise

    def stop(self, timeout: float = 3.0):
        if not self.is_alive():
            self.pid = None
            return

        self.append_log_line(f"⏹ Stopping process PID {self.pid}...")
        
        try:
            if hasattr(os, "killpg") and self.pid:
                try:
                    os.killpg(os.getpgid(self.pid), signal.SIGTERM)
                except ProcessLookupError:
                    pass
            elif self.process:
                self.process.terminate()

            for _ in range(int(timeout * 10)):
                if not self.is_alive():
                    break
                time.sleep(0.1)

            if self.is_alive():
                self.append_log_line(f"⚠️ Force killing PID {self.pid}...")
                if hasattr(os, "killpg") and self.pid:
                    try:
                        os.killpg(os.getpgid(self.pid), signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                elif self.process:
                    self.process.kill()
        except Exception as e:
            self.append_log_line(f"❌ Stop error: {e}")
        finally:
            self.process = None
            self.pid = None
            if self.log_file_handle and not self.log_file_handle.closed:
                try:
                    self.log_file_handle.close()
                except Exception:
                    pass
            kill_process_on_port(self.port)
            self.append_log_line("🛑 Service is stopped.")

    def restart(self, port: Optional[int] = None, device: Optional[str] = None, model_id: Optional[str] = None):
        self.stop()
        time.sleep(0.3)
        self.start(port=port, device=device, model_id=model_id)


class ServiceManager:
    def __init__(self):
        self.services: Dict[str, ManagedService] = {
            "server": ManagedService(
                service_id="server",
                name="Koda Voice",
                description="The website, studio and API your customers use.",
                script_path="server.py",
                default_port=8000,
                default_device="auto",
                default_model="openbmb/VoxCPM2",
                url_path="/",
                docs_path="/docs",
            ),
            "app": ManagedService(
                service_id="app",
                name="Classic studio",
                description="The original Gradio screen. It has no login, so keep it private.",
                script_path="app.py",
                default_port=8808,
                default_device="auto",
                default_model="openbmb/VoxCPM2",
                url_path="/",
            ),
            "lora": ManagedService(
                service_id="lora",
                name="Voice training",
                description="Train a custom voice model from your own recordings.",
                script_path="lora_ft_webui.py",
                default_port=7861,
                default_device="auto",
                url_path="/",
            ),
        }

    def get_service(self, service_id: str) -> ManagedService:
        if service_id not in self.services:
            raise HTTPException(status_code=404, detail=f"Service '{service_id}' not found")
        return self.services[service_id]

    def stop_all(self):
        for s in self.services.values():
            if s.is_alive():
                s.stop()


manager = ServiceManager()

def _cleanup_handler(*args):
    logger.info("Admin manager shutting down, stopping child services...")
    manager.stop_all()
    sys.exit(0)

signal.signal(signal.SIGINT, _cleanup_handler)
signal.signal(signal.SIGTERM, _cleanup_handler)


# ---------------------------------------------------------------------------
# FastAPI Endpoints
# ---------------------------------------------------------------------------

app = FastAPI(title="VoxCPM Admin Control Hub", version="2.6.0")


@app.middleware("http")
async def block_other_websites(request: Request, call_next):
    """The hub has no login, so a web page open in the same browser must not reach it."""
    if request.url.path != "/" and request.headers.get("sec-fetch-site") in ("cross-site", "same-site"):
        return JSONResponse({"detail": "Blocked: request came from another website."}, status_code=403)
    return await call_next(request)


class ServiceActionRequest(BaseModel):
    port: Optional[int] = None
    device: Optional[str] = None
    model_id: Optional[str] = None


@app.get("/health")
async def health():
    return {"status": "ok", "service": "VoxCPM Admin Manager", "port": 8809}


@app.get("/api/status")
async def get_all_status():
    services_list = [s.get_status_dict() for s in manager.services.values()]
    hw_info = get_system_hardware_info()
    public_url = None
    pub_file = WORKSPACE_DIR / "data" / "public_share_url.txt"
    if pub_file.exists():
        try:
            content = pub_file.read_text().strip()
            if content.startswith("http"):
                public_url = content
        except Exception:
            pass
    return {
        "services": services_list,
        "system": hw_info,
        "admin_port": 8809,
        "public_url": public_url,
    }


def _do_start(service_id: str, port: Optional[int] = None, device: Optional[str] = None, model_id: Optional[str] = None):
    service = manager.get_service(service_id)
    service.start(port=port, device=device, model_id=model_id)
    return {"success": True, "message": f"Service '{service.name}' started", "service": service.get_status_dict()}

def _do_stop(service_id: str):
    service = manager.get_service(service_id)
    service.stop()
    return {"success": True, "message": f"Service '{service.name}' stopped", "service": service.get_status_dict()}

def _do_restart(service_id: str, port: Optional[int] = None, device: Optional[str] = None, model_id: Optional[str] = None):
    service = manager.get_service(service_id)
    service.restart(port=port, device=device, model_id=model_id)
    return {"success": True, "message": f"Service '{service.name}' restarted", "service": service.get_status_dict()}


@app.get("/api/services/{service_id}/start")
async def api_get_start(service_id: str, port: Optional[int] = None, device: Optional[str] = None, model_id: Optional[str] = None):
    try:
        return _do_start(service_id, port, device, model_id)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@app.post("/api/services/{service_id}/start")
async def api_post_start(service_id: str, req: Optional[ServiceActionRequest] = None):
    p = req.port if req else None
    d = req.device if req else None
    m = req.model_id if req else None
    try:
        return _do_start(service_id, p, d, m)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/services/{service_id}/stop")
@app.post("/api/services/{service_id}/stop")
async def api_stop(service_id: str):
    try:
        return _do_stop(service_id)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/services/{service_id}/restart")
async def api_get_restart(service_id: str, port: Optional[int] = None, device: Optional[str] = None, model_id: Optional[str] = None):
    try:
        return _do_restart(service_id, port, device, model_id)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@app.post("/api/services/{service_id}/restart")
async def api_post_restart(service_id: str, req: Optional[ServiceActionRequest] = None):
    p = req.port if req else None
    d = req.device if req else None
    m = req.model_id if req else None
    try:
        return _do_restart(service_id, p, d, m)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/services/{service_id}/logs")
async def api_get_logs(service_id: str, limit: int = 300):
    service = manager.get_service(service_id)
    return {"id": service_id, "logs": service.get_logs(limit=limit)}


@app.get("/api/services/{service_id}/logs/clear")
@app.post("/api/services/{service_id}/logs/clear")
async def api_clear_logs(service_id: str):
    service = manager.get_service(service_id)
    service.clear_logs()
    return {"success": True}


@app.get("/api/start-all")
@app.post("/api/start-all")
async def api_start_all():
    results = {}
    for sid, s in manager.services.items():
        if not s.is_alive():
            try:
                s.start()
                results[sid] = "started"
            except Exception as e:
                results[sid] = f"error: {e}"
        else:
            results[sid] = "already_running"
    return {"success": True, "results": results}


@app.get("/api/stop-all")
@app.post("/api/stop-all")
async def api_stop_all():
    manager.stop_all()
    return {"success": True, "message": "All services stopped."}


# Convenience quick trigger endpoints
@app.get("/start")
async def quick_start_main():
    server_svc = manager.get_service("server")
    if not server_svc.is_alive():
        try:
            server_svc.start()
        except Exception as e:
            logger.warning(f"Error starting main server: {e}")
    return RedirectResponse(url="/?action=started&service=server", status_code=303)


@app.get("/stop")
async def quick_stop_main():
    server_svc = manager.get_service("server")
    server_svc.stop()
    return RedirectResponse(url="/?action=stopped&service=server", status_code=303)


@app.get("/restart")
async def quick_restart_main():
    server_svc = manager.get_service("server")
    server_svc.restart()
    return RedirectResponse(url="/?action=restarted&service=server", status_code=303)


# ---------------------------------------------------------------------------
# API Key Management Endpoints (ElevenLabs-style)
# ---------------------------------------------------------------------------

class KeyCreateRequest(BaseModel):
    name: str = "New customer"
    role: str = "customer"


class KeyRoleRequest(BaseModel):
    role: str


@app.get("/api/keys")
async def api_list_keys():
    store = get_api_key_store()
    activity = get_activity_store()
    return {"keys": [{**k, "usage": activity.usage(k["id"])} for k in store.list_all(expose_full_key=False)]}


@app.post("/api/keys")
async def api_create_key(req: KeyCreateRequest):
    store = get_api_key_store()
    created = store.create(name=req.name, role=req.role)
    return {
        "success": True,
        "key": created.to_dict(expose_full_key=True),
        "warning": "Copy this secret key now. For security, full keys are masked afterwards.",
    }


@app.delete("/api/keys/{key_id}")
async def api_delete_key(key_id: str):
    store = get_api_key_store()
    if not store.delete(key_id):
        raise HTTPException(status_code=404, detail="API Key not found")
    return {"success": True, "deleted": key_id}


@app.post("/api/keys/{key_id}/toggle")
async def api_toggle_key(key_id: str):
    store = get_api_key_store()
    updated = store.toggle_active(key_id)
    if not updated:
        raise HTTPException(status_code=404, detail="API Key not found")
    return {"success": True, "key": updated.to_dict(expose_full_key=False)}


@app.get("/api/keys/{key_id}/reveal")
async def api_reveal_key(key_id: str):
    store = get_api_key_store()
    key_obj = store.get_by_id(key_id)
    if not key_obj:
        raise HTTPException(status_code=404, detail="API Key not found")
    return {"id": key_obj.id, "name": key_obj.name, "key": key_obj.key}


@app.post("/api/keys/{key_id}/role")
async def api_key_role(key_id: str, req: KeyRoleRequest):
    updated = get_api_key_store().set_role(key_id, req.role)
    if not updated:
        raise HTTPException(status_code=404, detail="API Key not found")
    return {"success": True, "key": updated.to_dict(expose_full_key=False)}


# ---------------------------------------------------------------------------
# Voices offered to customers, and website settings
# ---------------------------------------------------------------------------

class ShareRequest(BaseModel):
    shared: bool


class SiteRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=40)
    contact_url: str = Field("", max_length=300)
    contact_label: str = Field("", max_length=40)
    demo_enabled: bool = True
    prices: Dict[str, str] = {}


@app.get("/api/voices")
async def api_voices():
    names = {k["id"]: k["name"] for k in get_api_key_store().list_all()}
    return {"voices": [
        {"id": p.id, "name": p.name, "description": p.description, "cloned": p.has_reference_audio,
         "shared": p.shared, "owner": names.get(p.owner_id, "")}
        for p in get_profile_store().list_all()
    ]}


@app.post("/api/voices/{voice_id}/share")
async def api_share_voice(voice_id: str, req: ShareRequest):
    store = get_profile_store()
    profile = store.load(voice_id)
    if not profile:
        raise HTTPException(status_code=404, detail="Voice not found")
    profile.shared = req.shared
    store.save(profile)
    return {"success": True, "shared": profile.shared}


@app.get("/api/site")
async def api_get_site():
    return load_site()


@app.post("/api/site")
async def api_save_site(req: SiteRequest):
    if req.contact_url and not re.match(r"^(https://|mailto:|tel:)", req.contact_url):
        raise HTTPException(status_code=400, detail="The contact link must start with https://, mailto: or tel:")
    return save_site(req.model_dump())


mount_web(app, "admin.html", ["/"])


# ---------------------------------------------------------------------------
# Main Entry Point
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="VoxCPM Admin Control Hub")
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Host address to bind (default: 127.0.0.1). The admin hub has no auth and can mint API keys; "
        "only bind 0.0.0.0 on a trusted network.",
    )
    parser.add_argument("--port", type=int, default=8809, help="Admin interface port (default: 8809)")
    parser.add_argument("--auto-start", action="store_true", help="Auto-start default core VoxCPM server on boot")
    args = parser.parse_args()

    print(f"\n=======================================================")
    print(f"⚡ VoxCPM Admin Control Hub starting on http://{args.host}:{args.port}")
    print(f"👉 Open Admin Dashboard:  http://localhost:{args.port}/")
    print(f"👉 Quick Start Endpoint:  http://localhost:{args.port}/start")
    print(f"👉 Status API:            http://localhost:{args.port}/api/status")
    if args.auto_start:
        print(f"🚀 Auto-start enabled: launching core VoxCPM server...")
    print(f"=======================================================\n")

    if args.auto_start:
        try:
            server_svc = manager.get_service("server")
            if not server_svc.is_alive():
                server_svc.start()
        except Exception as e:
            logger.warning(f"Failed to auto-start core server: {e}")

    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()


import os
import json
import base64
import tempfile
import subprocess
from pathlib import Path

try:
    import docker
except ImportError:
    docker = None

IMAGE_NAME = "ai-analyst-sandbox:latest"


def is_docker_available() -> tuple[bool, str]:
    if docker is None:
        return False, "docker package not installed"
    try:
        client = docker.from_env()
        client.ping()
        return True, "Docker is running"
    except Exception as e:
        return False, str(e)


def ensure_sandbox_image():
    available, _ = is_docker_available()
    if not available:
        return
    client = docker.from_env()
    try:
        client.images.get(IMAGE_NAME)
    except Exception:
        # Look for Dockerfile.sandbox at project root
        build_path = Path(__file__).parent.parent.resolve()
        if not (build_path / "Dockerfile.sandbox").exists():
            build_path = Path(".").resolve()
        client.images.build(path=str(build_path), dockerfile="Dockerfile.sandbox", tag=IMAGE_NAME, rm=True)


def run_in_sandbox(python_code: str, data: list[dict], timeout: int = 15) -> dict:
    docker_active, _ = is_docker_available()
    
    with tempfile.TemporaryDirectory() as temp_dir:
        temp_path = Path(temp_dir)
        
        # Save data.json and script.py
        with open(temp_path / "data.json", "w", encoding="utf-8") as f:
            json.dump(data, f, default=str, indent=2)
            
        with open(temp_path / "script.py", "w", encoding="utf-8") as f:
            f.write(python_code)

        chart_file = temp_path / "chart.png"
        logs = ""
        mode = "docker" if docker_active else "local"

        if docker_active:
            try:
                ensure_sandbox_image()
                client = docker.from_env()
                container = client.containers.run(
                    image=IMAGE_NAME,
                    command=["python", "script.py"],
                    volumes={str(temp_path.resolve()): {"bind": "/workspace", "mode": "rw"}},
                    network_mode="none",
                    mem_limit="512m",
                    working_dir="/workspace",
                    remove=True,
                    detach=False
                )
                logs = container.decode("utf-8") if isinstance(container, bytes) else str(container)
            except Exception as e:
                return {"success": False, "image_base64": None, "logs": str(e), "error": str(e)}
        else:
            # Fallback to local python runner if Docker is off
            try:
                import sys
                proc = subprocess.run(
                    [sys.executable, str(temp_path / "script.py")],
                    cwd=str(temp_path),
                    capture_output=True,
                    text=True,
                    timeout=timeout
                )
                logs = f"{proc.stdout}\n{proc.stderr}".strip()
                if proc.returncode != 0:
                    return {"success": False, "image_base64": None, "logs": logs, "error": proc.stderr}
            except Exception as e:
                return {"success": False, "image_base64": None, "logs": str(e), "error": str(e)}

        # Return base64 chart if generated
        if chart_file.exists() and chart_file.stat().st_size > 0:
            with open(chart_file, "rb") as img:
                b64 = base64.b64encode(img.read()).decode("utf-8")
            return {"success": True, "image_base64": b64, "logs": logs, "error": None}
        
        return {"success": False, "image_base64": None, "logs": logs, "error": "No chart.png was generated."}

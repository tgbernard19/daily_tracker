"""Start the API and the Streamlit app together:  python run.py

Ctrl+C stops both. Set DAILY_TRACKER_DB to use another database file,
and API_PORT / UI_PORT to change the ports (8000 and 8501).
"""
import os
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main() -> int:
    api_port = os.environ.get("API_PORT", "8000")
    ui_port = os.environ.get("UI_PORT", "8501")
    env = {**os.environ, "DAILY_TRACKER_API_URL": f"http://127.0.0.1:{api_port}"}

    # Treat a plain `kill` like Ctrl+C, so both children are always stopped.
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))

    children = []
    try:
        api = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", api_port],
            cwd=ROOT,
            env=env,
        )
        children.append(api)
        for _ in range(100):
            if api.poll() is not None:
                print("The API failed to start; see the error above.", file=sys.stderr)
                return api.returncode or 1
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{api_port}/health", timeout=1)
                break
            except OSError:
                time.sleep(0.2)
        ui = subprocess.Popen(
            [sys.executable, "-m", "streamlit", "run", "streamlit_app.py", "--server.port", ui_port],
            cwd=ROOT,
            env=env,
        )
        children.append(ui)
        return ui.wait()
    except KeyboardInterrupt:
        return 0
    finally:
        for child in reversed(children):
            if child.poll() is None:
                child.terminate()
        for child in children:
            child.wait()

if __name__ == "__main__":
    sys.exit(main())

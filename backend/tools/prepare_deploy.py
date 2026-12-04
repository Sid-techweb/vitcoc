"""Install backend dependencies and download verified Scout weights before deployment.

Run from any directory: python backend/tools/prepare_deploy.py
Use the deployment virtual environment; this does not start the server.
"""
from pathlib import Path
import subprocess
import sys


def main() -> None:
    root = Path(__file__).resolve().parents[2]
    subprocess.run(
        [sys.executable, "-m", "pip", "install", "-r", str(root / "requirements.txt")],
        cwd=root, check=True,
    )
    subprocess.run(
        [sys.executable, str(root / "backend/scout/tools/download_weights.py")],
        cwd=root, check=True,
    )


if __name__ == "__main__":
    main()

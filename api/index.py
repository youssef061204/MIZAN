"""Entry point for the public walkthrough on Vercel. Real deployments use the Dockerfile."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["MIZAN_ENV"] = "demo"

from config.wsgi import application as app  # noqa: E402,F401

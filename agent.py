"""Entry point for the starter kit's evaluate.py:  python starter_kit/evaluate.py --agent agent.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kairos.agent import Agent  # noqa: E402,F401

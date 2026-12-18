"""Entry point: python run_server.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gira_logic.server import main  # noqa: E402

main()

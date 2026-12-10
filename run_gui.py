#!/usr/bin/env python3
"""Qt GUI launcher (needs: pip install PySide6).  python run_gui.py [song.mml]
For the no-install version use pmd_simple.py instead."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pmdstudio.gui import run
run(sys.argv[1:])

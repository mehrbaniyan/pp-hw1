#!/usr/bin/env python3
"""Thin alias for plot_main_sweep.py to avoid duplicate plotting code while preserving CLI usage."""
import runpy
from pathlib import Path

if __name__ == '__main__':
    runpy.run_path(str(Path(__file__).with_name('plot_main_sweep.py')), run_name='__main__')

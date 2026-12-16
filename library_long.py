"""Compatibility entry point for the native long-mate pipeline."""
import runpy
import sys
from pathlib import Path

if __name__ == '__main__':
    directory = Path(__file__).resolve().parent / 'longmate'
    sys.path.insert(0, str(directory))
    runpy.run_path(str(directory / 'run.py'), run_name='__main__')

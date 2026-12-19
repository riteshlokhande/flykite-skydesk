"""Starts the real app.py with stand-in models and invented text, to look at the layout: streamlit run tests/standin_app.py"""
import sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / 'tests'))
import fakes
fakes.patch_for_app(tempfile.mkdtemp())
exec(compile(open(ROOT / 'app.py').read(), str(ROOT / 'app.py'), 'exec'))

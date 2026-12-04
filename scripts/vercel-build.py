"""Build static/OCR assets; never migrate a database or send mail during a build."""
from pathlib import Path
import subprocess
import sys

root = Path(__file__).resolve().parents[1]
subprocess.run([sys.executable, str(root / 'scripts' / 'install-identity-ocr.py')], cwd=root, check=True)
subprocess.run([sys.executable, str(root / 'manage.py'), 'collectstatic', '--noinput'], cwd=root, check=True)

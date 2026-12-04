"""Build production only; previews must not connect to production data."""
import os
import sys

sys.exit(1 if os.environ.get('VERCEL_ENV') == 'production' else 0)

import sys
from pathlib import Path

# Make the `data` package importable as `data.*` (repo root on sys.path).
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

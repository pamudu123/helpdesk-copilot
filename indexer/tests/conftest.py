import os
import sys
import tempfile
from pathlib import Path

# Tests never call the embedding API and never touch the shared `app` database or the real reports.
os.environ["EMBED_FAKE"] = "1"
os.environ.setdefault("INDEXER_TEST_DSN", "postgresql://postgres@127.0.0.1:54329/indexer_test")
os.environ["DATABASE_URL"] = os.environ["INDEXER_TEST_DSN"]
os.environ["INDEXER_REPORTS"] = tempfile.mkdtemp(prefix="indexer_reports_")
os.environ["GROUND_TRUTH"] = os.path.join(os.environ["INDEXER_REPORTS"], "no_ground_truth.json")
sys.path.insert(0, str(Path(__file__).parent))

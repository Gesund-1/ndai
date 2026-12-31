from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DATABASE = DATA_DIR / "knowledge.db"

USER_AGENT = "SundAi/0.1 (local educational research)"
WIKI_API = "https://id.wikipedia.org/w/api.php"

MAX_ARTICLE_CHARS = 30000
DEFAULT_RESULTS = 3

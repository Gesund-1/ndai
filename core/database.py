import sqlite3

from core.config import DATABASE, DATA_DIR
from core import native


_LAST_SEARCH_BACKEND = "python"


def connect():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DATABASE)
    db.row_factory = sqlite3.Row
    return db


def initialize():
    with connect() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS articles (
                page_id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                url TEXT,
                revision INTEGER,
                learned_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS learning_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                topic TEXT NOT NULL,
                articles_found INTEGER DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Migrasi aman untuk database yang sudah dibuat sebelumnya.
        columns = {
            row["name"]
            for row in db.execute(
                "PRAGMA table_info(learning_events)"
            ).fetchall()
        }

        if "articles_rejected" not in columns:
            db.execute("""
                ALTER TABLE learning_events
                ADD COLUMN articles_rejected INTEGER DEFAULT 0
            """)
        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_article_title
            ON articles(title)
        """)


def save_article(article):
    with connect() as db:
        db.execute("""
            INSERT INTO articles
                (page_id, title, content, url, revision)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(page_id) DO UPDATE SET
                title=excluded.title,
                content=excluded.content,
                url=excluded.url,
                revision=excluded.revision,
                learned_at=CURRENT_TIMESTAMP
        """, (
            article["page_id"],
            article["title"],
            article["content"],
            article["url"],
            article["revision"]
        ))


def record_learning(topic, count, rejected=0):
    with connect() as db:
        db.execute("""
            INSERT INTO learning_events(
                topic, articles_found, articles_rejected
            )
            VALUES (?, ?, ?)
        """, (topic, count, rejected))


def _python_search(query, rows, limit):
    words = set(query.lower().split())
    results = []

    for row in rows:
        title = row["title"].lower()
        content = row["content"].lower()

        score = sum(
            3 if word in title else 0
            for word in words
        )
        score += sum(
            content.count(word)
            for word in words
        )

        if score > 0:
            results.append((score, row))

    results.sort(key=lambda item: item[0], reverse=True)
    return [row for _, row in results[:limit]]


def search_articles(query, limit=5):
    global _LAST_SEARCH_BACKEND

    _LAST_SEARCH_BACKEND = "python"

    if not isinstance(query, str):
        raise TypeError("query harus berupa string")

    if limit < 1:
        return []

    with connect() as db:
        rows = db.execute(
            "SELECT * FROM articles"
        ).fetchall()

    if not rows:
        return []

    # Utamakan mesin BM25 C++ jika tersedia.
    if native.available():
        try:
            documents = [
                row["title"] + "\n" + row["content"]
                for row in rows
            ]

            scores = native.rank_documents(query, documents)

            if scores is None or len(scores) != len(rows):
                raise RuntimeError("Jumlah skor native tidak sesuai.")

            ranked = [
                (scores[index], index, row)
                for index, row in enumerate(rows)
                if scores[index] > 0
            ]

            ranked.sort(
                key=lambda item: (-item[0], item[1])
            )

            _LAST_SEARCH_BACKEND = "cpp-bm25"

            return [
                row for _, _, row in ranked[:limit]
            ]

        except Exception as error:
            print(
                f"[WARNING] C++ retrieval gagal: {error}"
            )
            print("[FALLBACK] Menggunakan pencarian Python.")

    return _python_search(query, rows, limit)


def retrieval_backend():
    return _LAST_SEARCH_BACKEND


def statistics():
    with connect() as db:
        articles = db.execute(
            "SELECT COUNT(*) FROM articles"
        ).fetchone()[0]

        events = db.execute(
            "SELECT COUNT(*) FROM learning_events"
        ).fetchone()[0]

        rejected = db.execute(
            "SELECT COALESCE(SUM(articles_rejected), 0) "
            "FROM learning_events"
        ).fetchone()[0]

    return {
        "articles": articles,
        "learning_events": events,
        "rejected_articles": rejected
    }


def learning_topic_counts():
    """Mengambil jumlah percobaan belajar untuk setiap topik."""
    with connect() as db:
        rows = db.execute("""
            SELECT topic, COUNT(*) AS attempts
            FROM learning_events
            GROUP BY topic
        """).fetchall()

    return {
        row["topic"]: row["attempts"]
        for row in rows
    }

import sqlite3

from core.config import DATABASE, DATA_DIR
from core import native


_LAST_SEARCH_BACKEND = "python"


def connect():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DATABASE)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def initialize():
    with connect() as db:
        current_version = db.execute(
            "PRAGMA user_version"
        ).fetchone()[0]

        if current_version > 1:
            raise RuntimeError(
                f"Database schema v{current_version} "
                "lebih baru daripada versi aplikasi."
            )

        # Skema lama tetap dipertahankan.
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

        # Identitas penyedia sumber pengetahuan.
        db.execute("""
            CREATE TABLE IF NOT EXISTS knowledge_sources (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_key TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                base_url TEXT,
                source_type TEXT NOT NULL DEFAULT 'api',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                CHECK(length(trim(source_key)) > 0),
                CHECK(length(trim(name)) > 0)
            )
        """)

        # Dokumen dari berbagai penyedia.
        db.execute("""
            CREATE TABLE IF NOT EXISTS knowledge_documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_id INTEGER NOT NULL,
                external_id TEXT NOT NULL,
                title TEXT NOT NULL,
                content TEXT NOT NULL DEFAULT '',
                url TEXT,
                published_at TEXT,
                retrieved_at TEXT DEFAULT CURRENT_TIMESTAMP,
                content_hash TEXT,
                metadata_json TEXT,
                FOREIGN KEY(source_id)
                    REFERENCES knowledge_sources(id)
                    ON DELETE RESTRICT,
                UNIQUE(source_id, external_id),
                CHECK(length(trim(external_id)) > 0),
                CHECK(length(trim(title)) > 0)
            )
        """)

        # Identitas konsep utama.
        db.execute("""
            CREATE TABLE IF NOT EXISTS concepts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                canonical_name TEXT NOT NULL,
                normalized_name TEXT NOT NULL UNIQUE,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                CHECK(length(trim(canonical_name)) > 0),
                CHECK(length(trim(normalized_name)) > 0)
            )
        """)

        # Nama alternatif atau alias konsep.
        db.execute("""
            CREATE TABLE IF NOT EXISTS concept_aliases (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                concept_id INTEGER NOT NULL,
                alias TEXT NOT NULL,
                normalized_alias TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(concept_id)
                    REFERENCES concepts(id)
                    ON DELETE CASCADE,
                UNIQUE(concept_id, normalized_alias),
                CHECK(length(trim(alias)) > 0),
                CHECK(length(trim(normalized_alias)) > 0)
            )
        """)

        # Bukti definisi yang berasal dari dokumen.
        db.execute("""
            CREATE TABLE IF NOT EXISTS concept_evidence (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                concept_id INTEGER NOT NULL,
                document_id INTEGER NOT NULL,
                definition TEXT NOT NULL,
                evidence_text TEXT NOT NULL,
                confidence REAL NOT NULL DEFAULT 0.0,
                status TEXT NOT NULL DEFAULT 'candidate',
                extraction_method TEXT NOT NULL DEFAULT 'pattern',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(concept_id)
                    REFERENCES concepts(id)
                    ON DELETE CASCADE,
                FOREIGN KEY(document_id)
                    REFERENCES knowledge_documents(id)
                    ON DELETE RESTRICT,
                UNIQUE(concept_id, document_id, evidence_text),
                CHECK(confidence >= 0.0 AND confidence <= 1.0),
                CHECK(status IN (
                    'candidate', 'reviewed', 'verified', 'rejected'
                )),
                CHECK(length(trim(definition)) > 0),
                CHECK(length(trim(evidence_text)) > 0)
            )
        """)

        # Hubungan antarkonsep.
        db.execute("""
            CREATE TABLE IF NOT EXISTS concept_relations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_concept_id INTEGER NOT NULL,
                target_concept_id INTEGER NOT NULL,
                relation_type TEXT NOT NULL,
                evidence_id INTEGER,
                confidence REAL NOT NULL DEFAULT 0.0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(source_concept_id)
                    REFERENCES concepts(id)
                    ON DELETE CASCADE,
                FOREIGN KEY(target_concept_id)
                    REFERENCES concepts(id)
                    ON DELETE CASCADE,
                FOREIGN KEY(evidence_id)
                    REFERENCES concept_evidence(id)
                    ON DELETE SET NULL,
                CHECK(source_concept_id != target_concept_id),
                CHECK(confidence >= 0.0 AND confidence <= 1.0),
                CHECK(length(trim(relation_type)) > 0)
            )
        """)

        # Indeks untuk pencarian dan penghubung data.
        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_documents_source
            ON knowledge_documents(source_id)
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_concepts_normalized
            ON concepts(normalized_name)
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_alias_normalized
            ON concept_aliases(normalized_alias)
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_evidence_concept
            ON concept_evidence(concept_id)
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_evidence_document
            ON concept_evidence(document_id)
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_relations_source
            ON concept_relations(source_concept_id)
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_relations_target
            ON concept_relations(target_concept_id)
        """)

        # Daftarkan Wikipedia tanpa menggandakan sumber.
        db.execute("""
            INSERT INTO knowledge_sources(
                source_key, name, base_url, source_type
            )
            VALUES (?, ?, ?, ?)
            ON CONFLICT(source_key) DO NOTHING
        """, (
            "wikipedia_id",
            "Wikipedia Bahasa Indonesia",
            "https://id.wikipedia.org",
            "encyclopedia_api",
        ))

        db.execute("PRAGMA user_version = 1")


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

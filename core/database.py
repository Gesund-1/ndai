import sqlite3
import hashlib
import json
import re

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



# Kata umum yang tidak membantu pencarian topik.
SEARCH_STOPWORDS = {
    "apa", "apakah", "itu", "ini", "yang", "dan", "atau",
    "dengan", "tentang", "untuk", "dari", "pada", "di",
    "ke", "dalam", "adalah", "merupakan", "sebagai",
    "bagaimana", "mengapa", "kapan", "siapa", "dimana",
    "jelaskan", "terangkan", "pengertian", "definisi",
    "dimaksud", "sebuah", "suatu", "yaitu", "yakni",
    "the", "a", "an", "is", "are", "of", "and", "or",
    "what", "which", "who", "how", "why", "when",
    "explain", "about", "with", "for", "from", "to",
    "in", "on", "by", "as", "that", "this",
    "topik",
}


def _search_tokens(value):
    """Tokenisasi kata utuh dan buang kata umum."""
    tokens = re.findall(r"[^\W_]+", str(value or "").casefold())
    return [
        token for token in tokens
        if token not in SEARCH_STOPWORDS
        and not token.isdigit()
    ]



def _rank_search_results(
    query_tokens, rows, scores=None, limit=5,
    allow_content_only=False,
):
    """Urutkan hasil berdasarkan kecocokan judul, isi, lalu BM25."""
    query_set = set(query_tokens)
    ranked = []

    for index, row in enumerate(rows):
        title_tokens = set(_search_tokens(row["title"]))
        content_tokens = set(_search_tokens(row["content"]))

        title_matches = query_set & title_tokens
        content_matches = query_set & content_tokens

        # Pencarian normal wajib cocok dengan judul.
        # Mode content-only membutuhkan cakupan kata yang ketat.
        if not title_matches:
            if not allow_content_only:
                continue

            required_matches = (
                len(query_set)
                if len(query_set) <= 3
                else (3 * len(query_set) + 3) // 4
            )

            if len(content_matches) < required_matches:
                continue

        if not title_matches and not content_matches:
            continue

        if scores is not None:
            relevance_score = scores[index]
        else:
            relevance_score = sum(
                content_tokens.count(word)
                if isinstance(content_tokens, list) else
                row["content"].casefold().split().count(word)
                for word in query_set
            )

        ranked.append((
            len(title_matches),
            len(content_matches),
            relevance_score,
            index,
            row,
        ))

    ranked.sort(
        key=lambda item: (
            -item[0],
            -item[1],
            -item[2],
            item[3],
        )
    )

    return [item[4] for item in ranked[:limit]]


def _python_search(query, rows, limit, allow_content_only=False):
    query_tokens = _search_tokens(query)

    if not query_tokens:
        return []

    return _rank_search_results(
        query_tokens,
        rows,
        scores=None,
        limit=limit,
        allow_content_only=allow_content_only,
    )


def search_articles(query, limit=5, allow_content_only=False):
    global _LAST_SEARCH_BACKEND

    _LAST_SEARCH_BACKEND = "python"

    if not isinstance(query, str):
        raise TypeError("query harus berupa string")

    if limit < 1:
        return []

    query_tokens = _search_tokens(query)

    if not query_tokens:
        return []

    clean_query = " ".join(query_tokens)

    with connect() as db:
        rows = db.execute(
            "SELECT * FROM articles"
        ).fetchall()

    if not rows:
        return []

    if native.available():
        try:
            documents = [
                row["title"] + "\n" + row["content"]
                for row in rows
            ]

            scores = native.rank_documents(clean_query, documents)

            if scores is None or len(scores) != len(rows):
                raise RuntimeError("Jumlah skor native tidak sesuai.")

            _LAST_SEARCH_BACKEND = "cpp-bm25"

            return _rank_search_results(
                query_tokens,
                rows,
                scores=scores,
                limit=limit,
                allow_content_only=allow_content_only,
            )

        except Exception as error:
            print(f"[WARNING] C++ retrieval gagal: {error}")
            print("[FALLBACK] Menggunakan pencarian Python.")

    return _python_search(
        clean_query, rows, limit,
        allow_content_only=allow_content_only,
    )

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


def _normalize_knowledge_name(value):
    """Normalisasi nama konsep untuk pencocokan identitas."""
    if not isinstance(value, str):
        raise TypeError("Nama konsep harus berupa string.")

    value = re.sub(r"[^\w]+", " ", value.casefold())
    return re.sub(r"\s+", " ", value).strip()


def register_knowledge_source(
    source_key,
    name,
    base_url=None,
    source_type="api",
):
    """Mendaftarkan sumber pengetahuan atau memperbarui metadatanya."""
    source_key = str(source_key).strip()
    name = str(name).strip()

    if not source_key or not name:
        raise ValueError("source_key dan name wajib diisi.")

    with connect() as db:
        db.execute("""
            INSERT INTO knowledge_sources(
                source_key, name, base_url, source_type
            )
            VALUES (?, ?, ?, ?)
            ON CONFLICT(source_key) DO UPDATE SET
                name=excluded.name,
                base_url=excluded.base_url,
                source_type=excluded.source_type
        """, (source_key, name, base_url, source_type))

        row = db.execute("""
            SELECT id
            FROM knowledge_sources
            WHERE source_key = ?
        """, (source_key,)).fetchone()

        return row["id"]


def save_knowledge_document(
    source_key,
    external_id,
    title,
    content="",
    url=None,
    published_at=None,
    metadata=None,
):
    """Menyimpan dokumen dengan identitas sumber dan ID eksternal."""
    source_key = str(source_key).strip()
    external_id = str(external_id).strip()
    title = str(title).strip()
    content = content if isinstance(content, str) else ""

    if not source_key or not external_id or not title:
        raise ValueError(
            "source_key, external_id, dan title wajib diisi."
        )

    if metadata is None:
        metadata_json = None
    elif isinstance(metadata, str):
        metadata_json = metadata
    else:
        metadata_json = json.dumps(
            metadata,
            ensure_ascii=False,
            separators=(",", ":"),
        )

    content_hash = hashlib.sha256(
        content.encode("utf-8")
    ).hexdigest()

    with connect() as db:
        source = db.execute("""
            SELECT id
            FROM knowledge_sources
            WHERE source_key = ?
        """, (source_key,)).fetchone()

        if source is None:
            raise ValueError(
                f"Sumber belum terdaftar: {source_key}"
            )

        db.execute("""
            INSERT INTO knowledge_documents(
                source_id,
                external_id,
                title,
                content,
                url,
                published_at,
                content_hash,
                metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(source_id, external_id) DO UPDATE SET
                title=excluded.title,
                content=excluded.content,
                url=excluded.url,
                published_at=excluded.published_at,
                retrieved_at=CURRENT_TIMESTAMP,
                content_hash=excluded.content_hash,
                metadata_json=excluded.metadata_json
        """, (
            source["id"],
            external_id,
            title,
            content,
            url,
            published_at,
            content_hash,
            metadata_json,
        ))

        row = db.execute("""
            SELECT id
            FROM knowledge_documents
            WHERE source_id = ? AND external_id = ?
        """, (source["id"], external_id)).fetchone()

        return row["id"]


def _ensure_concept(db, name):
    normalized = _normalize_knowledge_name(name)

    if not normalized:
        raise ValueError("Nama konsep tidak valid.")

    db.execute("""
        INSERT INTO concepts(canonical_name, normalized_name)
        VALUES (?, ?)
        ON CONFLICT(normalized_name) DO NOTHING
    """, (name.strip(), normalized))

    row = db.execute("""
        SELECT id
        FROM concepts
        WHERE normalized_name = ?
    """, (normalized,)).fetchone()

    return row["id"]


def _ensure_concept_alias(db, concept_id, alias):
    if not isinstance(alias, str):
        return False

    alias = alias.strip()
    normalized = _normalize_knowledge_name(alias)

    if not normalized:
        return False

    canonical = db.execute("""
        SELECT normalized_name
        FROM concepts
        WHERE id = ?
    """, (concept_id,)).fetchone()

    if canonical is None:
        raise ValueError("Konsep tidak ditemukan.")

    if normalized == canonical["normalized_name"]:
        return False

    before = db.total_changes

    db.execute("""
        INSERT INTO concept_aliases(
            concept_id, alias, normalized_alias
        )
        VALUES (?, ?, ?)
        ON CONFLICT(concept_id, normalized_alias) DO NOTHING
    """, (concept_id, alias, normalized))

    return db.total_changes > before


def save_extracted_concepts(
    document_id,
    candidates,
    confidence=0.0,
):
    """
    Menyimpan kandidat ekstraksi sebagai konsep dan bukti.

    Seluruh kandidat diproses dalam satu transaksi.
    Status awal bukti selalu 'candidate'.
    """
    if not 0.0 <= float(confidence) <= 1.0:
        raise ValueError("Confidence harus antara 0 dan 1.")

    if not isinstance(candidates, (list, tuple)):
        raise TypeError("candidates harus berupa list atau tuple.")

    prepared = []

    for item in candidates:
        if not isinstance(item, dict):
            raise TypeError("Setiap kandidat harus berupa dict.")

        name = item.get("name")
        definition = item.get("definition")
        evidence = item.get("evidence")
        aliases = item.get("aliases", [])

        if not all(
            isinstance(value, str) and value.strip()
            for value in (name, definition, evidence)
        ):
            raise ValueError(
                "Nama, definisi, dan bukti wajib berupa teks."
            )

        if not isinstance(aliases, (list, tuple)):
            raise TypeError("aliases harus berupa list atau tuple.")

        prepared.append({
            "name": name.strip(),
            "definition": definition.strip(),
            "evidence": evidence.strip(),
            "aliases": aliases,
        })

    concepts_created = 0
    evidence_created = 0
    aliases_added = 0

    with connect() as db:
        document = db.execute("""
            SELECT id
            FROM knowledge_documents
            WHERE id = ?
        """, (document_id,)).fetchone()

        if document is None:
            raise ValueError(
                f"Dokumen tidak ditemukan: {document_id}"
            )

        for item in prepared:
            normalized = _normalize_knowledge_name(item["name"])

            existing = db.execute("""
                SELECT id
                FROM concepts
                WHERE normalized_name = ?
            """, (normalized,)).fetchone()

            concept_id = _ensure_concept(db, item["name"])

            if existing is None:
                concepts_created += 1

            for alias in item["aliases"]:
                if _ensure_concept_alias(
                    db, concept_id, alias
                ):
                    aliases_added += 1

            before = db.total_changes

            db.execute("""
                INSERT INTO concept_evidence(
                    concept_id,
                    document_id,
                    definition,
                    evidence_text,
                    confidence,
                    status,
                    extraction_method
                )
                VALUES (?, ?, ?, ?, ?, 'candidate', 'pattern')
                ON CONFLICT(
                    concept_id, document_id, evidence_text
                ) DO NOTHING
            """, (
                concept_id,
                document_id,
                item["definition"],
                item["evidence"],
                float(confidence),
            ))

            if db.total_changes > before:
                evidence_created += 1

    return {
        "concepts_created": concepts_created,
        "evidence_created": evidence_created,
        "aliases_added": aliases_added,
    }



def review_concept_evidence(evidence_id, decision):
    """
    Menyetujui atau menolak satu bukti konsep secara eksplisit.

    Keputusan yang diizinkan: verified atau rejected.
    Bukti hanya dapat ditinjau jika statusnya candidate/reviewed.
    Persetujuan mensyaratkan kutipan ditemukan dalam dokumen sumber.
    """
    if (
        not isinstance(evidence_id, int)
        or isinstance(evidence_id, bool)
        or evidence_id < 1
    ):
        raise ValueError("evidence_id harus berupa integer positif.")

    if not isinstance(decision, str):
        raise TypeError("decision harus berupa string.")

    decision = decision.strip().casefold()

    if decision not in {"verified", "rejected"}:
        raise ValueError(
            "decision hanya boleh 'verified' atau 'rejected'."
        )

    with connect() as db:
        row = db.execute("""
            SELECT
                e.id,
                e.status,
                e.evidence_text,
                d.content
            FROM concept_evidence e
            JOIN knowledge_documents d
                ON d.id = e.document_id
            WHERE e.id = ?
        """, (evidence_id,)).fetchone()

        if row is None:
            raise ValueError(
                f"Bukti tidak ditemukan: {evidence_id}"
            )

        previous_status = row["status"]

        if previous_status not in {"candidate", "reviewed"}:
            raise ValueError(
                "Bukti tidak dapat ditinjau dari status "
                f"'{previous_status}'."
            )

        if decision == "verified":
            quote = re.sub(
                r"\\s+", " ", row["evidence_text"]
            ).strip().casefold()

            document = re.sub(
                r"\\s+", " ", row["content"] or ""
            ).strip().casefold()

            if not quote or quote not in document:
                raise ValueError(
                    "Bukti tidak cocok dengan isi dokumen sumber."
                )

        db.execute("""
            UPDATE concept_evidence
            SET status = ?
            WHERE id = ?
        """, (decision, evidence_id))

        return {
            "evidence_id": evidence_id,
            "previous_status": previous_status,
            "status": decision,
        }


def save_concept_relation(
    source_concept_id,
    target_concept_id,
    relation_type,
    evidence_id=None,
    confidence=0.0,
):
    """Menyimpan relasi konsep tanpa menggandakan relasi identik."""
    relation_type = str(relation_type).strip()
    confidence = float(confidence)

    if not relation_type:
        raise ValueError("relation_type wajib diisi.")

    if not 0.0 <= confidence <= 1.0:
        raise ValueError("Confidence harus antara 0 dan 1.")

    if source_concept_id == target_concept_id:
        raise ValueError("Konsep tidak boleh berelasi dengan dirinya.")

    with connect() as db:
        existing = db.execute("""
            SELECT id
            FROM concept_relations
            WHERE source_concept_id = ?
              AND target_concept_id = ?
              AND relation_type = ?
              AND evidence_id IS ?
        """, (
            source_concept_id,
            target_concept_id,
            relation_type,
            evidence_id,
        )).fetchone()

        if existing is not None:
            return existing["id"]

        cursor = db.execute("""
            INSERT INTO concept_relations(
                source_concept_id,
                target_concept_id,
                relation_type,
                evidence_id,
                confidence
            )
            VALUES (?, ?, ?, ?, ?)
        """, (
            source_concept_id,
            target_concept_id,
            relation_type,
            evidence_id,
            confidence,
        ))

        return cursor.lastrowid



def search_related_concepts(
    concept_id,
    min_confidence=0.70,
    limit=5,
):
    """
    Mencari konsep terkait melalui relasi yang memiliki
    bukti berstatus verified dan confidence mencukupi.

    Relasi dapat dibaca dari kedua arah.
    Data kandidat tidak pernah digunakan.
    """
    if (
        not isinstance(concept_id, int)
        or isinstance(concept_id, bool)
        or concept_id < 1
    ):
        raise ValueError("concept_id harus berupa integer positif.")

    if not isinstance(min_confidence, (int, float)):
        raise TypeError("min_confidence harus berupa angka.")

    if not 0.0 <= min_confidence <= 1.0:
        raise ValueError("min_confidence harus antara 0 dan 1.")

    if (
        not isinstance(limit, int)
        or isinstance(limit, bool)
        or limit < 1
    ):
        raise ValueError("limit harus berupa integer positif.")

    with connect() as db:
        concept = db.execute("""
            SELECT id
            FROM concepts
            WHERE id = ?
        """, (concept_id,)).fetchone()

        if concept is None:
            raise ValueError("Konsep tidak ditemukan.")

        rows = db.execute("""
            SELECT
                CASE
                    WHEN r.source_concept_id = ?
                    THEN target.id
                    ELSE source.id
                END AS id,
                CASE
                    WHEN r.source_concept_id = ?
                    THEN target.canonical_name
                    ELSE source.canonical_name
                END AS name,
                r.relation_type,
                r.confidence,
                r.evidence_id,
                e.definition,
                e.evidence_text
            FROM concept_relations r
            JOIN concepts source
                ON source.id = r.source_concept_id
            JOIN concepts target
                ON target.id = r.target_concept_id
            JOIN concept_evidence e
                ON e.id = r.evidence_id
            WHERE (
                r.source_concept_id = ?
                OR r.target_concept_id = ?
            )
              AND e.status = 'verified'
              AND r.confidence >= ?
            ORDER BY
                r.confidence DESC,
                name COLLATE NOCASE
            LIMIT ?
        """, (
            concept_id,
            concept_id,
            concept_id,
            concept_id,
            float(min_confidence),
            limit,
        )).fetchall()

    return [dict(row) for row in rows]


def migrate_legacy_articles():
    """
    Menyalin artikel lama ke knowledge_documents.
    Tabel articles tetap dipertahankan.
    Aman dijalankan berulang kali.
    """
    inserted = 0
    skipped = 0

    with connect() as db:
        source = db.execute("""
            SELECT id
            FROM knowledge_sources
            WHERE source_key = 'wikipedia_id'
        """).fetchone()

        if source is None:
            raise RuntimeError(
                "Sumber wikipedia_id belum terdaftar."
            )

        source_id = source["id"]

        articles = db.execute("""
            SELECT page_id, title, content, url, revision
            FROM articles
            ORDER BY page_id
        """).fetchall()

        for article in articles:
            content = article["content"] or ""
            content_hash = hashlib.sha256(
                content.encode("utf-8")
            ).hexdigest()

            metadata = json.dumps({
                "legacy_table": "articles",
                "legacy_page_id": article["page_id"],
                "revision": article["revision"],
            }, ensure_ascii=False, separators=(",", ":"))

            before = db.total_changes

            db.execute("""
                INSERT INTO knowledge_documents(
                    source_id,
                    external_id,
                    title,
                    content,
                    url,
                    content_hash,
                    metadata_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(source_id, external_id) DO NOTHING
            """, (
                source_id,
                str(article["page_id"]),
                article["title"],
                content,
                article["url"],
                content_hash,
                metadata,
            ))

            if db.total_changes > before:
                inserted += 1
            else:
                skipped += 1

        total = db.execute("""
            SELECT COUNT(*)
            FROM knowledge_documents
            WHERE source_id = ?
        """, (source_id,)).fetchone()[0]

    return {
        "legacy_articles": len(articles),
        "inserted": inserted,
        "already_present": skipped,
        "source_documents_total": total,
    }




def search_concepts(query, limit=10):
    """
    Pencarian konsep berdasarkan nama, alias, dan definisi.
    Mengutamakan kecocokan nama dan menghindari kecocokan
    sebagian kata yang tidak relevan.
    """
    if not isinstance(query, str):
        raise TypeError("query harus berupa string.")

    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
        raise ValueError("limit harus berupa integer positif.")

    normalized_query = _normalize_knowledge_name(query)
    if not normalized_query:
        return []

    query_terms = normalized_query.split()
    results = []

    with connect() as db:
        concepts = db.execute("""
            SELECT
                c.id,
                c.canonical_name,
                c.normalized_name,
                COUNT(DISTINCT e.id) AS evidence_count
            FROM concepts c
            LEFT JOIN concept_evidence e
                ON e.concept_id = c.id
            GROUP BY c.id
        """).fetchall()

        for concept in concepts:
            aliases = db.execute("""
                SELECT alias, normalized_alias
                FROM concept_aliases
                WHERE concept_id = ?
                ORDER BY alias
            """, (concept["id"],)).fetchall()

            definitions = db.execute("""
                SELECT definition
                FROM concept_evidence
                WHERE concept_id = ?
            """, (concept["id"],)).fetchall()

            names = [concept["normalized_name"]]
            names.extend(
                item["normalized_alias"] for item in aliases
            )

            score = 0

            # Prioritas tertinggi: nama utama atau alias persis.
            if normalized_query == concept["normalized_name"]:
                score = 100
            elif normalized_query in names:
                score = 95

            # Kecocokan awalan nama atau alias.
            elif any(
                name.startswith(normalized_query)
                for name in names
            ):
                score = 80

            # Kecocokan sebagian nama atau alias.
            elif any(
                normalized_query in name
                for name in names
            ):
                score = 70

            else:
                # Definisi hanya cocok jika seluruh frasa query
                # ditemukan dalam satu definisi yang sama.
                for item in definitions:
                    definition = _normalize_knowledge_name(
                        item["definition"]
                    )

                    if len(query_terms) == 1:
                        matched = query_terms[0] in definition
                    else:
                        matched = normalized_query in definition

                    if matched:
                        score = 50
                        break

            if score:
                results.append({
                    "id": concept["id"],
                    "name": concept["canonical_name"],
                    "evidence_count": concept["evidence_count"],
                    "aliases": [
                        item["alias"] for item in aliases
                    ],
                    "score": score,
                })

    results.sort(
        key=lambda item: (
            -item["score"],
            -item["evidence_count"],
            item["name"].casefold(),
        )
    )

    return results[:limit]

def get_concept(name):
    """
    Mengambil satu konsep berdasarkan ID, nama utama, atau alias.
    Mengembalikan seluruh bukti dan metadata sumber.
    """
    with connect() as db:
        if isinstance(name, int):
            concept = db.execute("""
                SELECT id, canonical_name, normalized_name,
                       created_at, updated_at
                FROM concepts
                WHERE id = ?
            """, (name,)).fetchone()
        elif isinstance(name, str):
            normalized = _normalize_knowledge_name(name)
            if not normalized:
                return None

            concept = db.execute("""
                SELECT id, canonical_name, normalized_name,
                       created_at, updated_at
                FROM concepts
                WHERE normalized_name = ?
            """, (normalized,)).fetchone()

            if concept is None:
                matches = db.execute("""
                    SELECT c.id, c.canonical_name, c.normalized_name,
                           c.created_at, c.updated_at
                    FROM concepts c
                    JOIN concept_aliases a
                        ON a.concept_id = c.id
                    WHERE a.normalized_alias = ?
                    ORDER BY c.canonical_name
                """, (normalized,)).fetchall()

                if len(matches) > 1:
                    return {
                        "ambiguous": True,
                        "matches": [
                            {
                                "id": row["id"],
                                "name": row["canonical_name"],
                            }
                            for row in matches
                        ],
                    }

                concept = matches[0] if matches else None
        else:
            raise TypeError("name harus berupa string atau integer ID.")

        if concept is None:
            return None

        concept_id = concept["id"]

        aliases = db.execute("""
            SELECT alias
            FROM concept_aliases
            WHERE concept_id = ?
            ORDER BY alias
        """, (concept_id,)).fetchall()

        evidence = db.execute("""
            SELECT
                e.id AS evidence_id,
                e.definition,
                e.evidence_text,
                e.confidence,
                e.status,
                e.extraction_method,
                e.created_at,
                d.id AS document_id,
                d.title AS source_title,
                d.url AS source_url,
                s.name AS source_name,
                s.source_type
            FROM concept_evidence e
            JOIN knowledge_documents d
                ON d.id = e.document_id
            JOIN knowledge_sources s
                ON s.id = d.source_id
            WHERE e.concept_id = ?
            ORDER BY
                CASE e.status
                    WHEN 'verified' THEN 1
                    WHEN 'reviewed' THEN 2
                    WHEN 'candidate' THEN 3
                    WHEN 'rejected' THEN 4
                    ELSE 5
                END,
                e.created_at,
                e.id
        """, (concept_id,)).fetchall()

        return {
            "id": concept["id"],
            "name": concept["canonical_name"],
            "normalized_name": concept["normalized_name"],
            "created_at": concept["created_at"],
            "updated_at": concept["updated_at"],
            "aliases": [row["alias"] for row in aliases],
            "evidence": [dict(row) for row in evidence],
            "evidence_count": len(evidence),
        }


def concept_statistics():
    """Ringkasan statistik konsep dan status bukti, read-only."""
    with connect() as db:
        concept_count = db.execute("""
            SELECT COUNT(*) FROM concepts
        """).fetchone()[0]

        alias_count = db.execute("""
            SELECT COUNT(*) FROM concept_aliases
        """).fetchone()[0]

        evidence_count = db.execute("""
            SELECT COUNT(*) FROM concept_evidence
        """).fetchone()[0]

        relation_count = db.execute("""
            SELECT COUNT(*) FROM concept_relations
        """).fetchone()[0]

        status_rows = db.execute("""
            SELECT status, COUNT(*) AS total
            FROM concept_evidence
            GROUP BY status
            ORDER BY status
        """).fetchall()

        return {
            "concepts": concept_count,
            "aliases": alias_count,
            "evidence": evidence_count,
            "relations": relation_count,
            "evidence_status": {
                row["status"]: row["total"]
                for row in status_rows
            },
        }

import re

from core.database import (
    save_article,
    record_learning,
    learning_topic_counts,
)
from internet.wikipedia import search, fetch_article


CURRICULUM = [
    "Bahasa dan pemahaman teks",
    "Logika dan penalaran",
    "Matematika dasar",
    "Pengetahuan umum",
    "Ilmu pengetahuan alam",
    "Teknologi dan komputer",
    "Sejarah dan geografi",
    "Bahasa asing",
    "Pemecahan masalah",
    "Hubungan antarbidang ilmu",
]


TOPIC_KEYWORDS = {
    "Bahasa dan pemahaman teks": {
        "bahasa", "linguistik", "teks", "membaca",
        "bacaan", "pemahaman", "literasi", "tata",
        "grammar", "language", "reading",
        "comprehension", "semantics", "syntax",
        "morfologi", "semantik", "sintaksis",
    },
    "Logika dan penalaran": {
        "logika", "penalaran", "inferensi", "deduksi",
        "induksi", "silogisme", "reasoning", "logic",
        "argumen", "argumentasi",
    },
    "Matematika dasar": {
        "matematika", "aritmetika", "aljabar",
        "geometri", "bilangan", "angka", "kalkulus",
        "statistika", "mathematics", "arithmetic",
    },
    "Pengetahuan umum": {
        "pengetahuan", "ensiklopedia", "fakta",
        "informasi", "knowledge", "encyclopedia",
    },
    "Ilmu pengetahuan alam": {
        "sains", "biologi", "fisika", "kimia",
        "astronomi", "geologi", "ekologi",
        "science", "biology", "physics", "chemistry",
        "nature",
    },
    "Teknologi dan komputer": {
        "teknologi", "komputer", "pemrograman",
        "perangkat", "software", "hardware",
        "computer", "programming", "technology",
        "algoritma", "internet", "jaringan",
    },
    "Sejarah dan geografi": {
        "sejarah", "geografi", "peradaban",
        "kerajaan", "negara", "wilayah",
        "history", "geography", "civilization",
        "peta", "benua",
    },
    "Bahasa asing": {
        "bahasa", "inggris", "asing", "terjemahan",
        "translation", "english", "grammar",
        "vocabulary", "multilingual",
    },
    "Pemecahan masalah": {
        "masalah", "solusi", "pemecahan",
        "optimasi", "strategi", "problem",
        "solving", "solution", "optimization",
        "algoritma", "keputusan",
    },
    "Hubungan antarbidang ilmu": {
        "interdisipliner", "multidisipliner",
        "interdisciplinary", "multidisciplinary",
        "integrasi", "korelasi", "hubungan",
        "interaksi", "sistem", "sebab", "akibat",
    },
}


def tokenize(text):
    return set(
        re.findall(r"[^\W_]+", (text or "").lower())
    )



# Istilah inti hanya digunakan untuk mengenali judul/topik.
TOPIC_CORE_KEYWORDS = {
    "Bahasa dan pemahaman teks": {
        "bahasa", "teks", "pemahaman",
    },
    "Logika dan penalaran": {
        "logika", "penalaran",
    },
    "Matematika dasar": {
        "matematika",
    },
}

# Istilah spesifik menjadi bukti bahwa isi benar-benar membahas bidangnya.
TOPIC_SPECIFIC_KEYWORDS = {
    "Bahasa dan pemahaman teks": {
        "linguistik", "membaca", "bacaan", "literasi",
        "grammar", "language", "reading", "comprehension",
        "semantics", "syntax", "morfologi", "semantik",
        "sintaksis", "fonologi", "fonetik", "pragmatik",
        "vocabulary", "speech", "barrett",
    },
    "Logika dan penalaran": {
        "inferensi", "deduksi", "deduktif",
        "induksi", "induktif", "abduktif",
        "silogisme", "reasoning", "argumen",
        "argumentasi", "validitas", "kesahihan",
    },
    "Matematika dasar": {
        "aritmetika", "aljabar", "geometri",
        "bilangan", "kalkulus", "statistika",
        "statistik", "persamaan", "pertidaksamaan",
        "pecahan", "desimal", "persen", "rasio",
        "proporsi", "penjumlahan", "pengurangan",
        "perkalian", "pembagian", "akar", "pangkat",
        "eksponen", "logaritma", "variabel",
        "koefisien", "polinomial", "matriks",
        "vektor", "sudut", "segitiga", "lingkaran",
        "luas", "keliling", "volume", "peluang",
        "probabilitas", "distribusi", "median",
        "modus", "integral", "turunan", "limit",
        "himpunan", "simbol", "notasi", "teorema",
        "rumus", "mathematics", "arithmetic",
        "algebra", "geometry", "statistics",
        "equation", "fraction", "calculus",
    },
}

def relevance_details(topic, title="", snippet="", content=""):
    """Memeriksa relevansi dengan istilah inti dan bukti spesifik."""
    title_tokens = tokenize(title)
    snippet_tokens = tokenize(snippet)
    content_tokens = tokenize(content)

    core = TOPIC_CORE_KEYWORDS.get(topic, tokenize(topic))
    specific = TOPIC_SPECIFIC_KEYWORDS.get(topic, set())

    title_core = title_tokens & core
    title_specific = title_tokens & specific
    snippet_specific = snippet_tokens & specific
    content_specific = content_tokens & specific

    title_hits = title_tokens & (core | specific)
    snippet_hits = snippet_tokens & (core | specific)
    content_hits = content_tokens & (core | specific)

    # Matematika harus memiliki bukti kuat pada judul
    # atau bagian awal artikel, bukan hanya di seluruh isi.
    if topic == "Matematika dasar":
        normalized_title = " ".join(title.lower().split())

        excluded_title = (
            "sejarah" in normalized_title
            or "filsafat" in normalized_title
        )

        introductory_title = normalized_title in {
            "matematika",
            "garis besar matematika",
        }

        direct_title_match = bool(title_specific)
        strong_preview_match = len(snippet_specific) >= 3

        relevant = (
            not excluded_title
            and (
                introductory_title
                or direct_title_match
                or strong_preview_match
            )
        )

        score = (
            len(title_core) * 4
            + len(title_specific) * 5
            + len(snippet_specific) * 3
        )

        return {
            "relevant": relevant,
            "score": score,
            "title_hits": title_hits,
            "snippet_hits": snippet_hits,
            "content_hits": content_hits,
            "specific_hits": (
                title_specific | snippet_specific
            ),
        }

    # Judul yang secara langsung menyebut konsep inti dapat diterima.
    title_match = bool(
        title_specific
        or (
            title_core
            and (snippet_specific or content_specific)
        )
    )

    # Kandidat tanpa kecocokan judul harus memiliki bukti spesifik
    # pada cuplikan dan isi, atau minimal dua istilah spesifik di isi.
    body_match = (
        bool(snippet_specific and content_specific)
        or len(content_specific) >= 2
    )

    relevant = title_match or body_match

    score = (
        len(title_core) * 4
        + len(title_specific) * 5
        + len(snippet_specific) * 2
        + min(len(content_specific), 6) * 2
    )

    return {
        "relevant": relevant,
        "score": score,
        "title_hits": title_hits,
        "snippet_hits": snippet_hits,
        "content_hits": content_hits,
        "specific_hits": content_specific | snippet_specific,
    }


def is_relevant(topic, title="", snippet="", content=""):
    return relevance_details(
        topic, title, snippet, content
    )["relevant"]


def choose_next_topic():
    """Memilih topik dengan jumlah percobaan paling sedikit."""
    counts = learning_topic_counts()

    return min(
        CURRICULUM,
        key=lambda topic: counts.get(topic, 0)
    )


def learn_topic(topic, limit=3):
    print(f"\\n[SUNDAI] Siklus belajar: {topic}")

    results = search(topic, limit)
    saved = 0
    rejected = 0

    if not results:
        print("[INFO] Tidak ditemukan artikel.")
        record_learning(topic, 0, 0)
        return 0

    for item in results:
        title = item.get("title", "Tanpa judul")
        snippet = item.get("snippet", "")
        page_id = item.get("pageid")

        # Saring judul dan cuplikan sebelum mengunduh isi.
        preview = relevance_details(
            topic,
            title=title,
            snippet=snippet,
        )

        if not preview["relevant"]:
            print(
                f"[REVIEW] Preview belum cukup: {title}; "
                "isi akan diperiksa."
            )

        if not page_id:
            rejected += 1
            print(f"[REJECT] ID artikel tidak tersedia: {title}")
            continue

        print(
            f"[CHECK] {title} "
            f"(skor awal: {preview['score']})"
        )

        try:
            article = fetch_article(page_id)
        except (TimeoutError, OSError) as error:
            rejected += 1
            print(
                f"[ERROR] Unduhan gagal: {title} "
                f"({type(error).__name__}: {error})"
            )
            print("[CONTINUE] Melanjutkan kandidat berikutnya.")
            continue

        if not article:
            rejected += 1
            print(f"[REJECT] Isi artikel kosong: {title}")
            continue

        # Pemeriksaan kedua menggunakan isi artikel.
        details = relevance_details(
            topic,
            title=article["title"],
            snippet=snippet,
            content=article["content"],
        )

        if not details["relevant"]:
            rejected += 1
            print(
                f"[REJECT] Isi tidak relevan: "
                f"{article['title']}"
            )
            continue

        save_article(article)
        saved += 1

        print(
            f"[SAVED] {article['title']} "
            f"(skor: {details['score']})"
        )

    record_learning(topic, saved, rejected)

    print(f"\\n[LEARN] Artikel disimpan : {saved}")
    print(f"[FILTER] Artikel ditolak : {rejected}")

    return saved


def run_auto_learning(cycles=1, limit=3):
    if not 1 <= cycles <= 10:
        raise ValueError("Cycles harus 1 sampai 10.")

    if not 1 <= limit <= 10:
        raise ValueError("Limit harus 1 sampai 10.")

    total_saved = 0
    total_rejected = 0

    print("\\n===== SUNDAI AUTO LEARNING =====")
    print("Jumlah siklus :", cycles)
    print("Batas artikel :", limit)

    for number in range(1, cycles + 1):
        topic = choose_next_topic()

        print(f"\\n===== SIKLUS {number}/{cycles} =====")
        print(f"[CURRICULUM] {topic}")

        total_saved += learn_topic(topic, limit)

        # Hitung penolakan dari event terbaru.
        from core.database import connect

        with connect() as db:
            total_rejected += db.execute("""
                SELECT COALESCE(articles_rejected, 0)
                FROM learning_events
                ORDER BY id DESC
                LIMIT 1
            """).fetchone()[0]

    print("\\n===== AUTO LEARNING SELESAI =====")
    print("Siklus selesai :", cycles)
    print("Artikel disimpan:", total_saved)
    print("Artikel ditolak :", total_rejected)

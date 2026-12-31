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


def choose_next_topic():
    """Memilih topik dengan jumlah percobaan paling sedikit."""
    counts = learning_topic_counts()

    return min(
        CURRICULUM,
        key=lambda topic: counts.get(topic, 0)
    )


def learn_topic(topic, limit=3):
    print(f"\n[SUNDAI] Siklus belajar: {topic}")

    results = search(topic, limit)
    saved = 0

    if not results:
        print("[INFO] Tidak ditemukan artikel.")
        record_learning(topic, 0)
        return 0

    for item in results:
        title = item.get("title", "Tanpa judul")
        page_id = item.get("pageid")

        if not page_id:
            print(f"[SKIP] ID artikel tidak tersedia: {title}")
            continue

        print(f"[FETCH] {title}")

        article = fetch_article(page_id)

        if article:
            save_article(article)
            saved += 1
            print(f"[SAVED] {article['title']}")
        else:
            print(f"[SKIP] Artikel kosong: {title}")

    record_learning(topic, saved)

    print(f"[LEARN] {saved} artikel disimpan untuk topik: {topic}")
    return saved


def run_auto_learning(cycles=1, limit=3):
    if not 1 <= cycles <= 10:
        raise ValueError("Cycles harus 1 sampai 10.")

    if not 1 <= limit <= 10:
        raise ValueError("Limit harus 1 sampai 10.")

    total_saved = 0

    print("\n===== SUNDAI AUTO LEARNING =====")
    print("Jumlah siklus :", cycles)
    print("Batas artikel :", limit)

    for number in range(1, cycles + 1):
        topic = choose_next_topic()

        print(f"\n===== SIKLUS {number}/{cycles} =====")
        print(f"[CURRICULUM] {topic}")

        total_saved += learn_topic(topic, limit)

    print("\n===== AUTO LEARNING SELESAI =====")
    print("Siklus selesai :", cycles)
    print("Artikel disimpan:", total_saved)

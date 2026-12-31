import argparse
import re
import sys

from core.data_dashboard import serve_dashboard

from core.database import (
    initialize,
    search_articles,
    statistics,
    retrieval_backend,
    search_concepts,
    get_concept,
)

from core.learning_controller import (
    learn_topic,
    run_auto_learning,
)
from internet.wikipedia import search


def learn(topic, limit=3):
    """Gunakan jalur pembelajaran terpusat."""
    return learn_topic(topic, limit)




def extract_concept_query(question):
    """Mengambil nama konsep dari pertanyaan definisi."""
    value = str(question or "").strip().casefold()
    value = re.sub(r"[?!.,:;]+$", "", value).strip()

    prefixes = (
        "apa yang dimaksud dengan ",
        "apa yang dimaksud ",
        "apa itu ",
        "apakah ",
        "jelaskan tentang ",
        "jelaskan ",
        "terangkan tentang ",
        "terangkan ",
        "definisi ",
        "pengertian ",
    )

    for prefix in prefixes:
        if value.startswith(prefix):
            value = value[len(prefix):].strip()
            break

    value = re.sub(r"^[\"'`]+|[\"'`]+$", "", value)
    return value.strip()


from core.understanding import classify_question, extract_question_topic



def ask(question):
    intent = classify_question(question)
    topic = extract_question_topic(question)

    print(f"[UNDERSTANDING] Intent: {intent}")
    print(f"[UNDERSTANDING] Topik: {topic}")

    # Pencarian konsep hanya untuk pertanyaan definisi.
    if intent == "definition":
        concept_results = search_concepts(topic, limit=10)
        exact_matches = [
            item for item in concept_results
            if item["score"] >= 95
        ]

        if len(exact_matches) == 1:
            print("[RETRIEVAL] Mode: konsep")
            show_concept(topic)
            return

    # Pencarian artikel menggunakan inti topik.
    print("[RETRIEVAL] Mode: artikel")
    results = search_articles(topic, limit=3)

    # Fallback lokal jika frasa multi-kata tidak menemukan hasil.
    if not results:
        print("[RETRIEVAL] Fallback: pencarian kata topik")
        seen_titles = set()

        for word in topic.split():
            if len(word) < 2:
                continue

            word_results = search_articles(word, limit=3)

            for article in word_results:
                title = article["title"].casefold()
                if title not in seen_titles:
                    seen_titles.add(title)
                    results.append(article)

                if len(results) >= 3:
                    break

            if len(results) >= 3:
                break

    print(f"[RETRIEVAL] Backend: {retrieval_backend()}")

    if not results:
        print("[UNKNOWN] Belum ada pengetahuan lokal tentang topik ini.")
        print('Gunakan: python ai.py --learn "topik"')
        return

    print("\\n[SundAI] Hasil pengetahuan lokal:\\n".replace("\\n", "\n"))

    for article in results:
        print(f"SUMBER: {article['title']}")
        print(f"URL: {article['url']}")
        print(article["content"][:1800])
        print("-" * 45)


def show_concept(query):
    """Menampilkan konsep beserta seluruh bukti dan sumbernya."""
    results = search_concepts(query, limit=10)

    if not results:
        print("[UNKNOWN] Konsep belum ditemukan.")
        return

    exact = [item for item in results if item["score"] >= 95]
    if len(exact) == 1:
        results = exact

    if len(results) > 1:
        print("\n===== HASIL PENCARIAN KONSEP =====")
        for index, item in enumerate(results, 1):
            print(
                f"{index}. {item['name']} "
                f"(bukti: {item['evidence_count']})"
            )

    for item in results:
        detail = get_concept(item["id"])
        if detail is None:
            continue

        print("\n" + "=" * 48)
        print("KONSEP:", detail["name"])
        print("ALIAS:", ", ".join(detail["aliases"]) or "-")
        print("JUMLAH BUKTI:", detail["evidence_count"])

        for index, evidence in enumerate(detail["evidence"], 1):
            print(f"\nBUKTI {index}")
            print("Definisi:", evidence["definition"])
            print("Status:", evidence["status"])
            print("Confidence:", evidence["confidence"])
            print("Sumber:", evidence["source_title"])
            print("Penyedia:", evidence["source_name"])
            print("URL:", evidence["source_url"] or "-")
            print("Kutipan:", evidence["evidence_text"])

        print("=" * 48)

        statuses = {
            evidence["status"]
            for evidence in detail["evidence"]
        }
        if "verified" not in statuses:
            print(
                "[CATATAN] Definisi belum memiliki bukti "
                "berstatus verified."
            )

def main():
    parser = argparse.ArgumentParser(
        description="SundAI Self-Learning AI"
    )

    commands = parser.add_mutually_exclusive_group(required=True)

    commands.add_argument(
        "--status",
        action="store_true",
        help="Melihat status pengetahuan"
    )

    commands.add_argument(
        "--data",
        action="store_true",
        help="Membuka dashboard seluruh isi database"
    )

    commands.add_argument(
        "--search",
        metavar="TOPIK",
        help="Mencari artikel Wikipedia"
    )

    commands.add_argument(
        "--learn",
        metavar="TOPIK",
        help="Mempelajari dan menyimpan artikel"
    )

    commands.add_argument(
        "--ask",
        metavar="PERTANYAAN",
        help="Mencari jawaban dari pengetahuan lokal"
    )

    commands.add_argument(
        "--concept",
        metavar="NAMA",
        help="Mencari konsep dan membaca bukti definisinya"
    )

    commands.add_argument(
        "--auto-learn",
        action="store_true",
        help="Belajar otomatis mengikuti kurikulum"
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=3,
        help="Jumlah artikel per topik (1-10)"
    )

    parser.add_argument(
        "--cycles",
        type=int,
        default=1,
        help="Jumlah siklus belajar otomatis (1-10)"
    )

    args = parser.parse_args()
    initialize()

    try:
        if args.data:
            serve_dashboard()

        elif args.status:
            stats = statistics()
            print("===== SundAI STATUS =====")
            print("Articles       :", stats["articles"])
            print("Learning events:", stats["learning_events"])
            print("Rejected       :", stats["rejected_articles"])

        elif args.search is not None:
            results = search(args.search, args.limit)

            if not results:
                print("[INFO] Tidak ditemukan artikel.")
            else:
                for item in results:
                    print(item["title"])
                    print(item.get("snippet", ""))
                    print()

        elif args.learn is not None:
            if not 1 <= args.limit <= 10:
                raise ValueError("Limit harus 1 sampai 10.")

            learn(args.learn, args.limit)

        elif args.ask is not None:
            ask(args.ask)

        elif args.concept is not None:
            show_concept(args.concept)

        elif args.auto_learn:
            run_auto_learning(
                cycles=args.cycles,
                limit=args.limit,
            )

    except Exception as error:
        print(f"[ERROR] {type(error).__name__}: {error}")
        sys.exit(1)


if __name__ == "__main__":
    main()

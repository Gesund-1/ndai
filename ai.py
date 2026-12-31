import argparse
import sys

from core.database import (
    initialize,
    save_article,
    record_learning,
    search_articles,
    statistics,
    retrieval_backend,
)

from core.learning_controller import run_auto_learning
from internet.wikipedia import search, fetch_article


def learn(topic, limit=3):
    print(f"\n[SUNDAI] Mempelajari: {topic}")

    results = search(topic, limit)
    saved = 0

    if not results:
        print("[INFO] Tidak ditemukan artikel.")
        record_learning(topic, 0)
        return

    for item in results:
        print(f"[FETCH] {item['title']}")

        article = fetch_article(item["pageid"])

        if article:
            save_article(article)
            saved += 1
            print(f"[SAVED] {article['title']}")
        else:
            print(f"[SKIP] Artikel kosong: {item['title']}")

    record_learning(topic, saved)
    print(f"\n[LEARN] Berhasil menyimpan {saved} artikel.")


def ask(question):
    results = search_articles(question)

    print(f"[RETRIEVAL] Backend: {retrieval_backend()}")

    if not results:
        print("[UNKNOWN] Belum ada pengetahuan lokal tentang topik ini.")
        print('Gunakan: python ai.py --learn "topik"')
        return

    print("\n[SUNDAI] Hasil pengetahuan lokal:\n")

    for article in results:
        print(f"SUMBER: {article['title']}")
        print(f"URL: {article['url']}")
        print(article["content"][:1800])
        print("-" * 45)


def main():
    parser = argparse.ArgumentParser(
        description="SundAi Self-Learning AI"
    )

    commands = parser.add_mutually_exclusive_group(required=True)

    commands.add_argument(
        "--status",
        action="store_true",
        help="Melihat status pengetahuan"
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
        if args.status:
            stats = statistics()
            print("===== SUNDAI STATUS =====")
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

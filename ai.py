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
    search_related_concepts,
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

def select_relevant_sentences(content, topic, limit=5, max_chars=1000):
    """Memilih kalimat paling relevan berdasarkan kecocokan kata topik."""
    from core.database import _search_tokens
    from core.understanding import clean_sentence

    topic_tokens = set(_search_tokens(topic))
    if not topic_tokens:
        return ""

    sentences = re.split(r"(?<=[.!?])\s+|\n+", content or "")
    ranked = []

    for index, raw in enumerate(sentences):
        sentence = clean_sentence(raw.strip(" =#*-"))

        # Abaikan fragmen terakhir jika sumber terpotong.
        if index == len(sentences) - 1 and sentence:
            if sentence[-1] not in ".!?":
                continue

        if not 35 <= len(sentence) <= 600:
            continue

        sentence_tokens = set(_search_tokens(sentence))
        matches = topic_tokens & sentence_tokens

        if not matches:
            continue

        ranked.append((
            len(matches),
            len(matches) / len(topic_tokens),
            -index,
            index,
            sentence,
        ))

    ranked.sort(key=lambda item: (-item[0], -item[1], item[3]))

    selected = sorted(ranked[:limit], key=lambda item: item[3])
    output = []
    total = 0

    for item in selected:
        sentence = item[4]
        if total + len(sentence) > max_chars:
            continue
        output.append(sentence)
        total += len(sentence) + 1

    return " ".join(output)




def ask(question):
    intent = classify_question(question)
    topic = extract_question_topic(question)

    print(f"[UNDERSTANDING] Intent: {intent}")
    print(f"[UNDERSTANDING] Topik: {topic}")

    # Kenali konsep dan alias untuk semua jenis pertanyaan.
    concept_results = search_concepts(topic, limit=10)
    exact_matches = [
        item for item in concept_results
        if item["score"] >= 95
    ]

    article_topic = topic

    if len(exact_matches) == 1:
        concept = exact_matches[0]

        if intent == "definition":
            print("[RETRIEVAL] Mode: konsep")
            show_concept(topic)
            return

        article_topic = concept["name"]

        if article_topic.casefold() != topic.casefold():
            print(
                f"[UNDERSTANDING] Alias dikenali: "
                f"{topic} -> {article_topic}"
            )

    print("[RETRIEVAL] Mode: artikel")
    results = search_articles(article_topic, limit=3)

    # Jika judul tidak cocok, coba pencarian isi yang ketat.
    if not results:
        print("[RETRIEVAL] Fallback: pencarian isi artikel")
        results = search_articles(
            article_topic,
            limit=3,
            allow_content_only=True,
        )

        if results:
            print("[RETRIEVAL] Hasil ditemukan melalui kecocokan isi.")

    # Fallback token lama tetap dipertahankan sebagai tahap terakhir.
    if not results:
        import re
        from core.database import _search_tokens

        topic_tokens = set(_search_tokens(article_topic))

        if len(topic_tokens) >= 2:
            print("[RETRIEVAL] Fallback: verifikasi kecocokan kata topik")

            candidates = {}
            for word in sorted(topic_tokens):
                for article in search_articles(word, limit=20):
                    title = article["title"].casefold()
                    candidates[title] = article

            if len(topic_tokens) <= 3:
                required_matches = len(topic_tokens)
            else:
                required_matches = (3 * len(topic_tokens) + 3) // 4
            ranked_candidates = []

            for article in candidates.values():
                title_tokens = set(_search_tokens(article["title"]))
                content_tokens = set(_search_tokens(article["content"]))
                matched_tokens = topic_tokens & (title_tokens | content_tokens)

                if len(matched_tokens) < required_matches:
                    continue

                ranked_candidates.append((
                    len(matched_tokens),
                    len(topic_tokens & title_tokens),
                    article,
                ))

            ranked_candidates.sort(
                key=lambda item: (-item[0], -item[1], item[2]["title"].casefold())
            )

            results = [
                item[2] for item in ranked_candidates[:3]
            ]

    # Perluasan hasil hanya melalui relasi konsep terverifikasi.
    if len(results) < 3:
        concept_results = search_concepts(topic, limit=10)
        exact_matches = [
            item for item in concept_results
            if item["score"] >= 95
        ]

        if len(exact_matches) == 1:
            concept = exact_matches[0]
            related = search_related_concepts(
                concept["id"],
                min_confidence=0.70,
                limit=5,
            )

            if related:
                print(
                    "[RETRIEVAL] Perluasan melalui "
                    "relasi konsep terverifikasi"
                )

                existing_titles = {
                    article["title"].casefold()
                    for article in results
                }

                for relation in related:
                    related_articles = search_articles(
                        relation["name"],
                        limit=3,
                    )

                    for article in related_articles:
                        title_key = article["title"].casefold()

                        if title_key in existing_titles:
                            continue

                        results.append(article)
                        existing_titles.add(title_key)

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
        passage = select_relevant_sentences(
            article["content"],
            article_topic,
            limit=5,
            max_chars=1000,
        )
        print(passage or "[Tidak ditemukan kalimat relevan.]")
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

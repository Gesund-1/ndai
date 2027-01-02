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

def select_relevant_sentences(
    content, topic, limit=5, max_chars=1000,
    intent="general", question=""
):
    """Memilih cuplikan dengan prioritas bukti sesuai intent."""
    from core.database import _search_tokens
    from core.understanding import clean_sentence

    topic_tokens = set(_search_tokens(topic))
    if not topic_tokens:
        return ""

    # Perbandingan: ambil definisi dari subbagian kedua konsep.
    if intent == "comparison":
        lines = (content or "").splitlines()
        sections = []
        current_heading = None

        for line in lines:
            heading = re.match(
                r"^\s*={2,}\s*(.*?)\s*={2,}\s*$",
                line,
            )

            if heading:
                current_heading = heading.group(1).strip()
                continue

            if current_heading and line.strip():
                sections.append((current_heading, line.strip()))
                current_heading = None

        comparison_terms = topic_tokens - {"dalam", "himpunan"}
        selected_sections = []
        found_terms = set()

        for heading, definition in sections:
            heading_tokens = set(_search_tokens(heading))
            matched_terms = heading_tokens & comparison_terms

            if matched_terms:
                selected_sections.append(
                    f"{heading}: {definition}"
                )
                found_terms.update(matched_terms)

        if (
            comparison_terms
            and comparison_terms.issubset(found_terms)
            and len(selected_sections) >= 2
        ):
            output = []
            total = 0

            for item in selected_sections:
                added = len(item) + (1 if output else 0)
                if total + added > max_chars:
                    continue
                output.append(item)
                total += added

            if output:
                return "\n".join(output)

    # Ekstraksi daftar berdasarkan subjenis pertanyaan dan struktur artikel.
    if intent == "list":
        lines = (content or "").splitlines()
        folded_question = (question or "").casefold()

        if re.search(r"\b(ciri|karakteristik)\b", folded_question):
            requested = "ciri"
        elif re.search(r"\b(jenis|macam|tipe|bentuk)\b", folded_question):
            requested = "jenis"
        elif re.search(r"\b(kategori|klasifikasi|tingkatan)\b", folded_question):
            requested = "kategori"
        elif re.search(r"\b(unsur|anggota|elemen|komponen)\b", folded_question):
            requested = "unsur"
        else:
            requested = "ciri"

        sections = []
        current_heading = None
        current_level = 0
        current_lines = []

        def save_section():
            if current_heading is not None:
                sections.append({
                    "heading": current_heading,
                    "level": current_level,
                    "body": list(current_lines),
                })

        for line in lines:
            heading = re.match(
                r"^\s*(={2,})\s*(.*?)\s*\1\s*$",
                line,
            )

            if heading:
                save_section()
                current_heading = heading.group(2).strip()
                current_level = len(heading.group(1))
                current_lines = []
            elif current_heading is not None:
                current_lines.append(line.strip())

        save_section()

        output = []

        if requested == "ciri":
            for section in sections:
                heading = section["heading"].casefold()
                if not any(word in heading for word in ("karakteristik", "ciri")):
                    continue

                for item in section["body"]:
                    if re.match(r"^\d+[.)]\s+\S", item):
                        output.append(item)

                if output:
                    break

        elif requested == "jenis":
            for section in sections:
                heading = section["heading"].casefold()
                if not any(word in heading for word in ("metode", "jenis", "macam")):
                    continue

                for item in section["body"]:
                    folded = item.casefold()
                    if (
                        "penalaran" in folded
                        and any(word in folded for word in (
                            "induktif", "deduktif", "abduktif"
                        ))
                    ):
                        output.append(item)
                        break

                if output:
                    break

        elif requested == "kategori":
            category_index = None
            category_level = None

            for index, section in enumerate(sections):
                heading_tokens = set(
                    re.findall(r"[a-z0-9]+", section["heading"].casefold())
                )
                if "kategori" in heading_tokens:
                    category_index = index
                    category_level = section["level"]
                    break

            if category_index is not None:
                for section in sections[category_index + 1:]:
                    if section["level"] <= category_level:
                        break

                    heading = section["heading"].strip()
                    if not heading:
                        continue

                    output.append(heading)

                    for item in section["body"]:
                        if item and not re.match(r"^={2,}", item):
                            output.append(item)
                            break

        elif requested == "unsur":
            for section in sections:
                heading = section["heading"].casefold()
                if not any(word in heading for word in (
                    "anggota", "unsur", "elemen", "komponen"
                )):
                    continue

                for item in section["body"]:
                    if re.search(
                        r"\b(objek|anggota|elemen|unsur|keanggotaan)\b",
                        item,
                        re.I,
                    ):
                        output.append(item)

                if output:
                    break

        if output:
            result = []
            total = 0
            output_limit = (
                max(max_chars, 1600)
                if requested == "kategori"
                else max_chars
            )

            for item in output:
                added = len(item) + (1 if result else 0)
                if total + added > output_limit:
                    break
                result.append(item)
                total += added

            if result:
                return "\n".join(result)

    patterns = {
        "function": (
            (r"\bfungsi\b", 5),
            (r"\bmanfaat\b", 5),
            (r"\btujuan\b", 4),
            (r"\bperan penting\b", 5),
            (r"\bperan\b", 3),
            (r"\bkegunaan\b", 5),
            (r"\bberfungsi\b", 5),
            (r"\bberperan\b", 4),
            (r"\bdigunakan untuk\b", 4),
            (r"\bberguna untuk\b", 5),
            (r"\binstrumen\b", 3),
        ),
        "reason": (
            (r"\bperan penting\b", 8),
            (r"\bpenting dalam\b", 7),
            (r"\bpenting pada\b", 7),
            (r"\bsangat penting\b", 7),
            (r"\bdiperlukan\b", 7),
            (r"\bmemungkinkan\b", 5),
            (r"\bbermanfaat\b", 5),
            (r"\bberkontribusi\b", 5),
            (r"\bkarena\b", 2),
            (r"\bsebab\b", 2),
            (r"\bdisebabkan\b", 2),
            (r"\bakibat\b", 2),
            (r"\bsehingga\b", 1),
            (r"\bagar\b", 1),
            (r"\bmenyebabkan\b", 2),
        ),
        "method": (
            (r"\blangkah(?:-langkah)?\b", 5),
            (r"\btahap(?:an)?\b", 4),
            (r"\bmetode\b", 4),
            (r"\bprosedur\b", 5),
            (r"\bdimulai dari\b", 4),
            (r"\bdilakukan dengan\b", 5),
            (r"\bcara .* dengan\b", 5),
            (r"\bpertama\b", 3),
            (r"\bselanjutnya\b", 3),
        ),
        "comparison": (
            (r"\bmembedakan\b", 7),
            (r"\bperbedaan\b", 7),
            (r"\bberbeda\b", 7),
            (r"\bsedangkan\b", 6),
            (r"\bsebaliknya\b", 6),
            (r"\bdibandingkan\b", 7),
            (r"\bciri utama\b", 6),
            (r"\bpersamaan\b", 7),
            (r"\btidak sama\b", 6),
        ),
        "example": (
            (r"\bsebagai contoh\b", 7),
            (r"\bcontohnya\b", 6),
            (r"\bmisalnya\b", 6),
            (r"\bcontoh\b", 5),
        ),
    }

    limits = {
        "function": 3,
        "reason": 2,
        "method": 3,
        "comparison": 2,
        "example": 1,
    }

    intent_patterns = patterns.get(intent, ())
    sentences = re.split(r"(?<=[.!?])\s+|\n+", content or "")
    candidates = []

    pair = {"deduktif", "induktif"} & topic_tokens
    require_pair = intent == "comparison" and pair == {
        "deduktif", "induktif"
    }

    comparison_markers = (
        "membedakan", "perbedaan", "berbeda", "sedangkan",
        "sebaliknya", "dibandingkan", "persamaan",
        "tidak sama",
    )

    for index, raw in enumerate(sentences):
        sentence = clean_sentence(raw.strip(" =#*-"))

        if index == len(sentences) - 1 and sentence:
            if sentence[-1] not in ".!?":
                continue

        max_sentence_length = 350 if intent in (
            "comparison", "example"
        ) else 600

        if not 35 <= len(sentence) <= max_sentence_length:
            continue

        folded = sentence.casefold()
        tokens = set(_search_tokens(sentence))
        matches = topic_tokens & tokens

        if not matches:
            continue

        if require_pair:
            if not pair.issubset(tokens):
                continue
            if not any(marker in folded for marker in comparison_markers):
                continue
            if "abduktif" in tokens:
                continue

        intent_score = sum(
            weight * len(re.findall(pattern, folded))
            for pattern, weight in intent_patterns
        )

        candidates.append({
            "index": index,
            "sentence": sentence,
            "intent_score": intent_score,
            "topic_matches": len(matches),
            "topic_ratio": len(matches) / len(topic_tokens),
        })

    if not candidates:
        return ""

    evidence = [
        item for item in candidates
        if item["intent_score"] > 0
    ]

    # Intent ini wajib memiliki bukti yang sesuai.
    strict_intents = {"reason", "comparison", "example"}

    if intent in strict_intents:
        if not evidence:
            return ""

        if intent == "reason":
            evidence = [
                item for item in evidence
                if item["intent_score"] >= 5
            ]
            if not evidence:
                return ""

        candidates = evidence
    elif evidence:
        candidates = evidence

    candidates.sort(
        key=lambda item: (
            -item["intent_score"],
            -item["topic_matches"],
            -item["topic_ratio"],
            item["index"],
        )
    )

    selected_limit = min(limit, limits.get(intent, limit))
    selected = sorted(
        candidates[:selected_limit],
        key=lambda item: item["index"],
    )

    output = []
    total = 0

    for item in selected:
        sentence = item["sentence"]
        added_length = len(sentence) + (1 if output else 0)

        if total + added_length > max_chars:
            continue

        output.append(sentence)
        total += added_length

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

    # Perbandingan dan daftar menggunakan sumber utama saja.
    if intent in ("comparison", "list"):
        results = results[:1]

    # Perluasan hasil hanya melalui relasi konsep terverifikasi.
    if intent not in ("comparison", "list") and len(results) < 3:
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

    # Siapkan cuplikan terlebih dahulu dan buang sumber tanpa bukti.
    relevant_results = []

    for article in results:
        passage = select_relevant_sentences(
            article["content"],
            article_topic,
            limit=5,
            max_chars=1000,
            intent=intent,
            question=question,
        )

        if passage:
            relevant_results.append((article, passage))

    if not relevant_results:
        print("[UNKNOWN] Sumber ditemukan, tetapi belum ada cuplikan yang relevan.")
        return

    print("\\n[SundAI] Hasil pengetahuan lokal:\\n".replace("\\n", "\n"))

    for article, passage in relevant_results:
        print(f"SUMBER: {article['title']}")
        print(f"URL: {article['url']}")
        print(passage)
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

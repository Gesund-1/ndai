import re


DEFINITION_PATTERNS = (
    re.compile(
        r"^(.{2,100}?)\s+(?:adalah|merupakan)\s+(.{15,500})$",
        re.IGNORECASE,
    ),
)


def clean_sentence(value):
    return re.sub(r"\s+", " ", value or "").strip()


def extract_concepts(content, limit=30):
    """
    Ekstraksi definisi sederhana dari kalimat artikel.
    Hasil tetap berupa kandidat, bukan fakta terverifikasi.
    """
    if not isinstance(content, str):
        return []

    results = []
    seen = set()

    sentences = re.split(
        r"(?<=[.!?])\s+|\n+",
        content,
    )

    for sentence in sentences:
        sentence = clean_sentence(sentence)

        if not 20 <= len(sentence) <= 600:
            continue

        for pattern in DEFINITION_PATTERNS:
            match = pattern.match(sentence)

            if not match:
                continue

            name = clean_sentence(match.group(1)).strip(" ,:;.-")
            definition = clean_sentence(match.group(2)).strip(" ,:;.-")

            if not name or not definition:
                continue

            if len(name.split()) > 10:
                continue

            key = name.casefold()

            if key in seen:
                continue

            seen.add(key)

            results.append({
                "name": name,
                "definition": definition,
                "evidence": sentence,
            })

            break

        if len(results) >= limit:
            break

    return results

import re


DEFINITION_PATTERNS = (
    re.compile(
        r"^(.{2,100}?)\s+(?:adalah|merupakan)\s+(.{15,500})$",
        re.IGNORECASE,
    ),
)

INVALID_NAME_WORDS = {
    "yang", "dapat", "bisa", "akan", "telah", "sudah",
    "tidak", "bukan", "bahkan", "mungkin", "pertama",
    "kedua", "sebagai", "contoh", "menurut", "berdasarkan",
    "sedangkan", "sebaliknya", "maka", "hal", "ini", "itu",
    "tersebut", "disebut", "dikenal", "berbeda", "adjektiva",
    "penggunaan", "terkuno", "tujuannya", "mengatakan",
    "ialah", "merupakan",
    "sendiri", "mengartikan", "bahwa",
    "hakikatnya", "dikatakan", "berpendapat",
}

INVALID_NAME_PREFIXES = (
    "contoh ",
    "sebagai ",
    "misalnya ",
    "maka ",
    "sedangkan ",
    "sebaliknya ",
    "berdasarkan ",
    "menurut ",
    "pertama ",
    "kedua ",
    "hal ini ",
    "dapat ",
    "bahkan ",
    "atau ",
    "dan ",
    "sebuah ",
    "satu ",
    "yang ",
    "dalam ",
    "dari ",
    "untuk ",
    "pada ",
)

INVALID_NAME_SUFFIXES = (
    " juga",
    " adalah",
    " merupakan",
    " tentang",
    " bahwa",
    " dengan",
    " untuk",
    " karena",
    " jika",
    " apabila",
    " sebagai",
    " pada",
)

# Awal definisi yang biasanya menjelaskan makna,
# jenis, fungsi, proses, struktur, atau aturan.
DEFINITION_STARTS = (
    "studi ",
    "ilmu ",
    "bidang ",
    "proses ",
    "rangkaian ",
    "serangkaian ",
    "kegiatan ",
    "aktivitas ",
    "cara ",
    "metode ",
    "sistem ",
    "seperangkat ",
    "sekumpulan ",
    "himpunan ",
    "operasi ",
    "bagian ",
    "cabang ",
    "konsep ",
    "satu di antara ",
    "sebuah cabang ",
    "sebuah ilmu ",
    "sebuah proses ",
    "sebuah sistem ",
    "sebuah operasi ",
    "argumen ",
    "aturan ",
    "inti ",
    "fungsi ",
    "struktur ",
    "relasi ",
    "aritmetika ",
    "penjabaran ",
    "kesimpulan ",
    "pernyataan ",
    "suatu proses ",
    "suatu kegiatan ",
    "suatu sistem ",
    "suatu bentuk ",
    "bentuk ",
    "ukuran ",
    "studi tentang ",
    "ilmu yang ",
    "proses yang ",
    "proses penarikan ",
    "aktivitas mental ",
    "rangkaian kegiatan ",
    "serangkaian transformasi ",
    "seperangkat premis ",
    "himpunan yang ",
    "bagian yang ",
    "cara penggunaan ",
    "sistem berpikir ",
    "inti dari ",
    "argumen yang ",
    "aturan yang ",
)

GENERIC_DEFINITION_STARTS = (
    "satu di antara ",
    "inti dari ",
)


INVALID_DEFINITION_STARTS = (
    "sebagai contoh",
    "contohnya",
    "misalnya",
    "sebagai berikut",
    "dapat pula",
    "dapat juga",
    "melihat ",
    "pengujian ",
    "karena ",
    "tetapi ",
    "namun ",
    "dan ",
    "atau ",
    "jiwa ",
    "arkhe ",
)


def clean_sentence(value):
    return re.sub(r"\s+", " ", value or "").strip()


def valid_concept_name(name):
    name = clean_sentence(name)

    if not name or len(name) > 100:
        return False

    if not re.fullmatch(
        r"[\w\s()'’:\-–]+",
        name,
        flags=re.UNICODE,
    ):
        return False

    words = re.findall(r"[^\W_]+", name.casefold())

    if not 1 <= len(words) <= 7:
        return False

    if not any(len(word) >= 2 for word in words):
        return False

    normalized = name.casefold()

    # Tolak tahun yang biasanya menunjukkan atribusi sumber.
    if re.search(r"\b(?:1[89]|20)\d{2}\b", name):
        return False

    if normalized.startswith(INVALID_NAME_PREFIXES):
        return False

    if normalized.endswith(INVALID_NAME_SUFFIXES):
        return False

    if any(word in INVALID_NAME_WORDS for word in words):
        return False

    # Tolak nama yang terlalu umum untuk menjadi konsep.
    generic_phrases = (
        "perbedaan utama",
        "kesulitan lainnya",
        "salah satu tantangan",
        "sebuah daftar",
        "daftar parsial",
        "kepopularan",
        "kemasyhuran",
        "ekspresi umum",
        "pendekatan lain",
        "satu perbedaan",
    )

    if any(phrase in normalized for phrase in generic_phrases):
        return False

    return True


def normalize_concept_name(raw_name):
    """
    Memisahkan nama utama dan alias sederhana.
    Bukti asli tetap disimpan tanpa perubahan.
    """
    name = clean_sentence(raw_name)
    aliases = []

    # Hapus keterangan bahasa, bukan keterangan bidang.
    name = re.sub(
        r"\s*\(bahasa [^)]+\)",
        "",
        name,
        flags=re.IGNORECASE,
    )

    # Pisahkan alias yang diperkenalkan dengan kata "atau".
    match = re.search(
        r"\s+atau\s+([^()]+)$",
        name,
        flags=re.IGNORECASE,
    )

    if match:
        alias = clean_sentence(match.group(1)).strip(" ,:;.-")
        if alias:
            aliases.append(alias)
        name = name[:match.start()].strip()

    return name.strip(" ,:;.-"), aliases


def valid_definition(definition):
    definition = clean_sentence(definition).casefold()

    if len(definition) < 15:
        return False

    if definition.startswith(INVALID_DEFINITION_STARTS):
        return False

    if definition.startswith(GENERIC_DEFINITION_STARTS):
        return False

    if not definition.startswith(DEFINITION_STARTS):
        return False

    return True


def extract_concepts(content, limit=30):
    """
    Mengekstrak kandidat definisi dari artikel.

    Nama dan definisi diperiksa secara terpisah.
    Hasil tetap berupa kandidat, bukan fakta terverifikasi.
    Fungsi ini tidak mengubah database.
    """
    if not isinstance(content, str):
        return []

    try:
        limit = int(limit)
    except (TypeError, ValueError):
        return []

    if limit <= 0:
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

            name, aliases = normalize_concept_name(
                match.group(1)
            )

            definition = clean_sentence(
                match.group(2)
            ).strip(" ,:;.-")

            if not valid_concept_name(name):
                continue

            if not valid_definition(definition):
                continue

            key = re.sub(
                r"[^\w]+",
                " ",
                name.casefold(),
            ).strip()

            if key in seen:
                continue

            seen.add(key)

            results.append({
                "name": name,
                "aliases": aliases,
                "definition": definition,
                "evidence": sentence,
            })

            break

        if len(results) >= limit:
            break

    return results


# Klasifikasi maksud pertanyaan pengguna.
# Fungsi ini murni: tidak mengakses atau mengubah database.
QUESTION_INTENTS = (
    ("comparison", (
        r"\b(perbedaan|beda antara|bandingkan|dibandingkan|persamaan)\b",
    )),
    ("example", (
        r"\b(contoh|misalnya|berikan ilustrasi)\b",
    )),
    ("method", (
        r"\b(bagaimana cara|cara melakukan|langkah|tahapan|prosedur|metode|tips)\b",
    )),
    ("list", (
        r"\bciri(?:-ciri)?\b",
        r"\bkategori\b",
        r"\bjenis(?:-jenis)?\b",
        r"\bmacam(?:-macam)?\b",
        r"\bunsur(?:-unsur)?\b",
        r"\bkomponen\b",
    )),
    ("function", (
        r"\b(kegunaan|fungsi|manfaat|tujuan|peran)\b",
    )),
    ("reason", (
        r"\b(mengapa|kenapa|alasan|penyebab|apa sebab)\b",
    )),
    ("definition", (
        r"\b(apa arti|apa makna|apa itu|apakah yang dimaksud|apa yang dimaksud|definisi|pengertian)\b",
    )),
    ("explanation", (
        r"\b(jelaskan|terangkan|uraikan|paparkan)\b",
    )),
)


def classify_question(question):
    """Mengembalikan label maksud pertanyaan tanpa mengubah teks asli."""
    import re

    if not isinstance(question, str):
        return "general"

    text = question.casefold().strip()
    if not text:
        return "general"

    text = re.sub(r"\s+", " ", text)

    for intent, patterns in QUESTION_INTENTS:
        for pattern in patterns:
            if re.search(pattern, text):
                return intent

    return "general"


def extract_question_topic(question):
    """Mengambil inti topik dari pertanyaan tanpa membuang kata pembeda."""
    import re

    if not isinstance(question, str):
        return ""

    value = question.casefold().strip()
    value = re.sub(r"[?!.,:;]+", " ", value)
    value = re.sub(r"\s+", " ", value).strip()

    prefixes = (
        "apa yang dimaksud dengan ",
        "apa yang dimaksud ",
        "bagaimana langkah-langkah ",
        "bagaimana langkah langkah ",
        "bagaimana cara ",
        "apa perbedaan ",
        "apa arti ",
        "apa makna ",
        "apa pengertian ",
        "apa definisi ",
        "apa ciri-ciri ",
        "apa ciri ciri ",
        "apa karakteristik ",
        "apa kategori ",
        "apa jenis-jenis ",
        "apa jenis jenis ",
        "apa jenis ",
        "apa macam-macam ",
        "apa macam macam ",
        "apa unsur-unsur ",
        "apa komponen ",
        "apa kegunaan ",
        "apa manfaat ",
        "apa fungsi ",
        "apa tujuan ",
        "apa alasan ",
        "beda antara ",
        "perbedaan ",
        "bandingkan ",
        "berikan contoh ",
        "beri contoh ",
        "jelaskan tentang ",
        "terangkan tentang ",
        "bagaimana ",
        "mengapa ",
        "kenapa ",
        "jelaskan ",
        "terangkan ",
        "apa itu ",
        "apakah ",
        "definisi ",
        "pengertian ",
        "contoh ",
        "misalnya ",
        "kegunaan ",
        "manfaat ",
        "fungsi ",
        "tujuan ",
        "alasan ",
        "penyebab ",
        "cara ",
        "langkah-langkah ",
        "langkah langkah ",
        "tahapan ",
        "metode ",
        "prosedur ",
    )

    for _ in range(2):
        matched = False
        for prefix in prefixes:
            if value.startswith(prefix):
                value = value[len(prefix):].strip()
                matched = True
                break
        if not matched:
            break

    value = re.sub(r"\b(?:dan|atau)\b", " ", value)
    value = re.sub(r"\bpenting\b$", "", value).strip()
    value = re.sub(r"\s+", " ", value)
    value = re.sub(r"^[\"'`]+|[\"'`]+$", "", value)

    return value.strip()

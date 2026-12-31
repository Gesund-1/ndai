"""Python binding untuk mesin retrieval C++ SundAi."""

import ctypes
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
LIBRARY = ROOT / "build" / "libsundai_core.so"

_lib = None
_load_error = None

try:
    _lib = ctypes.CDLL(str(LIBRARY))

    _lib.sundai_rank.argtypes = [
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_char_p),
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_double),
    ]
    _lib.sundai_rank.restype = ctypes.c_int

    _lib.sundai_version.argtypes = []
    _lib.sundai_version.restype = ctypes.c_char_p

except (OSError, AttributeError) as error:
    _load_error = str(error)
    _lib = None


def available():
    return _lib is not None


def version():
    if not available():
        return None
    return _lib.sundai_version().decode("utf-8")


def load_error():
    return _load_error


def rank_documents(query, documents):
    """Menghasilkan skor BM25 sesuai urutan dokumen."""
    if not available():
        return None

    if not isinstance(query, str):
        raise TypeError("query harus berupa string")

    if not all(isinstance(doc, str) for doc in documents):
        raise TypeError("semua dokumen harus berupa string")

    if not documents:
        return []

    encoded = [doc.encode("utf-8") for doc in documents]
    doc_array = (ctypes.c_char_p * len(encoded))(*encoded)
    score_array = (ctypes.c_double * len(encoded))()

    result = _lib.sundai_rank(
        query.encode("utf-8"),
        doc_array,
        len(encoded),
        score_array,
    )

    if result != 0:
        raise RuntimeError(
            f"Native ranking gagal dengan kode {result}"
        )

    return list(score_array)

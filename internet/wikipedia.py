import json
import html
import re
import urllib.parse
import urllib.request
import urllib.error
import time

from core.config import (
    WIKI_API,
    USER_AGENT,
    MAX_ARTICLE_CHARS
)



_LAST_REQUEST_AT = 0.0
_MIN_REQUEST_INTERVAL = 1.2
_MAX_RETRIES = 3


def request_api(params):
    global _LAST_REQUEST_AT

    url = WIKI_API + "?" + urllib.parse.urlencode(params)

    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json"
        }
    )

    for attempt in range(_MAX_RETRIES + 1):
        elapsed = time.monotonic() - _LAST_REQUEST_AT
        wait = _MIN_REQUEST_INTERVAL - elapsed

        if wait > 0:
            time.sleep(wait)

        _LAST_REQUEST_AT = time.monotonic()

        try:
            with urllib.request.urlopen(
                request,
                timeout=20
            ) as response:
                return json.loads(
                    response.read().decode("utf-8")
                )

        except urllib.error.HTTPError as error:
            retryable = error.code in (429, 500, 502, 503, 504)

            if not retryable or attempt >= _MAX_RETRIES:
                raise

            retry_after = error.headers.get("Retry-After", "")
            try:
                delay = float(retry_after)
            except (TypeError, ValueError):
                delay = 3.0 * (2 ** attempt)

            delay = max(1.0, min(delay, 30.0))

            print(
                f"[WIKIPEDIA] HTTP {error.code}; "
                f"percobaan ulang {attempt + 1}/"
                f"{_MAX_RETRIES} dalam {delay:.1f} detik."
            )
            time.sleep(delay)

        except (urllib.error.URLError, TimeoutError):
            if attempt >= _MAX_RETRIES:
                raise

            delay = 2.0 * (2 ** attempt)
            print(
                f"[WIKIPEDIA] Gangguan jaringan; "
                f"percobaan ulang dalam {delay:.1f} detik."
            )
            time.sleep(delay)

    raise RuntimeError("Permintaan Wikipedia gagal.")


def clean_snippet(value):
    value = re.sub(r"<[^>]*>", "", value or "")
    return html.unescape(value).strip()


def search(topic, limit=3):
    data = request_api({
        "action": "query",
        "list": "search",
        "srsearch": topic,
        "srlimit": limit,
        "format": "json"
    })

    results = data.get("query", {}).get("search", [])

    for item in results:
        item["snippet"] = clean_snippet(item.get("snippet", ""))

    return results


def fetch_article(page_id):
    data = request_api({
        "action": "query",
        "pageids": str(page_id),
        "prop": "extracts|info",
        "inprop": "url",
        "explaintext": 1,
        "redirects": 1,
        "format": "json"
    })

    pages = data.get("query", {}).get("pages", {})

    # MediaWiki mengembalikan pages sebagai dictionary.
    if isinstance(pages, dict):
        page = next(iter(pages.values()), None)
    elif isinstance(pages, list):
        page = pages[0] if pages else None
    else:
        page = None

    if not page or "missing" in page:
        return None

    content = page.get("extract", "").strip()

    if not content:
        return None

    # API mengirim ekstrak lengkap; batas memori/penyimpanan
    # diterapkan secara lokal.
    content = content[:MAX_ARTICLE_CHARS]

    return {
        "page_id": int(page["pageid"]),
        "title": page["title"],
        "content": content,
        "url": page.get("fullurl", ""),
        "revision": page.get("lastrevid", 0)
    }

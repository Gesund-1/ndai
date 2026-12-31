import json
import html
import re
import urllib.parse
import urllib.request

from core.config import (
    WIKI_API,
    USER_AGENT,
    MAX_ARTICLE_CHARS
)


def request_api(params):
    url = WIKI_API + "?" + urllib.parse.urlencode(params)

    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json"
        }
    )

    with urllib.request.urlopen(request, timeout=20) as response:
        return json.loads(response.read().decode("utf-8"))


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
        "exchars": MAX_ARTICLE_CHARS,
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

    return {
        "page_id": int(page["pageid"]),
        "title": page["title"],
        "content": content,
        "url": page.get("fullurl", ""),
        "revision": page.get("lastrevid", 0)
    }

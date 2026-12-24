# Web search, fetch, and Tor tools for Qwen (deterministic backend router).
import html
import json
import re
import time
import requests
from urllib.parse import quote_plus, urlparse

TOR_PROXY = "socks5h://127.0.0.1:9050"
Q = chr(34)


def _proxies(net_enabled, tor_enabled):
    if not net_enabled:
        return None
    if tor_enabled:
        return {"http": TOR_PROXY, "https": TOR_PROXY}
    return {}


def web_get_date():
    return {"ok": True, "date": time.strftime("%Y-%m-%d %H:%M %Z")}


def web_search(query, net_enabled=True, tor_enabled=False):
    if not net_enabled:
        return {"ok": False, "error": "Internet access is disabled in Settings."}
    proxies = _proxies(net_enabled, tor_enabled)
    headers = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120.0 Safari/537.36"}
    url = "https://html.duckduckgo.com/html/?q=" + quote_plus(query)
    try:
        r = requests.get(url, timeout=15, proxies=proxies or None, headers=headers)
        r.raise_for_status()
        text = html.unescape(r.text)
        results = []
        pat = re.compile("result__a[^>]*href=" + Q + "([^" + Q + "]+)" + Q + "[^>]*>(.*?)</a>", re.S)
        for m in pat.finditer(text):
            href, title = m.group(1), re.sub(r"<[^>]+>", "", m.group(2))
            if href.startswith("//duckduckgo.com/l/?uddg="):
                href = href.split("uddg=")[1].split("&")[0]
            results.append({"title": title.strip(), "url": href.strip()})
            if len(results) >= 6:
                break
        if not results:
            url2 = "https://lite.duckduckgo.com/lite/?q=" + quote_plus(query)
            r2 = requests.get(url2, timeout=15, proxies=proxies or None, headers=headers)
            r2.raise_for_status()
            pat2 = re.compile("href=" + Q + "(https?://[^" + Q + "]+)" + Q + "[^>]*>(.*?)</a>", re.S)
            for m in pat2.finditer(r2.text):
                title = re.sub(r"<[^>]+>", "", m.group(2)).strip()
                if title:
                    results.append({"title": title, "url": m.group(1)})
                if len(results) >= 6:
                    break
        return {"ok": True, "query": query, "via_tor": bool(tor_enabled), "results": results}
    except Exception as e:
        return {"ok": False, "error": str(e), "via_tor": bool(tor_enabled)}


def web_fetch(url, net_enabled=True, tor_enabled=False):
    if not net_enabled:
        return {"ok": False, "error": "Internet access is disabled in Settings."}
    try:
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https"):
            return {"ok": False, "error": "Only http/https URLs allowed"}
        proxies = _proxies(net_enabled, tor_enabled)
        headers = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120.0 Safari/537.36"}
        r = requests.get(url, timeout=15, proxies=proxies or None, headers=headers)
        r.raise_for_status()
        raw = r.text[:250000]
        txt = re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>", " ", raw, flags=re.I)
        txt = re.sub(r"<[^>]+>", " ", txt)
        txt = re.sub(r"\s+", " ", html.unescape(txt)).strip()
        return {"ok": True, "url": url, "via_tor": bool(tor_enabled), "text": txt[:10000]}
    except Exception as e:
        return {"ok": False, "error": str(e), "via_tor": bool(tor_enabled)}


def tor_check(net_enabled=True, tor_enabled=False):
    if not net_enabled or not tor_enabled:
        return {"ok": False, "error": "Tor is disabled in Settings (enable Internet + Tor sliders)."}
    try:
        r = requests.get(
            "https://check.torproject.org/api/ip",
            timeout=15,
            proxies={"http": TOR_PROXY, "https": TOR_PROXY},
        )
        r.raise_for_status()
        return {"ok": True, "data": r.json()}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def build_web_context(user_message, net_enabled, tor_enabled):
    activities = []
    contexts = []
    msg = (user_message or "").strip()
    low = msg.lower()

    url_match = re.search(r"https?://[^\s<>" + Q + "]+", msg)
    if not net_enabled:
        if any(k in low for k in ("google", "search", "internet", "web", "news", "headlines", "tor", "website", "http", "latest", "current", "today")):
            contexts.append("SYSTEM NOTE: Internet and Tor access are currently DISABLED in Settings. Tell the user to turn ON the Internet access slider in Settings.")
        return activities, "\n".join(contexts)

    if any(k in low for k in ("tor", "onion")):
        activities.append({"name": "tor_check"})
        res = tor_check(True, tor_enabled)
        contexts.append("TOR CHECK (" + ("via Tor proxy" if tor_enabled else "Tor slider OFF") + "): " + json.dumps(res)[:2000])

    wants_date = any(k in low for k in ("date", "what day", "time is it", "today"))
    if wants_date:
        activities.append({"name": "web_get_date"})
        contexts.append("CURRENT DATE/TIME: " + json.dumps(web_get_date()))

    if url_match:
        url = url_match.group(0).rstrip(".,)")
        activities.append({"name": "web_fetch", "url": url})
        res = web_fetch(url, True, tor_enabled)
        contexts.append("WEB FETCH (" + url + "): " + json.dumps(res)[:8000])
        return activities, "\n".join(contexts)

    wants_search = any(k in low for k in ("google", "search", "news", "headline", "headlines", "latest", "current", "website", "check the website", "front page", "berliner", "guardian", "zeitung", "weather", "score", "price"))
    if wants_search:
        q = re.sub(r"^(please\s+)?(can you\s+)?(google|search(\s+the\s+web)?(\s+for)?)\s*", "", msg, flags=re.I).strip() or msg
        activities.append({"name": "web_search", "query": q})
        res = web_search(q, True, tor_enabled)
        contexts.append("WEB SEARCH RESULTS for " + Q + q + Q + " (via_tor=" + str(tor_enabled) + "): " + json.dumps(res)[:8000])
        if res.get("ok") and res.get("results"):
            first_url = res["results"][0].get("url")
            if first_url:
                activities.append({"name": "web_fetch", "url": first_url})
                fres = web_fetch(first_url, True, tor_enabled)
                contexts.append("TOP RESULT CONTENT (" + first_url + "): " + json.dumps(fres)[:8000])

    return activities, "\n".join(contexts)


WEB_TOOLS_SPEC = []


def run_web_tool(name, args, net_enabled=True, tor_enabled=False):
    if name == "web_get_date":
        return web_get_date()
    if name == "web_search":
        return web_search(str(args.get("query", "")), net_enabled, tor_enabled)
    if name == "web_fetch":
        return web_fetch(str(args.get("url", "")), net_enabled, tor_enabled)
    if name == "tor_check":
        return tor_check(net_enabled, tor_enabled)
    return {"ok": False, "error": "Unknown web tool: " + str(name)}

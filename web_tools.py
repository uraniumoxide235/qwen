'''Web search / fetch / Tor tools for Qwen, gated by Settings.'''
import html
import re
import time
import requests
from urllib.parse import quote_plus, urlparse

TOR_PROXY = "socks5h://127.0.0.1:9050"
DATE_STR = time.strftime("%Y-%m-%d %H:%M %Z")


def _proxies(net_enabled: bool, tor_enabled: bool):
    if not net_enabled:
        return None
    if tor_enabled:
        return {"http": TOR_PROXY, "https": TOR_PROXY}
    return {}


def web_get_date(net_enabled=True, tor_enabled=False):
    return {"ok": True, "date": DATE_STR, "timezone": time.tzname[0] if time.tzname else ""}


def web_search(query: str, net_enabled=True, tor_enabled=False):
    if not net_enabled:
        return {"ok": False, "error": "Internet access is disabled in Settings."}
    proxies = _proxies(net_enabled, tor_enabled)
    url = "https://html.duckduckgo.com/html/?q=" + quote_plus(query)
    try:
        r = requests.get(url, timeout=15, proxies=proxies or None, headers={"User-Agent": "Mozilla/5.0"})
        r.raise_for_status()
        text = html.unescape(r.text)
        results = []
        for m in re.finditer(r'result__a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', text, re.S):
            href, title = m.group(1), re.sub(r"<.*?>", "", m.group(2))
            if href.startswith("//duckduckgo.com/l/?uddg="):
                href = href.split("uddg=")[1].split("&")[0]
            results.append({"title": title.strip(), "url": href.strip()})
            if len(results) >= 6:
                break
        return {"ok": True, "query": query, "via_tor": bool(tor_enabled), "results": results}
    except Exception as e:
        return {"ok": False, "error": str(e), "via_tor": bool(tor_enabled)}


def web_fetch(url: str, net_enabled=True, tor_enabled=False):
    if not net_enabled:
        return {"ok": False, "error": "Internet access is disabled in Settings."}
    try:
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https"):
            return {"ok": False, "error": "Only http/https URLs allowed"}
        proxies = _proxies(net_enabled, tor_enabled)
        r = requests.get(url, timeout=15, proxies=proxies or None, headers={"User-Agent": "Mozilla/5.0"}, stream=True)
        r.raise_for_status()
        raw = r.text[:200000]
        txt = re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>", " ", raw, flags=re.I)
        txt = re.sub(r"<[^>]+>", " ", txt)
        txt = re.sub(r"\s+", " ", html.unescape(txt)).strip()
        return {"ok": True, "url": url, "via_tor": bool(tor_enabled), "text": txt[:12000]}
    except Exception as e:
        return {"ok": False, "error": str(e), "via_tor": bool(tor_enabled)}


def tor_check(net_enabled=True, tor_enabled=False):
    if not net_enabled or not tor_enabled:
        return {"ok": False, "error": "Tor is disabled in Settings (turn on Internet + Tor)."}
    try:
        r = requests.get("https://check.torproject.org/api/ip", timeout=15, proxies={"http": TOR_PROXY, "https": TOR_PROXY})
        r.raise_for_status()
        return {"ok": True, "data": r.json()}
    except Exception as e:
        return {"ok": False, "error": str(e)}


WEB_TOOLS_SPEC = [
    {
        "type": "function",
        "function": {
            "name": "web_get_date",
            "description": "Get the current local date and time on the user PC.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": "Search the web with DuckDuckGo (respects Internet/Tor sliders).",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "web_fetch",
            "description": "Fetch a URL and extract its text (respects Internet/Tor sliders).",
            "parameters": {
                "type": "object",
                "properties": {"url": {"type": "string"}},
                "required": ["url"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "tor_check",
            "description": "Check whether Tor proxy is enabled and working.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
]


def run_web_tool(name: str, args: dict, net_enabled=True, tor_enabled=False):
    if name == "web_get_date":
        return web_get_date(net_enabled, tor_enabled)
    if name == "web_search":
        return web_search(str(args.get("query", "")), net_enabled, tor_enabled)
    if name == "web_fetch":
        return web_fetch(str(args.get("url", "")), net_enabled, tor_enabled)
    if name == "tor_check":
        return tor_check(net_enabled, tor_enabled)
    return {"ok": False, "error": f"Unknown web tool: {name}"}

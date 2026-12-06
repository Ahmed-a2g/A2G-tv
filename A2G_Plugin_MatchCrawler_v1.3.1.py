#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
A2G_Plugin_MatchCrawler_v1.3.1.py
======================================================================
Official A2G Control Center v4.1.0 Plugin (02_PLUGINS/) + CLI / GitHub Actions Runner
Author / Brand: Ahmed Salah Mezaal | A2G Store
Dependencies: 100% Python Standard Library ONLY (ZERO pip required)

What's New in v1.3.1:
  - Fixed UI Freeze Bug: Base64-encoded self-booting JS + Triple-Boot Guarantee
    (script_url + visible 1x1 onload + onclick self-bootstrapper) with zero string escaping bugs.
  - Full General & Comprehensive Web Search (بحث عام وشامل):
      * Multi-engine search (Bing RSS + DuckDuckGo + Bing HTML + Yahoo) with real redirect decoding (ck/a, uddg, RU).
      * Dedicated search box for "بث مباشر مباريات اليوم" or any specific match/team.
      * Live list of discovered streaming websites with 1-click "+ حفظ كمصدر" button.
      * 1-click "🔥 بحث شامل (مصادري + البحث العام معاً)" + "🔍 بحث عام فقط" + "🚀 زحف مصادري".
  - 3-Layer Today-Only Discovery (Sitemap/WP-JSON + Schedule HTML + Zero-pip Headless Chrome).
  - Live Health Check (#EXTM3U / <MPD / HTTP 200) + Daily Auto-Reset -> Firebase (A2G TV).
"""

import argparse
import base64
import concurrent.futures
import datetime
import html as html_lib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

# Safe UTF-8 console output on Windows
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

PLUGIN_ID = "matchcrawler"
PLUGIN_VERSION = "1.3.1"

DB_BASE = "https://a2g-tv-default-rtdb.firebaseio.com/shared_sources"
EMBEDS_URL = DB_BASE + "/__live_match_embeds__"
SOURCES_URL = DB_BASE + "/__a2g_crawler_sources__"

DEFAULT_SITES = [
    "https://fabor-tv.to/fabor5/",
    "https://koralivez.com/",
    "https://sirtv.com/home",
    "https://ysporty.com/home",
    "https://yallahkoora.com/matches-today",
    "https://yallakora.casa/",
]

UA_DESKTOP = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

AD_RE = re.compile(
    r"(googlesyndication|doubleclick|google-analytics|googletagmanager|adnxs|popads|popcash|"
    r"exoclick|propellerads|onclickads|recaptcha|hcaptcha|turnstile|facebook\.com|twitter\.com|"
    r"(^|[/.])x\.com|instagram\.com|(^|[/.])t\.me|wa\.me|whatsapp|play\.google|apps\.apple|"
    r"disqus|gravatar|cloudflareinsights|histats|yandex\.ru|taboola|outbrain|mgid|adsterra|"
    r"monetag|bet365|1xbet|melbet|linebet|mostbet|koraplus\.app|kora\.plus|filgoal\.com|"
    r"kooora\.com|365scores\.com|sofascore\.com|flashscore\.com|chatango|cbox\.ws|clickadu|hilltopads)",
    re.I,
)
BLOCKED_HOSTS_RE = re.compile(
    r"(^|\.)(google\.|bing\.com|microsoft\.com|duckduckgo\.com|yahoo\.com|youtube\.com|youtu\.be|"
    r"facebook\.com|twitter\.com|x\.com|instagram\.com|tiktok\.com|wikipedia\.org|"
    r"play\.google\.com|apps\.apple\.com|amazon\.|reddit\.com|pinterest\.com|linkedin\.com|"
    r"t\.me|whatsapp\.com|dailymotion\.com|vimeo\.com|apple\.com|github\.com|kora\.plus|"
    r"filgoal\.com|kooora\.com|365scores\.com|sofascore\.com|flashscore\.com|espn\.com|bbc\.co)",
    re.I,
)
STRICT_PLAYER_RE = re.compile(
    r"(albaplayer|vplayer|jwplayer|clappr|hls|stream|live-?tv|ok\.ru/videoembed|vk\.com/video_ext|"
    r"\.m3u8|\.mpd|/embed/|/player/|/e/|/v/|/srv\d*|/server\d*|playerv?\d*\.php|embed\.php|"
    r"live\.php|stream\.php|watch\.php|[?&](?:ch|channel|srv|server|stream|vid|embed)=)",
    re.I,
)
NON_STREAM_IFRAME_RE = re.compile(
    r"(widget|scoreboard|standings|table|ranking|ticker|chat|cbox|disqus|comment|captcha|"
    r"recaptcha|hcaptcha|turnstile|login|register|signup|subscribe|newsletter|cookie|consent|"
    r"analytics|tracker|pixel|banner|promo|ads?/|/ad\.|wp-json|\boembed\b|twitter|facebook|instagram|"
    r"telegram|whatsapp|tiktok|youtube\.com/subscribe|google\.com/maps|about:blank)",
    re.I,
)
PLAYER_BODY_SIG_RE = re.compile(
    r"(<video\b|\.m3u8\b|\.mpd\b|hls\.js|hls\.min\.js|clappr|jwplayer|video\.js|videojs|"
    r"plyr|artplayer|dplayer|shaka|dash\.all|mpegurl|application/x-mpegurl|streamurl|file\s*:\s*[\"']https?://|"
    r"source\s*:\s*[\"']https?://|playerinstance|new\s+player|albaplayer|vplayer|<iframe[^>]+(?:embed|player|stream|live|albaplayer))",
    re.I,
)
NEWS_ONLY_HOST_RE = re.compile(
    r"(^|\.)(kooora\.com|filgoal\.com|kora\.plus|koraplus\.app|365scores\.com|sofascore\.com|"
    r"flashscore\.com|espn\.com|bbc\.co\.uk|goal\.com|transfermarkt\.|wikipedia\.org)$",
    re.I,
)
M3U8_RE = re.compile(r"https?://[^\s\"'<>\\]+?\.(?:m3u8|mpd)(?:\?[^\s\"'<>\\]*)?", re.I)
BAD_LINK_RE = re.compile(
    r"(login|register|signup|privacy|terms|contact|about|policy|dmca|telegram|whatsapp|"
    r"facebook|twitter|instagram|youtube|tiktok|apk|download|mailto:|tel:|javascript:|^#|"
    r"wp-admin|feed/$|/(news|articles|standings|table|privacy|contact|about|category|tag|author)\b|"
    r"yesterday|tomorrow|matches-yesterday|matches-tomorrow|al-?ams|ghadan|ams|ghad)",
    re.I,
)
DAY_NAV_RE = re.compile(
    r"^(?:مباريات\s*)?(?:الأمس|الامس|أمس|امس|اليوم|الغد|غدا|غداً|yesterday|today|tomorrow|"
    r"matches\s*today|yesterday'?s?\s*matches|tomorrow'?s?\s*matches|"
    r"الأمس\s*واليوم\s*وغد[ااً]?|مباريات\s*الأمس\s*واليوم\s*وغد[ااً]?)$",
    re.I,
)
FINISHED_RE = re.compile(
    r"(انتهت|إنتهت|انتهت\s*المباراة|نهاية\s*المباراة|مؤجلة|تأجلت|ملغاة|"
    r"\bft\b|\bfull[\s-]?time\b|\bfinished\b|\bended\b|\bpostponed\b|\bcancelled\b|\baet\b)",
    re.I,
)
JUNK_TITLE_RE = re.compile(
    r"(جدول\s*المباريات|جدول\s*مباريات|القنوات\s*الناقلة|نتائج\s*المباريات|المباريات\s*والنتائج|"
    r"بث\s*مباشر\s*مباريات\s*اليوم|مباريات\s*اليوم\s*(?:بث|مباشر|يلا|كورة|جدول|غدا|الامس|الأمس)|"
    r"مباريات\s*الأمس|مباريات\s*الامس|مباريات\s*الغد|أخبار\s*كرة\s*القدم|اخبار\s*كرة\s*القدم|"
    r"ترتيب\s*الدوري|تشكيلة\s*مباراة|ملخص\s*(?:وأهداف|مباراة)|أهداف\s*مباراة|كيف\s*تشاهد|"
    r"سياسة\s*الخصوصية|اتصل\s*بنا|من\s*نحن|شروط\s*الاستخدام|الرئيسية|الصفحة\s*الرئيسية|"
    r"404\s*not\s*found|page\s*not\s*found|access\s*denied|just\s*a\s*moment|attention\s*required|"
    r"\btoday'?s?\s*matches\b|\blive\s*scores?\b|\bstandings\b|\bhighlights\b|\bfixtures\s*and\s*results\b|"
    r"\bmatch\s*schedule\b|\bhomepage\b)",
    re.I,
)
BARE_DOMAIN_RE = re.compile(r"^(?:https?://)?(?:www\.)?[a-z0-9-]+(?:\.[a-z0-9-]+)+(?:/[^\s]*)?$", re.I)
BRAND_ONLY_RE = re.compile(
    r"^(?:موقع\s*)?(?:بث\s*مباشر\s*)?(?:مباريات\s*اليوم\s*)?"
    r"(?:يلا\s*شوت|يلا\s*كورة|يلا\s*لايف|كورة\s*لايف|كورة\s*بلس|كورة\s*ستار|كورة\s*أونلاين|كورة\s*365|"
    r"الأسطورة|الاسطورة|فابور\s*تيفي|سير\s*تيفي|جول\s*العرب|بين\s*ماتش|لايف\s*كورة|"
    r"yalla\s*shoot|yalla\s*kora|yalla\s*live|kora\s*live|kora\s*plus|kora\s*star|kora\s*online|"
    r"fabor\s*tv|sirtv|ysporty|as-?goal|alostora|bein\s*match|live\s*hd|hd\s*live)"
    r"(?:\s*[\|\-–•:]\s*(?:بث\s*مباشر|مباريات\s*اليوم|kora\s*live|yalla\s*shoot|yalla\s*live|live|hd|tv))*$",
    re.I,
)
MATCHUP_SEP_RE = re.compile(r"(?:\s+vs\.?\s+|\s+v\s+|\s+x\s+|×|ضد|أمام|امام|مقابل|\s+[-–]\s+|\bمباراة\b)", re.I)
MATCH_URL_RE = re.compile(
    r"(/(?:match|matches|live|watch|game|stream|play|channel|event|fixture|hard|ch|tv|video|bein|sport|مبار|بث)|[?&](?:match|id|ch|channel|game)=|\bvs\b|-vs-|ضد)",
    re.I,
)
MAJOR_RE = re.compile(
    r"(real\s*madrid|barcelona|liverpool|arsenal|manchester|chelsea|bayern|dortmund|inter|milan|"
    r"juventus|napoli|psg|paris|atletico|champions|premier|laliga|bundesliga|serie\s*a|hilal|nassr|"
    r"ittihad|ahli|iraq|ريال\s*مدريد|برشلون|ليفربول|أرسنال|ارسنال|مانشستر|تشيلسي|بايرن|دورتموند|"
    r"ميلان|إنتر|انتر|يوفنتوس|باريس|الأبطال|الابطال|الهلال|النصر|الاتحاد|الأهلي|الاهلي|الزمالك|العراق|الزوراء|الشرطة)",
    re.I,
)


def today_key() -> str:
    return datetime.datetime.now().strftime("%Y-%m-%d")


def date_key_from_ts(ts_ms) -> str:
    if not ts_ms:
        return ""
    try:
        return datetime.datetime.fromtimestamp(float(ts_ms) / 1000.0).strftime("%Y-%m-%d")
    except Exception:
        return ""


def norm_host(url: str) -> str:
    try:
        parsed = urllib.parse.urlparse(url if "://" in url else "https://" + url)
        h = (parsed.hostname or "").lower().strip()
        return h[4:] if h.startswith("www.") else h
    except Exception:
        return ""


def decode_search_redirect(raw_url: str) -> str:
    """Unwrap Bing (ck/a?u=a1...), DuckDuckGo (uddg=), Yahoo (RU=...), and Google (/url?q=)."""
    if not raw_url:
        return ""
    s = html_lib.unescape(str(raw_url)).strip()
    try:
        parsed = urllib.parse.urlparse(s)
        host = (parsed.hostname or "").lower()
        qs = urllib.parse.parse_qs(parsed.query)

        # Bing redirect: /ck/a?...&u=a1<base64url>
        if "bing.com" in host and "/ck/a" in parsed.path:
            u_vals = qs.get("u", [])
            if u_vals:
                u_val = u_vals[0]
                if u_val.startswith("a1"):
                    b64 = u_val[2:].replace("-", "+").replace("_", "/")
                    b64 += "=" * (-len(b64) % 4)
                    try:
                        dec = base64.b64decode(b64).decode("utf-8", errors="ignore")
                        if re.match(r"^https?://", dec, re.I):
                            return dec
                    except Exception:
                        pass
                elif re.match(r"^https?://", u_val, re.I):
                    return u_val

        # DuckDuckGo redirect: uddg=...
        if "uddg" in qs and qs["uddg"]:
            dec = urllib.parse.unquote(qs["uddg"][0])
            if re.match(r"^https?://", dec, re.I):
                return dec

        # Yahoo redirect: /RU=https%3A%2F%2F.../RK=
        ru_m = re.search(r"/RU=([^/]+)/R[EK]=", s)
        if ru_m:
            dec = urllib.parse.unquote(ru_m.group(1))
            if re.match(r"^https?://", dec, re.I):
                return dec

        # Google / generic ?url= or ?q=
        for key in ("url", "q", "r"):
            if key in qs and qs[key] and re.match(r"^https?://", qs[key][0], re.I):
                return qs[key][0]
    except Exception:
        pass
    return s


def clean_url(raw: str, base: str = "") -> str:
    if not raw or not isinstance(raw, str):
        return ""
    s = decode_search_redirect(raw).replace("\\u0026", "&").replace("\\/", "/").strip()
    if not s or re.match(r"^(javascript:|mailto:|tel:|data:|blob:|about:|#)", s, re.I):
        return ""
    if s.startswith("//"):
        s = "https:" + s
    try:
        abs_url = urllib.parse.urljoin(base, s) if base else s
        parsed = urllib.parse.urlparse(abs_url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            return ""
        if AD_RE.search(abs_url):
            return ""
        return abs_url
    except Exception:
        return ""


def clean_title(raw: str) -> str:
    t = html_lib.unescape(str(raw or ""))
    t = re.sub(r"<[^>]+>", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(
        r"^\s*(مباشر|بث\s*مباشر|شاهد\s*مباراة|مشاهدة\s*مباراة|live\s*stream|watch)\s*[:\-–|]*\s*",
        "",
        t,
        flags=re.I,
    )
    t = re.sub(
        r"\s*[\-|–|•].*?(يلا\s*شوت|كورة\s*لايف|الأسطورة|الاسطورة|كورة\s*ستار|yalla|kora|shoot|sirtv|fabor|live\s*hd).*$",
        "",
        t,
        flags=re.I,
    )
    return re.sub(r"\s{2,}", " ", t).strip()[:110]


def is_valid_title(title: str) -> bool:
    t = re.sub(r"\s+", " ", str(title or "")).strip()
    if len(t) < 5 or len(t) > 120:
        return False
    # Reject bare domains / URLs (e.g. "yallahkoora.com")
    if BARE_DOMAIN_RE.match(t) or "http://" in t.lower() or "https://" in t.lower():
        return False
    if re.search(r"^(?:مباراة|بث\s*مباشر)\s*[—\-:]\s*[a-z0-9.-]+\.[a-z]{2,}$", t, re.I):
        return False
    if DAY_NAV_RE.match(t) or JUNK_TITLE_RE.search(t) or BRAND_ONLY_RE.match(t):
        return False
    # Strip site-brand words and check if real team/match words remain
    stripped = re.sub(
        r"\b(yalla|shoot|kora|koora|live|online|star|plus|fabor|sirtv|ysporty|hd|tv|bein\s*match|alostora)\b|"
        r"(يلا\s*شوت|يلا\s*كورة|يلا\s*لايف|كورة\s*لايف|كورة\s*بلس|الأسطورة|الاسطورة|فابور\s*تيفي|بث\s*مباشر|مباريات\s*اليوم|مباشر)",
        " ",
        t,
        flags=re.I,
    )
    stripped = re.sub(r"[\|\-–—•:،,.]+", " ", stripped)
    stripped = re.sub(r"\s+", " ", stripped).strip()
    if len(stripped) < 4:
        return False
    # Require at least 2 words OR a matchup separator (team A vs team B)
    words = [w for w in stripped.split(" ") if len(w) >= 2]
    if len(words) < 2 and not MATCHUP_SEP_RE.search(t):
        return False
    return True


def fnv1a_key(title: str, fallback_url: str) -> str:
    cleaned = re.sub(r"[^a-z0-9\u0600-\u06ff]+", "", clean_title(title).lower())
    seed = cleaned if len(cleaned) >= 5 else fallback_url.split("#")[0]
    h = 2166136261
    for ch in seed:
        h ^= ord(ch)
        h = (h * 16777619) & 0xFFFFFFFF
    chars = "0123456789abcdefghijklmnopqrstuvwxyz"
    out = []
    n = h
    while n:
        out.append(chars[n % 36])
        n //= 36
    return "m_" + ("".join(reversed(out)) or "0")


def is_real_player_iframe(u: str, page_url: str) -> bool:
    if not u or AD_RE.search(u) or NON_STREAM_IFRAME_RE.search(u):
        return False
    try:
        parsed = urllib.parse.urlparse(u)
        host = norm_host(u)
        if not host:
            return False
        if BLOCKED_HOSTS_RE.search(host) and not re.search(r"ok\.ru/videoembed|vk\.com/video_ext", u, re.I):
            return False
        # Never treat any bare homepage (/) as a video player iframe!
        if (parsed.path in ("", "/")) and len(parsed.query) <= 2:
            return False
        # Must explicitly look like a video player / embed / stream endpoint
        return bool(STRICT_PLAYER_RE.search(u))
    except Exception:
        return False


def is_blocked_html(text: str) -> str:
    s = str(text or "").strip()
    if len(s) < 250:
        return "empty"
    if re.search(
        r"just a moment|cf-browser-verification|cf_chl_opt|attention required! \| cloudflare|enable javascript and cookies to continue",
        s,
        re.I,
    ):
        return "cloudflare"
    if re.search(r"<title[^>]*>[^<]*(404|not found|access denied|403 forbidden)", s, re.I):
        return "404"
    return ""


def find_system_chrome() -> str:
    """Locate pre-installed Chrome/Chromium/Edge binary without pip."""
    candidates = [
        shutil.which("google-chrome"),
        shutil.which("google-chrome-stable"),
        shutil.which("chromium"),
        shutil.which("chromium-browser"),
        shutil.which("msedge"),
        shutil.which("chrome"),
    ]
    if os.name == "nt":
        prog = os.environ.get("PROGRAMFILES", r"C:\Program Files")
        prog86 = os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")
        local_app = os.environ.get("LOCALAPPDATA", "")
        candidates.extend([
            os.path.join(prog, "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(prog86, "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(local_app, "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(prog86, "Microsoft", "Edge", "Application", "msedge.exe"),
            os.path.join(prog, "Microsoft", "Edge", "Application", "msedge.exe"),
        ])
    elif sys.platform == "darwin":
        candidates.extend([
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Chromium.app/Contents/MacOS/Chromium",
        ])
    for c in candidates:
        if c and os.path.isfile(c):
            return c
    return ""


def http_fetch(url: str, timeout: float = 10.0, referer: str = "") -> dict:
    headers = {
        "User-Agent": UA_DESKTOP,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "ar,en-US;q=0.9,en;q=0.8",
        "Cache-Control": "no-cache",
    }
    if referer:
        headers["Referer"] = referer
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read(1_500_000)
            ct = (resp.headers.get("Content-Type") or "").lower()
            text = raw.decode("utf-8", errors="replace")
            return {
                "ok": True,
                "status": getattr(resp, "status", 200),
                "final_url": resp.geturl() or url,
                "content_type": ct,
                "text": text,
            }
    except urllib.error.HTTPError as e:
        try:
            body = e.read(4096).decode("utf-8", errors="replace")
        except Exception:
            body = ""
        return {"ok": False, "status": e.code, "final_url": url, "content_type": "", "text": body, "error": f"HTTP {e.code}"}
    except Exception as e:
        return {"ok": False, "status": 0, "final_url": url, "content_type": "", "text": "", "error": str(e)}


def chrome_dump_dom(url: str, chrome_bin: str, timeout: int = 18) -> str:
    """Zero-pip headless Chrome DOM dump fallback for JS/Cloudflare-protected pages."""
    if not chrome_bin:
        return ""
    cmd = [
        chrome_bin,
        "--headless=new",
        "--disable-gpu",
        "--no-sandbox",
        "--disable-dev-shm-usage",
        "--mute-audio",
        "--disable-blink-features=AutomationControlled",
        "--virtual-time-budget=6500",
        "--user-agent=" + UA_DESKTOP,
        "--dump-dom",
        url,
    ]
    creationflags = 0x08000000 if os.name == "nt" else 0
    try:
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
            creationflags=creationflags,
        )
        if proc.stdout:
            return proc.stdout.decode("utf-8", errors="replace")
    except Exception:
        pass
    return ""


def fb_get(url: str):
    r = http_fetch(f"{url}.json?t={int(time.time() * 1000)}", timeout=12.0)
    if not r["ok"]:
        return None
    try:
        return json.loads(r["text"])
    except Exception:
        return None


def fb_put(url: str, data) -> bool:
    body = json.dumps(data, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        f"{url}.json",
        data=body,
        method="PUT",
        headers={"Content-Type": "application/json; charset=utf-8", "User-Agent": UA_DESKTOP},
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return 200 <= getattr(resp, "status", 200) < 300


def fb_delete(url: str) -> bool:
    req = urllib.request.Request(f"{url}.json", method="DELETE", headers={"User-Agent": UA_DESKTOP})
    try:
        with urllib.request.urlopen(req, timeout=12):
            return True
    except Exception:
        return False


class A2GMatchCrawlerEngine:
    def __init__(self, cc=None):
        self.cc = cc
        self.lock = threading.Lock()
        self.chrome_bin = find_system_chrome()
        self.abort_event = threading.Event()
        self.worker_thread = None
        self.scheduler_thread = None

        self.state = {
            "running": False,
            "todayOnly": True,
            "verifyStreams": True,
            "useChromeFallback": bool(self.chrome_bin),
            "chromeDetected": bool(self.chrome_bin),
            "searchQuery": "بث مباشر مباريات اليوم",
            "searchMaxSites": 10,
            "includeSearch": True,
            "autoEnabled": False,
            "autoIntervalMin": 20,
            "lastCrawlDate": today_key(),
            "lastRunAt": "",
            "progressCurrent": 0,
            "progressTotal": 0,
            "currentLabel": "",
            "customSites": DEFAULT_SITES[:],
            "discoveredSites": [],
            "results": [],
            "logs": [],
        }
        self._load_cloud_sources_silent()
        self._start_scheduler_loop()

    def _log(self, msg: str, color: str = "#cbd5e1", to_stdout: bool = False):
        entry = {"msg": str(msg), "color": color, "ts": int(time.time() * 1000)}
        with self.lock:
            self.state["logs"].append(entry)
            if len(self.state["logs"]) > 150:
                self.state["logs"] = self.state["logs"][-150:]
        if to_stdout:
            print(msg, flush=True)

    def _enforce_daily_freshness(self):
        today = today_key()
        with self.lock:
            if self.state["lastCrawlDate"] != today:
                self.state["results"] = []
                self.state["lastCrawlDate"] = today
                self.state["logs"].append({
                    "msg": f"📅 يوم جديد ({today}) — تم تصفير مباريات الأمس تلقائياً.",
                    "color": "#38bdf8",
                    "ts": int(time.time() * 1000),
                })

    def _load_cloud_sources_silent(self):
        try:
            remote = fb_get(SOURCES_URL)
            if isinstance(remote, list):
                clean = [
                    str(u).strip()
                    for u in remote
                    if re.match(r"^https?://", str(u or "").strip(), re.I)
                    and not NEWS_ONLY_HOST_RE.search(norm_host(str(u)))
                ]
                if clean:
                    with self.lock:
                        self.state["customSites"] = clean[:25]
        except Exception:
            pass

    def save_sources(self, sites: list) -> list:
        seen = set()
        clean = []
        skipped_news = []
        for s in sites:
            u = str(s or "").strip()
            if not re.match(r"^https?://", u, re.I):
                continue
            if NEWS_ONLY_HOST_RE.search(norm_host(u)):
                skipped_news.append(norm_host(u))
                continue
            if u not in seen:
                seen.add(u)
                clean.append(u)
        if skipped_news:
            self._log(f"ℹ️ تم استبعاد مواقع نتائج/أخبار بدون بث مباشر: {', '.join(dict.fromkeys(skipped_news))}", "#fbbf24")
        final_list = clean[:25] if clean else DEFAULT_SITES[:]
        with self.lock:
            self.state["customSites"] = final_list
        try:
            fb_put(SOURCES_URL, final_list)
            self._log(f"💾 تم حفظ {len(final_list)} مصدر في Firebase بنجاح.", "#4ade80")
        except Exception as e:
            self._log(f"⚠️ تم الحفظ محلياً لكن تعذّر التحديث السحابي: {e}", "#fbbf24")
        return final_list

    def add_single_source(self, url: str) -> list:
        u = str(url or "").strip()
        with self.lock:
            cur = self.state["customSites"][:]
        if re.match(r"^https?://", u, re.I) and u not in cur:
            cur.append(u)
            return self.save_sources(cur)
        return cur

    def _track_redirect(self, original_url: str, final_url: str, to_stdout: bool = False):
        if not original_url or not final_url:
            return
        o = original_url.split("#")[0].rstrip("/")
        f = final_url.split("#")[0].rstrip("/")
        if o == f or not re.match(r"^https?://", f, re.I) or AD_RE.search(f):
            return
        if BLOCKED_HOSTS_RE.search(norm_host(f)) or re.search(r"/(cdn-cgi|challenge|login|404|error)", f, re.I):
            return
        updated = False
        with self.lock:
            new_list = []
            for s in self.state["customSites"]:
                if s.split("#")[0].rstrip("/") == o:
                    new_list.append(final_url.split("#")[0])
                    updated = True
                else:
                    new_list.append(s)
            if updated:
                self.state["customSites"] = list(dict.fromkeys(new_list))
                snapshot = self.state["customSites"][:]
        if updated:
            try:
                fb_put(SOURCES_URL, snapshot)
            except Exception:
                pass
            self._log(f"🔀 تتبّع تلقائي للرابط الجديد: {norm_host(original_url)} ← {final_url.split('#')[0]}", "#38bdf8", to_stdout)

    # ------------------------------------------------------------------
    # Multi-Engine General Web Search (Bing RSS + DDG + Bing HTML + Yahoo)
    # ------------------------------------------------------------------
    def search_web_sites(self, query: str = "بث مباشر مباريات اليوم", max_sites: int = 10, to_stdout: bool = False) -> list:
        q = str(query or "").strip() or "بث مباشر مباريات اليوم"
        limit = max(2, min(20, int(max_sites or 10)))
        found = []
        seen_hosts = set()

        def add_cand(raw_u: str):
            cu = clean_url(raw_u, "https://www.bing.com/")
            if not cu:
                return
            nh = norm_host(cu)
            if not nh or BLOCKED_HOSTS_RE.search(nh) or nh in seen_hosts:
                return
            if BAD_LINK_RE.search(cu):
                return
            seen_hosts.add(nh)
            found.append(cu.split("#")[0])

        # 1. Bing RSS
        r1 = http_fetch("https://www.bing.com/search?q=" + urllib.parse.quote(q) + "&format=rss&count=25", timeout=8.5)
        if r1["ok"] and r1["text"]:
            for link in re.findall(r"<link>([^<]+)</link>", r1["text"], re.I):
                lk = link.strip()
                if re.match(r"^https?://", lk, re.I) and "bing.com/search" not in lk.lower():
                    add_cand(lk)

        # 2. DuckDuckGo HTML
        if len(found) < limit and not self.abort_event.is_set():
            r2 = http_fetch("https://html.duckduckgo.com/html/?q=" + urllib.parse.quote(q), timeout=8.5)
            if r2["ok"] and r2["text"]:
                for href in re.findall(r'class="result__a"[^>]*href="([^"]+)"', r2["text"], re.I):
                    add_cand(href)
                for enc in re.findall(r"uddg=([^&\"']+)", r2["text"], re.I):
                    dec = urllib.parse.unquote(enc)
                    if re.match(r"^https?://", dec, re.I):
                        add_cand(dec)

        # 3. Bing Web HTML
        if len(found) < limit and not self.abort_event.is_set():
            r3 = http_fetch("https://www.bing.com/search?q=" + urllib.parse.quote(q) + "&count=20", timeout=8.5)
            if r3["ok"] and r3["text"]:
                for href in re.findall(r'<li[^>]*class="b_algo"[\s\S]*?<h2[^>]*>[\s\S]*?href="([^"]+)"', r3["text"], re.I):
                    add_cand(href)

        # 4. Yahoo Search
        if len(found) < limit and not self.abort_event.is_set():
            r4 = http_fetch("https://search.yahoo.com/search?p=" + urllib.parse.quote(q), timeout=8.5)
            if r4["ok"] and r4["text"]:
                for ru in re.findall(r"/RU=([^/]+)/R[EK]=", r4["text"]):
                    dec = urllib.parse.unquote(ru)
                    if re.match(r"^https?://", dec, re.I):
                        add_cand(dec)

        result = found[:limit]
        with self.lock:
            self.state["discoveredSites"] = result
        return result

    # ------------------------------------------------------------------
    # Layer 1: Sitemap + WP-JSON Today-Only Discovery
    # ------------------------------------------------------------------
    def _discover_sitemap_today(self, site_url: str, limit: int) -> list:
        today = today_key()
        found = []
        seen = set()
        parsed = urllib.parse.urlparse(site_url)
        origin = f"{parsed.scheme}://{parsed.netloc}"

        def parse_xml(xml_text: str, depth: int = 0):
            if not xml_text or len(xml_text) < 50:
                return
            try:
                root = ET.fromstring(xml_text.strip().encode("utf-8", errors="ignore"))
            except Exception:
                return
            tag_name = root.tag.lower()
            if "sitemapindex" in tag_name and depth == 0:
                children = []
                for sm in root:
                    loc = mod = ""
                    for ch in sm:
                        ct = ch.tag.lower()
                        if ct.endswith("loc") and ch.text:
                            loc = ch.text.strip()
                        elif ct.endswith("lastmod") and ch.text:
                            mod = ch.text.strip()
                    if loc and (mod.startswith(today) or re.search(r"post|match|live", loc, re.I)):
                        children.append(loc)
                for cu in children[:2]:
                    if self.abort_event.is_set() or len(found) >= limit:
                        break
                    r = http_fetch(cu, timeout=6.0)
                    if r["ok"]:
                        parse_xml(r["text"], 1)
                return

            for node in root:
                if len(found) >= limit:
                    break
                loc = mod = ""
                for ch in node:
                    ct = ch.tag.lower()
                    if ct.endswith("loc") and ch.text:
                        loc = ch.text.strip()
                    elif ct.endswith("lastmod") and ch.text:
                        mod = ch.text.strip()
                if not loc or not mod.startswith(today):
                    continue
                cu = clean_url(loc, origin)
                if not cu or BAD_LINK_RE.search(cu) or cu in seen:
                    continue
                if not MATCH_URL_RE.search(cu):
                    continue
                seen.add(cu)
                seg = urllib.parse.unquote(urllib.parse.urlparse(cu).path).strip("/").split("/")[-1]
                slug_title = clean_title(re.sub(r"[-_]+", " ", seg))
                if is_valid_title(slug_title):
                    found.append({"url": cu, "title": slug_title, "score": 14})

        for path in ("/post-sitemap.xml", "/sitemap.xml", "/sitemap_index.xml"):
            if self.abort_event.is_set() or len(found) >= limit:
                break
            r = http_fetch(origin + path, timeout=6.0)
            if r["ok"] and re.search(r"<(urlset|sitemapindex)", r["text"], re.I):
                parse_xml(r["text"], 0)
                if found:
                    break

        if not found and not self.abort_event.is_set():
            r = http_fetch(f"{origin}/wp-json/wp/v2/posts?per_page=15&_fields=link,title,date,modified", timeout=6.0)
            if r["ok"] and r["text"].lstrip().startswith("["):
                try:
                    posts = json.loads(r["text"])
                    for p in posts:
                        if len(found) >= limit:
                            break
                        dt = str(p.get("modified") or p.get("date") or "")
                        if not dt.startswith(today):
                            continue
                        cu = clean_url(p.get("link", ""), origin)
                        ttl = clean_title((p.get("title") or {}).get("rendered", ""))
                        if cu and is_valid_title(ttl) and not BAD_LINK_RE.search(cu) and cu not in seen:
                            if MATCH_URL_RE.search(cu) or re.search(r"(مباراة|ضد|×|\bvs\b|بث)", ttl, re.I):
                                seen.add(cu)
                                found.append({"url": cu, "title": ttl, "score": 15})
                except Exception:
                    pass

        return found[:limit]

    # ------------------------------------------------------------------
    # Layer 2: HTML Schedule Discovery (Today-Only + Strip Hidden Other Days)
    # ------------------------------------------------------------------
    def _extract_links_from_html(self, html_text: str, base_url: str, limit: int, today_only: bool) -> list:
        seen = set()
        scored = []
        base_clean = base_url.split("#")[0]
        base_host = norm_host(base_url)
        body = str(html_text or "")

        if today_only:
            body = re.sub(
                r"<(div|section|ul)[^>]*(?:id|class)\s*=\s*[\"'][^\"']*(?:yesterday|tomorrow|yday|tomor|al-?ams|ghad)[^\"']*[\"'][^>]*>[\s\S]*?</\1>",
                " ",
                body,
                flags=re.I,
            )

        for m in re.finditer(r"<a\b[^>]*href\s*=\s*[\"']([^\"']+)[\"'][^>]*>([\s\S]*?)</a>", body, re.I):
            href = clean_url(m.group(1), base_url)
            if not href:
                continue
            clean_href = href.split("#")[0]
            if clean_href == base_clean or BAD_LINK_RE.search(clean_href) or clean_href in seen:
                continue
            p_link = urllib.parse.urlparse(clean_href)
            if norm_host(clean_href) != base_host and (p_link.path in ("", "/") or len(p_link.path) <= 2) and len(p_link.query) <= 2:
                continue

            inner = m.group(2)
            raw_txt = re.sub(r"\s+", " ", html_lib.unescape(re.sub(r"<[^>]+>", " ", inner))).strip()
            if DAY_NAV_RE.match(raw_txt):
                continue
            if today_only and FINISHED_RE.search(raw_txt):
                continue

            ttl = clean_title(raw_txt)
            if not is_valid_title(ttl):
                continue
            if JUNK_TITLE_RE.search(raw_txt) and not re.search(r"match=", clean_href, re.I):
                continue

            img_count = len(re.findall(r"<img\b", inner, re.I))
            score = 0
            if norm_host(clean_href) == base_host:
                score += 3
            if MATCH_URL_RE.search(p_link.path + ("?" + p_link.query if p_link.query else "")):
                score += 6
            if img_count >= 2:
                score += 6
            if re.search(r"مباشر|جارية|جاري|الشوط|\blive\b", raw_txt, re.I):
                score += 12
            if re.search(r"\d{1,2}:\d{2}|\d\s*-\s*\d|بعد\s*قليل|لم\s*تبدأ|\bvs\b|ضد|×", raw_txt, re.I):
                score += 7
            if FINISHED_RE.search(raw_txt):
                score -= 25
            if MAJOR_RE.search(raw_txt + " " + clean_href):
                score += 4
            if score < 7:
                continue

            seen.add(clean_href)
            scored.append({"url": clean_href, "title": ttl, "score": score})

        scored.sort(key=lambda x: x["score"], reverse=True)
        return scored[:limit]

    # ------------------------------------------------------------------
    # Stream Extraction + Health Check
    # ------------------------------------------------------------------
    def _extract_streams_from_html(self, raw: str, base_url: str) -> dict:
        m3u8 = set()
        iframes = set()
        txt = str(raw or "")
        if not txt:
            return {"m3u8": [], "iframes": [], "title": ""}

        title_m = re.search(r"<title[^>]*>([\s\S]*?)</title>", txt, re.I)
        doc_title = clean_title(title_m.group(1)) if title_m else ""

        for h in M3U8_RE.findall(txt):
            cu = clean_url(h, base_url)
            if cu and not re.search(r"\.(ts|m4s)(\?|$)", cu, re.I):
                m3u8.add(cu)

        for im in re.finditer(r"<iframe[^>]+?(?:src|data-src|data-lazy-src)\s*=\s*[\"']([^\"']+)[\"']", txt, re.I):
            cu = clean_url(im.group(1), base_url)
            if cu and is_real_player_iframe(cu, base_url):
                iframes.add(cu)

        for am in re.finditer(r"(?:data-url|data-embed|data-iframe|data-link|data-server|data-src)\s*=\s*[\"']([^\"']+)[\"']", txt, re.I):
            cu = clean_url(am.group(1), base_url)
            if not cu:
                continue
            if re.search(r"\.(m3u8|mpd)(\?|$)", cu, re.I):
                m3u8.add(cu)
            elif is_real_player_iframe(cu, base_url):
                iframes.add(cu)

        for oc in re.finditer(r"onclick\s*=\s*[\"']([^\"']+)[\"']", txt, re.I):
            for u in re.findall(r"https?://[^\s\"'<>\\)]+", oc.group(1)):
                cu = clean_url(u, base_url)
                if not cu:
                    continue
                if re.search(r"\.(m3u8|mpd)(\?|$)", cu, re.I):
                    m3u8.add(cu)
                elif is_real_player_iframe(cu, base_url):
                    iframes.add(cu)

        for b64 in re.findall(r"aHR0c[A-Za-z0-9+/=]{16,320}", txt)[:20]:
            try:
                pad = b64 + ("=" * (-len(b64) % 4))
                dec = base64.b64decode(pad).decode("utf-8", errors="ignore")
                if re.match(r"^https?://", dec, re.I):
                    cu = clean_url(dec, base_url)
                    if cu:
                        if re.search(r"\.(m3u8|mpd)(\?|$)", cu, re.I):
                            m3u8.add(cu)
                        elif is_real_player_iframe(cu, base_url):
                            iframes.add(cu)
            except Exception:
                pass

        return {"m3u8": list(m3u8), "iframes": list(iframes), "title": doc_title}

    def _verify_stream(self, url: str, stype: str, referer: str = "") -> tuple:
        """Verify stream is REAL (never a regular webpage!). Returns (is_valid, promoted_m3u8_list)."""
        r = http_fetch(url, timeout=6.0, referer=referer)
        status = r["status"]
        if status in (404, 410) or status >= 500:
            return False, []
        if stype == "m3u8":
            if status in (401, 403):
                return bool(re.search(r"[?&](token|sig|exp|hdnea|auth|key|hash)=", url, re.I)), []
            if not r["ok"]:
                return False, []
            chunk = r["text"][:2000]
            ct = r["content_type"]
            ok = ("#EXTM3U" in chunk) or ("<MPD" in chunk) or ("mpegurl" in ct) or ("dash+xml" in ct)
            return ok, []

        # Strict Player Iframe Verification (rejects regular articles/homepages/404/Cloudflare!)
        if status == 0 or status >= 400:
            return False, []
        body = r["text"] or ""
        if is_blocked_html(body):
            return False, []
        if re.search(r"<title[^>]*>[^<]*(404|not found|page not found|جدول المباريات|أخبار)", body[:2500], re.I):
            return False, []
        # Extract any hidden M3U8/MPD directly from the verified player iframe!
        sub = self._extract_streams_from_html(body, r["final_url"] or url)
        if sub["m3u8"]:
            return True, sub["m3u8"]
        # Otherwise, the iframe HTML MUST contain a genuine video player / stream signature
        if PLAYER_BODY_SIG_RE.search(body):
            return True, []
        return False, []

    # ------------------------------------------------------------------
    # Firebase Sync (Daily Auto-Purge + Merge -> __live_match_embeds__)
    # ------------------------------------------------------------------
    def purge_previous_days_firebase(self) -> tuple:
        today = today_key()
        now_ms = int(time.time() * 1000)
        existing = fb_get(EMBEDS_URL) or {}
        if not isinstance(existing, dict):
            return 0, 0
        kept = {}
        removed = 0
        for k, v in existing.items():
            if not isinstance(v, dict) or not is_valid_title(v.get("matchTitle", "")):
                removed += 1
                continue
            item_day = v.get("crawlDate") or date_key_from_ts(v.get("addedAt"))
            if item_day and item_day != today:
                removed += 1
                continue
            exp = v.get("expiresAt")
            if exp and float(exp) <= now_ms:
                removed += 1
                continue
            valid_srcs = [
                s for s in (v.get("sources") or [])
                if isinstance(s, dict) and s.get("url") and (
                    s.get("type") == "m3u8" or is_real_player_iframe(s.get("url", ""), v.get("site", ""))
                )
            ]
            if not valid_srcs:
                removed += 1
                continue
            v["sources"] = valid_srcs
            v["url"] = valid_srcs[0]["url"]
            v["type"] = valid_srcs[0]["type"]
            kept[k] = v
        if removed > 0:
            try:
                fb_put(EMBEDS_URL, kept)
            except Exception:
                pass
        return removed, len(kept)

    def _merge_and_push_firebase(self, extracted_list: list, replace_all: bool = False) -> tuple:
        now_ms = int(time.time() * 1000)
        today = today_key()
        merged = {}

        if not replace_all:
            existing = fb_get(EMBEDS_URL) or {}
            if isinstance(existing, dict):
                for k, v in existing.items():
                    if not isinstance(v, dict) or not is_valid_title(v.get("matchTitle", "")):
                        continue
                    item_day = v.get("crawlDate") or date_key_from_ts(v.get("addedAt"))
                    if item_day and item_day != today:
                        continue
                    exp = v.get("expiresAt")
                    if exp and float(exp) <= now_ms:
                        continue
                    merged[k] = v

        touched = []
        total_srvs = 0
        total_m3u8 = 0

        for item in extracted_list:
            title = clean_title(item["title"])
            if not is_valid_title(title):
                continue
            mid = fnv1a_key(title, item["site"])
            prev = merged.get(mid)
            all_srcs = []
            seen_u = set()

            def push_src(u: str, stype: str):
                if not u or u in seen_u or len(all_srcs) >= 8:
                    return
                seen_u.add(u)
                prefix = "صافي " if stype == "m3u8" else "سيرفر "
                all_srcs.append({"url": u, "type": stype, "serverName": f"{prefix}{len(all_srcs) + 1}"})

            for u in item.get("m3u8", []):
                push_src(u, "m3u8")
            if prev and isinstance(prev.get("sources"), list):
                for s in prev["sources"]:
                    if isinstance(s, dict) and s.get("type") == "m3u8":
                        push_src(s.get("url", ""), "m3u8")

            for u in item.get("iframes", []):
                push_src(u, "iframe")
            if prev and isinstance(prev.get("sources"), list):
                for s in prev["sources"]:
                    if isinstance(s, dict) and s.get("type") != "m3u8":
                        push_src(s.get("url", ""), "iframe")

            if not all_srcs:
                continue

            total_srvs += len(all_srcs)
            total_m3u8 += sum(1 for s in all_srcs if s["type"] == "m3u8")
            rec = {
                "id": mid,
                "matchTitle": title,
                "site": item["site"],
                "crawlDate": today,
                "sources": all_srcs,
                "url": all_srcs[0]["url"],
                "type": all_srcs[0]["type"],
                "serverName": all_srcs[0]["serverName"],
                "addedAt": now_ms,
                "expiresAt": now_ms + (3 * 60 * 60 * 1000),
            }
            merged[mid] = rec
            touched.append(rec)

        if touched or replace_all:
            fb_put(EMBEDS_URL, merged)
        return touched, total_srvs, total_m3u8

    # ------------------------------------------------------------------
    # Unified Crawl Runner (modes: "sources" | "search" | "comprehensive")
    # ------------------------------------------------------------------
    def run_crawl(
        self,
        mode: str = "comprehensive",
        sites: list = None,
        search_query: str = None,
        search_max_sites: int = None,
        max_per_site: int = 8,
        today_only: bool = None,
        verify_streams: bool = None,
        use_chrome: bool = None,
        fresh_reset: bool = False,
        to_stdout: bool = False,
    ) -> dict:
        with self.lock:
            if self.state["running"]:
                return {"ok": False, "error": "الزاحف يعمل حالياً بالفعل."}
            self.state["running"] = True
            self.abort_event.clear()
            if today_only is None:
                today_only = self.state["todayOnly"]
            if verify_streams is None:
                verify_streams = self.state["verifyStreams"]
            if use_chrome is None:
                use_chrome = self.state["useChromeFallback"]
            if search_query is None:
                search_query = self.state["searchQuery"]
            else:
                self.state["searchQuery"] = str(search_query).strip() or "بث مباشر مباريات اليوم"
            if search_max_sites is None:
                search_max_sites = self.state["searchMaxSites"]
            else:
                self.state["searchMaxSites"] = max(2, min(20, int(search_max_sites or 10)))

            today = today_key()
            day_changed = self.state["lastCrawlDate"] != today
            self.state["lastCrawlDate"] = today
            self.state["logs"] = []
            if fresh_reset or day_changed:
                self.state["results"] = []
            self.state["progressCurrent"] = 0
            self.state["progressTotal"] = 0
            self.state["currentLabel"] = "جارٍ تجهيز المصادر والبحث..."
            saved_sites = sites if sites else self.state["customSites"][:]

        try:
            if fresh_reset or day_changed:
                self._log(f"🔄 تصفير مباريات الأمس ({today}) في Firebase...", "#fbbf24", to_stdout)
                if fresh_reset:
                    fb_delete(EMBEDS_URL)
                else:
                    self.purge_previous_days_firebase()

            target_sites = []
            if mode in ("sources", "comprehensive"):
                target_sites.extend(saved_sites)

            if mode in ("search", "comprehensive") and not self.abort_event.is_set():
                with self.lock:
                    self.state["currentLabel"] = f"🔍 بحث عام في الإنترنت عن: {search_query}"
                self._log(f"🔍 جاري البحث العام عبر 4 محركات عن: «{search_query}»...", "#38bdf8", to_stdout)
                found_sites = self.search_web_sites(search_query, search_max_sites, to_stdout)
                if found_sites:
                    self._log(f"✅ عثر البحث العام على {len(found_sites)} موقع بث مباشر!", "#4ade80", to_stdout)
                    target_sites.extend(found_sites)
                else:
                    self._log("⚠️ لم تُعد محركات البحث نتائج جديدة حالياً — سيتم المتابعة بالمصادر المحفوظة إن وُجدت.", "#fbbf24", to_stdout)

            clean_sites = [clean_url(u) for u in target_sites]
            clean_sites = [u for u in dict.fromkeys(clean_sites) if u][:18]
            if not clean_sites:
                self._log("⚠️ لا توجد روابط مواقع صالحة للفحص.", "#fbbf24", to_stdout)
                return {"ok": False, "count": 0}

            mode_lbl = {"sources": "مصادري فقط", "search": "بحث عام فقط", "comprehensive": "بحث شامل (مصادري + الإنترنت)"}.get(mode, mode)
            self._log(
                f"⚡ بدء الزحف الثلاثي [{mode_lbl}] على {len(clean_sites)} موقع ليوم {today}"
                f"{' (مع كروم الصامت)' if (use_chrome and self.chrome_bin) else ''}...",
                "#38bdf8",
                to_stdout,
            )

            match_targets = []
            seen_urls = set()
            direct_matches = []

            for site_url in clean_sites:
                if self.abort_event.is_set():
                    break
                host = norm_host(site_url)
                with self.lock:
                    self.state["currentLabel"] = f"فحص جدول اليوم: {host}"

                links = []
                # Layer 1: Sitemap / WP-JSON Today-Only
                sm_links = self._discover_sitemap_today(site_url, max_per_site)
                if sm_links:
                    self._log(f"🗺️ {host} (Sitemap اليوم) ← رُصدت {len(sm_links)} مباراة", "#38bdf8", to_stdout)
                    links.extend(sm_links)

                # Layer 2: Direct HTTP Schedule HTML
                if len(links) < max_per_site and not self.abort_event.is_set():
                    res = http_fetch(site_url, timeout=9.0)
                    if res["ok"] and res["final_url"] != site_url:
                        self._track_redirect(site_url, res["final_url"], to_stdout)
                    html_body = res["text"] if res["ok"] else ""
                    blocked = is_blocked_html(html_body)

                    # Layer 3: Zero-pip Chrome Headless Fallback
                    if (not res["ok"] or blocked) and use_chrome and self.chrome_bin:
                        self._log(f"🕵️ {host} محمي/JS ({blocked or res.get('error', '')}) — استدعاء كروم الصامت...", "#93c5fd", to_stdout)
                        dumped = chrome_dump_dom(res["final_url"] or site_url, self.chrome_bin, timeout=18)
                        if dumped and not is_blocked_html(dumped):
                            html_body = dumped
                            blocked = ""

                    if html_body and not blocked:
                        dom_links = self._extract_links_from_html(html_body, res["final_url"] or site_url, max_per_site, today_only)
                        for dl in dom_links:
                            if not any(x["url"] == dl["url"] for x in links):
                                links.append(dl)
                        if not links:
                            final_u = res["final_url"] or site_url
                            p_final = urllib.parse.urlparse(final_u)
                            # ONLY allow direct stream extraction if URL is a real match sub-page (NOT a root homepage)
                            is_subpage = (len(p_final.path.strip("/")) >= 6 or len(p_final.query) >= 4) and MATCH_URL_RE.search(final_u)
                            if is_subpage:
                                direct = self._extract_streams_from_html(html_body, final_u)
                                if (direct["m3u8"] or direct["iframes"]) and is_valid_title(direct["title"]):
                                    dm_m3u8, dm_ifr = list(direct["m3u8"]), list(direct["iframes"])
                                    if verify_streams:
                                        ok_m, ok_i = [], []
                                        for u in dm_m3u8[:6]:
                                            ok, _ = self._verify_stream(u, "m3u8", referer=final_u)
                                            if ok:
                                                ok_m.append(u)
                                        for u in dm_ifr[:5]:
                                            ok, prom = self._verify_stream(u, "iframe", referer=final_u)
                                            for pu in prom:
                                                if pu not in ok_m:
                                                    ok_m.append(pu)
                                            if ok:
                                                ok_i.append(u)
                                        dm_m3u8, dm_ifr = ok_m, ok_i
                                    if dm_m3u8 or dm_ifr:
                                        direct_matches.append({
                                            "title": direct["title"],
                                            "site": final_u,
                                            "m3u8": dm_m3u8,
                                            "iframes": dm_ifr,
                                        })

                if links:
                    self._log(f"📋 {host} ← رُصدت {len(links[:max_per_site])} مباراة لليوم", "#4ade80", to_stdout)
                    for lk in links[:max_per_site]:
                        if lk["url"] not in seen_urls:
                            seen_urls.add(lk["url"])
                            match_targets.append(lk)
                elif not any(norm_host(d["site"]) == host for d in direct_matches):
                    self._log(f"ℹ️ {host} ← لا توجد مباريات جارية/قادمة حالياً", "#94a3b8", to_stdout)

            # Phase 2: Crawl each discovered match sub-page concurrently
            capped = match_targets[:32]
            with self.lock:
                self.state["progressTotal"] = len(capped)
                self.state["progressCurrent"] = 0

            extracted_all = list(direct_matches)
            if capped and not self.abort_event.is_set():
                self._log(f"🕷️ بدء الدخول إلى {len(capped)} صفحة مباراة فرعية لاستخراج وفحص السيرفرات...", "#38bdf8", to_stdout)

                def process_match(mt: dict):
                    if self.abort_event.is_set():
                        return None
                    m_url = mt["url"]
                    m_title = mt["title"]
                    res = http_fetch(m_url, timeout=9.0)
                    body = res["text"] if res["ok"] else ""
                    blocked = is_blocked_html(body)

                    if (not res["ok"] or blocked) and use_chrome and self.chrome_bin:
                        dumped = chrome_dump_dom(m_url, self.chrome_bin, timeout=18)
                        if dumped and not is_blocked_html(dumped):
                            body = dumped
                            blocked = ""

                    if not body or blocked:
                        return None

                    parsed = self._extract_streams_from_html(body, res["final_url"] or m_url)
                    m3u8_all = list(parsed["m3u8"])
                    iframes_all = list(parsed["iframes"])

                    if not m3u8_all and iframes_all:
                        for f_url in iframes_all[:3]:
                            if self.abort_event.is_set():
                                break
                            fr = http_fetch(f_url, timeout=6.0, referer=m_url)
                            if fr["ok"] and fr["text"]:
                                sub = self._extract_streams_from_html(fr["text"], f_url)
                                for u in sub["m3u8"]:
                                    if u not in m3u8_all:
                                        m3u8_all.append(u)

                    dropped = 0
                    if verify_streams:
                        ok_m = []
                        for u in m3u8_all[:6]:
                            ok, _ = self._verify_stream(u, "m3u8", referer=m_url)
                            if ok:
                                ok_m.append(u)
                            else:
                                dropped += 1
                        ok_i = []
                        for u in iframes_all[:5]:
                            ok, promoted = self._verify_stream(u, "iframe", referer=m_url)
                            for pu in promoted:
                                if pu not in ok_m:
                                    ok_m.append(pu)
                            if ok:
                                ok_i.append(u)
                            else:
                                dropped += 1
                        m3u8_all, iframes_all = ok_m, ok_i

                    if not m3u8_all and not iframes_all:
                        return None

                    best_title = m_title if is_valid_title(m_title) else parsed["title"]
                    if not is_valid_title(best_title):
                        return None
                    return {
                        "title": best_title,
                        "site": m_url,
                        "m3u8": m3u8_all,
                        "iframes": iframes_all,
                        "dropped": dropped,
                    }

                with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
                    fut_map = {pool.submit(process_match, mt): mt for mt in capped}
                    for fut in concurrent.futures.as_completed(fut_map):
                        mt = fut_map[fut]
                        with self.lock:
                            self.state["progressCurrent"] += 1
                            self.state["currentLabel"] = f"({self.state['progressCurrent']}/{len(capped)}) {mt['title']}"
                        try:
                            found = fut.result()
                        except Exception:
                            found = None
                        if found:
                            extracted_all.append(found)
                            m_cnt = len(found["m3u8"])
                            i_cnt = len(found["iframes"])
                            d_note = f" • استُبعد {found['dropped']} تالف" if found.get("dropped") else ""
                            self._log(
                                f"🟢 {found['title']} — ({m_cnt + i_cnt} سيرفر شغال{f'، منها {m_cnt} صافي M3U8' if m_cnt else ''}{d_note})",
                                "#4ade80",
                                to_stdout,
                            )
                        elif not self.abort_event.is_set():
                            self._log(f"⚪ {mt['title']} — لا يوجد بث شغال حالياً", "#94a3b8", to_stdout)

            if self.abort_event.is_set():
                self._log("⛔ تم إيقاف الزحف.", "#f87171", to_stdout)
                return {"ok": False, "count": 0}

            if extracted_all:
                touched, total_srvs, total_m3u8 = self._merge_and_push_firebase(extracted_all, replace_all=fresh_reset)
                with self.lock:
                    self.state["results"] = touched[:60]
                    self.state["lastRunAt"] = datetime.datetime.now().strftime("%H:%M:%S")
                self._log(
                    f"✅ اكتملت جولة {today}! رُفعت {len(touched)} مباراة ({total_srvs} سيرفر شغال، منها {total_m3u8} صافي M3U8) إلى Firebase (A2G TV).",
                    "#4ade80",
                    to_stdout,
                )
                return {"ok": True, "count": len(touched), "servers": total_srvs, "m3u8": total_m3u8}
            else:
                self.purge_previous_days_firebase()
                with self.lock:
                    self.state["lastRunAt"] = datetime.datetime.now().strftime("%H:%M:%S")
                self._log(f"ℹ️ انتهت جولة {today}: لم تُرصد مباريات شغالة حالياً (تم تنظيف مباريات الأمس).", "#fbbf24", to_stdout)
                return {"ok": True, "count": 0}
        except Exception as e:
            self._log(f"❌ خطأ أثناء الزحف: {e}", "#f87171", to_stdout)
            return {"ok": False, "error": str(e)}
        finally:
            with self.lock:
                self.state["running"] = False
                self.state["currentLabel"] = ""

    def start_crawl_async(self, **kwargs) -> dict:
        with self.lock:
            if self.state["running"]:
                return {"ok": False, "error": "الزاحف يعمل حالياً بالفعل."}
        t = threading.Thread(target=self.run_crawl, kwargs=kwargs, daemon=True)
        self.worker_thread = t
        t.start()
        return {"ok": True, "started": True}

    def _start_scheduler_loop(self):
        def loop():
            last_tick = 0.0
            while True:
                time.sleep(15)
                self._enforce_daily_freshness()
                with self.lock:
                    enabled = self.state["autoEnabled"]
                    interval_sec = max(5, int(self.state["autoIntervalMin"] or 20)) * 60
                    running = self.state["running"]
                    inc_search = self.state["includeSearch"]
                if enabled and not running and (time.time() - last_tick >= interval_sec):
                    last_tick = time.time()
                    self.start_crawl_async(mode="comprehensive" if inc_search else "sources", fresh_reset=False)

        self.scheduler_thread = threading.Thread(target=loop, daemon=True)
        self.scheduler_thread.start()


# ==============================================================================
# A2G CONTROL CENTER v4.1.0 PLUGIN JS (Raw String + Base64 Self-Bootstrap)
# ==============================================================================
PLUGIN_JS = r"""
(() => {
  if (window.__A2G_MC_V131_LOADED__) {
    if (window.__A2G_MC_V131_BOOT__) window.__A2G_MC_V131_BOOT__();
    return;
  }
  window.__A2G_MC_V131_LOADED__ = true;

  const CANDIDATE_BASES = [
    "/api/plugin/matchcrawler",
    "/api/plugins/matchcrawler",
    "/plugin/matchcrawler",
    "/plugins/matchcrawler"
  ];
  let ACTIVE_BASE = "";
  let pollTimer = null;
  let lastRenderedSitesSig = "";
  let lastState = null;

  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");

  function normHostJs(u) {
    try { return new URL(u).hostname.replace(/^www\./, ""); } catch { return u; }
  }

  function setConnBadge(text, ok) {
    const el = $("mcPlgConn");
    if (!el) return;
    el.textContent = text;
    el.style.background = ok ? "rgba(34,197,94,0.18)" : "rgba(239,68,68,0.22)";
    el.style.color = ok ? "#4ade80" : "#fca5a5";
    el.style.borderColor = ok ? "rgba(34,197,94,0.45)" : "rgba(239,68,68,0.45)";
  }

  function showInlineNotice(msg, color = "#38bdf8") {
    const box = $("mcLogBox");
    if (!box) return;
    const d = document.createElement("div");
    d.style.color = color;
    d.textContent = msg;
    box.appendChild(d);
    box.scrollTop = box.scrollHeight;
  }

  async function resolveBase() {
    if (ACTIVE_BASE) return ACTIVE_BASE;
    const tried = [];
    for (const base of CANDIDATE_BASES) {
      try {
        const r = await fetch(base + "/status?_=" + Date.now(), { cache: "no-store" });
        const ct = (r.headers.get("content-type") || "").toLowerCase();
        if (r.ok && ct.includes("json")) {
          const j = await r.json();
          if (j && j.state) {
            ACTIVE_BASE = base;
            setConnBadge("🟢 متصل بالخادم", true);
            return ACTIVE_BASE;
          }
        }
        tried.push(base + " (" + r.status + ")");
      } catch (e) {
        tried.push(base + " (err)");
      }
    }
    setConnBadge("🔴 خطأ اتصال API", false);
    showInlineNotice("⚠️ تعذّر الوصول لمسار إضافة البايثون. المفحوصة: " + tried.join(" | "), "#f87171");
    return "";
  }

  async function apiGet(path) {
    const base = await resolveBase();
    if (!base) return null;
    const sep = path.includes("?") ? "&" : "?";
    const r = await fetch(base + path + sep + "_=" + Date.now(), { cache: "no-store" });
    if (!r.ok) throw new Error("HTTP " + r.status);
    return await r.json();
  }

  async function apiPost(path, payload) {
    const base = await resolveBase();
    if (!base) return null;
    const r = await fetch(base + path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload || {})
    });
    if (!r.ok) throw new Error("HTTP " + r.status);
    return await r.json();
  }

  function renderState(st) {
    if (!st || !$("a2gMcPluginRoot")) return;
    lastState = st;
    setConnBadge(st.running ? "⚡ يعمل الآن..." : "🟢 متصل بالخادم", true);

    if ($("mcPlgDate")) $("mcPlgDate").textContent = "📅 " + (st.lastCrawlDate || "اليوم");
    if ($("mcPlgChrome")) {
      $("mcPlgChrome").textContent = st.chromeDetected ? "🕵️ كروم الصامت جاهز" : "⚡ وضع بايثون المباشر";
    }
    if ($("mcPlgLastRun")) $("mcPlgLastRun").textContent = "آخر تحديث: " + (st.lastRunAt || "—");

    const sitesEl = $("mcPlgSites");
    if (sitesEl && Array.isArray(st.customSites)) {
      const joined = st.customSites.join("\n");
      if (document.activeElement !== sitesEl && (sitesEl.value.trim() === "" || lastRenderedSitesSig !== joined)) {
        sitesEl.value = joined;
        lastRenderedSitesSig = joined;
      }
    }

    const qEl = $("mcSearchQuery");
    if (qEl && document.activeElement !== qEl && !qEl.value && st.searchQuery) {
      qEl.value = st.searchQuery;
    }
    const maxEl = $("mcSearchMax");
    if (maxEl && document.activeElement !== maxEl && st.searchMaxSites) {
      maxEl.value = st.searchMaxSites;
    }

    if ($("mcOptToday")) $("mcOptToday").checked = st.todayOnly !== false;
    if ($("mcOptVerify")) $("mcOptVerify").checked = st.verifyStreams !== false;
    if ($("mcOptChrome")) $("mcOptChrome").checked = !!st.useChromeFallback;
    if ($("mcOptSearch")) $("mcOptSearch").checked = st.includeSearch !== false;
    if ($("mcOptAuto")) $("mcOptAuto").checked = !!st.autoEnabled;
    if ($("mcOptMin") && document.activeElement !== $("mcOptMin")) {
      $("mcOptMin").value = st.autoIntervalMin || 20;
    }

    const pw = $("mcProgWrap");
    if (pw) {
      if (st.running) {
        pw.style.display = "block";
        const pct = st.progressTotal > 0 ? Math.round((st.progressCurrent / st.progressTotal) * 100) : 18;
        if ($("mcProgBar")) $("mcProgBar").style.width = Math.min(100, Math.max(8, pct)) + "%";
        if ($("mcProgTxt")) $("mcProgTxt").textContent = st.currentLabel || "جارٍ العمل...";
      } else {
        pw.style.display = "none";
      }
    }

    // Discovered sites from General Search
    const discBox = $("mcDiscoveredList");
    if (discBox) {
      const dList = Array.isArray(st.discoveredSites) ? st.discoveredSites : [];
      if ($("mcDiscCount")) $("mcDiscCount").textContent = String(dList.length);
      if (dList.length === 0) {
        discBox.innerHTML = '<div style="color:#64748b;font-size:11px;padding:6px;text-align:center;">اضغط «🔍 بحث عام في الإنترنت» أو «🔥 بحث شامل» لاكتشاف مواقع بث جديدة تلقائياً.</div>';
      } else {
        const saved = Array.isArray(st.customSites) ? st.customSites : [];
        discBox.innerHTML = dList.map(u => {
          const isSaved = saved.includes(u);
          return `
            <div class="mc-disc-row">
              <span style="color:#93c5fd;direction:ltr;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:11px;" title="${esc(u)}">${esc(normHostJs(u))}</span>
              <button type="button" class="mc-btn ${isSaved ? "" : "mc-btn-green"} mc-add-disc-btn" data-url="${esc(u)}" onclick="window.__A2G_MC_EXEC__ && window.__A2G_MC_EXEC__(this)" style="padding:2px 8px;font-size:10.5px;flex-shrink:0;">${isSaved ? "✓ محفوظ" : "+ حفظ كمصدر"}</button>
            </div>
          `;
        }).join("");
      }
    }

    // Logs
    const logBox = $("mcLogBox");
    if (logBox && Array.isArray(st.logs)) {
      if (st.logs.length === 0) {
        logBox.innerHTML = '<div style="color:#94a3b8;">جاهز — يمكنك تشغيل «🔥 بحث شامل (مصادري + الإنترنت)» أو «🔍 بحث عام» أو «🚀 زحف مصادري».</div>';
      } else {
        logBox.innerHTML = st.logs.slice(-60).map(l => `<div style="color:${l.color || "#cbd5e1"};">${esc(l.msg)}</div>`).join("");
        logBox.scrollTop = logBox.scrollHeight;
      }
    }

    // Results
    const list = Array.isArray(st.results) ? st.results : [];
    if ($("mcResCount")) $("mcResCount").textContent = String(list.length);
    const resBox = $("mcResList");
    if (resBox) {
      if (list.length === 0) {
        resBox.innerHTML = '<div style="color:#94a3b8;font-size:12px;padding:12px;text-align:center;">لا توجد مباريات مستخرجة في هذه الجلسة بعد.</div>';
      } else {
        resBox.innerHTML = list.map(m => {
          const srcs = Array.isArray(m.sources) ? m.sources : [];
          const mCnt = srcs.filter(s => s.type === "m3u8").length;
          return `
            <div class="mc-res-item">
              <div style="min-width:0;flex:1;">
                <div style="font-size:12px;font-weight:700;color:#4ade80;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${esc(m.matchTitle)}</div>
                <div style="font-size:10.5px;color:#94a3b8;">${srcs.length} سيرفر ${mCnt ? `• ${mCnt} صافي M3U8` : ""} • ${esc(m.crawlDate || "")}</div>
              </div>
              <button type="button" class="mc-btn mc-btn-blue mc-cp-btn" data-url="${esc(m.url || "")}" onclick="window.__A2G_MC_EXEC__ && window.__A2G_MC_EXEC__(this)" style="padding:4px 8px;font-size:11px;">📋 نسخ</button>
            </div>
          `;
        }).join("");
      }
    }
  }

  async function refreshStatus() {
    if (!$("a2gMcPluginRoot")) return;
    try {
      const res = await apiGet("/status");
      if (res && res.state) renderState(res.state);
    } catch (e) {
      setConnBadge("🔴 انقطاع مؤقت", false);
    }
  }

  async function withBtnFeedback(btn, busyText, fn) {
    const orig = btn ? btn.textContent : "";
    if (btn) { btn.disabled = true; btn.style.opacity = "0.7"; btn.textContent = busyText; }
    try {
      await fn();
    } catch (e) {
      showInlineNotice("❌ خطأ تنفيذ الأمر: " + (e.message || e), "#f87171");
    } finally {
      if (btn) { btn.disabled = false; btn.style.opacity = "1"; btn.textContent = orig; }
    }
  }

  async function pushOptions() {
    try {
      const r = await apiPost("/options", {
        todayOnly: !!$("mcOptToday")?.checked,
        verifyStreams: !!$("mcOptVerify")?.checked,
        useChromeFallback: !!$("mcOptChrome")?.checked,
        includeSearch: !!$("mcOptSearch")?.checked,
        autoEnabled: !!$("mcOptAuto")?.checked,
        autoIntervalMin: Number($("mcOptMin")?.value || 20),
        searchQuery: ($("mcSearchQuery")?.value || "").trim() || "بث مباشر مباريات اليوم",
        searchMaxSites: Number($("mcSearchMax")?.value || 10)
      });
      if (r && r.state) renderState(r.state);
    } catch (e) {
      showInlineNotice("⚠️ فشل حفظ الإعدادات: " + e.message, "#fbbf24");
    }
  }

  function handleAction(btn) {
    if (!btn) return;
    if (btn.classList.contains("mc-cp-btn")) {
      const u = btn.dataset.url;
      if (u && navigator.clipboard) {
        navigator.clipboard.writeText(u).then(() => {
          btn.textContent = "✓ نُسخ";
          setTimeout(() => { btn.textContent = "📋 نسخ"; }, 1200);
        });
      }
      return;
    }

    if (btn.classList.contains("mc-add-disc-btn")) {
      const u = btn.dataset.url;
      if (!u) return;
      withBtnFeedback(btn, "⏳", async () => {
        lastRenderedSitesSig = "";
        const r = await apiPost("/add_source", { url: u });
        if (r && r.state) renderState(r.state);
      });
      return;
    }

    const qVal = ($("mcSearchQuery")?.value || "").trim() || "بث مباشر مباريات اليوم";
    const maxS = Number($("mcSearchMax")?.value || 10);

    if (btn.id === "mcBtnSaveSites") {
      withBtnFeedback(btn, "⏳ جارٍ الحفظ...", async () => {
        const sites = ($("mcPlgSites")?.value || "").split(/\r?\n/).map(s => s.trim()).filter(Boolean);
        lastRenderedSitesSig = "";
        const r = await apiPost("/save_sources", { sites });
        if (r && r.state) renderState(r.state);
      });
    } else if (btn.id === "mcBtnReloadCloud") {
      withBtnFeedback(btn, "⏳ جلب...", async () => {
        lastRenderedSitesSig = "";
        const r = await apiPost("/reload_sources", {});
        if (r && r.state) renderState(r.state);
      });
    } else if (btn.id === "mcBtnSearchOnly") {
      withBtnFeedback(btn, "⏳ بدء البحث...", async () => {
        const r = await apiPost("/run", { mode: "search", searchQuery: qVal, searchMaxSites: maxS, freshReset: false });
        if (r && r.error) showInlineNotice("⚠️ " + r.error, "#fbbf24");
        if (r && r.state) renderState(r.state);
        await refreshStatus();
      });
    } else if (btn.id === "mcBtnComprehensive" || btn.id === "mcBtnResetRun") {
      const freshReset = btn.id === "mcBtnResetRun";
      withBtnFeedback(btn, "⏳ بدء الشامل...", async () => {
        const sites = ($("mcPlgSites")?.value || "").split(/\r?\n/).map(s => s.trim()).filter(Boolean);
        if (sites.length > 0) await apiPost("/save_sources", { sites });
        const r = await apiPost("/run", { mode: "comprehensive", searchQuery: qVal, searchMaxSites: maxS, freshReset });
        if (r && r.error) showInlineNotice("⚠️ " + r.error, "#fbbf24");
        if (r && r.state) renderState(r.state);
        await refreshStatus();
      });
    } else if (btn.id === "mcBtnRun") {
      withBtnFeedback(btn, "⏳ بدء الزحف...", async () => {
        const sites = ($("mcPlgSites")?.value || "").split(/\r?\n/).map(s => s.trim()).filter(Boolean);
        if (sites.length > 0) await apiPost("/save_sources", { sites });
        const r = await apiPost("/run", { mode: "sources", freshReset: false });
        if (r && r.error) showInlineNotice("⚠️ " + r.error, "#fbbf24");
        if (r && r.state) renderState(r.state);
        await refreshStatus();
      });
    } else if (btn.id === "mcBtnStop") {
      withBtnFeedback(btn, "⏳ إيقاف...", async () => {
        const r = await apiPost("/stop", {});
        if (r && r.state) renderState(r.state);
      });
    } else if (btn.id === "mcBtnClean") {
      withBtnFeedback(btn, "⏳ تنظيف...", async () => {
        const r = await apiPost("/clean_junk", {});
        if (r && r.state) renderState(r.state);
      });
    } else if (btn.id === "mcBtnClearCloud") {
      if (!confirm("مسح جميع المباريات من Firebase (A2G TV)؟")) return;
      withBtnFeedback(btn, "⏳ مسح...", async () => {
        const r = await apiPost("/clear_cloud", {});
        if (r && r.state) renderState(r.state);
      });
    }
  }

  window.__A2G_MC_EXEC__ = handleAction;
  window.__A2G_MC_OPT_CHANGE__ = pushOptions;

  window.__A2G_MC_V131_BOOT__ = () => {
    lastRenderedSitesSig = "";
    refreshStatus();
    if (!pollTimer) {
      pollTimer = setInterval(refreshStatus, 2200);
    }
  };

  window.__A2G_MC_V131_BOOT__();
})();
""".strip()

# Encode PLUGIN_JS in pure ASCII Base64 so ZERO escaping / newline / regex bugs can EVER happen!
_PLUGIN_JS_B64 = base64.b64encode(PLUGIN_JS.encode("utf-8")).decode("ascii")

# Inline 1-line safe bootstrapper (runs via onload AND on any button click if needed!)
_INLINE_BOOT = (
    "if(!window.__A2G_MC_V131_LOADED__){"
    "var b=document.getElementById('a2gMcJsB64');"
    "if(b){"
    "var bin=atob(b.value.trim());"
    "var u8=new Uint8Array(bin.length);"
    "for(var i=0;i<bin.length;i++)u8[i]=bin.charCodeAt(i);"
    "var code=new TextDecoder('utf-8').decode(u8);"
    "(new Function(code))();"
    "}"
    "}"
)
_ONCLICK_BOOT = _INLINE_BOOT + "if(window.__A2G_MC_EXEC__)window.__A2G_MC_EXEC__(this);"
_ONCHANGE_BOOT = _INLINE_BOOT + "if(window.__A2G_MC_OPT_CHANGE__)window.__A2G_MC_OPT_CHANGE__();"
_ONLOAD_BOOT = "try{" + _INLINE_BOOT + "if(window.__A2G_MC_V131_BOOT__)window.__A2G_MC_V131_BOOT__();}catch(e){var l=document.getElementById('mcLogBox');if(l)l.textContent='خطأ تشغيل الواجهة: '+e.message;}"

PLUGIN_HTML = (
    r"""
<style>
  #a2gMcPluginRoot, #a2gMcPluginRoot * {
    box-sizing: border-box;
    letter-spacing: 0 !important;
    text-transform: none !important;
  }
  #a2gMcPluginRoot {
    position: relative;
    direction: rtl;
    font-family: system-ui, -apple-system, Segoe UI, sans-serif;
    background: #0b1220;
    color: #f8fafc;
    border: 1px solid rgba(34, 197, 94, 0.38);
    border-radius: 14px;
    padding: 16px;
    max-width: 100%;
    overflow: hidden;
  }
  .mc-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    flex-wrap: wrap;
    padding-bottom: 12px;
    border-bottom: 1px solid rgba(255, 255, 255, 0.08);
    margin-bottom: 12px;
  }
  .mc-badge {
    background: rgba(56, 189, 248, 0.16);
    color: #38bdf8;
    border: 1px solid rgba(56, 189, 248, 0.35);
    border-radius: 99px;
    padding: 3px 10px;
    font-size: 11px;
    font-weight: 800;
  }
  .mc-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
    gap: 12px;
    margin-bottom: 12px;
  }
  .mc-card {
    background: #0f172a;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 11px;
    padding: 12px;
    min-width: 0;
  }
  .mc-input {
    width: 100%;
    background: #020617;
    color: #f8fafc;
    border: 1px solid #334155;
    border-radius: 8px;
    padding: 8px 10px;
    font-size: 12.5px;
    outline: none;
  }
  .mc-textarea {
    width: 100%;
    height: 112px;
    background: #020617;
    color: #e2e8f0;
    border: 1px solid #334155;
    border-radius: 8px;
    padding: 8px;
    font-size: 12px;
    font-family: monospace;
    direction: ltr;
    text-align: left;
    resize: vertical;
  }
  .mc-btn-row {
    display: flex;
    gap: 7px;
    flex-wrap: wrap;
    margin-top: 8px;
  }
  .mc-btn {
    border: none;
    border-radius: 8px;
    padding: 8px 12px;
    font-size: 12px;
    font-weight: 800;
    cursor: pointer;
    color: #fff;
    background: #1e293b;
  }
  .mc-btn:hover { filter: brightness(1.12); }
  .mc-btn-green { background: linear-gradient(135deg, #22c55e, #16a34a); color: #052e16; }
  .mc-btn-combo { background: linear-gradient(135deg, #16a34a, #0284c7); color: #ffffff; }
  .mc-btn-amber { background: rgba(245, 158, 11, 0.22); color: #fcd34d; border: 1px solid rgba(245, 158, 11, 0.45); }
  .mc-btn-blue { background: rgba(56, 189, 248, 0.2); color: #38bdf8; border: 1px solid rgba(56, 189, 248, 0.4); }
  .mc-btn-red { background: rgba(239, 68, 68, 0.22); color: #fca5a5; border: 1px solid rgba(239, 68, 68, 0.45); }
  .mc-log {
    background: #020617;
    border: 1px solid #1e293b;
    border-radius: 9px;
    padding: 10px;
    font-size: 12px;
    line-height: 1.65;
    max-height: 215px;
    overflow-y: auto;
    word-break: normal;
    overflow-wrap: break-word;
  }
  .mc-res-list, .mc-disc-list {
    display: flex;
    flex-direction: column;
    gap: 6px;
    max-height: 165px;
    overflow-y: auto;
  }
  .mc-res-item, .mc-disc-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    background: rgba(255, 255, 255, 0.035);
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 8px;
    padding: 6px 9px;
  }
</style>

<div id="a2gMcPluginRoot">
  <div class="mc-head">
    <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
      <strong style="font-size:15px;color:#4ade80;">⚡ صائد المباريات الشامل (Match Crawler)</strong>
      <span id="mcPlgVer" class="mc-badge">v1.3.1</span>
      <span id="mcPlgConn" class="mc-badge">⏳ جارٍ الربط...</span>
      <span id="mcPlgDate" class="mc-badge">📅 اليوم</span>
      <span id="mcPlgChrome" class="mc-badge">🌐 فحص كروم...</span>
    </div>
    <span id="mcPlgLastRun" style="font-size:11px;color:#94a3b8;">آخر تحديث: —</span>
  </div>

  <!-- General & Comprehensive Web Search Section -->
  <div class="mc-card" style="margin-bottom:12px;border-color:rgba(56,189,248,0.32);">
    <div style="font-size:13px;font-weight:800;color:#38bdf8;margin-bottom:8px;">🌍 البحث العام والشامل في مواقع البث على الإنترنت (4 محركات بحث)</div>
    <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;">
      <input id="mcSearchQuery" class="mc-input" type="text" value="بث مباشر مباريات اليوم" placeholder="اكتب: بث مباشر مباريات اليوم أو اسم فريق/مباراة محددة..." style="flex:1;min-width:210px;" onchange="__ONCHANGE__" />
      <label style="display:flex;align-items:center;gap:5px;font-size:12px;color:#cbd5e1;white-space:nowrap;">
        <span>عدد المواقع:</span>
        <input id="mcSearchMax" type="number" min="2" max="20" value="10" onchange="__ONCHANGE__" style="width:54px;background:#020617;color:#38bdf8;border:1px solid #334155;border-radius:7px;padding:6px;text-align:center;font-weight:800;" />
      </label>
    </div>
    <div class="mc-btn-row">
      <button id="mcBtnComprehensive" type="button" class="mc-btn mc-btn-combo" style="flex:1;" onclick="__ONCLICK__">🔥 بحث شامل الآن (مصادري + الإنترنت معاً)</button>
      <button id="mcBtnSearchOnly" type="button" class="mc-btn mc-btn-blue" onclick="__ONCLICK__">🔍 بحث عام في الإنترنت فقط</button>
      <button id="mcBtnResetRun" type="button" class="mc-btn mc-btn-amber" onclick="__ONCLICK__">🔄 تصفير اليوم + بحث شامل</button>
    </div>
    <div style="margin-top:9px;">
      <div style="font-size:11px;color:#94a3b8;margin-bottom:4px;">🌐 المواقع المكتشفة من البحث العام (<span id="mcDiscCount">0</span>):</div>
      <div id="mcDiscoveredList" class="mc-disc-list"></div>
    </div>
  </div>

  <div class="mc-grid">
    <div class="mc-card">
      <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:6px;">
        <span style="font-size:12px;font-weight:800;color:#38bdf8;">📌 مصادري المخصصة (مزامنة Firebase)</span>
        <button id="mcBtnReloadCloud" type="button" class="mc-btn mc-btn-blue" style="padding:3px 8px;font-size:10.5px;" onclick="__ONCLICK__">☁️ جلب من السحابة</button>
      </div>
      <textarea id="mcPlgSites" class="mc-textarea" placeholder="https://fabor-tv.to/fabor5/"></textarea>
      <div class="mc-btn-row">
        <button id="mcBtnSaveSites" type="button" class="mc-btn mc-btn-amber" onclick="__ONCLICK__">💾 حفظ المصادر</button>
        <button id="mcBtnRun" type="button" class="mc-btn mc-btn-green" style="flex:1;" onclick="__ONCLICK__">🚀 زحف مصادري فقط الآن</button>
      </div>
    </div>

    <div class="mc-card" style="display:flex;flex-direction:column;justify-content:space-between;gap:8px;">
      <div style="font-size:12px;font-weight:800;color:#38bdf8;">⚙️ إعدادات الزحف الذكي والتشغيل التلقائي</div>
      <div style="display:flex;flex-direction:column;gap:7px;font-size:12px;color:#cbd5e1;">
        <label style="display:flex;align-items:center;gap:6px;cursor:pointer;">
          <input id="mcOptToday" type="checkbox" checked onchange="__ONCHANGE__" />
          <span>✅ مباريات اليوم فقط (Sitemap + تجاهل الأمس والمنتهية)</span>
        </label>
        <label style="display:flex;align-items:center;gap:6px;cursor:pointer;">
          <input id="mcOptVerify" type="checkbox" checked onchange="__ONCHANGE__" />
          <span>🩺 فحص السيرفر الشغال قبل الرفع لـ Firebase</span>
        </label>
        <label style="display:flex;align-items:center;gap:6px;cursor:pointer;">
          <input id="mcOptChrome" type="checkbox" checked onchange="__ONCHANGE__" />
          <span>🕵️ استدعاء كروم الجهاز الصامت للمواقع المحمية (بدون pip)</span>
        </label>
        <label style="display:flex;align-items:center;gap:6px;cursor:pointer;">
          <input id="mcOptSearch" type="checkbox" checked onchange="__ONCHANGE__" />
          <span>🌍 شمول البحث العام أثناء التشغيل التلقائي</span>
        </label>
        <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;padding-top:4px;border-top:1px solid rgba(255,255,255,0.07);">
          <label style="display:flex;align-items:center;gap:5px;cursor:pointer;">
            <input id="mcOptAuto" type="checkbox" onchange="__ONCHANGE__" />
            <span>🔄 تشغيل تلقائي بالخلفية كل</span>
          </label>
          <input id="mcOptMin" type="number" min="5" max="180" value="20" onchange="__ONCHANGE__" style="width:54px;background:#020617;color:#4ade80;border:1px solid #334155;border-radius:6px;padding:3px 6px;text-align:center;font-weight:800;" />
          <span>دقيقة</span>
        </div>
      </div>
      <div class="mc-btn-row">
        <button id="mcBtnClean" type="button" class="mc-btn mc-btn-amber" onclick="__ONCLICK__">🧹 تنظيف الأمس و404</button>
        <button id="mcBtnStop" type="button" class="mc-btn mc-btn-red" onclick="__ONCLICK__">⛔ إيقاف</button>
        <button id="mcBtnClearCloud" type="button" class="mc-btn mc-btn-red" onclick="__ONCLICK__">🗑️ مسح السحابة</button>
      </div>
    </div>
  </div>

  <div id="mcProgWrap" style="display:none;background:#0f172a;border:1px solid rgba(56,189,248,0.35);border-radius:9px;padding:8px 10px;margin-bottom:10px;">
    <div id="mcProgTxt" style="font-size:12px;color:#38bdf8;font-weight:700;margin-bottom:5px;">جارٍ العمل...</div>
    <div style="height:6px;background:rgba(255,255,255,0.1);border-radius:99px;overflow:hidden;">
      <div id="mcProgBar" style="height:100%;width:12%;background:#22c55e;transition:width 0.35s;"></div>
    </div>
  </div>

  <div class="mc-grid" style="margin-bottom:8px;">
    <div class="mc-card">
      <div style="font-size:12px;font-weight:800;color:#4ade80;margin-bottom:6px;">📺 مباريات اليوم المرفوعة إلى A2G TV (<span id="mcResCount">0</span>)</div>
      <div id="mcResList" class="mc-res-list"></div>
    </div>
    <div class="mc-card">
      <div style="font-size:12px;font-weight:800;color:#93c5fd;margin-bottom:6px;">📜 السجل الحي للزحف والبحث العام</div>
      <div id="mcLogBox" class="mc-log">جاهز — كل التحديثات تُرفع تلقائياً إلى Firebase موقع A2G TV.</div>
    </div>
  </div>

  <div style="font-size:11px;color:#64748b;text-align:center;padding-top:6px;">
    👑 © Ahmed Salah Mezaal | A2G Store — Zero-pip Standard Library Plugin
  </div>

  <textarea id="a2gMcJsB64" style="display:none !important;">__JS_B64__</textarea>
  <img src="data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7" alt="" width="1" height="1" style="position:absolute;opacity:0;pointer-events:none;width:1px;height:1px;" onload="__ONLOAD__" />
</div>
""".replace("__JS_B64__", _PLUGIN_JS_B64)
    .replace("__ONCLICK__", html_lib.escape(_ONCLICK_BOOT, quote=True))
    .replace("__ONCHANGE__", html_lib.escape(_ONCHANGE_BOOT, quote=True))
    .replace("__ONLOAD__", html_lib.escape(_ONLOAD_BOOT, quote=True))
)


def register_plugin(cc) -> dict:
    """Official A2G Control Center v4.1.0 Plugin Entrypoint."""
    engine = A2GMatchCrawlerEngine(cc=cc)

    def handle_get(subpath: str, qs: dict):
        sp = str(subpath or "").strip("/")
        if sp == "script.js":
            return (200, "application/javascript; charset=utf-8", PLUGIN_JS.encode("utf-8"))
        if sp in ("", "status"):
            engine._enforce_daily_freshness()
            with engine.lock:
                snap = json.loads(json.dumps(engine.state, ensure_ascii=False))
            return {"ok": True, "state": snap}
        return {"ok": False, "error": f"Unknown GET route: {sp}"}

    def handle_post(subpath: str, body: dict):
        sp = str(subpath or "").strip("/")
        payload = body if isinstance(body, dict) else {}

        if sp == "save_sources":
            engine.save_sources(payload.get("sites", []))
            with engine.lock:
                return {"ok": True, "state": json.loads(json.dumps(engine.state, ensure_ascii=False))}

        if sp == "add_source":
            engine.add_single_source(payload.get("url", ""))
            with engine.lock:
                return {"ok": True, "state": json.loads(json.dumps(engine.state, ensure_ascii=False))}

        if sp == "reload_sources":
            engine._load_cloud_sources_silent()
            engine._log("☁️ تم تحديث قائمة المصادر من Firebase.", "#38bdf8")
            with engine.lock:
                return {"ok": True, "state": json.loads(json.dumps(engine.state, ensure_ascii=False))}

        if sp == "options":
            with engine.lock:
                if "todayOnly" in payload:
                    engine.state["todayOnly"] = bool(payload["todayOnly"])
                if "verifyStreams" in payload:
                    engine.state["verifyStreams"] = bool(payload["verifyStreams"])
                if "useChromeFallback" in payload:
                    engine.state["useChromeFallback"] = bool(payload["useChromeFallback"])
                if "includeSearch" in payload:
                    engine.state["includeSearch"] = bool(payload["includeSearch"])
                if "autoEnabled" in payload:
                    engine.state["autoEnabled"] = bool(payload["autoEnabled"])
                if "autoIntervalMin" in payload:
                    engine.state["autoIntervalMin"] = max(5, min(180, int(payload["autoIntervalMin"] or 20)))
                if "searchQuery" in payload:
                    engine.state["searchQuery"] = str(payload["searchQuery"] or "").strip() or "بث مباشر مباريات اليوم"
                if "searchMaxSites" in payload:
                    engine.state["searchMaxSites"] = max(2, min(20, int(payload["searchMaxSites"] or 10)))
                snap = json.loads(json.dumps(engine.state, ensure_ascii=False))
            return {"ok": True, "state": snap}

        if sp == "run":
            mode = str(payload.get("mode") or "comprehensive").strip().lower()
            if mode not in ("sources", "search", "comprehensive"):
                mode = "comprehensive"
            res = engine.start_crawl_async(
                mode=mode,
                search_query=payload.get("searchQuery"),
                search_max_sites=payload.get("searchMaxSites"),
                fresh_reset=bool(payload.get("freshReset", False)),
            )
            with engine.lock:
                res["state"] = json.loads(json.dumps(engine.state, ensure_ascii=False))
            return res

        if sp == "stop":
            engine.abort_event.set()
            engine._log("⛔ جاري إيقاف الزحف...", "#f87171")
            with engine.lock:
                return {"ok": True, "state": json.loads(json.dumps(engine.state, ensure_ascii=False))}

        if sp == "clean_junk":
            removed, kept = engine.purge_previous_days_firebase()
            engine._log(f"🧹 تم تنظيف {removed} مباراة قديمة/تالفة وبقيت {kept} مباراة لليوم ({today_key()}).", "#4ade80")
            with engine.lock:
                return {"ok": True, "removed": removed, "kept": kept, "state": json.loads(json.dumps(engine.state, ensure_ascii=False))}

        if sp == "clear_cloud":
            fb_delete(EMBEDS_URL)
            with engine.lock:
                engine.state["results"] = []
                engine.state["logs"] = []
            engine._log("🗑️ تم مسح جميع المباريات من Firebase (A2G TV).", "#4ade80")
            with engine.lock:
                return {"ok": True, "state": json.loads(json.dumps(engine.state, ensure_ascii=False))}

        return {"ok": False, "error": f"Unknown POST route: {sp}"}

    return {
        "id": PLUGIN_ID,
        "meta": {
            "id": PLUGIN_ID,
            "version": PLUGIN_VERSION,
            "title": "⚡ صائد المباريات الشامل (Match Crawler)",
            "html": PLUGIN_HTML,
            "script_url": f"/api/plugin/{PLUGIN_ID}/script.js",
        },
        "handle_get": handle_get,
        "handle_post": handle_post,
    }


def _cli_main():
    parser = argparse.ArgumentParser(description="A2G Match Crawler Plugin v1.3.1 — Zero-pip CLI & GitHub Actions Runner")
    parser.add_argument("--cli", action="store_true", help="تشغيل مباشر عبر سطر الأوامر أو GitHub Actions")
    parser.add_argument("--mode", choices=["sources", "search", "comprehensive"], default="comprehensive", help="وضع الزحف")
    parser.add_argument("--query", default="بث مباشر مباريات اليوم", help="كلمة البحث العام")
    parser.add_argument("--search", action="store_true", help="تفعيل البحث العام مع المصادر (comprehensive)")
    parser.add_argument("--reset", action="store_true", help="تصفير كل المباريات القديمة في Firebase قبل البدء")
    parser.add_argument("--no-chrome", action="store_true", help="تعطيل استدعاء كروم الصامت والاكتفاء بـ urllib")
    parser.add_argument("--no-verify", action="store_true", help="تعطيل فحص الشغال قبل الرفع")
    parser.add_argument("--all-matches", action="store_true", help="تضمين المباريات المنتهية (افتراضياً اليوم فقط)")
    parser.add_argument("--max-per-site", type=int, default=8, help="أقصى عدد مباريات لكل موقع")
    parser.add_argument("--url", action="append", default=[], help="رابط موقع محدد للفحص (يمكن تكراره)")
    args = parser.parse_args()

    engine = A2GMatchCrawlerEngine(cc=None)
    custom_urls = [u.strip() for u in args.url if re.match(r"^https?://", u.strip(), re.I)]
    effective_mode = "comprehensive" if args.search else args.mode
    if custom_urls and not args.search and args.mode == "comprehensive":
        effective_mode = "sources"

    res = engine.run_crawl(
        mode=effective_mode,
        sites=custom_urls or None,
        search_query=args.query,
        max_per_site=max(1, min(20, args.max_per_site)),
        today_only=not args.all_matches,
        verify_streams=not args.no_verify,
        use_chrome=(not args.no_chrome) and bool(engine.chrome_bin),
        fresh_reset=args.reset,
        to_stdout=True,
    )
    print(json.dumps({"ok": res.get("ok"), "count": res.get("count", 0), "date": today_key()}, ensure_ascii=False))


if __name__ == "__main__":
    _cli_main()

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
A2G_Plugin_MatchCrawler_v1.1.0.py
======================================================================
Official A2G Control Center v4.1.0 Plugin (02_PLUGINS/) + CLI / GitHub Actions Runner
Author / Brand: Ahmed Salah Mezaal | A2G Store
Dependencies: 100% Python Standard Library ONLY (ZERO pip required)

Capabilities:
  - 3-Layer Smart Today-Only Match Discovery:
      (1) Sitemap & WP-JSON Today-Only (<lastmod> == YYYY-MM-DD)
      (2) Direct Schedule HTML Parsing + Auto-Redirect Domain Tracker (e.g. fabor5 -> fabor6)
      (3) Zero-pip Local Chrome/Edge Headless DOM Fallback via subprocess for JS/Cloudflare sites
  - Deep Match Sub-Page Crawling (extracts M3U8/MPD, Base64 streams, player iframes, data-server links)
  - 1-Level Player Iframe Peeking with proper Referer header
  - Live Stream Health Check (#EXTM3U / <MPD / HTTP 200 verification before upload)
  - Strict Daily Auto-Reset (auto-purges yesterday's matches at midnight / new day)
  - Direct Sync to Firebase (__live_match_embeds__ & __a2g_crawler_sources__) for A2G TV
  - Built-in Background Auto-Scheduler Thread (every N minutes while A2G Control Center runs)
  - Unified CLI Mode (--cli) for GitHub Actions Cloud AutoSync (works even when PC is off)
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
PLUGIN_VERSION = "1.1.0"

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
    r"monetag|bet365|1xbet|melbet|linebet|mostbet|koraplus\.app|kora\.plus|filgoal\.com|kooora\.com|365scores\.com|sofascore\.com|flashscore\.com|chatango|cbox\.ws|clickadu|hilltopads)",
    re.I,
)
BLOCKED_HOSTS_RE = re.compile(
    r"(^|\.)(google\.|bing\.com|microsoft\.com|duckduckgo\.com|youtube\.com|youtu\.be|"
    r"facebook\.com|twitter\.com|x\.com|instagram\.com|tiktok\.com|wikipedia\.org|"
    r"play\.google\.com|apps\.apple\.com|amazon\.|reddit\.com|pinterest\.com|linkedin\.com|"
    r"t\.me|whatsapp\.com|dailymotion\.com|vimeo\.com|apple\.com|github\.com)",
    re.I,
)
STRICT_PLAYER_RE = re.compile(
    r"(player|embed|vplayer|albaplayer|hls|stream|live-?tv|match=|ch=|channel=|vid=|sirtv|"
    r"ok\.ru/videoembed|vk\.com/video_ext|\.m3u8|\.mpd|/embed/|/player/|/live/|/watch/|/server|"
    r"/srv|playerv?\d*\.php|koora|yalla|shoot|bein|sport)",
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
    r"(^\s*(مباريات\s*اليوم|مباريات\s*الأمس|مباريات\s*الامس|مباريات\s*الغد|جدول\s*المباريات|"
    r"بث\s*مباشر|جدول\s*مباريات\s*اليوم|الرئيسية|الأسطورة|الاسطورة|يلا\s*شوت|يلا\s*كورة|يلا\s*لايف|كورة\s*بلس|كورة\s*لايف|كورة\s*ستار|فابور\s*تيفي|fabor\s*tv|kora\s*plus|yalla\s*live|yalla\s*shoot|yalla\s*kora|أخبار|اخبار|"
    r"الدوريات|الترتيب|الأمس|الامس|الغد|404|not\s*found|error|home|live\s*matches|today\s*matches)\s*$|"
    r"كيف\s*تشاهد|أخبار\s*كرة\s*القدم|404\s*not\s*found|page\s*not\s*found|access\s*denied|"
    r"just\s*a\s*moment|attention\s*required|سياسة\s*الخصوصية|اتصل\s*بنا)",
    re.I,
)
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


def clean_url(raw: str, base: str = "") -> str:
    if not raw or not isinstance(raw, str):
        return ""
    s = html_lib.unescape(raw).replace("\\u0026", "&").replace("\\/", "/").strip()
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
    t = str(title or "").strip()
    if len(t) < 4 or len(t) > 130:
        return False
    if DAY_NAV_RE.match(t) or JUNK_TITLE_RE.search(t):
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
    if not u or AD_RE.search(u):
        return False
    try:
        parsed = urllib.parse.urlparse(u)
        host = norm_host(u)
        page_host = norm_host(page_url)
        if BLOCKED_HOSTS_RE.search(host) and not re.search(r"ok\.ru/videoembed|vk\.com/video_ext", u, re.I):
            return False
        if host == page_host and (parsed.path in ("", "/")) and len(parsed.query) <= 2:
            return False
        if STRICT_PLAYER_RE.search(u):
            return True
        if host != page_host and (len(parsed.path) > 4 or len(parsed.query) > 2):
            return True
        return False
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
    creationflags = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW on Windows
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
            "includeSearch": False,
            "autoEnabled": False,
            "autoIntervalMin": 20,
            "lastCrawlDate": today_key(),
            "lastRunAt": "",
            "progressCurrent": 0,
            "progressTotal": 0,
            "currentLabel": "",
            "customSites": DEFAULT_SITES[:],
            "results": [],
            "logs": [],
        }
        self._load_cloud_sources_silent()
        self._start_scheduler_loop()

    def _log(self, msg: str, color: str = "#cbd5e1", to_stdout: bool = False):
        entry = {"msg": str(msg), "color": color, "ts": int(time.time() * 1000)}
        with self.lock:
            self.state["logs"].append(entry)
            if len(self.state["logs"]) > 120:
                self.state["logs"] = self.state["logs"][-120:]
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
                clean = [str(u).strip() for u in remote if re.match(r"^https?://", str(u or "").strip(), re.I)]
                if clean:
                    with self.lock:
                        self.state["customSites"] = clean[:25]
        except Exception:
            pass

    def save_sources(self, sites: list) -> list:
        seen = set()
        clean = []
        for s in sites:
            u = str(s or "").strip()
            if re.match(r"^https?://", u, re.I) and u not in seen:
                seen.add(u)
                clean.append(u)
        final_list = clean[:25] if clean else DEFAULT_SITES[:]
        with self.lock:
            self.state["customSites"] = final_list
        try:
            fb_put(SOURCES_URL, final_list)
            self._log(f"💾 تم حفظ {len(final_list)} مصدر في Firebase بنجاح.", "#4ade80")
        except Exception as e:
            self._log(f"⚠️ تم الحفظ محلياً لكن تعذّر التحديث السحابي: {e}", "#fbbf24")
        return final_list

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
                found.append({
                    "url": cu,
                    "title": slug_title if is_valid_title(slug_title) else ("مباراة اليوم — " + norm_host(cu)),
                    "score": 14,
                })

        for path in ("/post-sitemap.xml", "/sitemap.xml", "/sitemap_index.xml"):
            if self.abort_event.is_set() or len(found) >= limit:
                break
            r = http_fetch(origin + path, timeout=6.0)
            if r["ok"] and re.search(r"<(urlset|sitemapindex)", r["text"], re.I):
                parse_xml(r["text"], 0)
                if found:
                    break

        # Optional WP-JSON fallback for WordPress match portals (today only)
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
        body = str(html_text or "")

        if today_only:
            # Strip yesterday/tomorrow hidden blocks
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
            if norm_host(clean_href) != norm_host(base_url) and (p_link.path in ("", "/") or len(p_link.path) <= 2) and len(p_link.query) <= 2:
                continue

            raw_txt = re.sub(r"\s+", " ", html_lib.unescape(re.sub(r"<[^>]+>", " ", m.group(2)))).strip()
            if DAY_NAV_RE.match(raw_txt):
                continue
            if today_only and FINISHED_RE.search(raw_txt):
                continue

            ttl = clean_title(raw_txt)
            if not is_valid_title(ttl) and not re.search(r"match|live|watch|stream|hard/|sirtv", clean_href, re.I):
                continue
            if JUNK_TITLE_RE.search(raw_txt) and not re.search(r"match=", clean_href, re.I):
                continue

            score = 0
            if MATCH_URL_RE.search(clean_href):
                score += 6
            if re.search(r"مباشر|جارية|جاري|الشوط|\blive\b", raw_txt, re.I):
                score += 12
            if re.search(r"\d{1,2}:\d{2}|\d\s*-\s*\d|\bvs\b|ضد|×", raw_txt, re.I):
                score += 7
            if FINISHED_RE.search(raw_txt):
                score -= 25
            if MAJOR_RE.search(raw_txt + " " + clean_href):
                score += 4
            if score < 6:
                continue

            seen.add(clean_href)
            scored.append({
                "url": clean_href,
                "title": ttl if is_valid_title(ttl) else ("مباراة: " + norm_host(clean_href)),
                "score": score,
            })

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

    def _verify_stream(self, url: str, stype: str, referer: str = "") -> bool:
        r = http_fetch(url, timeout=5.5, referer=referer)
        status = r["status"]
        if status in (404, 410) or status >= 500:
            return False
        if stype == "m3u8":
            if status in (401, 403):
                return bool(re.search(r"[?&](token|sig|exp|hdnea|auth|key|hash)=", url, re.I))
            if not r["ok"]:
                return False
            chunk = r["text"][:1500]
            ct = r["content_type"]
            return ("#EXTM3U" in chunk) or ("<MPD" in chunk) or ("mpegurl" in ct) or ("dash+xml" in ct)
        # iframe check
        if status == 0:
            return False
        if re.search(r"<title[^>]*>[^<]*(404|not found|page not found)", r["text"][:2000], re.I):
            return False
        return 200 <= status < 404

    def _search_extra_sites(self, query: str = "بث مباشر مباريات اليوم", max_sites: int = 6) -> list:
        found = []
        seen_hosts = set()

        def add_cand(u: str):
            cu = clean_url(u, "https://www.bing.com/")
            if not cu:
                return
            nh = norm_host(cu)
            if not nh or BLOCKED_HOSTS_RE.search(nh) or nh in seen_hosts:
                return
            seen_hosts.add(nh)
            found.append(cu.split("#")[0])

        r1 = http_fetch("https://www.bing.com/search?q=" + urllib.parse.quote(query) + "&format=rss&count=20", timeout=8.0)
        if r1["ok"]:
            for link in re.findall(r"<link>([^<]+)</link>", r1["text"], re.I):
                if re.match(r"^https?://", link.strip(), re.I):
                    add_cand(link.strip())

        if len(found) < max_sites:
            r2 = http_fetch("https://html.duckduckgo.com/html/?q=" + urllib.parse.quote(query), timeout=8.0)
            if r2["ok"]:
                for enc in re.findall(r"uddg=([^&\"']+)", r2["text"], re.I):
                    dec = urllib.parse.unquote(enc)
                    if re.match(r"^https?://", dec, re.I):
                        add_cand(dec)

        return found[:max_sites]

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
    # Full 3-Layer Crawl Runner (Used by Control Center UI, Scheduler & CLI)
    # ------------------------------------------------------------------
    def run_crawl(
        self,
        sites: list = None,
        max_per_site: int = 8,
        today_only: bool = None,
        verify_streams: bool = None,
        use_chrome: bool = None,
        include_search: bool = None,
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
            if include_search is None:
                include_search = self.state["includeSearch"]

            today = today_key()
            day_changed = self.state["lastCrawlDate"] != today
            self.state["lastCrawlDate"] = today
            self.state["logs"] = []
            if fresh_reset or day_changed:
                self.state["results"] = []
            self.state["progressCurrent"] = 0
            self.state["progressTotal"] = 0
            self.state["currentLabel"] = "جارٍ تجهيز المصادر..."
            target_sites = sites if sites else self.state["customSites"][:]

        try:
            if fresh_reset or day_changed:
                self._log(f"🔄 تصفير مباريات الأمس ({today}) في Firebase...", "#fbbf24", to_stdout)
                if fresh_reset:
                    fb_delete(EMBEDS_URL)
                else:
                    self.purge_previous_days_firebase()

            if include_search and not self.abort_event.is_set():
                self._log("🔍 جاري البحث التلقائي عن مواقع بث إضافية لليوم...", "#38bdf8", to_stdout)
                extra = self._search_extra_sites("بث مباشر مباريات اليوم", 5)
                if extra:
                    self._log(f"🔎 أضاف البحث التلقائي {len(extra)} موقع بث.", "#93c5fd", to_stdout)
                    target_sites = list(dict.fromkeys(target_sites + extra))[:14]

            clean_sites = [clean_url(u) for u in target_sites]
            clean_sites = [u for u in dict.fromkeys(clean_sites) if u][:14]
            if not clean_sites:
                self._log("⚠️ لا توجد روابط مواقع صالحة للفحص.", "#fbbf24", to_stdout)
                return {"ok": False, "count": 0}

            self._log(
                f"⚡ بدء الزحف الثلاثي (Sitemap + جدول اليوم"
                f"{' + كروم صامت' if (use_chrome and self.chrome_bin) else ''}) على {len(clean_sites)} موقع ليوم {today}...",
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

                    # Layer 3: Zero-pip Chrome Headless Fallback when blocked or JS-only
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
                            direct = self._extract_streams_from_html(html_body, res["final_url"] or site_url)
                            if direct["m3u8"] or direct["iframes"]:
                                direct_matches.append({
                                    "title": direct["title"] if is_valid_title(direct["title"]) else ("بث مباشر — " + host),
                                    "site": res["final_url"] or site_url,
                                    "m3u8": direct["m3u8"],
                                    "iframes": direct["iframes"],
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
            capped = match_targets[:28]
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

                    # Peek 1 level deep into player iframes with proper Referer to catch hidden M3U8!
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

                    # Live Health Check
                    dropped = 0
                    if verify_streams:
                        ok_m = []
                        for u in m3u8_all[:6]:
                            if self._verify_stream(u, "m3u8", referer=m_url):
                                ok_m.append(u)
                            else:
                                dropped += 1
                        ok_i = []
                        for u in iframes_all[:5]:
                            if self._verify_stream(u, "iframe", referer=m_url):
                                ok_i.append(u)
                            else:
                                dropped += 1
                        m3u8_all, iframes_all = ok_m, ok_i

                    if not m3u8_all and not iframes_all:
                        return None

                    best_title = m_title if is_valid_title(m_title) else parsed["title"]
                    return {
                        "title": best_title if is_valid_title(best_title) else ("مباراة — " + norm_host(m_url)),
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
                if enabled and not running and (time.time() - last_tick >= interval_sec):
                    last_tick = time.time()
                    self.start_crawl_async(fresh_reset=False)

        self.scheduler_thread = threading.Thread(target=loop, daemon=True)
        self.scheduler_thread.start()


# ==============================================================================
# A2G CONTROL CENTER v4.1.0 PLUGIN UI (Strict RTL, Zero-Overlap, Clean UX)
# ==============================================================================
PLUGIN_HTML = r"""
<style>
  #a2gMcPluginRoot, #a2gMcPluginRoot * {
    box-sizing: border-box;
    letter-spacing: 0 !important;
    text-transform: none !important;
  }
  #a2gMcPluginRoot {
    direction: rtl;
    font-family: system-ui, -apple-system, Segoe UI, sans-serif;
    background: #0b1220;
    color: #f8fafc;
    border: 1px solid rgba(34, 197, 94, 0.35);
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
    grid-template-columns: repeat(auto-fit, minmax(290px, 1fr));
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
  .mc-textarea {
    width: 100%;
    height: 125px;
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
  .mc-btn-green { background: linear-gradient(135deg, #22c55e, #16a34a); color: #052e16; }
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
    max-height: 210px;
    overflow-y: auto;
    word-break: normal;
    overflow-wrap: break-word;
  }
  .mc-res-list {
    display: flex;
    flex-direction: column;
    gap: 6px;
    max-height: 210px;
    overflow-y: auto;
  }
  .mc-res-item {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    background: rgba(255, 255, 255, 0.035);
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 8px;
    padding: 7px 10px;
  }
</style>

<div id="a2gMcPluginRoot">
  <div class="mc-head">
    <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
      <strong style="font-size:15px;color:#4ade80;">⚡ صائد المباريات التلقائي (Match Crawler)</strong>
      <span id="mcPlgVer" class="mc-badge">v1.1.0</span>
      <span id="mcPlgDate" class="mc-badge">📅 اليوم</span>
      <span id="mcPlgChrome" class="mc-badge">🌐 فحص كروم...</span>
    </div>
    <span id="mcPlgLastRun" style="font-size:11px;color:#94a3b8;">آخر تحديث: —</span>
  </div>

  <div class="mc-grid">
    <div class="mc-card">
      <div style="font-size:12px;font-weight:800;color:#38bdf8;margin-bottom:6px;">📌 مصادر مواقع المباريات (مزامنة Firebase)</div>
      <textarea id="mcPlgSites" class="mc-textarea" placeholder="https://fabor-tv.to/fabor5/"></textarea>
      <div class="mc-btn-row">
        <button id="mcBtnSaveSites" class="mc-btn mc-btn-amber">💾 حفظ المصادر</button>
        <button id="mcBtnRun" class="mc-btn mc-btn-green" style="flex:1;">🚀 زحف مباريات اليوم الآن</button>
        <button id="mcBtnResetRun" class="mc-btn mc-btn-blue">🔄 تصفير + زحف جديد</button>
      </div>
    </div>

    <div class="mc-card" style="display:flex;flex-direction:column;justify-content:space-between;gap:8px;">
      <div style="font-size:12px;font-weight:800;color:#38bdf8;">⚙️ إعدادات الزحف الذكي والتشغيل التلقائي</div>
      <div style="display:flex;flex-direction:column;gap:7px;font-size:12px;color:#cbd5e1;">
        <label style="display:flex;align-items:center;gap:6px;cursor:pointer;">
          <input id="mcOptToday" type="checkbox" checked />
          <span>✅ مباريات اليوم فقط (Sitemap + تجاهل الأمس والمنتهية)</span>
        </label>
        <label style="display:flex;align-items:center;gap:6px;cursor:pointer;">
          <input id="mcOptVerify" type="checkbox" checked />
          <span>🩺 فحص السيرفر الشغال قبل الرفع لـ Firebase</span>
        </label>
        <label style="display:flex;align-items:center;gap:6px;cursor:pointer;">
          <input id="mcOptChrome" type="checkbox" checked />
          <span>🕵️ استدعاء كروم الجهاز الصامت للمواقع المحمية (بدون pip)</span>
        </label>
        <label style="display:flex;align-items:center;gap:6px;cursor:pointer;">
          <input id="mcOptSearch" type="checkbox" />
          <span>🔍 بحث تلقائي إضافي عن مواقع بث جديدة</span>
        </label>
        <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;padding-top:4px;border-top:1px solid rgba(255,255,255,0.07);">
          <label style="display:flex;align-items:center;gap:5px;cursor:pointer;">
            <input id="mcOptAuto" type="checkbox" />
            <span>🔄 تشغيل تلقائي بالخلفية كل</span>
          </label>
          <input id="mcOptMin" type="number" min="5" max="180" value="20" style="width:54px;background:#020617;color:#4ade80;border:1px solid #334155;border-radius:6px;padding:3px 6px;text-align:center;font-weight:800;" />
          <span>دقيقة</span>
        </div>
      </div>
      <div class="mc-btn-row">
        <button id="mcBtnClean" class="mc-btn mc-btn-amber">🧹 تنظيف الأمس و404</button>
        <button id="mcBtnStop" class="mc-btn mc-btn-red">⛔ إيقاف</button>
        <button id="mcBtnClearCloud" class="mc-btn mc-btn-red">🗑️ مسح السحابة</button>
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
      <div style="font-size:12px;font-weight:800;color:#93c5fd;margin-bottom:6px;">📜 السجل الحي للزحف</div>
      <div id="mcLogBox" class="mc-log">جاهز — كل التحديثات تُرفع تلقائياً إلى Firebase موقع A2G TV.</div>
    </div>
  </div>

  <div style="font-size:11px;color:#64748b;text-align:center;padding-top:6px;">
    👑 © Ahmed Salah Mezaal | A2G Store — Zero-pip Standard Library Plugin
  </div>
</div>
"""

PLUGIN_JS = r"""
(() => {
  const BASE = "/api/plugin/matchcrawler";
  let pollTimer = null;

  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

  async function apiGet(path) {
    const r = await fetch(BASE + path, { cache: "no-store" });
    return await r.json();
  }
  async function apiPost(path, payload) {
    const r = await fetch(BASE + path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload || {})
    });
    return await r.json();
  }

  function renderState(st) {
    if (!st) return;
    if ($("mcPlgDate")) $("mcPlgDate").textContent = "📅 " + (st.lastCrawlDate || "اليوم");
    if ($("mcPlgChrome")) {
      $("mcPlgChrome").textContent = st.chromeDetected ? "🕵️ كروم الصامت جاهز" : "⚡ وضع بايثون المباشر";
    }
    if ($("mcPlgLastRun")) $("mcPlgLastRun").textContent = "آخر تحديث: " + (st.lastRunAt || "—");

    const sitesEl = $("mcPlgSites");
    if (sitesEl && document.activeElement !== sitesEl && Array.isArray(st.customSites)) {
      sitesEl.value = st.customSites.join("\n");
    }

    if ($("mcOptToday")) $("mcOptToday").checked = st.todayOnly !== false;
    if ($("mcOptVerify")) $("mcOptVerify").checked = st.verifyStreams !== false;
    if ($("mcOptChrome")) $("mcOptChrome").checked = !!st.useChromeFallback;
    if ($("mcOptSearch")) $("mcOptSearch").checked = !!st.includeSearch;
    if ($("mcOptAuto")) $("mcOptAuto").checked = !!st.autoEnabled;
    if ($("mcOptMin") && document.activeElement !== $("mcOptMin")) {
      $("mcOptMin").value = st.autoIntervalMin || 20;
    }

    const pw = $("mcProgWrap");
    if (pw) {
      if (st.running) {
        pw.style.display = "block";
        const pct = st.progressTotal > 0 ? Math.round((st.progressCurrent / st.progressTotal) * 100) : 15;
        if ($("mcProgBar")) $("mcProgBar").style.width = Math.min(100, Math.max(8, pct)) + "%";
        if ($("mcProgTxt")) $("mcProgTxt").textContent = st.currentLabel || "جارٍ الزحف...";
      } else {
        pw.style.display = "none";
      }
    }

    const logBox = $("mcLogBox");
    if (logBox && Array.isArray(st.logs)) {
      if (st.logs.length === 0) {
        logBox.innerHTML = '<div style="color:#94a3b8;">جاهز — اضغط «🚀 زحف مباريات اليوم الآن» أو فعّل التشغيل التلقائي.</div>';
      } else {
        logBox.innerHTML = st.logs.slice(-40).map(l => `<div style="color:${l.color || "#cbd5e1"};">${esc(l.msg)}</div>`).join("");
        logBox.scrollTop = logBox.scrollHeight;
      }
    }

    const list = Array.isArray(st.results) ? st.results : [];
    if ($("mcResCount")) $("mcResCount").textContent = String(list.length);
    const resBox = $("mcResList");
    if (resBox) {
      if (list.length === 0) {
        resBox.innerHTML = '<div style="color:#94a3b8;font-size:12px;padding:12px;text-align:center;">لا توجد مباريات مستخرجة في هذه الجلسة بعد.</div>';
      } else {
        resBox.innerHTML = list.map((m, idx) => {
          const srcs = Array.isArray(m.sources) ? m.sources : [];
          const mCnt = srcs.filter(s => s.type === "m3u8").length;
          return `
            <div class="mc-res-item">
              <div style="min-width:0;flex:1;">
                <div style="font-size:12px;font-weight:700;color:#4ade80;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${esc(m.matchTitle)}</div>
                <div style="font-size:10.5px;color:#94a3b8;">${srcs.length} سيرفر ${mCnt ? `• ${mCnt} صافي M3U8` : ""} • ${esc(m.crawlDate || "")}</div>
              </div>
              <button class="mc-btn mc-btn-blue mc-cp-btn" data-url="${esc(m.url || "")}" style="padding:4px 8px;font-size:11px;">📋 نسخ</button>
            </div>
          `;
        }).join("");
        resBox.querySelectorAll(".mc-cp-btn").forEach(btn => {
          btn.addEventListener("click", () => {
            const u = btn.dataset.url;
            if (!u) return;
            navigator.clipboard.writeText(u).then(() => {
              btn.textContent = "✓ نُسخ";
              setTimeout(() => btn.textContent = "📋 نسخ", 1200);
            });
          });
        });
      }
    }
  }

  async function refreshStatus() {
    if (!$("a2gMcPluginRoot")) return;
    try {
      const res = await apiGet("/status");
      if (res && res.state) renderState(res.state);
    } catch {}
  }

  function pushOptions() {
    apiPost("/options", {
      todayOnly: !!$("mcOptToday")?.checked,
      verifyStreams: !!$("mcOptVerify")?.checked,
      useChromeFallback: !!$("mcOptChrome")?.checked,
      includeSearch: !!$("mcOptSearch")?.checked,
      autoEnabled: !!$("mcOptAuto")?.checked,
      autoIntervalMin: Number($("mcOptMin")?.value || 20)
    }).then(r => { if (r?.state) renderState(r.state); });
  }

  function bindUI() {
    if (!$("a2gMcPluginRoot") || $("a2gMcPluginRoot").dataset.bound) return;
    $("a2gMcPluginRoot").dataset.bound = "1";

    $("mcBtnSaveSites")?.addEventListener("click", async () => {
      const sites = ($("mcPlgSites")?.value || "").split(/\r?\n/);
      const r = await apiPost("/save_sources", { sites });
      if (r?.state) renderState(r.state);
    });
    $("mcBtnRun")?.addEventListener("click", async () => {
      const sites = ($("mcPlgSites")?.value || "").split(/\r?\n/).map(s => s.trim()).filter(Boolean);
      await apiPost("/save_sources", { sites });
      await apiPost("/run", { freshReset: false });
      refreshStatus();
    });
    $("mcBtnResetRun")?.addEventListener("click", async () => {
      const sites = ($("mcPlgSites")?.value || "").split(/\r?\n/).map(s => s.trim()).filter(Boolean);
      await apiPost("/save_sources", { sites });
      await apiPost("/run", { freshReset: true });
      refreshStatus();
    });
    $("mcBtnStop")?.addEventListener("click", async () => {
      const r = await apiPost("/stop", {});
      if (r?.state) renderState(r.state);
    });
    $("mcBtnClean")?.addEventListener("click", async () => {
      const r = await apiPost("/clean_junk", {});
      if (r?.state) renderState(r.state);
    });
    $("mcBtnClearCloud")?.addEventListener("click", async () => {
      if (!confirm("مسح جميع المباريات من Firebase (A2G TV)؟")) return;
      const r = await apiPost("/clear_cloud", {});
      if (r?.state) renderState(r.state);
    });

    ["mcOptToday", "mcOptVerify", "mcOptChrome", "mcOptSearch", "mcOptAuto", "mcOptMin"].forEach(id => {
      $(id)?.addEventListener("change", pushOptions);
    });

    refreshStatus();
    if (pollTimer) clearInterval(pollTimer);
    pollTimer = setInterval(refreshStatus, 2500);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", bindUI);
  } else {
    bindUI();
  }
  setTimeout(bindUI, 350);
})();
"""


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
                snap = json.loads(json.dumps(engine.state, ensure_ascii=False))
            return {"ok": True, "state": snap}

        if sp == "run":
            res = engine.start_crawl_async(fresh_reset=bool(payload.get("freshReset", False)))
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
            "title": "⚡ صائد المباريات التلقائي (Match Crawler)",
            "html": PLUGIN_HTML,
            "script_url": f"/api/plugin/{PLUGIN_ID}/script.js",
        },
        "handle_get": handle_get,
        "handle_post": handle_post,
    }


def _cli_main():
    parser = argparse.ArgumentParser(description="A2G Match Crawler Plugin — Zero-pip CLI & GitHub Actions Runner")
    parser.add_argument("--cli", action="store_true", help="تشغيل مباشر عبر سطر الأوامر أو GitHub Actions")
    parser.add_argument("--reset", action="store_true", help="تصفير كل المباريات القديمة في Firebase قبل البدء")
    parser.add_argument("--search", action="store_true", help="تفعيل البحث التلقائي الإضافي عن مواقع البث")
    parser.add_argument("--no-chrome", action="store_true", help="تعطيل استدعاء كروم الصامت والاكتفاء بـ urllib")
    parser.add_argument("--no-verify", action="store_true", help="تعطيل فحص الشغال قبل الرفع")
    parser.add_argument("--all-matches", action="store_true", help="تضمين المباريات المنتهية (افتراضياً اليوم فقط)")
    parser.add_argument("--max-per-site", type=int, default=8, help="أقصى عدد مباريات لكل موقع (افتراضي: 8)")
    parser.add_argument("--url", action="append", default=[], help="رابط موقع محدد للفحص (يمكن تكراره)")
    args = parser.parse_args()

    engine = A2GMatchCrawlerEngine(cc=None)
    custom_urls = [u.strip() for u in args.url if re.match(r"^https?://", u.strip(), re.I)]
    res = engine.run_crawl(
        sites=custom_urls or None,
        max_per_site=max(1, min(20, args.max_per_site)),
        today_only=not args.all_matches,
        verify_streams=not args.no_verify,
        use_chrome=(not args.no_chrome) and bool(engine.chrome_bin),
        include_search=args.search,
        fresh_reset=args.reset,
        to_stdout=True,
    )
    print(json.dumps({"ok": res.get("ok"), "count": res.get("count", 0), "date": today_key()}, ensure_ascii=False))


if __name__ == "__main__":
    _cli_main()

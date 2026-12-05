# -*- coding: utf-8 -*-
"""
A2G_Plugin_Keysfinder_v4.0.0.py
إضافة اختصاص Keysfinder v4.0.0 (محرك الزحف العميق ذاتي التوسع) لمنظومة A2G Control Center v4.0.0
- مكتبة بايثون القياسية فقط (Python Standard Library Only)
- زحف مستمر لا يتوقف: يقرأ الجداول الرسمية + يفحص شجرة ملفات مستودعات GitHub بالكامل + يستخرج روابط مستودعات جديدة تلقائياً (Frontier Queue) + زحف ويب عام
- يستخرج الأكواد مع تسمية كل إصدار/برنامج بدقة (labeledCodes) وليس أكواداً عشوائية مبهمة
- كشف ذكي متعدد المسارات لتوكن GitHub من مركز التحكم (cc) أو ملفات الإعدادات حتى لا يتوقف بصمت أبداً
- يرفع التحديثات التراكمية تلقائياً إلى apps/a2g-keysfinder/data/data.json
© Ahmed Salah Mezaal | A2G Store
"""

import base64
import datetime
import hashlib
import html
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

PLUGIN_ID = "keysfinder"
APP_ID = "a2g-keysfinder"
PLUGIN_VERSION = "4.0.0"
DEFAULT_REPO = "Ahmed-a2g/A2G-tv"
DATA_PATH_IN_REPO = "apps/a2g-keysfinder/data/data.json"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"

# زحف مستمر بدفعات سريعة كل 150 ثانية (دقيقتين ونصف)
BATCH_INTERVAL_SEC = 150
AUTO_START_DELAY_SEC = 6
BATCH_SIZE = 4
MAX_ITEMS_VAULT = 2500

# خزان الاستعلامات الدوّار + يتوسع تلقائياً عبر روابط المستودعات المكتشفة داخل ملفات README
DISCOVERY_POOL = [
    "Windows 11 Pro product key KMS GVLK",
    "Windows 10 Enterprise LTSC GVLK key",
    "Microsoft Office 2024 2021 LTSC GVLK",
    "Microsoft Activation Scripts MAS irm",
    "WinRAR rarreg.key license key",
    "IDM activation script powershell",
    "Adobe GenP Creative Cloud activation",
    "JetBrains IntelliJ PyCharm license activation",
    "VMware Workstation Pro 17 license key",
    "Visual Studio 2022 Enterprise product key",
    "Canva Pro team invite link activation",
    "ESET NOD32 Internet Security license key",
    "Malwarebytes Premium license key",
    "CCleaner Professional license key",
    "Driver Booster Pro license key",
    "IObit Uninstaller Advanced SystemCare key",
    "Sublime Text 4 license key",
    "Beyond Compare 4 5 license key",
    "Navicat Premium license key",
    "KMS_VL_ALL activation script",
    "Office 365 C2R activation cmd",
    "Windows Server 2025 2022 KMS GVLK",
    "Autodesk AutoCAD activation license",
    "CorelDRAW activation key",
    "Filmora activation license key",
    "Bandicam license key serial",
    "PowerISO UltraISO registration code",
    "AIDA64 Extreme product key",
    "EaseUS Data Recovery license key",
    "MiniTool Partition Wizard license key",
    "free AI API key OpenAI Gemini Claude tools",
    "awesome activation keys software serials",
]

CATEGORY_RULES = [
    ("Windows", ["windows 11", "windows 10", "windows server", "windows", "win11", "win10", "ويندوز", "slmgr", "ltsc"]),
    ("Microsoft Office", ["office", "اوفيس", "أوفيس", "word", "excel", "visio", "project", "ospp", "gvlk"]),
    ("WinRAR", ["winrar", "rarreg", "وينرار", "ونرار"]),
    ("IDM", ["idm", "internet download manager", "داونلود مانجر"]),
    ("Adobe", ["adobe", "photoshop", "premiere", "illustrator", "after effects", "acrobat", "فوتوشوب", "ادوبي", "genp"]),
    ("Canva", ["canva", "كانفا"]),
    ("AI Tools", ["chatgpt", "openai", "claude", "gemini", "cursor", "copilot", "ai tool", "ذكاء اصطناعي"]),
    ("JetBrains", ["jetbrains", "intellij", "pycharm", "webstorm", "phpstorm", "clion", "rider"]),
    ("VMware", ["vmware", "workstation", "vsphere", "esxi"]),
    ("Visual Studio", ["visual studio", "vs2022", "vs2019"]),
    ("Antivirus & Security", ["eset", "nod32", "malwarebytes", "kaspersky", "avast", "bitdefender", "antivirus"]),
    ("System Utilities", ["ccleaner", "iobit", "driver booster", "aida64", "easeus", "minitool", "poweriso", "ultraiso", "beyond compare", "sublime", "navicat"]),
    ("Design & Media", ["autocad", "autodesk", "coreldraw", "filmora", "bandicam", "camtasia", "davinci"]),
]

SERIAL_5X5 = re.compile(r"\b[A-Z0-9]{5}-[A-Z0-9]{5}-[A-Z0-9]{5}-[A-Z0-9]{5}-[A-Z0-9]{5}\b")
SERIAL_4X4 = re.compile(r"\b[A-Z0-9]{4}-[A-Z0-9]{4}-[A-Z0-9]{4}-[A-Z0-9]{4}\b")
SERIAL_5X4 = re.compile(r"\b[A-Z0-9]{5}-[A-Z0-9]{5}-[A-Z0-9]{5}-[A-Z0-9]{5}\b")
CMD_PATTERNS = [
    re.compile(r"\birm\s+https?://[^\s|`\"'<>]+(?:\s*\|\s*iex)?", re.IGNORECASE),
    re.compile(r"\biwr\s+[^\n\r;<>]+(?:\|\s*iex)?", re.IGNORECASE),
    re.compile(r"\bslmgr(?:\.vbs)?\s+/(?:ipk|skms|ato)\s+[^\n\r;`<>]+", re.IGNORECASE),
    re.compile(r"\bcscript\s+[^\n\r;<>]*ospp\.vbs[^\n\r;<>]+", re.IGNORECASE),
    re.compile(r"\bcurl\s+-[a-zA-Z]+\s+https?://[^\s|`\"'<>]+(?:\s*\|\s*(?:bash|sh))?", re.IGNORECASE),
    re.compile(r"RAR registration data[\s\S]{15,340}", re.IGNORECASE),
]

GH_REPO_LINK_RX = re.compile(r"https?://github\.com/([a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+)")
INTERESTING_FILE_RX = re.compile(r"(key|keys|serial|license|gvlk|kms|activat|rarreg|crack|code|reg|script|mas)", re.IGNORECASE)

_FRONTIER_REPOS: list[str] = []
_VISITED_REPOS: set[str] = set()
_BG_STATE = {
    "running": False,
    "autoEnabled": True,
    "cycleCount": 0,
    "cursor": 0,
    "page": 1,
    "frontierSize": 0,
    "tokenSource": "unknown",
    "lastRunAt": "",
    "lastStatus": "جاهز للزحف العميق المستمر (كل دقيقتين ونصف)",
    "lastTotalItems": 0,
    "lastTotalCodes": 0,
    "threadStarted": False,
}
_SYNC_LOCK = threading.Lock()


def utc_now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def http_get_text(url: str, headers: dict | None = None, timeout: int = 16, max_bytes: int = 180000) -> str:
    req_headers = {"User-Agent": USER_AGENT}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read(max_bytes).decode("utf-8", errors="replace")
    except Exception:
        return ""


def http_get_json(url: str, headers: dict | None = None, timeout: int = 18) -> dict | list | None:
    req_headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    txt = http_get_text(url, headers=req_headers, timeout=timeout, max_bytes=450000)
    if not txt:
        return None
    try:
        return json.loads(txt)
    except Exception:
        return None


def _is_placeholder_key(val: str) -> bool:
    if re.fullmatch(r"([A-Z0-9])\1{3,4}(?:-\1{4,5}){3,4}", val, re.IGNORECASE):
        return True
    low = val.lower()
    if any(bad in low for bad in ("xxxxx", "00000-00000", "12345-12345", "aaaaa-aaaaa")):
        return True
    return False


def strip_html(text: str) -> str:
    if not text:
        return ""
    txt = html.unescape(re.sub(r"<[^>]+>", " ", text))
    return re.sub(r"\s+", " ", txt).strip()


def extract_labeled_codes(text: str, is_html: bool = False) -> list[dict]:
    """يستخرج الأكواد مع تسمية الإصدار/البرنامج المقابل لكل كود بدقة"""
    if not text:
        return []
    out: list[dict] = []
    seen: set[str] = set()

    def _add(label: str, code: str):
        c = re.sub(r"\s+", " ", code).strip() if not code.lower().startswith("rar registration") else code.strip()
        if len(c) < 12 or _is_placeholder_key(c):
            return
        k = c.lower()
        if k in seen:
            return
        seen.add(k)
        lbl = re.sub(r"[|`*#_:\-]+$", "", (label or "").strip())
        lbl = re.sub(r"^[|`*#_:\-\s]+", "", lbl)[:90].strip()
        out.append({"label": lbl, "code": c})

    # 1) استخراج جداول HTML الرسمية (مثل Microsoft Learn GVLK)
    if is_html and "<tr" in text.lower():
        for row_html in re.findall(r"<tr[^>]*>(.*?)</tr>", text, re.IGNORECASE | re.DOTALL):
            cells = [strip_html(c) for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row_html, re.IGNORECASE | re.DOTALL)]
            if len(cells) >= 2:
                for idx, cell in enumerate(cells):
                    for m in SERIAL_5X5.findall(cell):
                        lbl = cells[0] if idx != 0 else (cells[1] if len(cells) > 1 else "")
                        _add(lbl, m)
                        if len(out) >= 180:
                            return out

    # 2) استخراج سطر بسطر من النصوص والماركداون (يحفظ اسم الإصدار بجانب المفتاح)
    plain = strip_html(text) if is_html else text
    for raw_line in plain.splitlines():
        line = raw_line.strip()
        if not line or len(line) > 500:
            continue
        for pat in (SERIAL_5X5, SERIAL_5X4, SERIAL_4X4):
            for m in pat.findall(line):
                lbl = line.replace(m, " ")
                lbl = re.sub(r"\s+", " ", lbl).strip()
                if len(lbl) > 85:
                    lbl = lbl[:85]
                _add(lbl, m)
                if len(out) >= 180:
                    return out

    # 3) استخراج الأوامر والسكربتات ومحتوى rarreg.key
    for pat in CMD_PATTERNS:
        for m in pat.findall(text):
            lbl = "PowerShell / Script"
            low_m = m.lower()
            if "slmgr" in low_m:
                lbl = "Windows KMS Command (slmgr)"
            elif "ospp.vbs" in low_m:
                lbl = "Office KMS Command (ospp.vbs)"
            elif "rar registration" in low_m:
                lbl = "WinRAR License (rarreg.key)"
            elif "irm " in low_m or "iwr " in low_m:
                lbl = "One-Click PowerShell Activator"
            elif "curl " in low_m:
                lbl = "Terminal Script (curl)"
            _add(lbl, m)
            if len(out) >= 180:
                return out

    return out


def detect_program_group(text: str, fallback: str = "") -> tuple[str, list[str]]:
    low = (text or "").lower()
    for group_name, keywords in CATEGORY_RULES:
        for kw in keywords:
            if kw in low:
                return group_name, keywords
    clean = re.sub(
        r"\b(activation|activator|key|keys|license|serial|serials|crack|patch|script|kms|gvlk|free|tool|tools|github|or|list|pro|premium|enterprise|software)\b",
        "",
        fallback or "",
        flags=re.I,
    )
    clean = re.sub(r"[^a-zA-Z0-9\u0600-\u06FF\s\.\-\+]", " ", clean)
    clean = re.sub(r"\s+", " ", clean).strip()
    if len(clean) >= 3:
        return clean[:26].title(), [clean.lower()]
    return "General Tools", ["tools", "activation"]


def classify_item(title: str, snippet: str, labeled_codes: list[dict]) -> str:
    combined = f"{title} {snippet}".lower()
    if any(k in combined for k in ("irm ", "iwr ", "powershell", "script", ".cmd", ".bat", "slmgr", "ospp", "curl ", "mas")):
        return "script"
    if labeled_codes:
        return "key"
    return "guide"


def make_item_id(source: str, url: str) -> str:
    h = hashlib.sha1(f"{source}|{url}".encode("utf-8", errors="ignore")).hexdigest()[:12]
    return f"kf_{h}"


def clean_snippet(text: str, max_len: int = 240) -> str:
    txt = strip_html(text)
    return txt[:max_len] + ("..." if len(txt) > max_len else "")


def _enqueue_discovered_repos(text: str):
    if not text:
        return
    for slug in GH_REPO_LINK_RX.findall(text):
        slug = slug.rstrip(".,);\"'").replace(".git", "")
        if slug.count("/") != 1:
            continue
        owner, name = slug.split("/", 1)
        if owner.lower() in ("topics", "orgs", "features", "marketplace", "settings", "sponsors"):
            continue
        if slug not in _VISITED_REPOS and slug not in _FRONTIER_REPOS and len(_FRONTIER_REPOS) < 250:
            _FRONTIER_REPOS.append(slug)


def fetch_microsoft_official_kms() -> list[dict]:
    sources = [
        ("Windows 11 / 10 / Server — Official KMS Client Keys (GVLK)", "Windows", "https://learn.microsoft.com/en-us/windows-server/get-started/kms-client-activation-keys"),
        ("Microsoft Office LTSC 2024 / 2021 / 2019 — Official GVLK Keys", "Microsoft Office", "https://learn.microsoft.com/en-us/deployoffice/vlactivation/gvlks"),
    ]
    results = []
    now = utc_now_iso()
    for title, prog, url in sources:
        raw_html = http_get_text(url, timeout=20, max_bytes=350000)
        labeled = extract_labeled_codes(raw_html, is_html=True)
        if labeled:
            _, aliases = detect_program_group(prog, prog)
            results.append({
                "id": make_item_id("Microsoft", url),
                "program": prog,
                "aliases": aliases,
                "category": "key",
                "title": title,
                "extractedCodes": [x["code"] for x in labeled],
                "labeledCodes": labeled,
                "snippet": f"Extracted {len(labeled)} official labeled KMS keys directly from Microsoft Learn tables.",
                "source": "Microsoft Docs",
                "url": url,
                "stars": 99999,
                "checkedAt": now,
            })
    return results


def inspect_single_github_repo(full_name: str, gh_token: str = "", fallback_query: str = "", repo_obj: dict | None = None) -> dict | None:
    """فحص عميق لمستودع GitHub: يقرأ README + يفحص شجرة الملفات الداخلية لاستخراج الأكواد من .txt/.md/.key/.cmd"""
    if not full_name:
        return None
    _VISITED_REPOS.add(full_name)
    headers = {"Accept": "application/vnd.github+json"}
    if gh_token:
        headers["Authorization"] = f"Bearer {gh_token}"

    if not repo_obj:
        repo_obj = http_get_json(f"https://api.github.com/repos/{full_name}", headers=headers)
        if not isinstance(repo_obj, dict) or not repo_obj.get("html_url"):
            return None

    desc = repo_obj.get("description") or ""
    html_url = repo_obj.get("html_url") or f"https://github.com/{full_name}"
    br = repo_obj.get("default_branch") or "main"
    stars = int(repo_obj.get("stargazers_count") or 0)

    # 1) قراءة README
    raw_headers = {"Authorization": f"Bearer {gh_token}"} if gh_token else {}
    readme_txt = http_get_text(f"https://raw.githubusercontent.com/{full_name}/{br}/README.md", headers=raw_headers, timeout=12, max_bytes=80000)
    if not readme_txt and br != "master":
        readme_txt = http_get_text(f"https://raw.githubusercontent.com/{full_name}/master/README.md", headers=raw_headers, timeout=12, max_bytes=80000)

    _enqueue_discovered_repos(readme_txt)
    combined_txt = f"{full_name}\n{desc}\n{readme_txt}"

    # 2) فحص شجرة ملفات المستودع للعثور على ملفات الأكواد الداخلية
    tree_data = http_get_json(f"https://api.github.com/repos/{full_name}/git/trees/{br}?recursive=1", headers=headers, timeout=12)
    extra_files_scanned = 0
    if isinstance(tree_data, dict):
        blobs = [t for t in (tree_data.get("tree") or []) if t.get("type") == "blob"]
        candidates = []
        for b in blobs:
            p = b.get("path") or ""
            low_p = p.lower()
            if low_p == "readme.md":
                continue
            if low_p.endswith((".txt", ".md", ".key", ".cmd", ".ps1", ".reg")) and INTERESTING_FILE_RX.search(low_p):
                if int(b.get("size") or 0) <= 120000:
                    candidates.append(p)
        for path in candidates[:4]:
            file_txt = http_get_text(
                f"https://raw.githubusercontent.com/{full_name}/{br}/{urllib.parse.quote(path)}",
                headers=raw_headers,
                timeout=10,
                max_bytes=70000,
            )
            if file_txt:
                combined_txt += f"\n--- {path} ---\n{file_txt}"
                extra_files_scanned += 1

    labeled = extract_labeled_codes(combined_txt, is_html=False)
    cat = classify_item(full_name, f"{desc} {readme_txt[:900]}", labeled)
    if not labeled and cat != "script" and stars < 25:
        return None

    prog, aliases = detect_program_group(f"{full_name} {desc}", fallback_query or full_name)
    return {
        "id": make_item_id("GitHub", html_url),
        "program": prog,
        "aliases": aliases,
        "category": cat,
        "title": full_name,
        "extractedCodes": [x["code"] for x in labeled],
        "labeledCodes": labeled,
        "snippet": clean_snippet(desc or f"Deep-scanned {1 + extra_files_scanned} files inside {full_name}."),
        "source": f"GitHub (Deep +{extra_files_scanned})" if extra_files_scanned else "GitHub (README)",
        "url": html_url,
        "stars": stars,
        "checkedAt": utc_now_iso(),
    }


def fetch_github_repos_deep(query: str, gh_token: str = "", limit: int = 5, page: int = 1) -> list[dict]:
    q = urllib.parse.quote_plus(query)
    url = f"https://api.github.com/search/repositories?q={q}&sort=stars&order=desc&per_page={limit}&page={page}"
    headers = {"Accept": "application/vnd.github+json"}
    if gh_token:
        headers["Authorization"] = f"Bearer {gh_token}"
    data = http_get_json(url, headers=headers)
    if not isinstance(data, dict):
        return []
    results = []
    for repo in data.get("items") or []:
        full_name = repo.get("full_name") or ""
        item = inspect_single_github_repo(full_name, gh_token=gh_token, fallback_query=query, repo_obj=repo)
        if item:
            results.append(item)
        time.sleep(0.15)
    return results


def fetch_github_code_files(query: str, gh_token: str = "", limit: int = 5, page: int = 1) -> list[dict]:
    if not gh_token:
        return []
    q = urllib.parse.quote_plus(f"{query} extension:txt OR extension:md OR extension:key")
    url = f"https://api.github.com/search/code?q={q}&per_page={limit}&page={page}"
    headers = {"Accept": "application/vnd.github+json", "Authorization": f"Bearer {gh_token}"}
    data = http_get_json(url, headers=headers)
    if not isinstance(data, dict):
        return []
    results = []
    now = utc_now_iso()
    for item in data.get("items") or []:
        html_url = item.get("html_url") or ""
        repo = item.get("repository") or {}
        full_name = repo.get("full_name") or ""
        path = item.get("path") or ""
        if not html_url or not full_name or not path:
            continue
        raw_url = html_url.replace("https://github.com/", "https://raw.githubusercontent.com/").replace("/blob/", "/")
        txt = http_get_text(raw_url, headers={"Authorization": f"Bearer {gh_token}"}, timeout=12, max_bytes=90000)
        labeled = extract_labeled_codes(txt, is_html=False)
        if not labeled:
            continue
        prog, aliases = detect_program_group(f"{full_name} {path}", query)
        results.append({
            "id": make_item_id("GitHubCode", html_url),
            "program": prog,
            "aliases": aliases,
            "category": classify_item(path, txt[:600], labeled),
            "title": f"{full_name} / {path}",
            "extractedCodes": [x["code"] for x in labeled],
            "labeledCodes": labeled,
            "snippet": f"Extracted {len(labeled)} labeled keys/commands directly from {path}.",
            "source": "GitHub (Code File)",
            "url": html_url,
            "stars": 500 + len(labeled),
            "checkedAt": now,
        })
    return results


def fetch_web_duckduckgo(query: str, limit: int = 4) -> list[dict]:
    q = urllib.parse.quote_plus(query)
    ddg_html = http_get_text(f"https://html.duckduckgo.com/html/?q={q}", timeout=15, max_bytes=160000)
    if not ddg_html:
        return []
    links = re.findall(r'class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', ddg_html, re.IGNORECASE | re.DOTALL)
    results = []
    now = utc_now_iso()
    checked = 0
    for raw_href, raw_title in links:
        if checked >= limit:
            break
        href = html.unescape(raw_href)
        if "uddg=" in href:
            m = re.search(r"uddg=([^&]+)", href)
            if m:
                href = urllib.parse.unquote(m.group(1))
        if not href.startswith("http"):
            continue
        checked += 1
        page_txt = http_get_text(href, timeout=10, max_bytes=110000)
        _enqueue_discovered_repos(page_txt)
        labeled = extract_labeled_codes(page_txt, is_html=True)
        if not labeled:
            continue
        title = clean_snippet(raw_title, 120)
        prog, aliases = detect_program_group(f"{title} {query}", query)
        results.append({
            "id": make_item_id("Web", href),
            "program": prog,
            "aliases": aliases,
            "category": classify_item(title, page_txt[:600], labeled),
            "title": title or href,
            "extractedCodes": [x["code"] for x in labeled],
            "labeledCodes": labeled,
            "snippet": f"Crawled {len(labeled)} real keys/commands directly from open web page.",
            "source": "Web Crawl",
            "url": href,
            "stars": 200 + len(labeled),
            "checkedAt": now,
        })
    return results


def collect_batch(queries: list[str], gh_token: str = "", existing_items: list[dict] | None = None, page: int = 1, include_ms: bool = False) -> dict:
    collected: dict[str, dict] = {}
    for old in existing_items or []:
        if not isinstance(old, dict) or not old.get("id") or not old.get("url"):
            continue
        # تنظيف أي صفحات قديمة فارغة (مثل صفحات ISO بدون أكواد من v1)
        if old.get("source") == "Archive.org" and not (old.get("extractedCodes") or []):
            continue
        # ضمان وجود labeledCodes للنتائج القديمة
        if "labeledCodes" not in old:
            old["labeledCodes"] = [{"label": "", "code": c} for c in (old.get("extractedCodes") or [])]
        collected[old["id"]] = old

    if include_ms or not collected:
        for item in fetch_microsoft_official_kms():
            collected[item["id"]] = item

    # زحف الاستعلامات الدوّارة
    for q in queries:
        for item in fetch_github_repos_deep(q, gh_token=gh_token, limit=4, page=page):
            collected[item["id"]] = item
        time.sleep(0.25)
        for item in fetch_github_code_files(q, gh_token=gh_token, limit=4, page=page):
            collected[item["id"]] = item
        time.sleep(0.25)
        for item in fetch_web_duckduckgo(q, limit=3):
            collected[item["id"]] = item
        time.sleep(0.25)

    # زحف ذاتي للمستودعات المكتشفة تلقائياً من الروابط الداخلية (Frontier Expansion)
    frontier_batch = []
    while _FRONTIER_REPOS and len(frontier_batch) < 3:
        cand = _FRONTIER_REPOS.pop(0)
        if cand not in _VISITED_REPOS:
            frontier_batch.append(cand)
    for slug in frontier_batch:
        item = inspect_single_github_repo(slug, gh_token=gh_token)
        if item:
            collected[item["id"]] = item
        time.sleep(0.2)

    items_list = sorted(
        collected.values(),
        key=lambda x: (len(x.get("extractedCodes") or []), int(x.get("stars") or 0)),
        reverse=True,
    )[:MAX_ITEMS_VAULT]

    total_codes = sum(len(x.get("extractedCodes") or []) for x in items_list)
    programs_found = sorted({x.get("program") or "General Tools" for x in items_list})
    _BG_STATE["frontierSize"] = len(_FRONTIER_REPOS)

    return {
        "schemaVersion": "4.0.0",
        "appId": APP_ID,
        "updatedAt": utc_now_iso(),
        "crawlCycle": _BG_STATE["cycleCount"] + 1,
        "frontierQueueSize": len(_FRONTIER_REPOS),
        "sourcesScanned": ["Microsoft Docs (GVLK)", "GitHub (Deep Tree & README)", "GitHub (Code Files)", "Web Crawl"],
        "totalItems": len(items_list),
        "totalCodes": total_codes,
        "programs": programs_found,
        "items": items_list,
    }


def standalone_github_upsert(token: str, repo: str, path_in_repo: str, content_bytes: bytes, commit_msg: str) -> dict:
    api_url = f"https://api.github.com/repos/{repo}/contents/{path_in_repo}"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "User-Agent": USER_AGENT,
        "Content-Type": "application/json",
    }
    sha = None
    existing = http_get_json(api_url, headers=headers)
    if isinstance(existing, dict) and existing.get("sha"):
        sha = existing["sha"]
    payload = {
        "message": commit_msg,
        "content": base64.b64encode(content_bytes).decode("ascii"),
        "branch": "main",
    }
    if sha:
        payload["sha"] = sha
    req = urllib.request.Request(api_url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="PUT")
    with urllib.request.urlopen(req, timeout=25) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def _discover_cc_credentials(cc) -> tuple[str, str, str]:
    """كشف ذكي متعدد المسارات لتوكن ومستودع GitHub من مركز التحكم حتى لا يتوقف المحرك بصمت"""
    token = ""
    repo = DEFAULT_REPO
    src = "none"

    # 1) فحص دوال وخصائص cc القياسية والمحتملة
    for fn_name in ("get_github_token", "github_token", "get_token"):
        attr = getattr(cc, fn_name, None)
        val = attr() if callable(attr) else attr
        if isinstance(val, str) and val.strip():
            token = val.strip()
            src = f"cc.{fn_name}"
            break

    # 2) فحص قاموس الإعدادات داخل cc
    if not token:
        for cfg_name in ("load_config", "get_config", "CONFIG", "config", "settings", "STATE"):
            attr = getattr(cc, cfg_name, None)
            cfg = attr() if callable(attr) else attr
            if isinstance(cfg, dict):
                for k in ("github_token", "gh_token", "token", "GITHUB_TOKEN"):
                    v = cfg.get(k)
                    if isinstance(v, str) and v.strip():
                        token = v.strip()
                        src = f"cc.{cfg_name}[{k}]"
                        break
                r_val = cfg.get("github_repo") or cfg.get("repo") or cfg.get("GITHUB_REPO")
                if isinstance(r_val, str) and "/" in r_val:
                    repo = r_val.strip()
            if token:
                break

    # 3) فحص متغيرات البيئة
    if not token:
        env_t = os.environ.get("GITHUB_TOKEN", "").strip() or os.environ.get("GH_TOKEN", "").strip()
        if env_t:
            token = env_t
            src = "env"

    # 4) فحص ملفات الإعدادات المحلية لمركز التحكم
    if not token:
        base_dirs = [os.getcwd(), os.path.dirname(os.path.abspath(__file__)), os.path.dirname(os.path.dirname(os.path.abspath(__file__)))]
        for d in dict.fromkeys(base_dirs):
            for fname in ("a2g_config.json", "config.json", "settings.json", "cc_config.json"):
                fp = os.path.join(d, fname)
                if os.path.isfile(fp):
                    try:
                        with open(fp, "r", encoding="utf-8") as f:
                            cfg = json.load(f)
                        if isinstance(cfg, dict):
                            for k in ("github_token", "gh_token", "token", "GITHUB_TOKEN"):
                                v = cfg.get(k)
                                if isinstance(v, str) and v.strip():
                                    token = v.strip()
                                    src = f"file:{fname}"
                                    break
                            r_val = cfg.get("github_repo") or cfg.get("repo")
                            if isinstance(r_val, str) and "/" in r_val:
                                repo = r_val.strip()
                    except Exception:
                        pass
                if token:
                    break
            if token:
                break

    for r_fn in ("get_github_repo", "github_repo"):
        attr = getattr(cc, r_fn, None)
        val = attr() if callable(attr) else attr
        if isinstance(val, str) and "/" in val:
            repo = val.strip()
            break

    return token, repo, src


def register_plugin(cc) -> dict:
    """نقطة الدخول القياسية لإضافة A2G Control Center v4.0.0 مع زحف عميق مستمر"""

    def _load_existing_items(token: str, repo: str) -> list[dict]:
        try:
            if hasattr(cc, "github_get_bytes") and token:
                raw = cc.github_get_bytes(token, repo, DATA_PATH_IN_REPO)
                if raw:
                    parsed = json.loads(raw.decode("utf-8", errors="replace"))
                    return parsed.get("items") or []
        except Exception:
            pass
        # بديل مباشر من raw.githubusercontent
        raw_txt = http_get_text(f"https://raw.githubusercontent.com/{repo}/main/{DATA_PATH_IN_REPO}", timeout=12, max_bytes=2000000)
        if raw_txt:
            try:
                return (json.loads(raw_txt) or {}).get("items") or []
            except Exception:
                pass
        return []

    def _next_rotating_batch() -> tuple[list[str], int]:
        start = _BG_STATE["cursor"]
        batch = [DISCOVERY_POOL[(start + i) % len(DISCOVERY_POOL)] for i in range(BATCH_SIZE)]
        new_cursor = start + BATCH_SIZE
        page = _BG_STATE["page"]
        if new_cursor >= len(DISCOVERY_POOL):
            new_cursor = 0
            page = (page % 10) + 1
        _BG_STATE["cursor"] = new_cursor
        _BG_STATE["page"] = page
        return batch, page

    def _run_sync_job(queries: list[str] | None = None, trigger: str = "manual") -> dict:
        if not _SYNC_LOCK.acquire(blocking=False):
            return {"ok": False, "error": "عملية زحف عميق جارية بالفعل في الخلفية."}
        try:
            _BG_STATE["running"] = True
            token, repo, token_src = _discover_cc_credentials(cc)
            _BG_STATE["tokenSource"] = token_src
            if not token:
                _BG_STATE["lastStatus"] = "⚠️ لم يتم العثور على GitHub Token — اضبطه في إعدادات مركز التحكم"
                return {"ok": False, "error": "GitHub Token غير مضبوط في مركز التحكم.", "tokenSource": token_src}

            batch, page = (queries, 1) if queries else _next_rotating_batch()
            _BG_STATE["lastStatus"] = f"⏳ زحف عميق (دورة #{_BG_STATE['cycleCount']+1} | صفحة {page} | قائمة التوسع: {len(_FRONTIER_REPOS)})..."

            existing = _load_existing_items(token, repo)
            payload = collect_batch(
                queries=batch,
                gh_token=token,
                existing_items=existing,
                page=page,
                include_ms=(_BG_STATE["cycleCount"] == 0),
            )
            content_bytes = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
            commit_msg = f"[Keysfinder v4] {trigger} cycle#{_BG_STATE['cycleCount']+1}: {payload['totalItems']} items / {payload['totalCodes']} codes"
            if hasattr(cc, "github_upsert_file"):
                cc.github_upsert_file(token, repo, DATA_PATH_IN_REPO, content_bytes, commit_msg)
            else:
                standalone_github_upsert(token, repo, DATA_PATH_IN_REPO, content_bytes, commit_msg)

            _BG_STATE["cycleCount"] += 1
            _BG_STATE["lastRunAt"] = payload["updatedAt"]
            _BG_STATE["lastTotalItems"] = payload["totalItems"]
            _BG_STATE["lastTotalCodes"] = payload["totalCodes"]
            _BG_STATE["lastStatus"] = (
                f"✅ دورة #{_BG_STATE['cycleCount']} اكتملت ({token_src}): "
                f"{payload['totalItems']} مصدر / {payload['totalCodes']} كود | توسع ذاتي: {len(_FRONTIER_REPOS)}"
            )
            return {
                "ok": True,
                "cycle": _BG_STATE["cycleCount"],
                "page": page,
                "tokenSource": token_src,
                "batch": batch,
                "totalItems": payload["totalItems"],
                "totalCodes": payload["totalCodes"],
                "frontierSize": len(_FRONTIER_REPOS),
                "updatedAt": payload["updatedAt"],
            }
        except Exception as exc:
            _BG_STATE["lastStatus"] = f"❌ خطأ: {exc}"
            return {"ok": False, "error": str(exc)}
        finally:
            _BG_STATE["running"] = False
            _SYNC_LOCK.release()

    def _background_daemon():
        time.sleep(AUTO_START_DELAY_SEC)
        while True:
            if _BG_STATE["autoEnabled"]:
                _run_sync_job(queries=None, trigger="auto-deep")
            time.sleep(BATCH_INTERVAL_SEC)

    if not _BG_STATE["threadStarted"]:
        _BG_STATE["threadStarted"] = True
        threading.Thread(target=_background_daemon, name="KeysfinderDeepV4", daemon=True).start()

    panel_html = """
    <div style="padding:14px;background:#0d1b2a;color:#e2e8f0;border-radius:12px;border:1px solid #334155;">
      <h3 style="margin:0 0 6px 0;">🔑 Keysfinder Deep Crawler Engine (v4.0.0)</h3>
      <p style="margin:0 0 10px 0;font-size:13px;color:#94a3b8;">
        زحف عميق ذاتي التوسع كل دقيقتين ونصف: يقرأ جداول Microsoft الرسمية + شجرة ملفات مستودعات GitHub + ملفات الكود + زحف ويب عام + توسع تلقائي عبر الروابط الداخلية ويرفع إلى <code>apps/a2g-keysfinder/data/data.json</code>.
      </p>
      <div id="kfBgBanner" style="padding:8px 10px;border-radius:8px;background:#1e293b;border:1px solid #38bdf8;font-size:12px;margin-bottom:10px;">
        ⏳ جاري قراءة حالة المحرك...
      </div>
      <textarea id="kfQueries" rows="2" style="width:100%;padding:8px;border-radius:8px;background:#1b263b;color:#fff;border:1px solid #475569;box-sizing:border-box;" placeholder="استعلامات إضافية اختيارية (سطر لكل برنامج) أو اتركه فارغاً للدورة التلقائية التالية"></textarea>
      <div style="margin-top:10px;display:flex;gap:8px;flex-wrap:wrap;">
        <button id="kfRunSyncBtn" style="padding:8px 14px;border-radius:8px;border:none;background:#2563eb;color:#fff;cursor:pointer;font-weight:bold;">
          🚀 تشغيل دورة زحف عميق الآن
        </button>
        <button id="kfToggleAutoBtn" style="padding:8px 14px;border-radius:8px;border:1px solid #22c55e;background:#14532d;color:#fff;cursor:pointer;">
          ⚡ الزحف المستمر: مفعّل
        </button>
        <button id="kfStatusBtn" style="padding:8px 14px;border-radius:8px;border:1px solid #475569;background:#1e293b;color:#e2e8f0;cursor:pointer;">
          📊 تحديث الحالة
        </button>
      </div>
      <pre id="kfLog" style="margin-top:12px;padding:10px;background:#020617;color:#38bdf8;border-radius:8px;font-size:12px;max-height:230px;overflow:auto;white-space:pre-wrap;"></pre>
    </div>
    <script>
      (function(){
        const logEl = document.getElementById('kfLog');
        const banner = document.getElementById('kfBgBanner');
        const btnRun = document.getElementById('kfRunSyncBtn');
        const btnStat = document.getElementById('kfStatusBtn');
        const btnToggle = document.getElementById('kfToggleAutoBtn');

        async function loadStatus(){
          try{
            const r = await fetch('/api/plugin/keysfinder/status');
            const d = await r.json();
            banner.textContent = (d.bg && d.bg.lastStatus) ? d.bg.lastStatus : 'جاهز';
            if(btnToggle && d.bg){
              btnToggle.textContent = d.bg.autoEnabled ? '⚡ الزحف المستمر: مفعّل' : '⏸️ الزحف المستمر: متوقف';
            }
            logEl.textContent = JSON.stringify(d, null, 2);
          }catch(e){ banner.textContent = '❌ ' + e.message; }
        }
        if(btnRun){
          btnRun.onclick = async () => {
            logEl.textContent = '⏳ جاري الزحف العميق والرفع إلى GitHub...';
            const rawQ = (document.getElementById('kfQueries').value || '').split('\\n').map(s=>s.trim()).filter(Boolean);
            try{
              const r = await fetch('/api/plugin/keysfinder/sync', {
                method:'POST',
                headers:{'Content-Type':'application/json'},
                body: JSON.stringify({queries: rawQ})
              });
              const d = await r.json();
              logEl.textContent = JSON.stringify(d, null, 2);
              loadStatus();
            }catch(e){ logEl.textContent = '❌ ' + e.message; }
          };
        }
        if(btnToggle){
          btnToggle.onclick = async () => {
            await fetch('/api/plugin/keysfinder/toggle-auto', {method:'POST', headers:{'Content-Type':'application/json'}, body:'{}'});
            loadStatus();
          };
        }
        if(btnStat) btnStat.onclick = loadStatus;
        loadStatus();
      })();
    </script>
    """

    def handle_get(subpath: str, qs: dict):
        if subpath in ("status", "", "/"):
            return {"ok": True, "plugin": PLUGIN_ID, "version": PLUGIN_VERSION, "dataPath": DATA_PATH_IN_REPO, "bg": dict(_BG_STATE)}
        return {"ok": False, "error": f"Unknown GET subpath: {subpath}"}

    def handle_post(subpath: str, body: dict):
        if subpath == "sync":
            queries = body.get("queries") if isinstance(body, dict) else None
            return _run_sync_job(queries=queries or None, trigger="manual")
        if subpath == "toggle-auto":
            _BG_STATE["autoEnabled"] = not _BG_STATE["autoEnabled"]
            return {"ok": True, "autoEnabled": _BG_STATE["autoEnabled"]}
        return {"ok": False, "error": f"Unknown POST subpath: {subpath}"}

    return {
        "id": PLUGIN_ID,
        "meta": {"id": PLUGIN_ID, "version": PLUGIN_VERSION, "title": "Keysfinder Deep Crawler v4", "html": panel_html, "script_url": ""},
        "handle_get": handle_get,
        "handle_post": handle_post,
    }


def main():
    if "--sync" in sys.argv:
        gh_token = os.environ.get("GITHUB_TOKEN", "").strip()
        repo = os.environ.get("GITHUB_REPOSITORY", DEFAULT_REPO).strip() or DEFAULT_REPO
        out_path = os.path.join(os.getcwd(), DATA_PATH_IN_REPO)
        existing = []
        if os.path.isfile(out_path):
            try:
                with open(out_path, "r", encoding="utf-8") as f:
                    existing = (json.load(f) or {}).get("items") or []
            except Exception:
                existing = []
        # تدوير الاستعلامات حسب الساعة لكي تغطي GitHub Actions كل الخزان تلقائياً
        hour_slot = datetime.datetime.now(datetime.timezone.utc).hour % max(1, len(DISCOVERY_POOL) // 8)
        start = hour_slot * 8
        batch = DISCOVERY_POOL[start:start + 8] or DISCOVERY_POOL[:8]
        page = (datetime.datetime.now(datetime.timezone.utc).day % 5) + 1
        payload = collect_batch(queries=batch, gh_token=gh_token, existing_items=existing, page=page, include_ms=True)
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        print(f"[Keysfinder v4] Saved {payload['totalItems']} items ({payload['totalCodes']} codes) to {out_path}")
        if "--push" in sys.argv and gh_token:
            content_bytes = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
            standalone_github_upsert(gh_token, repo, DATA_PATH_IN_REPO, content_bytes, f"[Keysfinder v4] Cloud Crawl: {payload['totalItems']} items / {payload['totalCodes']} codes")
    else:
        print(f"A2G Plugin {PLUGIN_ID} v{PLUGIN_VERSION} ready. Use --sync for standalone crawl.")


if __name__ == "__main__":
    main()

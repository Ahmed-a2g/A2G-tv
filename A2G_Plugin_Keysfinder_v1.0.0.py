# -*- coding: utf-8 -*-
"""
A2G_Plugin_Keysfinder_v1.0.0.py
إضافة اختصاص Keysfinder لمنظومة A2G Control Center v4.0.0
- مكتبة بايثون القياسية فقط (Python Standard Library Only)
- تعمل كإضافة داخل A2G Control Center عبر register_plugin(cc)
- وتعمل أيضاً كسكربت مستقل عبر GitHub Actions (--sync) لتحديث apps/keysfinder/data/data.json
© Ahmed Salah Mezaal | A2G Store
"""

import base64
import datetime
import difflib
import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

PLUGIN_ID = "keysfinder"
PLUGIN_VERSION = "1.0.0"
DEFAULT_REPO = "Ahmed-a2g/A2G-tv"
DATA_PATH_IN_REPO = "apps/keysfinder/data/data.json"
USER_AGENT = "A2G-Keysfinder/1.0.0 (+https://a2g.website)"

# قاموس البرامج والمرادفات متعددة اللغات (AR / EN / DE)
PROGRAM_CATALOG = [
    {"name": "Windows 11", "aliases": ["ويندوز 11", "ويندوز", "win11", "windows", "window 11"]},
    {"name": "Windows 10", "aliases": ["ويندوز 10", "win10", "windows 10", "win 10"]},
    {"name": "Microsoft Office", "aliases": ["اوفيس", "أوفيس", "مايكروسوفت اوفيس", "office", "office 365", "office 2021", "office 2024", "offce"]},
    {"name": "Adobe Photoshop", "aliases": ["فوتوشوب", "ادوبي فوتوشوب", "photoshop", "ps", "fotoshop"]},
    {"name": "IDM", "aliases": ["انترنت داونلود مانجر", "داونلود مانجر", "internet download manager", "idm"]},
    {"name": "WinRAR", "aliases": ["وينرار", "ونرار", "winrar", "rar"]},
    {"name": "JetBrains", "aliases": ["جيت برينز", "intellij", "pycharm", "webstorm", "jetbrains"]},
    {"name": "VMware Workstation", "aliases": ["في ام وير", "vmware", "vm ware"]},
    {"name": "Visual Studio", "aliases": ["فيجوال ستوديو", "vs", "visual studio"]},
    {"name": "ESET NOD32", "aliases": ["ايست", "نود32", "eset", "nod32", "antivirus"]},
    {"name": "CCleaner", "aliases": ["سي كلينر", "ccleaner", "cleaner"]},
    {"name": "Malwarebytes", "aliases": ["مالوير بايتس", "malwarebytes", "mbam"]},
]

# أنماط استخراج المفاتيح والأكواد الحقيقية فقط
KEY_PATTERNS = [
    re.compile(r"\b[A-Z0-9]{5}-[A-Z0-9]{5}-[A-Z0-9]{5}-[A-Z0-9]{5}-[A-Z0-9]{5}\b"),
    re.compile(r"\b[A-Z0-9]{4}-[A-Z0-9]{4}-[A-Z0-9]{4}-[A-Z0-9]{4}\b"),
    re.compile(r"\b[A-Z0-9]{5}-[A-Z0-9]{5}-[A-Z0-9]{5}-[A-Z0-9]{5}\b"),
    re.compile(r"\birm\s+https?://[^\s|]+(?:\s*\|\s*iex)?\b", re.IGNORECASE),
    re.compile(r"\bslmgr(?:\.vbs)?\s+/(?:ipk|skms|ato)\s+[^\n\r;]+", re.IGNORECASE),
]

DEFAULT_QUERIES = [
    "Windows 11 KMS activation key",
    "Windows 10 generic key",
    "Microsoft Office KMS key",
    "Microsoft Activation Scripts",
    "WinRAR license key",
    "VMware Workstation license key",
    "Visual Studio product key",
    "JetBrains activation",
]


def utc_now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def http_get_json(url: str, headers: dict | None = None, timeout: int = 18) -> dict | list | None:
    req_headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw)
    except Exception:
        return None


def extract_codes(text: str) -> list[str]:
    if not text:
        return []
    found = []
    seen = set()
    for pat in KEY_PATTERNS:
        for m in pat.findall(text):
            val = m.strip()
            if len(val) < 12 or val.lower() in seen:
                continue
            # تجنب سلاسل وهمية متكررة مثل XXXXX-XXXXX...
            if re.fullmatch(r"([A-Z0-9])\1{4}(?:-\1{5}){3,4}", val, re.IGNORECASE):
                continue
            seen.add(val.lower())
            found.append(val)
            if len(found) >= 8:
                return found
    return found


def detect_program_and_aliases(text: str, fallback_query: str) -> tuple[str, list[str]]:
    low = (text or "").lower()
    for entry in PROGRAM_CATALOG:
        if entry["name"].lower() in low:
            return entry["name"], entry["aliases"]
        for al in entry["aliases"]:
            if al.lower() in low:
                return entry["name"], entry["aliases"]
    # مطابقة تقريبية مع الاستعلام
    q_low = (fallback_query or "").lower()
    all_names = [e["name"] for e in PROGRAM_CATALOG]
    matches = difflib.get_close_matches(q_low, [n.lower() for n in all_names], n=1, cutoff=0.55)
    if matches:
        for entry in PROGRAM_CATALOG:
            if entry["name"].lower() == matches[0]:
                return entry["name"], entry["aliases"]
    clean_prog = re.sub(r"\b(key|keys|activation|license|serial|kms|script|free)\b", "", fallback_query, flags=re.I).strip()
    return (clean_prog or fallback_query or "General Software"), []


def classify_item(title: str, snippet: str, codes: list[str]) -> str:
    combined = f"{title} {snippet}".lower()
    if any(k in combined for k in ("irm ", "powershell", "script", ".cmd", ".bat", "slmgr", "mas")):
        return "script"
    if codes:
        return "key"
    return "guide"


def make_item_id(source: str, url: str) -> str:
    h = hashlib.sha1(f"{source}|{url}".encode("utf-8", errors="ignore")).hexdigest()[:12]
    return f"kf_{h}"


def clean_snippet(text: str, max_len: int = 260) -> str:
    if not text:
        return ""
    txt = html.unescape(re.sub(r"\s+", " ", text)).strip()
    return txt[:max_len] + ("..." if len(txt) > max_len else "")


def fetch_github_repos(query: str, gh_token: str = "", limit: int = 4) -> list[dict]:
    q = urllib.parse.quote_plus(query)
    url = f"https://api.github.com/search/repositories?q={q}&sort=stars&order=desc&per_page={limit}"
    headers = {"Accept": "application/vnd.github+json"}
    if gh_token:
        headers["Authorization"] = f"Bearer {gh_token}"
    data = http_get_json(url, headers=headers)
    if not isinstance(data, dict):
        return []
    results = []
    now = utc_now_iso()
    for repo in data.get("items") or []:
        title = repo.get("full_name") or repo.get("name") or ""
        desc = repo.get("description") or ""
        html_url = repo.get("html_url") or ""
        if not html_url:
            continue
        codes = extract_codes(f"{title}\n{desc}")
        prog, aliases = detect_program_and_aliases(f"{title} {desc}", query)
        results.append({
            "id": make_item_id("GitHub", html_url),
            "program": prog,
            "aliases": aliases,
            "category": classify_item(title, desc, codes),
            "title": title,
            "extractedCodes": codes,
            "snippet": clean_snippet(desc or title),
            "source": "GitHub",
            "url": html_url,
            "stars": int(repo.get("stargazers_count") or 0),
            "checkedAt": now,
        })
    return results


def fetch_reddit(query: str, limit: int = 3) -> list[dict]:
    q = urllib.parse.quote_plus(query)
    url = f"https://www.reddit.com/search.json?q={q}&sort=relevance&limit={limit}"
    data = http_get_json(url)
    if not isinstance(data, dict):
        return []
    children = ((data.get("data") or {}).get("children")) or []
    results = []
    now = utc_now_iso()
    for ch in children:
        post = ch.get("data") or {}
        title = post.get("title") or ""
        body = post.get("selftext") or ""
        permalink = post.get("permalink") or ""
        if not permalink:
            continue
        full_url = f"https://www.reddit.com{permalink}"
        codes = extract_codes(f"{title}\n{body}")
        prog, aliases = detect_program_and_aliases(f"{title} {body}", query)
        results.append({
            "id": make_item_id("Reddit", full_url),
            "program": prog,
            "aliases": aliases,
            "category": classify_item(title, body, codes),
            "title": title,
            "extractedCodes": codes,
            "snippet": clean_snippet(body or title),
            "source": "Reddit",
            "url": full_url,
            "stars": int(post.get("ups") or 0),
            "checkedAt": now,
        })
    return results


def fetch_archive_org(query: str, limit: int = 3) -> list[dict]:
    q = urllib.parse.quote_plus(query)
    url = (
        f"https://archive.org/advancedsearch.php?q={q}"
        f"&fl[]=identifier&fl[]=title&fl[]=description&fl[]=downloads"
        f"&sort[]=downloads+desc&rows={limit}&page=1&output=json"
    )
    data = http_get_json(url)
    if not isinstance(data, dict):
        return []
    docs = ((data.get("response") or {}).get("docs")) or []
    results = []
    now = utc_now_iso()
    for doc in docs:
        ident = doc.get("identifier") or ""
        if not ident:
            continue
        title = doc.get("title") or ident
        if isinstance(title, list):
            title = " ".join(str(x) for x in title)
        desc = doc.get("description") or ""
        if isinstance(desc, list):
            desc = " ".join(str(x) for x in desc)
        full_url = f"https://archive.org/details/{urllib.parse.quote(ident)}"
        codes = extract_codes(f"{title}\n{desc}")
        prog, aliases = detect_program_and_aliases(f"{title} {desc}", query)
        results.append({
            "id": make_item_id("Archive.org", full_url),
            "program": prog,
            "aliases": aliases,
            "category": classify_item(title, desc, codes),
            "title": str(title),
            "extractedCodes": codes,
            "snippet": clean_snippet(str(desc) or str(title)),
            "source": "Archive.org",
            "url": full_url,
            "stars": int(doc.get("downloads") or 0),
            "checkedAt": now,
        })
    return results


def collect_all_data(queries: list[str] | None = None, gh_token: str = "") -> dict:
    active_queries = [q.strip() for q in (queries or DEFAULT_QUERIES) if q and q.strip()]
    collected: dict[str, dict] = {}
    for q in active_queries:
        for item in fetch_github_repos(q, gh_token=gh_token, limit=4):
            collected[item["id"]] = item
        time.sleep(0.4)
        for item in fetch_reddit(q, limit=3):
            collected[item["id"]] = item
        time.sleep(0.4)
        for item in fetch_archive_org(q, limit=2):
            collected[item["id"]] = item
        time.sleep(0.3)

    items_list = sorted(
        collected.values(),
        key=lambda x: (len(x.get("extractedCodes") or []), int(x.get("stars") or 0)),
        reverse=True,
    )
    return {
        "schemaVersion": "1.0.0",
        "appId": PLUGIN_ID,
        "updatedAt": utc_now_iso(),
        "sourcesScanned": ["GitHub", "Reddit", "Archive.org"],
        "totalItems": len(items_list),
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

    req = urllib.request.Request(
        api_url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="PUT",
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def register_plugin(cc) -> dict:
    """نقطة الدخول القياسية لإضافة A2G Control Center v4.0.0"""
    panel_html = """
    <div style="padding:14px;background:#0d1b2a;color:#e2e8f0;border-radius:12px;border:1px solid #334155;">
      <h3 style="margin:0 0 8px 0;">🔑 Keysfinder Auto-Collector (v1.0.0)</h3>
      <p style="margin:0 0 12px 0;font-size:13px;color:#94a3b8;">
        جمع وفحص الأكواد ومصادر التفعيل الحقيقية من GitHub وReddit وArchive.org ورفعها إلى apps/keysfinder/data/data.json
      </p>
      <textarea id="kfQueries" rows="3" style="width:100%;padding:8px;border-radius:8px;background:#1b263b;color:#fff;border:1px solid #475569;box-sizing:border-box;" placeholder="استعلامات مخصصة (سطر لكل برنامج) أو اتركه فارغاً للافتراضي"></textarea>
      <div style="margin-top:10px;display:flex;gap:8px;flex-wrap:wrap;">
        <button id="kfRunSyncBtn" style="padding:8px 14px;border-radius:8px;border:none;background:#2563eb;color:#fff;cursor:pointer;font-weight:bold;">
          🚀 فحص ورفع data.json إلى GitHub
        </button>
        <button id="kfStatusBtn" style="padding:8px 14px;border-radius:8px;border:1px solid #475569;background:#1e293b;color:#e2e8f0;cursor:pointer;">
          📊 فحص حالة data.json
        </button>
      </div>
      <pre id="kfLog" style="margin-top:12px;padding:10px;background:#020617;color:#38bdf8;border-radius:8px;font-size:12px;max-height:220px;overflow:auto;white-space:pre-wrap;"></pre>
    </div>
    <script>
      (function(){
        const logEl = document.getElementById('kfLog');
        const btnRun = document.getElementById('kfRunSyncBtn');
        const btnStat = document.getElementById('kfStatusBtn');
        if(btnRun){
          btnRun.onclick = async () => {
            logEl.textContent = '⏳ جاري الجمع والفحص والرفع...';
            const rawQ = (document.getElementById('kfQueries').value || '').split('\\n').map(s=>s.trim()).filter(Boolean);
            try{
              const r = await fetch('/api/plugin/keysfinder/sync', {
                method:'POST',
                headers:{'Content-Type':'application/json'},
                body: JSON.stringify({queries: rawQ})
              });
              const d = await r.json();
              logEl.textContent = JSON.stringify(d, null, 2);
            }catch(e){ logEl.textContent = '❌ ' + e.message; }
          };
        }
        if(btnStat){
          btnStat.onclick = async () => {
            logEl.textContent = '⏳ جاري قراءة الحالة...';
            try{
              const r = await fetch('/api/plugin/keysfinder/status');
              const d = await r.json();
              logEl.textContent = JSON.stringify(d, null, 2);
            }catch(e){ logEl.textContent = '❌ ' + e.message; }
          };
        }
      })();
    </script>
    """

    def _get_repo_and_token():
        token = getattr(cc, "get_github_token", lambda: "")() or os.environ.get("GITHUB_TOKEN", "")
        repo = getattr(cc, "get_github_repo", lambda: DEFAULT_REPO)() or DEFAULT_REPO
        return token, repo

    def handle_get(subpath: str, qs: dict):
        if subpath in ("status", "", "/"):
            token, repo = _get_repo_and_token()
            if hasattr(cc, "github_get_bytes") and token:
                raw = cc.github_get_bytes(token, repo, DATA_PATH_IN_REPO)
                if raw:
                    try:
                        parsed = json.loads(raw.decode("utf-8", errors="replace"))
                        return {
                            "ok": True,
                            "updatedAt": parsed.get("updatedAt"),
                            "totalItems": parsed.get("totalItems", 0),
                            "sourcesScanned": parsed.get("sourcesScanned", []),
                        }
                    except Exception:
                        pass
            return {"ok": True, "plugin": PLUGIN_ID, "version": PLUGIN_VERSION, "dataPath": DATA_PATH_IN_REPO}
        return {"ok": False, "error": f"Unknown GET subpath: {subpath}"}

    def handle_post(subpath: str, body: dict):
        if subpath == "sync":
            token, repo = _get_repo_and_token()
            if not token:
                return {"ok": False, "error": "GitHub Token غير مضبوط في مركز التحكم."}
            queries = body.get("queries") if isinstance(body, dict) else None
            payload = collect_all_data(queries=queries or DEFAULT_QUERIES, gh_token=token)
            content_bytes = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
            commit_msg = f"[Keysfinder] Auto-sync {payload['totalItems']} items ({payload['updatedAt']})"
            if hasattr(cc, "github_upsert_file"):
                cc.github_upsert_file(token, repo, DATA_PATH_IN_REPO, content_bytes, commit_msg)
            else:
                standalone_github_upsert(token, repo, DATA_PATH_IN_REPO, content_bytes, commit_msg)
            return {
                "ok": True,
                "repo": repo,
                "path": DATA_PATH_IN_REPO,
                "totalItems": payload["totalItems"],
                "updatedAt": payload["updatedAt"],
            }
        return {"ok": False, "error": f"Unknown POST subpath: {subpath}"}

    return {
        "id": PLUGIN_ID,
        "meta": {
            "id": PLUGIN_ID,
            "version": PLUGIN_VERSION,
            "title": "Keysfinder Collector",
            "html": panel_html,
            "script_url": "",
        },
        "handle_get": handle_get,
        "handle_post": handle_post,
    }


def main():
    if "--sync" in sys.argv:
        gh_token = os.environ.get("GITHUB_TOKEN", "").strip()
        repo = os.environ.get("GITHUB_REPOSITORY", DEFAULT_REPO).strip() or DEFAULT_REPO
        payload = collect_all_data(queries=DEFAULT_QUERIES, gh_token=gh_token)
        out_path = os.path.join(os.getcwd(), DATA_PATH_IN_REPO)
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        print(f"[Keysfinder] Saved {payload['totalItems']} items to {out_path}")
        if "--push" in sys.argv and gh_token:
            content_bytes = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
            standalone_github_upsert(
                gh_token,
                repo,
                DATA_PATH_IN_REPO,
                content_bytes,
                f"[Keysfinder] Scheduled sync {payload['totalItems']} items",
            )
            print(f"[Keysfinder] Pushed to {repo}/{DATA_PATH_IN_REPO}")
    else:
        print(f"A2G Plugin {PLUGIN_ID} v{PLUGIN_VERSION} ready. Use --sync to run standalone.")


if __name__ == "__main__":
    main()

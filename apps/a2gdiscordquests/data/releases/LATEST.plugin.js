/**
 * @name A2GDiscordQuests
 * @author Ahmed Salah Mezaal | A2G World
 * @description مراقبة وإكمال مهمات ديسكورد وجمع Orbs تلقائياً مع إشعارات ويندوز وصوت (Alt+Q)
 * @version 2.1.0
 */
// A2G-META:{"appName":"A2G Discord Quests BD Plugin","appId":"a2g-discord-quests-bd","currentVersion":"2.1.0","appliedPatches":["p001"]}

module.exports = class A2GDiscordQuests {
  start() {
    this._stopped = false;
    this._onKeyDown = e => {
      if (e.altKey && e.key.toLowerCase() === "q") {
        e.preventDefault();
        window.__A2G_QUEST_HUD__?.toggleMinimize?.();
      }
    };
    window.addEventListener("keydown", this._onKeyDown);
    this._bootWithRetry(1);
  }

  stop() {
    this._stopped = true;
    clearTimeout(this._bootTimer);
    if (this._onKeyDown) window.removeEventListener("keydown", this._onKeyDown);
    if (window.__A2G_QUEST_HUD__?.destroy) window.__A2G_QUEST_HUD__.destroy();
  }

  async _bootWithRetry(attempt) {
    if (this._stopped) return;
    const ok = await this.initHud();
    if (!ok && attempt < 8 && !this._stopped) {
      this._bootTimer = setTimeout(() => this._bootWithRetry(attempt + 1), 3000);
    }
  }

  async initHud() {
    if (window.__A2G_QUEST_HUD__?.destroy) window.__A2G_QUEST_HUD__.destroy();
    if (typeof webpackChunkdiscord_app === "undefined") return false;

    const wpRequire = webpackChunkdiscord_app.push([[Symbol()], {}, r => r]);
    webpackChunkdiscord_app.pop();
    const mods = Object.values(wpRequire.c);

    /* @ANCHOR:JS_STATE */

    function findExports(pred) {
      const found = [];
      const seen = new Set();
      for (const m of mods) {
        const exp = m?.exports;
        if (!exp || (typeof exp !== "object" && typeof exp !== "function")) continue;
        const check = v => {
          if (!v || seen.has(v)) return;
          try {
            if (v.__a2g_nonexistent_prop__ !== undefined) return;
            if (pred(v)) { seen.add(v); found.push(v); }
          } catch {}
        };
        check(exp);
        try { for (const k of Object.keys(exp)) check(exp[k]); } catch {}
      }
      return found;
    }

    const bdStore = n => { try { return window.BdApi?.Webpack?.getStore?.(n) || null; } catch { return null; } };

    const RunningGameStore = bdStore("RunningGameStore") || findExports(x => typeof x.getRunningGames === "function" && typeof x.getGameForPID === "function")[0];
    const ApplicationStreamingStore = bdStore("ApplicationStreamingStore") || findExports(x => typeof x.getStreamerActiveStreamMetadata === "function")[0];
    const ChannelStore = bdStore("ChannelStore") || findExports(x => typeof x.getSortedPrivateChannels === "function")[0];
    const GuildChannelStore = bdStore("GuildChannelStore") || findExports(x => typeof x.getAllGuilds === "function" && typeof x.getChannels === "function")[0];
    const FluxDispatcher = findExports(x => typeof x.dispatch === "function" && typeof x.subscribe === "function" && typeof x.unsubscribe === "function" && (x._actionHandlers || x._subscriptions || typeof x.flushWaitQueue === "function"))[0];

    const apiCandidates = findExports(x => typeof x.get === "function" && typeof x.post === "function" && typeof x.put === "function" && typeof x.patch === "function" && typeof x.del === "function" && typeof x.getName !== "function");
    let api = null;
    for (const cand of apiCandidates) {
      try {
        const r = await cand.get({ url: "/quests/@me" });
        if (r?.body && Array.isArray(r.body.quests)) { api = cand; break; }
      } catch {}
    }

    if (!RunningGameStore || !FluxDispatcher || !api) return false;

    if (!window.__A2G_ORIG_STORES__) {
      window.__A2G_ORIG_STORES__ = {
        getRunningGames: RunningGameStore.getRunningGames,
        getGameForPID: RunningGameStore.getGameForPID,
        getStreamMeta: ApplicationStreamingStore?.getStreamerActiveStreamMetadata || null
      };
    }

    const ORIG = window.__A2G_ORIG_STORES__;
    const VERSION = "v2.1.0";
    const CFG_KEY = "a2g_quests_cfg_v21";
    const SUPPORTED = ["WATCH_VIDEO", "WATCH_VIDEO_ON_MOBILE", "PLAY_ON_DESKTOP", "PLAY_ACTIVITY", "STREAM_ON_DESKTOP"];

    const savedCfg = (() => {
      try { return JSON.parse(localStorage.getItem(CFG_KEY) || "{}"); } catch { return {}; }
    })();

    const state = {
      quests: [],
      selectedIds: new Set(),
      knownIds: new Set(),
      captchaIds: new Set(),
      failedIds: new Set(),
      running: false,
      stopRequested: false,
      autoEnroll: savedCfg.autoEnroll ?? true,
      autoClaim: savedCfg.autoClaim ?? true,
      autoWatch: savedCfg.autoWatch ?? true,
      watchMin: savedCfg.watchMin ?? 30,
      notifyOn: savedCfg.notifyOn ?? true,
      soundOn: savedCfg.soundOn ?? true,
      minimized: true,
      sessionOrbs: 0,
      nextScanAt: 0,
      activeBgQuestId: null,
      activeFakeGame: null,
      bgAbortFn: null,
      logs: []
    };

    const saveCfg = () => {
      try {
        localStorage.setItem(CFG_KEY, JSON.stringify({
          autoEnroll: state.autoEnroll,
          autoClaim: state.autoClaim,
          autoWatch: state.autoWatch,
          watchMin: state.watchMin,
          notifyOn: state.notifyOn,
          soundOn: state.soundOn,
          left: root.style.left,
          top: root.style.top
        }));
      } catch {}
    };

    const sleep = ms => new Promise(r => setTimeout(r, ms));

    function playTone(type = "done") {
      if (!state.soundOn) return;
      try {
        const ctx = new (window.AudioContext || window.webkitAudioContext)();
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.connect(gain); gain.connect(ctx.destination);
        osc.type = type === "warn" ? "triangle" : "sine";
        const freqs = { new: [520, 780], done: [640, 860], warn: [440, 340], all: [700, 1180] };
        const [f1, f2] = freqs[type] || freqs.done;
        osc.frequency.setValueAtTime(f1, ctx.currentTime);
        osc.frequency.exponentialRampToValueAtTime(f2, ctx.currentTime + 0.18);
        gain.gain.setValueAtTime(0.08, ctx.currentTime);
        gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.28);
        osc.start(); osc.stop(ctx.currentTime + 0.3);
      } catch {}
    }

    function notifyUser(title, body, type = "info") {
      if (!state.notifyOn) return;
      try {
        window.BdApi?.UI?.showToast?.(`${title}: ${body}`, { type: type === "warn" ? "warning" : type === "err" ? "error" : "success" });
      } catch {}
      showInAppToast(title, body, type);
      try {
        if ("Notification" in window) {
          if (Notification.permission === "granted") {
            new Notification(`A2G Quests — ${title}`, { body, silent: !state.soundOn });
          } else if (Notification.permission === "default") {
            Notification.requestPermission().then(p => {
              if (p === "granted") new Notification(`A2G Quests — ${title}`, { body, silent: !state.soundOn });
            });
          }
        }
      } catch {}
    }

    function restoreAllSpoofs() {
      try {
        RunningGameStore.getRunningGames = ORIG.getRunningGames;
        RunningGameStore.getGameForPID = ORIG.getGameForPID;
        if (state.activeFakeGame) {
          FluxDispatcher.dispatch({ type: "RUNNING_GAMES_CHANGE", removed: [state.activeFakeGame], added: [], games: [] });
          state.activeFakeGame = null;
        }
        if (ApplicationStreamingStore && ORIG.getStreamMeta) {
          ApplicationStreamingStore.getStreamerActiveStreamMetadata = ORIG.getStreamMeta;
        }
      } catch {}
    }

    async function safeApi(method, url, body = undefined) {
      for (let attempt = 0; attempt < 4; attempt++) {
        try {
          const res = await api[method](body !== undefined ? { url, body } : { url });
          return { ok: true, status: res?.status || 200, body: res?.body || {} };
        } catch (err) {
          const status = err?.status || err?.body?.code || 0;
          if (status === 429) {
            const waitSec = Math.ceil((err?.body?.retry_after || 5) + 1);
            addLog(`حد سرعة (429)، انتظار ${waitSec}s...`, "warn");
            await sleep(waitSec * 1000);
            continue;
          }
          return { ok: false, status, body: err?.body || { message: err?.message || "Error" } };
        }
      }
      return { ok: false, status: 429, body: { message: "Rate limited" } };
    }

    function extractOrbs(cfg) {
      for (const r of (cfg?.rewards_config?.rewards || [])) {
        if (typeof r.orb_quantity === "number" && r.orb_quantity > 0) return r.orb_quantity;
        const m = (r.messages?.name || r.name || "").match(/(\d+)\s*Orbs?/i);
        if (m) return parseInt(m[1], 10);
      }
      return 0;
    }

    function taskLabel(t) {
      if (t.includes("VIDEO")) return { text: "فيديو", cls: "vid" };
      if (t === "PLAY_ON_DESKTOP") return { text: "لعب PC", cls: "play" };
      if (t === "PLAY_ACTIVITY") return { text: "نشاط", cls: "act" };
      if (t === "STREAM_ON_DESKTOP") return { text: "بث", cls: "str" };
      return { text: "غير مدعوم", cls: "unk" };
    }

    function fmtSec(sec) {
      const s = Math.max(0, Math.floor(sec));
      return s < 60 ? `${s}s` : `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
    }

    function parseQuest(q) {
      const cfg = q.config || {};
      const tasks = (cfg.task_config_v2 || cfg.task_config || {}).tasks || {};
      const taskName = SUPPORTED.find(t => tasks[t]) || Object.keys(tasks)[0] || "UNKNOWN";
      const st = q.user_status || {};
      return {
        id: q.id,
        name: cfg.messages?.quest_name || cfg.application?.name || q.id,
        appId: cfg.application?.id || "",
        appName: cfg.application?.name || "Game",
        taskName,
        supported: SUPPORTED.includes(taskName),
        target: tasks[taskName]?.target || 0,
        progress: Math.floor(st.progress?.[taskName]?.value || 0),
        enrolledAt: st.enrolled_at || null,
        completed: Boolean(st.completed_at),
        claimed: Boolean(st.claimed_at),
        orbs: extractOrbs(cfg)
      };
    }

    const root = document.createElement("div");
    root.id = "a2g-quest-hud-root";
    root.className = "minimized";
    if (savedCfg.left) root.style.left = savedCfg.left;
    if (savedCfg.top) root.style.top = savedCfg.top;

    root.innerHTML = `
      <style>
        #a2g-quest-hud-root {
          position: fixed; top: 44px; left: 80px; z-index: 999999;
          width: 405px; max-width: 94vw; direction: rtl;
          font-family: "Segoe UI", Tahoma, system-ui, sans-serif;
          color: #f2f3f5; user-select: none;
        }
        .a2g-box { background: #111214; border: 1px solid #2b2d31; border-radius: 12px; box-shadow: 0 12px 36px rgba(0,0,0,0.65); overflow: hidden; }
        .a2g-hdr { background: linear-gradient(135deg, #1e1f22, #262833); padding: 10px 12px; display: flex; align-items: center; justify-content: space-between; cursor: move; border-bottom: 1px solid #2b2d31; }
        .a2g-brand { display: flex; align-items: center; gap: 7px; font-weight: 700; font-size: 13px; color: #fff; }
        #a2gAppVer { font-size: 10px; background: #5865f2; color: #fff; padding: 2px 6px; border-radius: 6px; font-weight: 700; }
        .a2g-win-btns button { width: 24px; height: 24px; border: none; border-radius: 6px; background: #2b2d31; color: #dbdee1; cursor: pointer; font-weight: 700; }
        .a2g-body { padding: 10px 12px; }
        .a2g-stats { display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; margin-bottom: 8px; }
        .a2g-stat { background: #1e1f22; border: 1px solid #2b2d31; border-radius: 8px; padding: 6px; text-align: center; }
        .a2g-stat small { display: block; font-size: 10px; color: #949ba4; }
        .a2g-stat strong { font-size: 13px; color: #fff; }
        .a2g-stat strong.orbs { color: #c084fc; }
        .a2g-toggles { display: grid; grid-template-columns: repeat(3, 1fr); gap: 5px; margin-bottom: 8px; background: #1a1b1e; padding: 7px 8px; border-radius: 8px; font-size: 11px; color: #dbdee1; }
        .a2g-toggles label { display: flex; align-items: center; gap: 4px; cursor: pointer; }
        .a2g-toggles input { accent-color: #5865f2; cursor: pointer; }
        .a2g-watch-row { display: flex; align-items: center; justify-content: space-between; gap: 6px; background: #1a1b1e; border: 1px solid #2b2d31; border-radius: 8px; padding: 6px 8px; margin-bottom: 8px; font-size: 11px; }
        .a2g-watch-row select { background: #2b2d31; color: #fff; border: none; border-radius: 5px; padding: 2px 6px; font-size: 11px; }
        .a2g-btns { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; margin-bottom: 8px; }
        .a2g-btn { border: none; border-radius: 7px; padding: 8px 6px; font-size: 12px; font-weight: 600; cursor: pointer; color: #fff; background: #5865f2; }
        .a2g-btn:disabled { opacity: 0.45; cursor: not-allowed; }
        .a2g-btn.green { background: #248046; } .a2g-btn.red { background: #da373c; } .a2g-btn.sec { background: #2b2d31; color: #dbdee1; } .a2g-btn.full { grid-column: span 2; }
        .a2g-list { max-height: 200px; overflow-y: auto; display: flex; flex-direction: column; gap: 6px; margin-bottom: 8px; }
        .a2g-card { background: #1e1f22; border: 1px solid #2b2d31; border-radius: 8px; padding: 7px 9px; }
        .a2g-card.active { border-color: #5865f2; background: #1d2030; }
        .a2g-card.done { border-color: #248046; opacity: 0.85; }
        .a2g-c-top { display: flex; align-items: center; justify-content: space-between; gap: 6px; margin-bottom: 4px; }
        .a2g-c-left { display: flex; align-items: center; gap: 6px; min-width: 0; }
        .a2g-c-name { font-size: 12px; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
        .a2g-pill { font-size: 10px; padding: 1px 6px; border-radius: 5px; font-weight: 700; white-space: nowrap; }
        .a2g-pill.vid { background: #24804633; color: #4ade80; } .a2g-pill.play { background: #5865f233; color: #93c5fd; }
        .a2g-pill.act { background: #a855f733; color: #d8b4fe; } .a2g-pill.str { background: #f59e0b33; color: #fcd34d; } .a2g-pill.unk { background: #3f4248; color: #949ba4; }
        .a2g-c-meta { display: flex; justify-content: space-between; font-size: 10px; color: #949ba4; margin-bottom: 4px; }
        .a2g-bar { height: 5px; background: #2b2d31; border-radius: 4px; overflow: hidden; }
        .a2g-bar > i { display: block; height: 100%; background: #5865f2; transition: width 0.3s; }
        .a2g-card.done .a2g-bar > i { background: #23a55a; }
        .a2g-logs { height: 85px; overflow-y: auto; background: #0b0c0e; border: 1px solid #232428; border-radius: 7px; padding: 6px 8px; font-size: 11px; line-height: 1.45; font-family: Consolas, monospace; user-select: text; }
        .a2g-log.ok { color: #4ade80; } .a2g-log.warn { color: #facc15; } .a2g-log.err { color: #f87171; } .a2g-log.info { color: #cbd5e1; }
        .a2g-ftr { display: flex; justify-content: space-between; align-items: center; font-size: 10px; color: #80848e; margin-top: 7px; padding-top: 5px; border-top: 1px solid #1e1f22; }
        .a2g-mini-pill { display: none; background: #1e1f22; border: 1px solid #5865f2; border-radius: 99px; padding: 6px 13px; cursor: pointer; align-items: center; gap: 8px; box-shadow: 0 8px 24px rgba(0,0,0,0.55); font-size: 12px; font-weight: 700; }
        .a2g-dot { width: 8px; height: 8px; border-radius: 50%; background: #4ade80; display: inline-block; }
        .a2g-dot.run { background: #facc15; box-shadow: 0 0 8px #facc15; }
        #a2g-quest-hud-root.minimized { width: auto; }
        #a2g-quest-hud-root.minimized .a2g-box { display: none; }
        #a2g-quest-hud-root.minimized .a2g-mini-pill { display: flex; }
        #a2g-toast-wrap { position: fixed; bottom: 20px; left: 20px; z-index: 1000000; display: flex; flex-direction: column; gap: 6px; direction: rtl; pointer-events: none; }
        .a2g-toast { background: #18191c; border: 1px solid #5865f2; border-right: 4px solid #5865f2; color: #fff; padding: 9px 12px; border-radius: 8px; font-size: 12px; box-shadow: 0 8px 20px rgba(0,0,0,0.5); max-width: 310px; }
        .a2g-toast.ok { border-color: #248046; } .a2g-toast.warn { border-color: #f0b232; } .a2g-toast.err { border-color: #da373c; }
        /* @ANCHOR:CSS */
      </style>

      <div class="a2g-mini-pill" id="a2gMiniPill" title="اضغط للفتح أو اسحب (Alt+Q)">
        <span class="a2g-dot" id="a2gMiniDot"></span>
        <span>A2G Quests</span>
        <span id="a2gMiniText" style="color:#93c5fd;">مراقب نشط</span>
      </div>

      <div class="a2g-box">
        <div class="a2g-hdr" id="a2gDragHandle">
          <div class="a2g-brand"><b>A2G Discord Quests</b><span id="a2gAppVer">${VERSION}</span></div>
          <div class="a2g-win-btns"><button id="a2gBtnMin" title="تصغير (Alt+Q)">—</button></div>
        </div>
        <div class="a2g-body">
          <div class="a2g-stats">
            <div class="a2g-stat"><small>المتاحة</small><strong id="a2gStTotal">0</strong></div>
            <div class="a2g-stat"><small>الحالة</small><strong id="a2gStState" style="color:#4ade80;">جاهز</strong></div>
            <div class="a2g-stat"><small>Orbs الجلسة</small><strong id="a2gStOrbs" class="orbs">+0</strong></div>
          </div>

          <div class="a2g-toggles">
            <label><input type="checkbox" id="a2gOptEnroll" ${state.autoEnroll ? "checked" : ""} /> قبول تلقائي</label>
            <label><input type="checkbox" id="a2gOptClaim" ${state.autoClaim ? "checked" : ""} /> جمع تلقائي</label>
            <label><input type="checkbox" id="a2gOptWatch" ${state.autoWatch ? "checked" : ""} /> إكمال تلقائي</label>
            <label><input type="checkbox" id="a2gOptNotify" ${state.notifyOn ? "checked" : ""} /> إشعارات</label>
            <label><input type="checkbox" id="a2gOptSound" ${state.soundOn ? "checked" : ""} /> صوت</label>
          </div>

          <div class="a2g-watch-row">
            <span>⏱ الفحص التلقائي كل:
              <select id="a2gWatchInterval">
                <option value="15" ${state.watchMin === 15 ? "selected" : ""}>15 دقيقة</option>
                <option value="30" ${state.watchMin === 30 ? "selected" : ""}>30 دقيقة</option>
                <option value="60" ${state.watchMin === 60 ? "selected" : ""}>60 دقيقة</option>
              </select>
            </span>
            <span id="a2gNextScan" style="color:#93c5fd;">الفحص القادم: --</span>
          </div>

          <div class="a2g-btns">
            <button id="a2gBtnStart" class="a2g-btn green">▶ تشغيل المحدد</button>
            <button id="a2gBtnStop" class="a2g-btn red" disabled>■ إيقاف واستعادة</button>
            <button id="a2gBtnSkip" class="a2g-btn sec" disabled>⏭ تخطي الحالية</button>
            <button id="a2gBtnRefresh" class="a2g-btn sec">↻ فحص الآن</button>
            <button id="a2gBtnClaimAll" class="a2g-btn full">✦ جمع كل الجوائز المكتملة (Claim Orbs)</button>
          </div>

          <!-- @ANCHOR:HTML_BODY -->
          <div class="a2g-list" id="a2gQuestList"></div>
          <div class="a2g-logs" id="a2gLogBox"></div>
          <!-- @ANCHOR:HTML_MODALS -->

          <div class="a2g-ftr">
            <span>© أحمد صلاح مزعل | A2G World</span>
            <span id="a2gSelectToggle" style="color:#93c5fd;cursor:pointer;">تحديد / إلغاء الكل</span>
          </div>
        </div>
      </div>
    `;
    document.body.appendChild(root);

    const toastWrap = document.createElement("div");
    toastWrap.id = "a2g-toast-wrap";
    document.body.appendChild(toastWrap);

    function showInAppToast(title, body, type = "info") {
      const el = document.createElement("div");
      el.className = `a2g-toast ${type}`;
      el.innerHTML = `<b>${title}</b><div style="color:#dbdee1;margin-top:2px;">${body}</div>`;
      toastWrap.appendChild(el);
      setTimeout(() => el.remove(), 5500);
    }

    const $ = id => root.querySelector(`#${id}`);

    let dragging = false, moved = false, startX = 0, startY = 0, offX = 0, offY = 0;
    const onMouseMove = e => {
      if (!dragging) return;
      if (Math.abs(e.clientX - startX) > 4 || Math.abs(e.clientY - startY) > 4) moved = true;
      root.style.left = `${Math.max(0, Math.min(window.innerWidth - 120, e.clientX - offX))}px`;
      root.style.top = `${Math.max(0, Math.min(window.innerHeight - 40, e.clientY - offY))}px`;
    };
    const onMouseUp = () => { if (dragging) { dragging = false; saveCfg(); } };
    const startDrag = e => {
      if (e.target.tagName === "BUTTON") return;
      dragging = true; moved = false; startX = e.clientX; startY = e.clientY;
      const r = root.getBoundingClientRect();
      offX = e.clientX - r.left; offY = e.clientY - r.top;
    };
    $("a2gDragHandle").addEventListener("mousedown", startDrag);
    $("a2gMiniPill").addEventListener("mousedown", startDrag);
    window.addEventListener("mousemove", onMouseMove);
    window.addEventListener("mouseup", onMouseUp);

    function addLog(msg, type = "info") {
      const t = new Date().toLocaleTimeString("en-GB", { hour12: false });
      state.logs.unshift({ t, msg, type });
      if (state.logs.length > 60) state.logs.length = 60;
      $("a2gLogBox").innerHTML = state.logs.map(l => `<div class="a2g-log ${l.type}">[${l.t}] ${l.msg}</div>`).join("");
    }

    function updateScanLabel() {
      if (!state.autoWatch) { $("a2gNextScan").textContent = "المراقب متوقف"; return; }
      if (state.running) { $("a2gNextScan").textContent = "جاري التنفيذ الآن..."; return; }
      const left = Math.max(0, Math.ceil((state.nextScanAt - Date.now()) / 1000));
      $("a2gNextScan").textContent = `الفحص القادم: ${fmtSec(left)}`;
    }

    function renderUI() {
      const actionable = state.quests.filter(q => !q.claimed && q.supported);
      $("a2gStTotal").textContent = actionable.length;
      $("a2gStOrbs").textContent = `+${state.sessionOrbs}`;
      $("a2gStState").textContent = state.running ? "يعمل..." : (state.autoWatch ? "يراقب" : "جاهز");
      $("a2gStState").style.color = state.running ? "#facc15" : "#4ade80";
      $("a2gBtnStart").disabled = state.running;
      $("a2gBtnStop").disabled = !state.running;
      $("a2gBtnSkip").disabled = !state.running || !state.activeBgQuestId;
      $("a2gMiniDot").className = `a2g-dot ${state.running ? "run" : ""}`;

      const activeQ = state.quests.find(q => q.id === state.activeBgQuestId);
      $("a2gMiniText").textContent = state.running
        ? (activeQ ? `${activeQ.name.slice(0, 12)} ${fmtSec(activeQ.progress)}/${fmtSec(activeQ.target)}` : "يعمل...")
        : (state.sessionOrbs ? `+${state.sessionOrbs} Orbs` : (state.autoWatch ? "مراقب نشط" : "Alt+Q"));

      updateScanLabel();

      const list = $("a2gQuestList");
      list.innerHTML = "";
      if (!state.quests.length) {
        list.innerHTML = `<div class="a2g-card" style="text-align:center;color:#949ba4;font-size:12px;">لا توجد مهمات جديدة حالياً — المراقب يفحص تلقائياً</div>`;
        return;
      }
      for (const q of state.quests) {
        const pct = q.target > 0 ? Math.min(100, Math.round((q.progress / q.target) * 100)) : 0;
        const lbl = taskLabel(q.taskName);
        const stText = q.claimed ? "تم الجمع ✓"
          : q.completed ? (state.captchaIds.has(q.id) ? "⚠ تحتاج Claim يدوي" : "مكتملة")
          : q.enrolledAt ? `${fmtSec(q.progress)} / ${fmtSec(q.target)} (${pct}%)` : "بانتظار القبول";

        const card = document.createElement("div");
        card.className = `a2g-card ${q.id === state.activeBgQuestId ? "active" : ""} ${q.completed || q.claimed ? "done" : ""}`;
        card.innerHTML = `
          <div class="a2g-c-top">
            <div class="a2g-c-left">
              <input type="checkbox" ${state.selectedIds.has(q.id) ? "checked" : ""} ${q.claimed || !q.supported || state.running ? "disabled" : ""} />
              <span class="a2g-c-name" title="${q.name}">${q.name}</span>
            </div>
            <span class="a2g-pill ${lbl.cls}">${lbl.text}</span>
          </div>
          <div class="a2g-c-meta"><span>${stText}</span><span style="color:#c084fc;">${q.orbs ? `${q.orbs} Orbs` : "هدية"}</span></div>
          <div class="a2g-bar"><i style="width:${q.completed || q.claimed ? 100 : pct}%"></i></div>
        `;
        const cb = card.querySelector("input");
        cb.addEventListener("change", () => cb.checked ? state.selectedIds.add(q.id) : state.selectedIds.delete(q.id));
        list.appendChild(card);
      }
    }

    /* @ANCHOR:JS_FEATURES */

    async function refreshQuests(preserveSelection = false) {
      const res = await safeApi("get", "/quests/@me");
      if (!res.ok) { addLog(`فشل جلب المهمات (كود ${res.status})`, "err"); return []; }
      const now = Date.now();
      const list = (res.body.quests || [])
        .filter(q => !q.config?.expires_at || new Date(q.config.expires_at).getTime() > now)
        .map(parseQuest);

      list.sort((a, b) => {
        const sc = q => (q.claimed ? 4 : q.completed ? 3 : q.taskName.includes("VIDEO") ? 0 : q.enrolledAt ? 1 : 2);
        return sc(a) - sc(b);
      });

      const newlyFound = list.filter(q => !q.claimed && q.supported && !state.knownIds.has(q.id));
      list.forEach(q => state.knownIds.add(q.id));

      state.quests = list;
      if (!preserveSelection) {
        state.selectedIds.clear();
        for (const q of list) if (!q.claimed && q.supported && !state.captchaIds.has(q.id)) state.selectedIds.add(q.id);
      }
      renderUI();
      return newlyFound;
    }

    async function enrollQuest(q) {
      const res = await safeApi("post", `/quests/${q.id}/enroll`, { location: 11, is_targeted: false, metadata_raw: null });
      if (res.ok) { q.enrolledAt = res.body?.enrolled_at || new Date().toISOString(); addLog(`تم قبول: ${q.name}`, "ok"); renderUI(); return true; }
      addLog(`تعذر قبول (${q.name}): ${res.status}`, "err"); state.failedIds.add(q.id); return false;
    }

    async function claimQuest(q) {
      const res = await safeApi("post", `/quests/${q.id}/claim-reward`, { platform: 0, location: 11, is_targeted: false, metadata_raw: null });
      if (res.ok) {
        q.claimed = true; state.captchaIds.delete(q.id);
        state.sessionOrbs += q.orbs || 0;
        const orbTxt = q.orbs ? ` (+${q.orbs} Orbs)` : "";
        addLog(`★ تم الجمع: ${q.name}${orbTxt}`, "ok");
        playTone("done");
        notifyUser("تم جمع جائزة ديسكورد!", `${q.name}${orbTxt}`, "ok");
        renderUI(); return true;
      }
      if (res.body?.captcha_key) {
        state.captchaIds.add(q.id);
        addLog(`⚠ (${q.name}) مكتملة 100% وتطلب Captcha — اضغط Claim يدوياً.`, "warn");
        playTone("warn");
        notifyUser("تحتاج ضغطة يدوية (Captcha)", `المهمة (${q.name}) مكتملة وجاهزة للجمع من صفحة Quests.`, "warn");
      } else {
        addLog(`تعذر جمع (${q.name}): ${res.status}`, "err");
      }
      renderUI();
      return false;
    }

    async function runVideoQuest(q) {
      addLog(`▶ تخطي فيديو: ${q.name} (${q.target}s)`, "info");
      const enrolledMs = new Date(q.enrolledAt || Date.now()).getTime();
      let cur = q.progress;
      while (cur < q.target && !state.stopRequested) {
        const maxAllowed = Math.floor((Date.now() - enrolledMs) / 1000) + 10;
        if (maxAllowed - cur < 1) { await sleep(1300); continue; }
        const nxt = Math.min(q.target, cur + 7, maxAllowed);
        const res = await safeApi("post", `/quests/${q.id}/video-progress`, { timestamp: Number(Math.min(q.target, nxt + Math.random() * 0.35).toFixed(2)) });
        if (!res.ok) { addLog(`توقف فيديو (${q.name}): ${res.status}`, "err"); state.failedIds.add(q.id); return false; }
        cur = nxt; q.progress = cur;
        if (res.body?.completed_at || cur >= q.target) {
          q.completed = true; q.progress = q.target;
          addLog(`✓ اكتمل الفيديو: ${q.name}`, "ok"); renderUI(); return true;
        }
        renderUI(); await sleep(1100 + Math.floor(Math.random() * 300));
      }
      return q.completed;
    }

    function getActivityStreamKey() {
      try {
        const priv = ChannelStore?.getSortedPrivateChannels?.()?.[0]?.id;
        if (priv) return `call:${priv}:1`;
        const guilds = Object.values(GuildChannelStore?.getAllGuilds?.() || {});
        const g = guilds.find(x => x?.VOCAL?.length > 0);
        if (g) return `call:${g.VOCAL[0].channel.id}:1`;
      } catch {}
      return "call:0:1";
    }

    async function runActivityQuest(q) {
      state.activeBgQuestId = q.id; renderUI();
      const streamKey = getActivityStreamKey();
      addLog(`▶ بدء نشاط: ${q.name}`, "info");
      let skipped = false; state.bgAbortFn = () => { skipped = true; };
      let errs = 0;
      while (q.progress < q.target && !state.stopRequested && !skipped) {
        const res = await safeApi("post", `/quests/${q.id}/heartbeat`, { stream_key: streamKey, terminal: false });
        if (!res.ok) { if (++errs >= 3) { state.failedIds.add(q.id); break; } }
        else {
          errs = 0;
          q.progress = Math.max(q.progress, Math.floor(res.body?.progress?.[q.taskName]?.value ?? (q.progress + 20)));
          if (res.body?.completed_at || q.progress >= q.target) {
            await safeApi("post", `/quests/${q.id}/heartbeat`, { stream_key: streamKey, terminal: true });
            q.completed = true; q.progress = q.target; addLog(`✓ اكتمل النشاط: ${q.name}`, "ok"); break;
          }
          renderUI();
        }
        for (let i = 0; i < 20 && !state.stopRequested && !skipped; i++) await sleep(1000);
      }
      state.bgAbortFn = null; state.activeBgQuestId = null; renderUI();
      return q.completed;
    }

    async function runDesktopOrStreamQuest(q) {
      state.activeBgQuestId = q.id; renderUI();
      const pid = Math.floor(Math.random() * 30000) + 1000;
      if (q.taskName === "STREAM_ON_DESKTOP") {
        if (!ApplicationStreamingStore) { state.activeBgQuestId = null; return false; }
        ApplicationStreamingStore.getStreamerActiveStreamMetadata = () => ({ id: q.appId, pid, sourceName: null });
        addLog(`▶ محاكاة بث: ${q.name} (يتطلب وجودك بروم صوتي مع صديق)`, "warn");
      } else {
        const res = await safeApi("get", `/applications/public?application_ids=${q.appId}`);
        const appData = res.body?.[0] || { name: q.appName, executables: [] };
        const rawExe = (appData.executables?.find(x => x.os === "win32") || { name: `${q.appName}.exe` }).name.replace(">", "");
        const fakeGame = {
          cmdLine: `C:\\Program Files\\${appData.name}\\${rawExe.replace(/\//g, "\\")}`,
          exeName: rawExe.split("/").pop(),
          exePath: `c:/program files/${appData.name.toLowerCase()}/${rawExe.toLowerCase()}`,
          hidden: false, isLauncher: false, id: q.appId, name: appData.name,
          pid, pidPath: [pid], processName: appData.name, start: Date.now()
        };
        const realGames = ORIG.getRunningGames.call(RunningGameStore) || [];
        state.activeFakeGame = fakeGame;
        RunningGameStore.getRunningGames = () => [fakeGame];
        RunningGameStore.getGameForPID = p => (p === pid ? fakeGame : undefined);
        FluxDispatcher.dispatch({ type: "RUNNING_GAMES_CHANGE", removed: realGames, added: [fakeGame], games: [fakeGame] });
        addLog(`▶ محاكاة لعبة: ${appData.name} (~${Math.ceil((q.target - q.progress) / 60)} دقيقة)`, "info");
      }

      await new Promise(resolve => {
        let finished = false;
        const done = (wasSkipped = false) => {
          if (finished) return;
          finished = true; clearInterval(pollTimer);
          FluxDispatcher.unsubscribe("QUESTS_SEND_HEARTBEAT_SUCCESS", onHb);
          restoreAllSpoofs(); state.bgAbortFn = null; state.activeBgQuestId = null;
          if (wasSkipped) addLog(`⏭ تم تخطي: ${q.name}`, "warn");
          renderUI(); resolve();
        };
        state.bgAbortFn = () => done(true);
        const onHb = data => {
          if ((data.questId || data.quest_id) !== q.id) return;
          const u = data.userStatus || data.user_status || {};
          q.progress = Math.max(q.progress, Math.floor(u.progress?.[q.taskName]?.value ?? u.streamProgressSeconds ?? q.progress));
          renderUI();
          if (q.progress >= q.target || u.completedAt || u.completed_at) {
            q.completed = true; q.progress = q.target; addLog(`✓ اكتملت: ${q.name}`, "ok"); done(false);
          }
        };
        FluxDispatcher.subscribe("QUESTS_SEND_HEARTBEAT_SUCCESS", onHb);
        const pollTimer = setInterval(async () => {
          if (state.stopRequested) return done(true);
          const check = await safeApi("get", "/quests/@me");
          const found = (check.body?.quests || []).find(x => x.id === q.id);
          const u = found?.user_status || {};
          q.progress = Math.max(q.progress, Math.floor(u.progress?.[q.taskName]?.value ?? q.progress));
          renderUI();
          if (q.progress >= q.target || u.completed_at) {
            q.completed = true; q.progress = q.target; addLog(`✓ اكتملت: ${q.name}`, "ok"); done(false);
          }
        }, 45000);
      });
      return q.completed;
    }

    async function processSingleQuest(q) {
      if (state.stopRequested || q.claimed) return;
      if (!q.enrolledAt && !q.completed) {
        if (!state.autoEnroll) return;
        if (!(await enrollQuest(q))) return;
        await sleep(1200);
      }
      if (!q.completed && !state.stopRequested) {
        if (q.taskName.includes("VIDEO")) await runVideoQuest(q);
        else if (q.taskName === "PLAY_ACTIVITY") await runActivityQuest(q);
        else if (q.taskName === "PLAY_ON_DESKTOP" || q.taskName === "STREAM_ON_DESKTOP") await runDesktopOrStreamQuest(q);
      }
      if (q.completed && !q.claimed && state.autoClaim && !state.stopRequested) {
        await sleep(1000); await claimQuest(q);
      }
    }

    async function startParallelRun(autoTriggered = false) {
      if (state.running) return;
      const chosen = state.quests.filter(q =>
        state.selectedIds.has(q.id) &&
        !q.claimed &&
        q.supported &&
        !(autoTriggered && (state.captchaIds.has(q.id) || state.failedIds.has(q.id)))
      );
      if (!chosen.length) {
        if (!autoTriggered) addLog("لا توجد مهمات محددة قابلة للتشغيل.", "warn");
        return;
      }
      state.running = true; state.stopRequested = false; renderUI();
      const videoLane = chosen.filter(q => q.taskName.includes("VIDEO"));
      const bgLane = chosen.filter(q => !videoLane.includes(q));
      addLog(`🚀 انطلاق ${autoTriggered ? "تلقائي" : "يدوي"}: ${videoLane.length} فيديو + ${bgLane.length} لعب/نشاط`, "ok");

      await Promise.all([
        (async () => { for (const q of videoLane) { if (state.stopRequested) break; await processSingleQuest(q); } })(),
        (async () => { for (const q of bgLane) { if (state.stopRequested) break; await processSingleQuest(q); } })()
      ]);

      restoreAllSpoofs();
      state.running = false;
      state.nextScanAt = Date.now() + state.watchMin * 60000;
      renderUI();

      if (state.stopRequested) {
        addLog("تم الإيقاف واستعادة حالة الألعاب.", "warn");
      } else {
        addLog("🎉 انتهت دورة المهمات الحالية!", "ok");
        playTone("all");
        notifyUser("انتهت جميع المهمات!", `إجمالي Orbs الجلسة: +${state.sessionOrbs}`, "ok");
      }
    }

    async function autoScanAndRun(isBoot = false) {
      if (state.running) return;
      addLog(isBoot ? "🔍 فحص أولي للمهمات عند الإقلاع..." : "🔍 فحص تلقائي دوري للمهمات...", "info");
      const newlyFound = await refreshQuests(false);
      state.nextScanAt = Date.now() + state.watchMin * 60000;

      const readyToWork = state.quests.filter(q => !q.claimed && q.supported && !state.captchaIds.has(q.id) && !state.failedIds.has(q.id));
      if (newlyFound.length && !isBoot) {
        playTone("new");
        notifyUser(`تم اكتشاف ${newlyFound.length} مهمة جديدة!`, state.autoWatch ? "جاري الإكمال والجمع تلقائياً..." : "افتح لوحة A2G للبدء.", "info");
      }
      if (state.autoWatch && readyToWork.length) {
        if (isBoot) {
          playTone("new");
          notifyUser(`تم تحميل ${readyToWork.length} مهمة`, "بدأ الإكمال التلقائي في الخلفية.", "info");
        }
        await startParallelRun(true);
      } else {
        addLog("لا توجد مهمات جديدة جاهزة الآن.", "info");
        renderUI();
      }
    }

    const watchTick = setInterval(() => {
      updateScanLabel();
      if (state.autoWatch && !state.running && state.nextScanAt > 0 && Date.now() >= state.nextScanAt) {
        autoScanAndRun(false);
      }
    }, 5000);

    const toggleMinimize = () => {
      state.minimized = !state.minimized;
      root.classList.toggle("minimized", state.minimized);
    };

    $("a2gOptEnroll").addEventListener("change", e => { state.autoEnroll = e.target.checked; saveCfg(); });
    $("a2gOptClaim").addEventListener("change", e => { state.autoClaim = e.target.checked; saveCfg(); });
    $("a2gOptWatch").addEventListener("change", e => {
      state.autoWatch = e.target.checked;
      if (state.autoWatch) state.nextScanAt = Date.now() + state.watchMin * 60000;
      saveCfg(); renderUI();
    });
    $("a2gOptNotify").addEventListener("change", e => {
      state.notifyOn = e.target.checked;
      if (state.notifyOn && "Notification" in window && Notification.permission === "default") Notification.requestPermission();
      saveCfg();
    });
    $("a2gOptSound").addEventListener("change", e => { state.soundOn = e.target.checked; saveCfg(); });
    $("a2gWatchInterval").addEventListener("change", e => {
      state.watchMin = parseInt(e.target.value, 10) || 30;
      state.nextScanAt = Date.now() + state.watchMin * 60000;
      saveCfg(); updateScanLabel();
    });

    $("a2gBtnStart").addEventListener("click", () => { state.failedIds.clear(); startParallelRun(false); });
    $("a2gBtnStop").addEventListener("click", () => { state.stopRequested = true; if (state.bgAbortFn) state.bgAbortFn(); restoreAllSpoofs(); });
    $("a2gBtnSkip").addEventListener("click", () => { if (state.bgAbortFn) state.bgAbortFn(); });
    $("a2gBtnRefresh").addEventListener("click", () => { state.failedIds.clear(); autoScanAndRun(false); });
    $("a2gBtnClaimAll").addEventListener("click", async () => {
      await refreshQuests(true);
      for (const q of state.quests.filter(x => x.completed && !x.claimed)) { await claimQuest(q); await sleep(800); }
    });
    $("a2gSelectToggle").addEventListener("click", () => {
      if (state.running) return;
      const eligible = state.quests.filter(q => !q.claimed && q.supported);
      if (state.selectedIds.size >= eligible.length) state.selectedIds.clear();
      else eligible.forEach(q => state.selectedIds.add(q.id));
      renderUI();
    });
    $("a2gBtnMin").addEventListener("click", toggleMinimize);
    $("a2gMiniPill").addEventListener("click", () => { if (!moved) toggleMinimize(); });

    const destroy = () => {
      clearInterval(watchTick);
      state.stopRequested = true;
      if (state.bgAbortFn) state.bgAbortFn();
      restoreAllSpoofs();
      window.removeEventListener("mousemove", onMouseMove);
      window.removeEventListener("mouseup", onMouseUp);
      root.remove();
      toastWrap.remove();
      delete window.__A2G_QUEST_HUD__;
    };

    window.__A2G_QUEST_HUD__ = { destroy, toggleMinimize, version: VERSION };
    await autoScanAndRun(true);

    /* @ANCHOR:JS_AFTER_BOOT */
    return true;
  }
};
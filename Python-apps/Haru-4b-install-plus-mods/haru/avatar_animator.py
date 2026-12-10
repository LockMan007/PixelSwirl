import re
from pathlib import Path
from aiohttp import web
from haru.server import DemoServer

ALLOWED_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
PAIR_PATTERN = re.compile(r"^(?P<base>.+?)1(?P<ext>\.[^.]+)$", re.IGNORECASE)

DEFAULT_AVATAR_SETTINGS = {
    "selected_frame1": "",
    "flap_ms": 160,
    "sync_hold_ms": 450,
}

LIVE_AVATAR_SETTINGS = dict(DEFAULT_AVATAR_SETTINGS)
_INSTALLED = False


def get_avatars_dir(base_dir: Path | None = None) -> Path:
    root = base_dir or Path(__file__).resolve().parent
    avatars_dir = root / "avatars"
    avatars_dir.mkdir(parents=True, exist_ok=True)
    return avatars_dir


def scan_avatar_pairs(avatars_dir: Path) -> list[dict]:
    """Find all *1.<ext> files that have a matching *2.<ext> file in avatars_dir."""
    if not avatars_dir.exists() or not avatars_dir.is_dir():
        return []

    files_by_lower = {}
    for entry in avatars_dir.iterdir():
        if entry.is_file() and entry.suffix.lower() in ALLOWED_EXTS:
            files_by_lower[entry.name.lower()] = entry.name

    pairs = []
    for _, actual_name in sorted(files_by_lower.items(), key=lambda x: x[1].lower()):
        match = PAIR_PATTERN.match(actual_name)
        if not match:
            continue
        base = match.group("base")
        ext = match.group("ext")
        expected_frame2_lower = f"{base.lower()}2{ext.lower()}"
        if expected_frame2_lower in files_by_lower:
            frame2_name = files_by_lower[expected_frame2_lower]
            pairs.append({
                "label": base,
                "frame1": actual_name,
                "frame2": frame2_name,
                "url1": f"/avatars/{actual_name}",
                "url2": f"/avatars/{frame2_name}",
            })
    return pairs


def resolve_initial_selection(pairs: list[dict]) -> str:
    """Prefer default1.* if present, otherwise the first valid *1.* pair."""
    current = LIVE_AVATAR_SETTINGS.get("selected_frame1", "")
    if current:
        for p in pairs:
            if p["frame1"].lower() == current.lower():
                return p["frame1"]

    for p in pairs:
        if p["frame1"].lower().startswith("default1."):
            return p["frame1"]

    return pairs[0]["frame1"] if pairs else ""


INJECTED_AVATAR_SCRIPT = """
<script>
(function() {
  const STORAGE_KEY = "haru_avatar_animator_v1";
  const DEFAULTS = { selected_frame1: "", flap_ms: 160, sync_hold_ms: 450 };

  let pairs = [];
  let state = loadLocalState();
  let animTimer = null;
  let showFrame2 = false;
  let isTalking = false;
  let testFlapping = false;
  let lastTranscriptSpeechTime = 0;
  let lastTranscriptSnapshot = "";

  function clampFlapMs(val) {
    const n = parseInt(val, 10);
    if (Number.isNaN(n)) return DEFAULTS.flap_ms;
    return Math.max(40, Math.min(1000, n));
  }

  function clampSyncHoldMs(val) {
    const n = parseInt(val, 10);
    if (Number.isNaN(n)) return DEFAULTS.sync_hold_ms;
    return Math.max(100, Math.min(1500, n));
  }

  function loadLocalState() {
    try {
      const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || "null");
      const merged = saved ? Object.assign({}, DEFAULTS, saved) : Object.assign({}, DEFAULTS);
      merged.flap_ms = clampFlapMs(merged.flap_ms);
      merged.sync_hold_ms = clampSyncHoldMs(merged.sync_hold_ms);
      return merged;
    } catch (e) {
      return Object.assign({}, DEFAULTS);
    }
  }

  function saveLocalState(nextState) {
    const merged = Object.assign({}, DEFAULTS, state, nextState);
    merged.flap_ms = clampFlapMs(merged.flap_ms);
    merged.sync_hold_ms = clampSyncHoldMs(merged.sync_hold_ms);
    state = merged;
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(state)); } catch (e) {}
  }

  async function pushAvatarSettings(nextState) {
    saveLocalState(nextState);
    try {
      await fetch("/api/avatar-settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(state)
      });
    } catch (e) {}
  }

  function getActivePair() {
    if (!pairs.length) return null;
    const found = pairs.find(p => p.frame1 === state.selected_frame1);
    return found || pairs[0];
  }

  function setFrameImage(whichFrame) {
    const img = document.getElementById("haru-avatar-img");
    const statusEl = document.getElementById("haru-avatar-status");
    const pair = getActivePair();
    if (!img) return;

    if (!pair) {
      img.removeAttribute("src");
      if (statusEl) statusEl.textContent = "No *1 + *2 avatar pair found in /avatars/";
      return;
    }

    const targetUrl = whichFrame === 2 ? pair.url2 : pair.url1;
    if (img.getAttribute("src") !== targetUrl) {
      img.setAttribute("src", targetUrl);
    }
    if (statusEl) {
      const active = isTalking || testFlapping;
      statusEl.textContent = pair.label + (active ? (whichFrame === 2 ? " [mouth open]" : " [mouth closed]") : " [idle]");
    }
  }

  function stopFlapLoop() {
    if (animTimer !== null) {
      clearInterval(animTimer);
      animTimer = null;
    }
    showFrame2 = false;
    setFrameImage(1);
  }

  function startFlapLoop() {
    const pair = getActivePair();
    if (!pair) {
      stopFlapLoop();
      return;
    }
    const intervalMs = clampFlapMs(state.flap_ms);
    if (animTimer !== null) {
      clearInterval(animTimer);
    }
    showFrame2 = true;
    setFrameImage(2);
    animTimer = setInterval(() => {
      if (!isTalking && !testFlapping) {
        stopFlapLoop();
        return;
      }
      showFrame2 = !showFrame2;
      setFrameImage(showFrame2 ? 2 : 1);
    }, intervalMs);
  }

  function refreshAnimationState() {
    const shouldAnimate = isTalking || testFlapping;
    if (shouldAnimate && animTimer === null) {
      startFlapLoop();
    } else if (!shouldAnimate && animTimer !== null) {
      stopFlapLoop();
    } else if (!shouldAnimate) {
      setFrameImage(1);
    }
  }

  function setTalkingState(talkingNow) {
    const nextTalking = Boolean(talkingNow);
    if (nextTalking === isTalking) return;
    isTalking = nextTalking;
    refreshAnimationState();
  }

  function isTelemetryOrUiNoise(str) {
    if (!str) return true;
    const t = str.trim();
    if (!t) return true;
    if (/^\d+\s*ms$/i.test(t)) return true;
    if (/^\d+:\d+(\.\d+)?$/.test(t)) return true;
    if (/^10\s*ms\s*→\s*\d+\s*ms$/i.test(t)) return true;
    if (/^Since refresh:/i.test(t)) return true;
    if (/^default\s*\[(idle|mouth open|mouth closed)\]/i.test(t)) return true;
    if (/^(2-Frame Talking Avatar|Avatar Pair|Flap speed:|Sync hold:|Rescan \/avatars\/|Test Flap|Stop Flap)$/i.test(t)) return true;
    return false;
  }

  function collectSpokenTranscriptText() {
    const panel = document.getElementById("haru-avatar-animator-panel");
    const spans = Array.from(document.querySelectorAll("span, p"));
    const parts = [];
    for (const el of spans) {
      if (panel && panel.contains(el)) continue;
      if (el.children && el.children.length > 1) continue;
      const txt = (el.textContent || "").trim();
      if (!txt || isTelemetryOrUiNoise(txt)) continue;
      if (/[a-zA-Z]{2,}/.test(txt) && txt.length >= 4) {
        parts.push(txt);
      }
    }
    return parts.join(" ");
  }

  function pollTranscriptSpeaking() {
    const now = performance.now();
    const currentSnapshot = collectSpokenTranscriptText();
    if (currentSnapshot && currentSnapshot !== lastTranscriptSnapshot) {
      lastTranscriptSnapshot = currentSnapshot;
      lastTranscriptSpeechTime = now;
    }
    const holdMs = clampSyncHoldMs(state.sync_hold_ms);
    setTalkingState((now - lastTranscriptSpeechTime) < holdMs);
  }

  function syncControlsFromState() {
    const speedEl = document.getElementById("haru-avatar-speed");
    const speedValEl = document.getElementById("haru-avatar-speed-val");
    const syncEl = document.getElementById("haru-avatar-sync");
    const syncValEl = document.getElementById("haru-avatar-sync-val");

    const flapVal = clampFlapMs(state.flap_ms);
    const holdVal = clampSyncHoldMs(state.sync_hold_ms);

    if (speedEl) speedEl.value = String(flapVal);
    if (speedValEl) speedValEl.textContent = flapVal + " ms";
    if (syncEl) syncEl.value = String(holdVal);
    if (syncValEl) syncValEl.textContent = holdVal + " ms";
  }

  async function refreshAvatarList() {
    try {
      const res = await fetch("/api/avatars");
      const data = await res.json();
      pairs = Array.isArray(data.pairs) ? data.pairs : [];
      if (data.settings) {
        state = Object.assign({}, DEFAULTS, state, data.settings);
        state.flap_ms = clampFlapMs(state.flap_ms);
        state.sync_hold_ms = clampSyncHoldMs(state.sync_hold_ms);
      }
      syncControlsFromState();

      const selectEl = document.getElementById("haru-avatar-select");
      if (selectEl) {
        selectEl.innerHTML = "";
        if (!pairs.length) {
          const opt = document.createElement("option");
          opt.value = "";
          opt.textContent = "(No *1 + *2 pairs found)";
          selectEl.appendChild(opt);
        } else {
          for (const p of pairs) {
            const opt = document.createElement("option");
            opt.value = p.frame1;
            opt.textContent = p.label + " (" + p.frame1 + ")";
            selectEl.appendChild(opt);
          }
          const active = getActivePair();
          if (active) {
            state.selected_frame1 = active.frame1;
            selectEl.value = active.frame1;
          }
        }
      }
      setFrameImage((isTalking || testFlapping) && showFrame2 ? 2 : 1);
    } catch (e) {}
  }

  function findMountTarget() {
    const headings = Array.from(document.querySelectorAll("h1, h2, h3, div, p, span"));
    const settingsHeader = headings.find(el => el.textContent && el.textContent.trim() === "Settings");
    if (settingsHeader) {
      const card = settingsHeader.closest("section, div");
      if (card) return card;
    }
    return document.body;
  }

  function injectAvatarPanel() {
    if (document.getElementById("haru-avatar-animator-panel")) return;
    const mountTarget = findMountTarget();
    if (!mountTarget) return;

    const initialFlap = clampFlapMs(state.flap_ms);
    const initialHold = clampSyncHoldMs(state.sync_hold_ms);

    const panel = document.createElement("div");
    panel.id = "haru-avatar-animator-panel";
    panel.style.cssText = "margin:16px auto;max-width:780px;padding:14px 16px;border:1px solid #d4d4d8;border-radius:12px;background:#fafafa;color:#111;font-family:inherit;";
    panel.innerHTML =
      '<div style="display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:10px;">' +
        '<span style="font-weight:600;font-size:14px;">2-Frame Talking Avatar</span>' +
        '<div style="display:flex;gap:6px;">' +
          '<button id="haru-avatar-test" type="button" style="padding:3px 9px;border:1px solid #ccc;border-radius:6px;background:#fff;color:#111;font-size:12px;cursor:pointer;">Test Flap</button>' +
          '<button id="haru-avatar-rescan" type="button" style="padding:3px 9px;border:1px solid #ccc;border-radius:6px;background:#fff;color:#111;font-size:12px;cursor:pointer;">Rescan /avatars/</button>' +
        '</div>' +
      '</div>' +
      '<div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin-bottom:10px;">' +
        '<div style="width:110px;height:110px;border:1px solid #d4d4d8;border-radius:10px;overflow:hidden;background:#111;display:flex;align-items:center;justify-content:center;flex-shrink:0;">' +
          '<img id="haru-avatar-img" alt="Avatar preview" style="max-width:100%;max-height:100%;object-fit:contain;display:block;">' +
        '</div>' +
        '<div style="flex:1;min-width:190px;">' +
          '<label for="haru-avatar-select" style="display:block;font-size:12px;color:#555;margin-bottom:4px;">Avatar Pair (*1 &amp; *2)</label>' +
          '<select id="haru-avatar-select" style="width:100%;padding:6px 8px;border:1px solid #ccc;border-radius:8px;font-size:13px;background:#fff;color:#111;margin-bottom:10px;"></select>' +
          '<div style="display:flex;align-items:center;gap:8px;margin-bottom:8px;">' +
            '<label for="haru-avatar-speed" style="font-size:12px;color:#555;min-width:68px;white-space:nowrap;">Flap speed:</label>' +
            '<input id="haru-avatar-speed" type="range" min="60" max="400" step="10" value="' + initialFlap + '" style="flex:1;accent-color:#111;">' +
            '<span id="haru-avatar-speed-val" style="font-size:12px;color:#333;min-width:58px;text-align:right;font-variant-numeric:tabular-nums;">' + initialFlap + ' ms</span>' +
          '</div>' +
          '<div style="display:flex;align-items:center;gap:8px;">' +
            '<label for="haru-avatar-sync" style="font-size:12px;color:#555;min-width:68px;white-space:nowrap;">Sync hold:</label>' +
            '<input id="haru-avatar-sync" type="range" min="100" max="1500" step="25" value="' + initialHold + '" style="flex:1;accent-color:#111;">' +
            '<span id="haru-avatar-sync-val" style="font-size:12px;color:#333;min-width:58px;text-align:right;font-variant-numeric:tabular-nums;">' + initialHold + ' ms</span>' +
          '</div>' +
        '</div>' +
      '</div>' +
      '<div id="haru-avatar-status" style="font-size:12px;color:#666;">Idle (frame 1)</div>';

    mountTarget.appendChild(panel);

    const selectEl = document.getElementById("haru-avatar-select");
    const speedEl = document.getElementById("haru-avatar-speed");
    const speedValEl = document.getElementById("haru-avatar-speed-val");
    const syncEl = document.getElementById("haru-avatar-sync");
    const syncValEl = document.getElementById("haru-avatar-sync-val");
    const testBtn = document.getElementById("haru-avatar-test");
    const rescanBtn = document.getElementById("haru-avatar-rescan");

    selectEl.addEventListener("change", () => {
      pushAvatarSettings({
        selected_frame1: selectEl.value,
        flap_ms: state.flap_ms,
        sync_hold_ms: state.sync_hold_ms,
      });
      stopFlapLoop();
      refreshAnimationState();
    });

    speedEl.addEventListener("input", () => {
      const ms = clampFlapMs(speedEl.value);
      speedValEl.textContent = ms + " ms";
      saveLocalState({
        selected_frame1: state.selected_frame1,
        flap_ms: ms,
        sync_hold_ms: state.sync_hold_ms,
      });
      if (isTalking || testFlapping) startFlapLoop();
    });

    speedEl.addEventListener("change", () => {
      const ms = clampFlapMs(speedEl.value);
      pushAvatarSettings({
        selected_frame1: state.selected_frame1,
        flap_ms: ms,
        sync_hold_ms: state.sync_hold_ms,
      });
    });

    syncEl.addEventListener("input", () => {
      const holdMs = clampSyncHoldMs(syncEl.value);
      syncValEl.textContent = holdMs + " ms";
      saveLocalState({
        selected_frame1: state.selected_frame1,
        flap_ms: state.flap_ms,
        sync_hold_ms: holdMs,
      });
    });

    syncEl.addEventListener("change", () => {
      const holdMs = clampSyncHoldMs(syncEl.value);
      pushAvatarSettings({
        selected_frame1: state.selected_frame1,
        flap_ms: state.flap_ms,
        sync_hold_ms: holdMs,
      });
    });

    testBtn.addEventListener("click", () => {
      testFlapping = !testFlapping;
      testBtn.textContent = testFlapping ? "Stop Flap" : "Test Flap";
      refreshAnimationState();
    });

    rescanBtn.addEventListener("click", () => {
      refreshAvatarList();
    });

    refreshAvatarList();
  }

  const observer = new MutationObserver(() => {
    injectAvatarPanel();
  });
  observer.observe(document.documentElement, { childList: true, subtree: true });
  window.addEventListener("DOMContentLoaded", () => {
    injectAvatarPanel();
  });
  setInterval(pollTranscriptSpeaking, 60);
})();
</script>
"""


def install_avatar_animator(base_dir: Path | None = None) -> None:
    """Attach /avatars/ static files, API routes, and UI injection to DemoServer."""
    global _INSTALLED
    if _INSTALLED:
        return
    _INSTALLED = True

    root = Path(base_dir) if base_dir else Path(__file__).resolve().parent
    avatars_dir = get_avatars_dir(root)

    orig_handle_index = DemoServer.handle_index
    orig_build_app = DemoServer.build_app

    async def patched_handle_index(self, request):
        resp = await orig_handle_index(self, request)
        if isinstance(resp, web.FileResponse):
            html = resp._path.read_text(encoding="utf-8")
            html = html.replace("</body>", INJECTED_AVATAR_SCRIPT + "\n</body>")
            return web.Response(text=html, content_type="text/html")
        if isinstance(resp, web.Response) and resp.text:
            html = resp.text.replace("</body>", INJECTED_AVATAR_SCRIPT + "\n</body>")
            return web.Response(text=html, content_type="text/html")
        return resp

    async def handle_list_avatars(request):
        pairs = scan_avatar_pairs(avatars_dir)
        selected = resolve_initial_selection(pairs)
        LIVE_AVATAR_SETTINGS["selected_frame1"] = selected
        return web.json_response({
            "pairs": pairs,
            "settings": LIVE_AVATAR_SETTINGS,
        })

    async def handle_save_avatar_settings(request):
        data = await request.json()
        if "selected_frame1" in data and isinstance(data["selected_frame1"], str):
            LIVE_AVATAR_SETTINGS["selected_frame1"] = data["selected_frame1"]
        if "flap_ms" in data:
            try:
                ms = int(data["flap_ms"])
                LIVE_AVATAR_SETTINGS["flap_ms"] = max(40, min(1000, ms))
            except (TypeError, ValueError):
                pass
        if "sync_hold_ms" in data:
            try:
                hold_ms = int(data["sync_hold_ms"])
                LIVE_AVATAR_SETTINGS["sync_hold_ms"] = max(100, min(1500, hold_ms))
            except (TypeError, ValueError):
                pass
        return web.json_response({"ok": True, "settings": LIVE_AVATAR_SETTINGS})

    def patched_build_app(self):
        app = orig_build_app(self)
        app.router.add_static("/avatars/", path=str(avatars_dir), name="avatars", show_index=False)
        app.router.add_get("/api/avatars", handle_list_avatars)
        app.router.add_post("/api/avatar-settings", handle_save_avatar_settings)
        return app

    DemoServer.handle_index = patched_handle_index
    DemoServer.build_app = patched_build_app
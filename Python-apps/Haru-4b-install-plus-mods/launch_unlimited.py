import os
import sys
from pathlib import Path

base_dir = os.path.dirname(os.path.abspath(__file__))
inner_haru = os.path.join(base_dir, "haru")
sys.path = [p for p in sys.path if os.path.abspath(p) != base_dir]
sys.path.insert(0, inner_haru)

import torch
from aiohttp import web
from haru.session import DuplexSession
from haru.server import DemoServer, main

sys.path.insert(0, base_dir)
from avatar_animator import install_avatar_animator
sys.path.remove(base_dir)

install_avatar_animator(Path(base_dir))

# ==============================================================================
#  DEFAULT USER SETTINGS (Also adjustable live inside the Web GUI Settings!)
# ==============================================================================
DEFAULT_EOP_BIAS = 0.0        # Default in original Haru: 0.0 (1.0 = max eager to start talking)
DEFAULT_PAD_BIAS = 0.0       # Default in original Haru: 0.0 (-0.8 = long stories/monologues)
DEFAULT_MAX_HISTORY = 27000    # Default in original Haru: 27000 (3000 = ~6.7 min rolling window for 16GB VRAM)
DEFAULT_REFRESH_MINS = 0     # 0 = Off, 1-60 = Auto-refresh state every X mins for 24/7 clarity
DEFAULT_SPEAK_FIRST = False    # True = Immediately starts talking on connect and after each refresh

# ==============================================================================
#  INTERNAL LAUNCHER & WEB GUI INJECTION (No need to edit below this line)
# ==============================================================================

base_dir = os.path.dirname(os.path.abspath(__file__))
inner_haru = os.path.join(base_dir, "haru")
sys.path = [p for p in sys.path if os.path.abspath(p) != base_dir]
sys.path.insert(0, inner_haru)

import torch
from aiohttp import web
from haru.session import DuplexSession
from haru.server import DemoServer, main

LIVE_SETTINGS = {
    "eop_bias": DEFAULT_EOP_BIAS,
    "pad_bias": DEFAULT_PAD_BIAS,
    "max_history": DEFAULT_MAX_HISTORY,
    "refresh_mins": DEFAULT_REFRESH_MINS,
    "speak_first": DEFAULT_SPEAK_FIRST,
}

_FORCE_REFRESH = False
_CURRENT_SESSION_INDEX = 0
_REFRESH_COUNT = 0
_original_init = DuplexSession.__init__
_original_step = DuplexSession.step
_original_logits_fp32 = None


def _patched_init(self, model, system_prompt="", reference=None, config=None):
    global _original_logits_fp32, _CURRENT_SESSION_INDEX, _REFRESH_COUNT
    _original_init(self, model, system_prompt, reference, config)
    self.config.eop_bias = float(LIVE_SETTINGS["eop_bias"])
    self.config.speak_first = bool(LIVE_SETTINGS["speak_first"])
    _CURRENT_SESSION_INDEX = 0
    _REFRESH_COUNT = 0

    if _original_logits_fp32 is None:
        _original_logits_fp32 = model.logits_fp32
        pad_token_id = self.pad_id

        def _biased_logits_fp32(hidden, token_ids):
            out = _original_logits_fp32(hidden, token_ids)
            bias = float(LIVE_SETTINGS["pad_bias"])
            if bias != 0.0:
                matches = (token_ids == pad_token_id).nonzero(as_tuple=True)[0]
                if len(matches) > 0:
                    out[:, matches[0]] += bias
            return out

        model.logits_fp32 = _biased_logits_fp32


def _trim_cache(session: DuplexSession) -> None:
    cache = session._cache
    if cache is None or not getattr(cache, "layers", None):
        return
    max_hist = max(300, int(LIVE_SETTINGS["max_history"]))
    max_total = session.prompt_length + max_hist
    for layer in cache.layers:
        keys = getattr(layer, "keys", None)
        values = getattr(layer, "values", None)
        if keys is not None and keys.shape[2] > max_total:
            keep_recent = max_hist - 1
            layer.keys = torch.cat(
                [keys[:, :, :session.prompt_length], keys[:, :, -keep_recent:]], dim=2
            ).contiguous()
            layer.values = torch.cat(
                [values[:, :, :session.prompt_length], values[:, :, -keep_recent:]], dim=2
            ).contiguous()


def _unlimited_step(self, user_audio):
    global _FORCE_REFRESH, _CURRENT_SESSION_INDEX, _REFRESH_COUNT
    self.config.eop_bias = float(LIVE_SETTINGS["eop_bias"])
    self.config.speak_first = bool(LIVE_SETTINGS["speak_first"])

    if _FORCE_REFRESH:
        _FORCE_REFRESH = False
        _REFRESH_COUNT += 1
        print(f"[Manual Refresh #{_REFRESH_COUNT}] Resetting KV & DeltaNet state at {self.index} frames...")
        self._cache = None
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        frame = self.start()
        frame.done = False
        _CURRENT_SESSION_INDEX = self.index
        return frame

    refresh_mins = int(LIVE_SETTINGS.get("refresh_mins", 0))
    if refresh_mins > 0:
        refresh_frames = refresh_mins * 450  # 7.5 frames/sec * 60 sec = 450 frames/min
        if self.index >= refresh_frames:
            _REFRESH_COUNT += 1
            print(f"[24/7 Auto-Refresh #{_REFRESH_COUNT}] Resetting KV & DeltaNet state at {refresh_mins} min ({self.index} frames)...")
            self._cache = None
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
            frame = self.start()
            frame.done = False
            _CURRENT_SESSION_INDEX = self.index
            return frame

    _trim_cache(self)
    frame = _original_step(self, user_audio)
    frame.done = False  # Prevent 60-minute hard cutoff for 24/7 operation
    _CURRENT_SESSION_INDEX = self.index
    return frame


DuplexSession.__init__ = _patched_init
DuplexSession.step = _unlimited_step

# --- Inject live UI controls into both the Settings card and Active Call bar ---

INJECTED_UI_SCRIPT = """
<script>
(function() {
  const DEFAULTS = { eop_bias: 1.0, pad_bias: -0.8, max_history: 3000, refresh_mins: 20, speak_first: true };
  const STORAGE_KEY = "haru_custom_tuning_v2";

  function loadLocal() {
    try {
      const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || "null");
      return saved ? Object.assign({}, DEFAULTS, saved) : Object.assign({}, DEFAULTS);
    } catch (e) {
      return Object.assign({}, DEFAULTS);
    }
  }

  function pushToServer(state) {
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(state)); } catch (e) {}
    fetch("/api/custom-tuning", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(state)
    }).catch(() => {});
  }

  function formatMMSS(totalSeconds) {
    const s = Math.max(0, Math.floor(totalSeconds));
    const mins = Math.floor(s / 60);
    const secs = s % 60;
    return String(mins).padStart(2, "0") + ":" + String(secs).padStart(2, "0");
  }

  function injectCallControls() {
    const buttons = Array.from(document.querySelectorAll("button"));
    const endBtn = buttons.find(b => b.textContent && b.textContent.trim() === "End conversation");
    if (!endBtn) return;
    if (document.getElementById("hc-live-refresh-wrap")) return;

    const wrap = document.createElement("span");
    wrap.id = "hc-live-refresh-wrap";
    wrap.style.cssText = "display:inline-flex;align-items:center;gap:10px;margin-left:8px;vertical-align:middle;";

    const btn = document.createElement("button");
    btn.id = "hc-live-refresh-btn";
    btn.type = "button";
    btn.textContent = "Refresh chat";
    btn.title = "Clear audio/KV cache and break repetition loops without ending the call";
    btn.style.cssText = "padding:6px 14px;border-radius:9999px;border:1px solid #d4d4d8;background:#fff;color:#111;font-size:13px;font-weight:500;cursor:pointer;transition:background 0.15s;";

    btn.addEventListener("mouseenter", () => { btn.style.background = "#f4f4f5"; });
    btn.addEventListener("mouseleave", () => { btn.style.background = "#fff"; });

    const timerBadge = document.createElement("span");
    timerBadge.id = "hc-refresh-timer-badge";
    timerBadge.style.cssText = "font-size:12px;color:#52525b;background:#f4f4f5;padding:4px 10px;border-radius:9999px;font-variant-numeric:tabular-nums;";
    timerBadge.textContent = "Since refresh: 00:00";

    btn.addEventListener("click", () => {
      const origText = btn.textContent;
      btn.textContent = "Refreshing...";
      btn.disabled = true;
      fetch("/api/refresh-session", { method: "POST" })
        .then(() => {
          btn.textContent = "Refreshed!";
          timerBadge.textContent = "Since refresh: 00:00";
          setTimeout(() => {
            btn.textContent = origText;
            btn.disabled = false;
          }, 1200);
        })
        .catch(() => {
          btn.textContent = origText;
          btn.disabled = false;
        });
    });

    wrap.appendChild(btn);
    wrap.appendChild(timerBadge);
    endBtn.insertAdjacentElement("afterend", wrap);
  }

  setInterval(() => {
    const badge = document.getElementById("hc-refresh-timer-badge");
    if (!badge) return;
    fetch("/api/refresh-status")
      .then(r => r.json())
      .then(data => {
        const elapsed = formatMMSS(data.elapsed_seconds || 0);
        const targetMins = Number(data.refresh_mins || 0);
        const targetStr = targetMins > 0 ? " / " + formatMMSS(targetMins * 60) : " (Auto: Off)";
        const countStr = data.refresh_count > 0 ? " • #" + data.refresh_count : "";
        badge.textContent = "Since refresh: " + elapsed + targetStr + countStr;
      })
      .catch(() => {});
  }, 1000);

  function injectSettingsControls() {
    if (document.getElementById("haru-custom-tuning-panel")) return;
    const headings = Array.from(document.querySelectorAll("h1, h2, h3, div, p, span"));
    const settingsHeader = headings.find(el => el.textContent && el.textContent.trim() === "Settings");
    if (!settingsHeader) return;
    const card = settingsHeader.closest("section, div");
    if (!card) return;

    const state = loadLocal();
    pushToServer(state);

    const wrap = document.createElement("div");
    wrap.id = "haru-custom-tuning-panel";
    wrap.style.cssText = "margin-top:18px;padding-top:16px;border-top:1px solid rgba(0,0,0,0.08);font-family:inherit;";
    wrap.innerHTML = `
      <div style="font-weight:600;font-size:14px;margin-bottom:12px;">Chattiness, Memory &amp; 24/7 Auto-Refresh (Live)</div>

      <div style="margin-bottom:14px;">
        <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
          <span style="min-width:155px;font-size:13px;font-weight:500;">Reply Length (PAD bias)</span>
          <span style="font-size:12px;color:#666;">Chatty</span>
          <input id="hc-pad-slider" type="range" min="-1.5" max="0.5" step="0.05" value="${state.pad_bias}" style="flex:1;min-width:110px;accent-color:#111;">
          <span style="font-size:12px;color:#666;">Brief</span>
          <input id="hc-pad-num" type="number" min="-2.0" max="1.0" step="0.05" value="${state.pad_bias}" style="width:68px;padding:4px 8px;border:1px solid #ccc;border-radius:8px;font-size:13px;">
        </div>
        <div style="font-size:12px;color:#666;margin-top:3px;">Original default 0.0, storyteller default -0.8. Lower values produce longer stories and monologues.</div>
      </div>

      <div style="margin-bottom:14px;">
        <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
          <span style="min-width:155px;font-size:13px;font-weight:500;">Jump-In Speed (EOP bias)</span>
          <span style="font-size:12px;color:#666;">Patient</span>
          <input id="hc-eop-slider" type="range" min="-0.8" max="1.0" step="0.05" value="${state.eop_bias}" style="flex:1;min-width:110px;accent-color:#111;">
          <span style="font-size:12px;color:#666;">Eager</span>
          <input id="hc-eop-num" type="number" min="-1.0" max="1.5" step="0.05" value="${state.eop_bias}" style="width:68px;padding:4px 8px;border:1px solid #ccc;border-radius:8px;font-size:13px;">
        </div>
        <div style="font-size:12px;color:#666;margin-top:3px;">Original default 0.0, preset default 1.0. Higher values make Haru start speaking immediately.</div>
      </div>

      <div style="margin-bottom:14px;">
        <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
          <span style="min-width:155px;font-size:13px;font-weight:500;">Rolling Memory (frames)</span>
          <span style="font-size:12px;color:#666;">1000</span>
          <input id="hc-mem-slider" type="range" min="1000" max="4500" step="100" value="${state.max_history}" style="flex:1;min-width:110px;accent-color:#111;">
          <span style="font-size:12px;color:#666;">4500</span>
          <input id="hc-mem-num" type="number" min="500" max="27000" step="100" value="${state.max_history}" style="width:76px;padding:4px 8px;border:1px solid #ccc;border-radius:8px;font-size:13px;">
        </div>
        <div style="font-size:12px;color:#666;margin-top:3px;">3000 frames (~6.7 min) keeps 16 GB VRAM from overflowing.</div>
      </div>

      <div style="margin-bottom:14px;">
        <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
          <span style="min-width:155px;font-size:13px;font-weight:500;">Auto State Refresh (mins)</span>
          <span style="font-size:12px;color:#666;">Off (0)</span>
          <input id="hc-ref-slider" type="range" min="0" max="60" step="1" value="${state.refresh_mins}" style="flex:1;min-width:110px;accent-color:#111;">
          <span style="font-size:12px;color:#666;">60m</span>
          <input id="hc-ref-num" type="number" min="0" max="60" step="1" value="${state.refresh_mins}" style="width:68px;padding:4px 8px;border:1px solid #ccc;border-radius:8px;font-size:13px;">
        </div>
        <div style="font-size:12px;color:#666;margin-top:3px;">0 = Off. Recommended 15-20 mins for 24/7 audio clarity without RoPE/DeltaNet distortion.</div>
      </div>

      <div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:10px;margin-top:8px;">
        <label style="display:flex;align-items:center;gap:8px;font-size:13px;cursor:pointer;">
          <input id="hc-speak-first" type="checkbox" ${state.speak_first ? "checked" : ""}>
          <span>Speak first immediately when call connects (and after refresh)</span>
        </label>
        <button id="hc-reset-btn" type="button" style="background:none;border:none;color:#c94a38;font-size:13px;cursor:pointer;padding:0;">Reset tuning to defaults</button>
      </div>
    `;

    const webrtcBox = Array.from(card.querySelectorAll("div")).find(d => d.textContent && d.textContent.trim().startsWith("WebRTC (optional)"));
    if (webrtcBox && webrtcBox.parentElement === card) {
      card.insertBefore(wrap, webrtcBox);
    } else {
      card.appendChild(wrap);
    }

    function bindPair(sliderId, numId, key, isInt) {
      const s = document.getElementById(sliderId);
      const n = document.getElementById(numId);
      s.addEventListener("input", () => {
        n.value = s.value;
        state[key] = isInt ? parseInt(s.value, 10) : parseFloat(s.value);
        pushToServer(state);
      });
      n.addEventListener("change", () => {
        s.value = n.value;
        state[key] = isInt ? parseInt(n.value, 10) : parseFloat(n.value);
        pushToServer(state);
      });
    }

    bindPair("hc-pad-slider", "hc-pad-num", "pad_bias", false);
    bindPair("hc-eop-slider", "hc-eop-num", "eop_bias", false);
    bindPair("hc-mem-slider", "hc-mem-num", "max_history", true);
    bindPair("hc-ref-slider", "hc-ref-num", "refresh_mins", true);

    const sf = document.getElementById("hc-speak-first");
    sf.addEventListener("change", () => {
      state.speak_first = sf.checked;
      pushToServer(state);
    });

    document.getElementById("hc-reset-btn").addEventListener("click", () => {
      Object.assign(state, DEFAULTS);
      document.getElementById("hc-pad-slider").value = state.pad_bias;
      document.getElementById("hc-pad-num").value = state.pad_bias;
      document.getElementById("hc-eop-slider").value = state.eop_bias;
      document.getElementById("hc-eop-num").value = state.eop_bias;
      document.getElementById("hc-mem-slider").value = state.max_history;
      document.getElementById("hc-mem-num").value = state.max_history;
      document.getElementById("hc-ref-slider").value = state.refresh_mins;
      document.getElementById("hc-ref-num").value = state.refresh_mins;
      sf.checked = state.speak_first;
      pushToServer(state);
    });
  }

  function injectAll() {
    injectSettingsControls();
    injectCallControls();
  }

  const observer = new MutationObserver(() => injectAll());
  observer.observe(document.documentElement, { childList: true, subtree: true });
  window.addEventListener("DOMContentLoaded", injectAll);
  setTimeout(injectAll, 500);
})();
</script>
"""

_original_handle_index = DemoServer.handle_index
_original_build_app = DemoServer.build_app


async def _patched_handle_index(self, request):
    resp = await _original_handle_index(self, request)
    if isinstance(resp, web.FileResponse):
        html = resp._path.read_text(encoding="utf-8")
        html = html.replace("</body>", INJECTED_UI_SCRIPT + "\n</body>")
        return web.Response(text=html, content_type="text/html")
    if isinstance(resp, web.Response) and resp.text:
        html = resp.text.replace("</body>", INJECTED_UI_SCRIPT + "\n</body>")
        return web.Response(text=html, content_type="text/html")
    return resp


async def _handle_custom_tuning(request):
    data = await request.json()
    for key in ("eop_bias", "pad_bias", "max_history", "refresh_mins", "speak_first"):
        if key in data:
            LIVE_SETTINGS[key] = data[key]
    return web.json_response({"ok": True, "settings": LIVE_SETTINGS})


async def _handle_refresh_session(request):
    global _FORCE_REFRESH
    _FORCE_REFRESH = True
    return web.json_response({"ok": True})


async def _handle_refresh_status(request):
    return web.json_response({
        "elapsed_seconds": _CURRENT_SESSION_INDEX / 7.5,
        "refresh_mins": int(LIVE_SETTINGS.get("refresh_mins", 0)),
        "refresh_count": _REFRESH_COUNT,
    })


def _patched_build_app(self):
    app = _original_build_app(self)
    app.router.add_post("/api/custom-tuning", _handle_custom_tuning)
    app.router.add_post("/api/refresh-session", _handle_refresh_session)
    app.router.add_get("/api/refresh-status", _handle_refresh_status)
    return app


DemoServer.handle_index = _patched_handle_index
DemoServer.build_app = _patched_build_app

if __name__ == "__main__":
    print(f"[Unlimited 24/7 Mode + Live GUI] Initial settings: {LIVE_SETTINGS}")
    main()

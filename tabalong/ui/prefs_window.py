"""Preferences popup window.

Opens as a second pywebview window.  The JS API class is exposed to the page
so the HTML can call Python directly via `window.pywebview.api.*`.
"""
from __future__ import annotations

import json
import logging
from typing import Callable, Optional

from ..license import LicenseResult, LicenseStatus, activate, check_license, get_stored_key
from ..prefs import Prefs

logger = logging.getLogger(__name__)

ALL_TAB_TYPES = ["Official", "Chords", "Tab", "Bass", "Ukulele", "Power", "Drums"]

# ---------------------------------------------------------------------------
# Embedded HTML — dark theme, drag-sort list, license section
# ---------------------------------------------------------------------------

_HTML = """\
<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>TabAlong Preferences</title>
<style>
:root{--bg:#1a1a2e;--surf:#242438;--border:#383860;--text:#e0e0f0;--muted:#8888aa;
      --accent:#6ab0ff;--err:#ff6b6b;--ok:#6bff9e;--r:6px;font-size:13px}
*{box-sizing:border-box;margin:0;padding:0}
body{background:var(--bg);color:var(--text);font-family:system-ui,-apple-system,sans-serif;
     padding:22px;user-select:none;-webkit-user-select:none}
h2{font-size:15px;font-weight:600;margin-bottom:18px}
h3{font-size:11px;font-weight:600;color:var(--muted);text-transform:uppercase;
   letter-spacing:.07em;margin:20px 0 8px}
h3:first-of-type{margin-top:0}
p.hint{font-size:11px;color:var(--muted);margin-bottom:8px}

.chain-list{list-style:none;display:flex;flex-direction:column;gap:4px}
.chain-item{display:flex;align-items:center;gap:10px;background:var(--surf);
            border:1px solid var(--border);border-radius:var(--r);padding:8px 12px;cursor:grab}
.chain-item.dragging{opacity:.35}
.chain-item.drag-over{border-color:var(--accent);background:#242450}
.handle{color:var(--muted);font-size:15px;line-height:1}
.chain-item input[type=checkbox]{accent-color:var(--accent);width:14px;height:14px;cursor:pointer}
.type-label{flex:1}

.row{display:flex;align-items:center;gap:10px;margin-top:4px}
.row label{min-width:90px;color:var(--muted)}
input[type=range]{flex:1;accent-color:var(--accent)}
.val{min-width:28px;text-align:right;font-variant-numeric:tabular-nums}

.radio-group{display:flex;flex-direction:column;gap:7px;margin-top:4px}
.radio-group label{display:flex;align-items:center;gap:8px;cursor:pointer}
.radio-group input[type=radio]{accent-color:var(--accent)}

hr{border:none;border-top:1px solid var(--border);margin:20px 0}

.lic-status{font-size:12px;margin-bottom:10px}
.lic-status.active{color:var(--ok)}
.lic-status.inactive{color:var(--muted)}
.lic-row{display:flex;gap:8px}
.key-input{flex:1;background:var(--surf);border:1px solid var(--border);
           border-radius:var(--r);color:var(--text);padding:7px 10px;
           font-family:ui-monospace,monospace;font-size:12px;outline:none;letter-spacing:.04em}
.key-input:focus{border-color:var(--accent)}

button{border:none;border-radius:var(--r);padding:8px 16px;font-size:13px;cursor:pointer;
       transition:opacity .12s;font-family:inherit}
button:hover{opacity:.82}
button:active{opacity:.65}
.btn-p{background:var(--accent);color:#09091a;font-weight:600}
.btn-s{background:var(--surf);color:var(--text);border:1px solid var(--border)}
.btn-sm{padding:6px 12px;font-size:12px}

.footer{display:flex;justify-content:flex-end;gap:8px;margin-top:24px;
        padding-top:16px;border-top:1px solid var(--border)}
.msg{font-size:11px;margin-top:6px;min-height:16px;color:var(--muted)}
.msg.err{color:var(--err)}
.msg.ok{color:var(--ok)}
</style>
</head>
<body>
<h2>TabAlong Preferences</h2>

<h3>Tab type priority</h3>
<p class="hint">Drag to reorder. Uncheck to skip a type entirely.</p>
<ul class="chain-list" id="chainList"></ul>

<h3>Quality filter</h3>
<div class="row">
  <label>Min votes</label>
  <input type="range" id="minVotes" min="0" max="500" step="5" value="25"
         oninput="document.getElementById('minVotesVal').textContent=this.value">
  <span class="val" id="minVotesVal">25</span>
</div>

<h3>Navigation mode</h3>
<div class="radio-group">
  <label><input type="radio" name="mode" value="follow">
    <span><strong>Follow</strong> — navigate automatically on every track change</span></label>
  <label><input type="radio" name="mode" value="manual">
    <span><strong>Manual</strong> — show the song but wait for me to click "Find Tab"</span></label>
</div>

<h3>Open tabs in</h3>
<div class="radio-group">
  <label><input type="radio" name="dest" value="webview">
    <span>App window <span style="color:var(--muted)">(recommended — single window, no tab spam)</span></span></label>
  <label><input type="radio" name="dest" value="browser">
    <span>Default browser</span></label>
</div>

<hr>

<h3>License</h3>
<div class="lic-status inactive" id="licStatus">Checking…</div>
<div class="lic-row">
  <input class="key-input" type="text" id="licKey"
         placeholder="Paste your license key here" spellcheck="false" autocomplete="off">
  <button class="btn-s btn-sm" onclick="doActivate()">Activate</button>
</div>
<div class="msg" id="licMsg"></div>
<p style="margin-top:10px;font-size:11px;color:var(--muted)">
  Purchase at <em>gumroad.com</em> · $9 one-time · unlocks auto-resolution and Follow mode
</p>

<div class="footer">
  <button class="btn-s" onclick="window.pywebview.api.cancel()">Cancel</button>
  <button class="btn-p" onclick="doSave()">Save</button>
</div>

<script>
let chainEnabled={};

function init(raw){
  const d=JSON.parse(raw);
  const chain=d.preference_chain||[];
  const allTypes=d.all_types||[];
  const inChain=new Set(chain);
  const ordered=[...chain,...allTypes.filter(t=>!inChain.has(t))];
  allTypes.forEach(t=>{chainEnabled[t]=inChain.has(t);});
  renderList(ordered);

  const mv=document.getElementById('minVotes');
  mv.value=d.min_votes||25;
  document.getElementById('minVotesVal').textContent=mv.value;

  document.querySelectorAll('input[name=mode]').forEach(r=>{r.checked=r.value===d.mode;});
  document.querySelectorAll('input[name=dest]').forEach(r=>{
    r.checked=r.value===(d.use_webview?'webview':'browser');
  });

  setLicStatus(d.license_active,d.license_key||'');
}

function renderList(ordered){
  const ul=document.getElementById('chainList');
  ul.innerHTML='';
  ordered.forEach(type=>{
    const li=document.createElement('li');
    li.className='chain-item';li.draggable=true;li.dataset.type=type;
    li.innerHTML=`<span class="handle">&#x2807;</span>`+
      `<input type="checkbox" ${chainEnabled[type]?'checked':''}`+
      ` onchange="chainEnabled['${type}']=this.checked">`+
      `<span class="type-label">${type}</span>`;
    addDrag(li);
    ul.appendChild(li);
  });
}

let dragSrc=null;
function addDrag(el){
  el.addEventListener('dragstart',e=>{dragSrc=el;el.classList.add('dragging');
    e.dataTransfer.effectAllowed='move';});
  el.addEventListener('dragend',()=>{el.classList.remove('dragging');
    document.querySelectorAll('.chain-item').forEach(i=>i.classList.remove('drag-over'));});
  el.addEventListener('dragover',e=>{e.preventDefault();e.dataTransfer.dropEffect='move';
    document.querySelectorAll('.chain-item').forEach(i=>i.classList.remove('drag-over'));
    el.classList.add('drag-over');});
  el.addEventListener('drop',e=>{e.preventDefault();
    if(dragSrc&&dragSrc!==el){
      const ul=document.getElementById('chainList');
      const items=[...ul.children];
      const si=items.indexOf(dragSrc),di=items.indexOf(el);
      if(si<di)ul.insertBefore(dragSrc,el.nextSibling);else ul.insertBefore(dragSrc,el);}});
}

function setLicStatus(active,key){
  const el=document.getElementById('licStatus');
  if(active){el.className='lic-status active';el.textContent='✓ Pro — auto-resolution active';}
  else{el.className='lic-status inactive';el.textContent='✗ Free tier — navigates to search page only';}
  if(key)document.getElementById('licKey').value=key;
}

async function doActivate(){
  const key=document.getElementById('licKey').value.trim();
  const msg=document.getElementById('licMsg');
  if(!key)return;
  msg.className='msg';msg.textContent='Verifying…';
  try{
    const r=JSON.parse(await window.pywebview.api.activate_license(key));
    if(r.ok){msg.className='msg ok';msg.textContent=r.message;setLicStatus(true,key);}
    else{msg.className='msg err';msg.textContent=r.message;}
  }catch(e){msg.className='msg err';msg.textContent='Could not reach verification server.';}
}

function doSave(){
  const ul=document.getElementById('chainList');
  const allOrdered=[...ul.children].map(li=>li.dataset.type);
  const chain=allOrdered.filter(t=>chainEnabled[t]);
  const mode=document.querySelector('input[name=mode]:checked')?.value||'follow';
  const useWebview=document.querySelector('input[name=dest]:checked')?.value==='webview';
  window.pywebview.api.save_prefs(JSON.stringify({
    preference_chain:chain,
    min_votes:parseInt(document.getElementById('minVotes').value),
    mode:mode,
    use_webview:useWebview,
  }));
}

window.addEventListener('pywebviewready',()=>{
  window.pywebview.api.get_prefs().then(init);
});
</script>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# JS-exposed API class
# ---------------------------------------------------------------------------

class _PrefsAPI:
    """Methods on this class are callable from the preferences page JS."""

    def __init__(
        self,
        prefs: Prefs,
        on_save: Callable[[Prefs], None],
        close_fn: Callable[[], None],
    ) -> None:
        self._prefs = prefs
        self._on_save = on_save
        self._close = close_fn

    def get_prefs(self) -> str:
        lic = check_license()
        return json.dumps({
            "all_types": ALL_TAB_TYPES,
            "preference_chain": self._prefs.preference_chain,
            "min_votes": self._prefs.min_votes,
            "mode": self._prefs.mode,
            "use_webview": self._prefs.use_webview,
            "license_active": lic.is_pro,
            "license_key": get_stored_key() or "",
        })

    def save_prefs(self, raw: str) -> None:
        try:
            data = json.loads(raw)
            if data.get("preference_chain") is not None:
                self._prefs.preference_chain = data["preference_chain"]
            if data.get("min_votes") is not None:
                self._prefs.min_votes = int(data["min_votes"])
            if data.get("mode") in ("follow", "manual"):
                self._prefs.mode = data["mode"]
            if "use_webview" in data:
                self._prefs.use_webview = bool(data["use_webview"])
            self._prefs.save()
            self._on_save(self._prefs)
        except Exception as exc:
            logger.exception("Failed to save prefs: %s", exc)
        finally:
            self._close()

    def activate_license(self, key: str) -> str:
        result = activate(key)
        return json.dumps({"ok": result.is_pro, "message": result.message})

    def cancel(self) -> None:
        self._close()


# ---------------------------------------------------------------------------
# Public opener
# ---------------------------------------------------------------------------

def open_prefs_window(
    prefs: Prefs,
    on_save: Optional[Callable[[Prefs], None]] = None,
) -> None:
    """Create and show the preferences window.

    Safe to call from any thread after pywebview.start() has been called.
    """
    try:
        import webview
    except ImportError:
        logger.error("pywebview not installed — cannot open preferences window")
        return

    win_ref: list = [None]

    def close():
        if win_ref[0]:
            try:
                win_ref[0].destroy()
            except Exception:
                pass

    api = _PrefsAPI(prefs, on_save=on_save or (lambda _: None), close_fn=close)

    win = webview.create_window(
        title="TabAlong Preferences",
        html=_HTML,
        js_api=api,
        width=520,
        height=680,
        resizable=False,
        on_top=True,
    )
    win_ref[0] = win

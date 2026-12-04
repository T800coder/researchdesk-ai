"""Local labelling page for the headline set. Standard library only.

Runs on http://127.0.0.1:8765 (this machine only). Shows one headline at a time, saves
each label immediately to data/curated/, and never shows any model output.
Usage: python -m researchdesk.eval.label_app [primary|second]
"""

from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from researchdesk.config import load_settings
from researchdesk.eval import labels as L

HOST, PORT = "127.0.0.1", 8765


def load_items(jsonl: Path) -> dict[str, dict[str, Any]]:
    items: dict[str, dict[str, Any]] = {}
    for line in jsonl.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rec = json.loads(line)
            items[rec["id"]] = rec
    return items


PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Headline labelling</title>
<style>
 body{font:16px/1.5 -apple-system,system-ui,sans-serif;max-width:760px;margin:32px auto;padding:0 16px;
      color:#1d1d1f;background:#fafafa}
 .card{background:#fff;border:1px solid #ddd;border-radius:10px;padding:20px 24px}
 .meta{color:#666;font-size:14px}.title{font-size:21px;font-weight:600;margin:10px 0 18px}
 fieldset{border:none;padding:0;margin:0 0 14px}legend{font-weight:600;margin-bottom:6px}
 label{display:inline-block;margin:0 12px 6px 0;cursor:pointer}
 button{font:inherit;padding:8px 16px;border-radius:8px;border:1px solid #888;background:#fff;cursor:pointer}
 button.primary{background:#1d1d1f;color:#fff;border-color:#1d1d1f}
 .bar{height:6px;background:#e5e5e5;border-radius:3px;margin:12px 0 20px}
 .bar div{height:6px;background:#1d1d1f;border-radius:3px}
 #err{color:#b00020;min-height:22px}
</style></head><body>
<h2>Headline labelling <span class="meta" id="who"></span></h2>
<div class="meta" id="progress"></div><div class="bar"><div id="fill"></div></div>
<div class="card">
 <div class="meta" id="info"></div>
 <div class="title" id="title"></div>
 <form id="f">
  <fieldset><legend>Is the company the subject of this headline?</legend><span id="subject"></span></fieldset>
  <fieldset><legend>Effect for the company's shareholders</legend><span id="effect"></span></fieldset>
  <fieldset id="fs_event_type"><legend>Event type</legend><span id="event_type"></span></fieldset>
  <fieldset id="fs_materiality"><legend>Materiality</legend><span id="materiality"></span></fieldset>
 </form>
 <div id="err"></div>
 <button id="prev">Previous</button> <button class="primary" id="save">Save and next</button>
</div>
<p class="meta">Label from the headline text alone. Guide: docs/label_guide_news.md</p>
<script>
const OPTS = __OPTS__;
let items=[], labels={}, i=0;
function radios(name, values){
  document.getElementById(name).innerHTML = values.map(v =>
   `<label><input type="radio" name="${name}" value="${v}"> ${v.replaceAll('_',' ')}</label>`).join('');
}
for (const [k,v] of Object.entries(OPTS)) radios(k, v);
for (const k of ['event_type','materiality']) if (!(k in OPTS)) document.getElementById('fs_'+k).style.display='none';
function show(){
  const it = items[i], done = Object.keys(labels).length;
  document.getElementById('progress').textContent = `Item ${i+1} of ${items.length}, ${done} labelled`;
  document.getElementById('fill').style.width = (100*done/items.length)+'%';
  document.getElementById('info').textContent = `${it.ticker} (searched: "${it.query}") | ${it.source||'unknown source'} | ${it.published.slice(0,10)}`;
  document.getElementById('title').textContent = it.title;
  const l = labels[it.id] || {};
  for (const k of Object.keys(OPTS))
    document.querySelectorAll(`input[name=${k}]`).forEach(r => r.checked = (r.value === l[k]));
  document.getElementById('err').textContent='';
}
async function save(){
  const body = {id: items[i].id};
  for (const k of Object.keys(OPTS)){
    const c = document.querySelector(`input[name=${k}]:checked`);
    if (!c){ document.getElementById('err').textContent = 'Please answer every question.'; return; }
    body[k] = c.value;
  }
  const r = await fetch('/api/label',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  const j = await r.json();
  if (!r.ok){ document.getElementById('err').textContent = j.error; return; }
  labels[body.id] = body;
  const next = items.findIndex((x,k) => k>i && !labels[x.id]);
  i = next >= 0 ? next : Math.min(i+1, items.length-1);
  if (Object.keys(labels).length === items.length)
    document.getElementById('err').textContent = 'All items labelled. You can close this page.';
  show();
}
document.getElementById('save').onclick = save;
document.getElementById('prev').onclick = () => { if (i>0){ i--; show(); } };
fetch('/api/items').then(r=>r.json()).then(j => {
  items=j.items; labels=j.labels; document.getElementById('who').textContent='('+j.labeller+' labeller)';
  const first = items.findIndex(x => !labels[x.id]); i = first >= 0 ? first : 0; show();
});
</script></body></html>"""


def make_handler(labeller: str, items: dict[str, dict[str, Any]], out: Path) -> type:
    order = L.labeller_ids(list(items), labeller)
    known = set(order)
    all_opts = {"subject": L.SUBJECT, "effect": L.EFFECT, "event_type": L.EVENT_TYPES,
                "materiality": L.MATERIALITY}
    fields = L.fields_for(labeller)
    opts = {k: all_opts[k] for k in fields}
    page = PAGE.replace("__OPTS__", json.dumps(opts)).encode("utf-8")

    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, obj: Any) -> None:
            self._send(code, json.dumps(obj).encode("utf-8"), "application/json")

        def do_GET(self) -> None:  # noqa: N802
            if self.path == "/":
                self._send(200, page, "text/html; charset=utf-8")
            elif self.path == "/api/items":
                fields = ("id", "ticker", "query", "title", "source", "published")
                self._json(200, {
                    "labeller": labeller,
                    "items": [{k: items[i][k] for k in fields} for i in order],
                    "labels": L.read_labels(out),
                })
            else:
                self._send(404, b"not found", "text/plain")

        def do_POST(self) -> None:  # noqa: N802
            if self.path != "/api/label":
                self._send(404, b"not found", "text/plain")
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                row = L.validate(json.loads(self.rfile.read(length)), known, fields)
            except (L.LabelError, ValueError) as exc:
                self._json(400, {"error": str(exc)})
                return
            L.write_label(out, row)
            self._json(200, {"ok": True})

        def log_message(self, *args: Any) -> None:
            return

    return Handler


def main(labeller: str = "human") -> None:
    if labeller not in L.LABELLERS:
        raise SystemExit(f"labeller must be one of {sorted(L.LABELLERS)}")
    s = load_settings()
    items = load_items(s.data_raw / "news" / "headline_set_v1.jsonl")
    out = s.data_curated / L.file_for(labeller)
    server = ThreadingHTTPServer((HOST, PORT), make_handler(labeller, items, out))
    print(f"Labelling page: http://{HOST}:{PORT}  (labels -> {out})  Ctrl+C to stop")
    server.serve_forever()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "human")

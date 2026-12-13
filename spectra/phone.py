"""Phone control over home Wi-Fi. Only runs while the Phone window is open."""
from __future__ import annotations

import json
import queue
import secrets
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

PAGE = r"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1">
<title>Spectra remote</title>
<style>
:root{--bg:#0d0f14;--card:#171a22;--fg:#e9ecf2;--mut:#8a93a6;--acc:#7c5cff}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px system-ui,-apple-system,Segoe UI,sans-serif;padding:16px}
h1{font-size:20px;margin:4px 0 2px}.sub{color:var(--mut);font-size:13px;margin-bottom:14px}
.card{background:var(--card);border-radius:14px;padding:14px;margin-bottom:12px}
label{display:flex;justify-content:space-between;font-size:14px;margin:10px 0 4px}label b{color:var(--acc)}
input[type=range]{width:100%;accent-color:var(--acc);height:28px}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:8px}
button{background:#232838;color:var(--fg);border:0;border-radius:10px;padding:12px 8px;font-size:14px}
button.on{background:var(--acc)}button:active{opacity:.7}
</style></head><body>
<h1 style="letter-spacing:4px">SPECTRA</h1><div class="sub" id="who">Connected</div>
<div class="card" id="sliders"></div>
<div class="card"><div style="margin-bottom:8px;color:var(--mut)">Scene presets</div><div class="grid" id="scenes"></div></div>
<div class="card grid">
 <button id="xh">Crosshair</button><button onclick="send({reset:1})">Reset look</button>
</div>
<div style="text-align:center;color:var(--mut);font-size:12px;margin:18px 0 8px">SPECTRA · made by <b style="color:#B39DFF;letter-spacing:2px">TM</b></div>
<script>
const T=new URLSearchParams(location.search).get('t');
const S=[["saturation","Saturation",0,300,1],["vibrance","Vibrance",50,350,1],["brightness","Brightness",-50,50,1],
["contrast","Contrast",50,150,1],["gamma","Gamma",0.5,2,0.05],["temperature","Temperature",3000,10000,100]];
let timer=null,pending={};
function send(o){Object.assign(pending,o);clearTimeout(timer);timer=setTimeout(()=>{
 fetch('/api/set?t='+T,{method:'POST',body:JSON.stringify(pending)}).then(r=>r.json()).then(paint);pending={}},60)}
function paint(st){
 document.getElementById('who').textContent='Editing: '+st.target;
 for(const [k]of S){const i=document.getElementById('i_'+k);if(i&&document.activeElement!==i){i.value=st.look[k]}
  const v=document.getElementById('v_'+k);if(v)v.textContent=st.look[k]}
 document.getElementById('xh').className=st.crosshair?'on':'';}
const box=document.getElementById('sliders');
for(const [k,n,lo,hi,st]of S){box.insertAdjacentHTML('beforeend',
 `<label>${n}<b id="v_${k}"></b></label><input id="i_${k}" type="range" min="${lo}" max="${hi}" step="${st}">`);}
for(const [k]of S){const i=document.getElementById('i_'+k);i.oninput=()=>{document.getElementById('v_'+k).textContent=i.value;send({[k]:+i.value})}}
fetch('/api/state?t='+T).then(r=>r.json()).then(st=>{
 const g=document.getElementById('scenes');
 for(const s of st.scenes){const b=document.createElement('button');b.textContent=s;b.onclick=()=>send({scene:s});g.appendChild(b)}
 paint(st)});
document.getElementById('xh').onclick=()=>send({crosshair:'toggle'});
setInterval(()=>fetch('/api/state?t='+T).then(r=>r.json()).then(paint),3000);
</script></body></html>"""


def lan_ip() -> str:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))  # no packet is sent; just picks the LAN interface
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


class PhoneServer:
    """get_state() -> dict is called from the HTTP thread; changes go into self.inbox
    and the UI thread drains it, so Tk is never touched off the main thread."""

    def __init__(self, port: int, get_state):
        self.port = port
        self.get_state = get_state
        self.token = secrets.token_urlsafe(8)
        self.inbox: "queue.Queue[dict]" = queue.Queue()
        self.httpd = None
        self.thread = None

    @property
    def url(self) -> str:
        return f"http://{lan_ip()}:{self.port}/?t={self.token}"

    def start(self) -> None:
        server = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):  # keep quiet
                pass

            def _auth(self):
                q = parse_qs(urlparse(self.path).query)
                if q.get("t", [""])[0] != server.token:
                    self.send_error(403, "Wrong or missing code")
                    return False
                return True

            def _json(self, obj):
                body = json.dumps(obj).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if not self._auth():
                    return
                path = urlparse(self.path).path
                if path == "/":
                    body = PAGE.encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                elif path == "/api/state":
                    self._json(server.get_state())
                else:
                    self.send_error(404)

            def do_POST(self):
                if not self._auth():
                    return
                n = min(int(self.headers.get("Content-Length") or 0), 10_000)
                try:
                    data = json.loads(self.rfile.read(n) or b"{}")
                except ValueError:
                    data = {}
                if isinstance(data, dict):
                    server.inbox.put(data)
                state = server.get_state()
                for k, v in data.items() if isinstance(data, dict) else []:
                    if k in state.get("look", {}):
                        state["look"][k] = v
                self._json(state)

        self.httpd = ThreadingHTTPServer(("0.0.0.0", self.port), Handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def stop(self) -> None:
        if self.httpd:
            self.httpd.shutdown()
            self.httpd.server_close()
            self.httpd = None

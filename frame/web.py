"""Routes for the photo web UI: list, upload and delete photos.

Pure Python over frame.httpd and frame.store, so it is tested on CPython
with real sockets. Every route needs HTTP Basic auth (any user name, the
configured password). Requests that change something must also carry the
X-Frame-Request header: browsers cache Basic credentials, and a plain HTML
form on some other web page could otherwise delete photos (CSRF). A
cross-site page cannot add a custom header without a CORS preflight, which
this server never approves.

  GET  /                          the page
  GET  /api/photos                {"photos": [{"name", "size"}], "free": bytes|null}
  PUT  /api/photos/<name>         raw JPEG body; streamed to .tmp, validated, renamed
  POST /api/photos/<name>/delete
"""

import binascii
import json
import time

from frame.httpd import BodySink, Response
from frame.store import StoreError

REALM = 'Basic realm="Photo Frame", charset="UTF-8"'
CSRF_HEADER = "x-frame-request"
MAX_FAILURES = 5
LOCKOUT_S = 60


def _json(status, obj):
    return Response(status, json.dumps(obj), "application/json")


def _error(status, message):
    return _json(status, {"error": message})


def _equal(a, b):
    # Constant-time comparison: no early exit that leaks how much matched.
    if len(a) != len(b):
        return False
    diff = 0
    for x, y in zip(a, b):
        diff |= x ^ y
    return diff == 0


def basic_password(header):
    """Password from an Authorization header, or None."""
    if not header or not header[:6].lower() == "basic ":
        return None
    try:
        decoded = binascii.a2b_base64(header[6:].strip())
    except Exception:  # binascii.Error is not on every CircuitPython build
        return None
    colon = decoded.find(b":")
    return None if colon < 0 else decoded[colon + 1:]


class _UploadSink(BodySink):
    def __init__(self, upload):
        self.upload = upload

    def write(self, chunk):
        self.upload.write(chunk)

    def finish(self):
        info = self.upload.commit()
        return _json(201, {"name": self.upload.name, "width": info.width,
                           "height": info.height})

    def abort(self):
        self.upload.abort()


class WebUI:
    def __init__(self, store, password, clock=time.monotonic, log=None):
        if not password:
            raise ValueError("web UI needs a password")
        self.store = store
        self.password = password.encode()
        self.clock = clock
        self.log = log or (lambda msg: None)
        self.failures = 0
        self.locked_until = 0

    def __call__(self, req):
        denied = self._check_auth(req)
        if denied is not None:
            return denied
        path = req.path
        if path == "/" or path == "/index.html":
            if req.method != "GET":
                return _error(405, "method not allowed")
            return Response(200, PAGE, "text/html; charset=utf-8")
        if path == "/api/photos":
            if req.method != "GET":
                return _error(405, "method not allowed")
            photos = [{"name": n, "size": s} for n, s in self.store.entries()]
            return _json(200, {"photos": photos, "free": self.store.free_bytes()})
        if path.startswith("/api/photos/"):
            rest = path[len("/api/photos/"):]
            if req.header(CSRF_HEADER) != "1":
                return _error(403, "missing X-Frame-Request header")
            if rest.endswith("/delete"):
                if req.method != "POST":
                    return _error(405, "method not allowed")
                return self._delete(rest[:-len("/delete")])
            if req.method != "PUT":
                return _error(405, "method not allowed")
            return self._upload(rest, req.content_length)
        return _error(404, "not found")

    def _check_auth(self, req):
        now = self.clock()
        if now < self.locked_until:
            return _error(429, "too many wrong passwords; try again in a minute")
        given = basic_password(req.header("authorization"))
        if given is not None and _equal(given, self.password):
            self.failures = 0
            return None
        if given is not None:
            self.failures += 1
            self.log("web: wrong password from %s" % (req.client[0] if req.client else "?"))
            if self.failures >= MAX_FAILURES:
                self.failures = 0
                self.locked_until = now + LOCKOUT_S
        return Response(401, "authentication required", headers=[("WWW-Authenticate", REALM)])

    def _upload(self, name, length):
        if length is None:
            return _error(411, "Content-Length required")
        try:
            upload = self.store.begin_upload(name, length)
        except StoreError as e:
            return _error(e.status, str(e))
        except OSError as e:
            return _error(500, "cannot write to the card (%s)" % e)
        self.log("web: receiving %s (%d bytes)" % (name, length))
        return _UploadSink(upload)

    def _delete(self, name):
        try:
            self.store.delete(name)
        except StoreError as e:
            return _error(e.status, str(e))
        self.log("web: deleted %s" % name)
        return Response(204)


PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Photo Frame</title>
<style>
body{font:16px system-ui,sans-serif;margin:0 auto;max-width:46rem;padding:1rem;color:#222}
h1{font-size:1.4rem}
#drop{border:2px dashed #999;border-radius:8px;padding:1.5rem;text-align:center;margin:1rem 0}
#drop.over{background:#eef}
table{width:100%;border-collapse:collapse}
td{padding:.35rem .25rem;border-bottom:1px solid #ddd;word-break:break-all}
td.n{text-align:right;white-space:nowrap}
button{font:inherit;padding:.2rem .6rem}
#status{min-height:1.5em}
.err{color:#b00}
</style></head><body>
<h1>Photo Frame</h1>
<div id="drop"><p>Drop JPEG photos here, or</p>
<input type="file" id="files" accept=".jpg,.jpeg,image/jpeg" multiple>
<p><label><input type="checkbox" id="full"> Upload at full size (slower to show, uses more card space)</label></p></div>
<p id="status"></p>
<p id="summary"></p>
<table><tbody id="list"></tbody></table>
<script>
const H={"X-Frame-Request":"1"};
const $=id=>document.getElementById(id);
function mb(n){return (n/1048576).toFixed(1)+" MB";}
function say(t,err){const s=$("status");s.textContent=t;s.className=err?"err":"";}
function clean(name){
  let base=name.replace(/\\.[^.]*$/,"").replace(/[^A-Za-z0-9._-]/g,"_").replace(/\\.\\.+/g,".");
  base=base.replace(/^[._]+/,"")||"photo";
  return base.slice(0,95)+".jpg";
}
async function refresh(){
  const r=await fetch("/api/photos");
  if(!r.ok){say("Could not load the photo list ("+r.status+")",true);return;}
  const d=await r.json(), body=$("list");
  body.textContent="";
  for(const p of d.photos){
    const tr=document.createElement("tr");
    const a=document.createElement("td");a.textContent=p.name;
    const b=document.createElement("td");b.className="n";b.textContent=mb(p.size);
    const c=document.createElement("td");c.className="n";
    const x=document.createElement("button");x.textContent="Delete";
    x.onclick=()=>del(p.name);c.appendChild(x);
    tr.append(a,b,c);body.appendChild(tr);
  }
  $("summary").textContent=d.photos.length+" photos"+(d.free==null?"":", "+mb(d.free)+" free");
}
async function del(name){
  if(!confirm("Delete "+name+"?"))return;
  const r=await fetch("/api/photos/"+encodeURIComponent(name)+"/delete",{method:"POST",headers:H});
  if(!r.ok){say("Delete failed: "+(await r.text()),true);}
  refresh();
}
function put(file,name,i,n){
  return new Promise(res=>{
    const x=new XMLHttpRequest();
    x.open("PUT","/api/photos/"+encodeURIComponent(name));
    x.setRequestHeader("X-Frame-Request","1");
    x.upload.onprogress=e=>say("Uploading "+i+"/"+n+": "+name+" "+Math.round(100*e.loaded/e.total)+"%");
    x.onload=()=>res({ok:x.status==201,text:x.responseText});
    x.onerror=()=>res({ok:false,text:"connection lost"});
    x.send(file);
  });
}
// The frame decodes in software at about 1-2 MP/s, so a 12 MP original
// takes several seconds per slide. Shrinking here to what the screen can
// show (short side 1280, long side at most 4096 for panoramas) makes that
// well under a second. createImageBitmap applies the EXIF orientation, so
// the result is stored upright.
const SHORT=1280,LONG=4096;
async function shrink(file){
  let img;
  try{img=await createImageBitmap(file);}catch(e){return file;}
  const w=img.width,h=img.height;
  const s=Math.min(1,SHORT/Math.min(w,h),LONG/Math.max(w,h));
  if(s>=1&&file.type=="image/jpeg"){img.close();return file;}
  const c=document.createElement("canvas");
  c.width=Math.max(1,Math.round(w*s));c.height=Math.max(1,Math.round(h*s));
  const g=c.getContext("2d");g.imageSmoothingQuality="high";
  g.drawImage(img,0,0,c.width,c.height);img.close();
  const b=await new Promise(r=>c.toBlob(r,"image/jpeg",0.92));
  return b||file;
}
async function upload(files){
  let ok=0;const errs=[];
  for(let i=0;i<files.length;i++){
    const f=files[i],name=clean(f.name);
    let body=f;
    if(!$("full").checked){say("Preparing "+(i+1)+"/"+files.length+": "+name);body=await shrink(f);}
    const r=await put(body,name,i+1,files.length);
    if(r.ok)ok++;else{let m=r.text;try{m=JSON.parse(m).error}catch(e){}errs.push(name+": "+m);}
  }
  say(ok+" uploaded"+(errs.length?"; failed: "+errs.join("; "):""),errs.length>0);
  refresh();
}
$("files").onchange=e=>{upload([...e.target.files]);e.target.value="";};
const d=$("drop");
d.ondragover=e=>{e.preventDefault();d.className="over";};
d.ondragleave=()=>d.className="";
d.ondrop=e=>{e.preventDefault();d.className="";upload([...e.dataTransfer.files]);};
refresh();
</script></body></html>
"""

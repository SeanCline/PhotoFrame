"""Routes for the photo web UI: list, upload and delete photos.

Pure Python over frame.httpd and frame.store, so it is tested on CPython
with real sockets. Every route needs HTTP Basic auth (any user name, the
configured password). Requests that change something must also carry the
X-Frame-Request header: browsers cache Basic credentials, and a plain HTML
form on some other web page could otherwise delete photos (CSRF). A
cross-site page cannot add a custom header without a CORS preflight, which
this server never approves.

  GET  /                          the page
  GET  /api/photos                {"photos": [{"name", "size", "thumb"}], "free": bytes|null}
  GET  /api/photos/<name>         the photo
  PUT  /api/photos/<name>         raw JPEG body; streamed to .tmp, validated, renamed
  POST /api/photos/<name>/delete  also deletes its thumbnail
  GET  /api/thumbs/<name>         the photo's thumbnail (404 if none)
  PUT  /api/thumbs/<name>         a thumbnail the browser made; the frame
                                  cannot make them quickly itself
"""

import binascii
import json
import time

from frame.httpd import BodySink, FileResponse, Response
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


class _ThumbSink(_UploadSink):
    def finish(self):
        self.upload.commit()
        return Response(201)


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
        try:
            return self._route(req)
        except OSError as e:
            self.log("web: cannot read the card (%s)" % e)
            return _error(500, "the frame can't read its photo card; try again in a minute")

    def _route(self, req):
        path = req.path
        if path == "/" or path == "/index.html":
            if req.method != "GET":
                return _error(405, "method not allowed")
            return Response(200, PAGE, "text/html; charset=utf-8")
        if path == "/api/photos":
            if req.method != "GET":
                return _error(405, "method not allowed")
            photos = [{"name": n, "size": s, "thumb": t} for n, s, t in self.store.entries()]
            return _json(200, {"photos": photos, "free": self.store.free_bytes()})
        if path.startswith("/api/photos/"):
            rest = path[len("/api/photos/"):]
            if req.method == "GET":
                return self._serve(self.store.photo_size(rest), self.store.photo_path(rest))
            if req.header(CSRF_HEADER) != "1":
                return _error(403, "missing X-Frame-Request header")
            if rest.endswith("/delete"):
                if req.method != "POST":
                    return _error(405, "method not allowed")
                return self._delete(rest[:-len("/delete")])
            if req.method != "PUT":
                return _error(405, "method not allowed")
            return self._upload(rest, req.content_length)
        if path.startswith("/api/thumbs/"):
            name = path[len("/api/thumbs/"):]
            if req.method == "GET":
                size = self.store.thumb_size(name) if self.store.photo_size(name) is not None else None
                return self._serve(size, self.store.thumb_path(name))
            if req.header(CSRF_HEADER) != "1":
                return _error(403, "missing X-Frame-Request header")
            if req.method != "PUT":
                return _error(405, "method not allowed")
            return self._upload_thumb(name, req.content_length)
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

    def _serve(self, size, path):
        if size is None:
            return _error(404, "not found")
        # Names are unique while a photo exists; the page adds ?v=<size> so a
        # replaced photo gets a fresh URL.
        return FileResponse(path, size, "image/jpeg", cache="private, max-age=86400")

    def _upload_thumb(self, name, length):
        if length is None:
            return _error(411, "Content-Length required")
        try:
            upload = self.store.begin_thumb(name, length)
        except StoreError as e:
            return _error(e.status, str(e))
        except OSError as e:
            return _error(500, "cannot write to the card (%s)" % e)
        return _ThumbSink(upload)

    def _delete(self, name):
        try:
            self.store.delete(name)
        except StoreError as e:
            return _error(e.status, str(e))
        self.log("web: deleted %s" % name)
        return Response(204)


PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Photo Frame</title>
<style>
body{font:16px system-ui,sans-serif;margin:0 auto;max-width:64rem;padding:1rem;color:#222}
h1{font-size:1.4rem;margin:.2rem 0}
#drop{border:2px dashed #999;border-radius:8px;padding:1rem;text-align:center;margin:1rem 0}
#drop.over{background:#eef}
#drop p{margin:.4rem 0}
button{font:inherit;padding:.25rem .7rem}
#status{min-height:1.5em}
.err{color:#b00}
.bar{display:flex;gap:.6rem;align-items:center;flex-wrap:wrap;position:sticky;top:0;background:#fff;padding:.5rem 0;z-index:2}
.bar .grow{flex:1}
#grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:8px}
.card{position:relative;aspect-ratio:1;background:#ddd;border-radius:6px;overflow:hidden;cursor:pointer;user-select:none}
.card img{width:100%;height:100%;object-fit:cover;display:block}
.card .name{position:absolute;top:0;left:0;right:0;padding:.35rem 2.1rem .9rem .45rem;font-size:.8rem;line-height:1.2;color:#fff;
  background:linear-gradient(rgba(0,0,0,.75),rgba(0,0,0,0));word-break:break-all;text-shadow:0 0 2px #000}
.card input{position:absolute;top:.35rem;right:.35rem;width:1.25rem;height:1.25rem;margin:0;cursor:pointer}
.card .size{position:absolute;bottom:.3rem;right:.45rem;color:#fff;font-size:.75rem;text-shadow:0 0 3px #000}
.card.sel{outline:4px solid #2a6ee8;outline-offset:-4px}
.card.sel img{opacity:.75}
</style></head><body>
<h1>Photo Frame</h1>
<div id="drop"><p>Drop JPEG photos here, or <input type="file" id="files" accept=".jpg,.jpeg,image/jpeg" multiple></p>
<p><label><input type="checkbox" id="full"> Upload at full size (slower to show, uses more card space)</label></p></div>
<p id="status"></p>
<div class="bar"><span id="summary" class="grow"></span><span id="count"></span>
<button id="all">Select all</button><button id="delsel" disabled>Delete selected</button></div>
<div id="grid"></div>
<script>
const H={"X-Frame-Request":"1"};
const $=id=>document.getElementById(id);
const enc=encodeURIComponent;
function mb(n){return (n/1048576).toFixed(1)+" MB";}
function say(t,err){const s=$("status");s.textContent=t;s.className=err?"err":"";}
function clean(name){
  let base=name.replace(/\.[^.]*$/,"").replace(/[^A-Za-z0-9._-]/g,"_").replace(/\.\.+/g,".");
  base=base.replace(/^[._]+/,"")||"photo";
  return base.slice(0,95)+".jpg";
}
let photos=[];
const sel=new Set();
const thumbs=new Map();  // name|size -> object URL, so a refresh doesn't fetch again
let gen=0;
async function refresh(){
  const r=await fetch("/api/photos");
  if(!r.ok){
    let m=r.status;try{m=(await r.json()).error}catch(e){}
    say("Could not load the photo list: "+m,true);return;
  }
  const d=await r.json();
  photos=d.photos;
  const names=new Set(photos.map(p=>p.name));
  for(const n of [...sel])if(!names.has(n))sel.delete(n);
  $("summary").textContent=photos.length+" photos"+(d.free==null?"":", "+mb(d.free)+" free");
  render();
}
function render(){
  const g=$("grid");g.textContent="";
  const todo=[];
  for(const p of photos){
    const card=document.createElement("div");card.className="card"+(sel.has(p.name)?" sel":"");
    const img=document.createElement("img");img.alt="";
    const name=document.createElement("div");name.className="name";name.textContent=p.name;
    const box=document.createElement("input");box.type="checkbox";box.checked=sel.has(p.name);
    box.setAttribute("aria-label","Select "+p.name);
    const size=document.createElement("div");size.className="size";size.textContent=mb(p.size);
    const toggle=on=>{if(on)sel.add(p.name);else sel.delete(p.name);box.checked=on;card.classList.toggle("sel",on);bar();};
    box.onclick=e=>{e.stopPropagation();toggle(box.checked);};
    card.onclick=()=>toggle(!sel.has(p.name));
    card.append(img,name,box,size);g.appendChild(card);
    const url=thumbs.get(p.name+"|"+p.size);
    if(url)img.src=url;else todo.push([p,img]);
  }
  bar();
  loadThumbs(todo,++gen);
}
function bar(){
  $("count").textContent=sel.size?sel.size+" selected":"";
  $("delsel").disabled=!sel.size;
  $("all").textContent=photos.length&&sel.size==photos.length?"Select none":"Select all";
}
// One request at a time: the frame serves a single connection.
async function loadThumbs(list,g){
  for(const [p,img] of list){
    if(g!==gen)return;
    try{
      let blob=null;
      if(p.thumb){const r=await fetch("/api/thumbs/"+enc(p.name)+"?v="+p.size);if(r.ok)blob=await r.blob();}
      if(!blob){
        // No thumbnail yet (copied onto the card directly): make one from
        // the photo and give it to the frame for next time.
        const r=await fetch("/api/photos/"+enc(p.name)+"?v="+p.size);if(!r.ok)continue;
        blob=await makeThumb(await r.blob());if(!blob)continue;
        await fetch("/api/thumbs/"+enc(p.name),{method:"PUT",headers:H,body:blob});
      }
      const url=URL.createObjectURL(blob);thumbs.set(p.name+"|"+p.size,url);img.src=url;
    }catch(e){}
  }
}
const SHORT=1280,LONG=4096,THUMB=320;
async function scaled(src,s,quality){
  let img;
  try{img=await createImageBitmap(src);}catch(e){return null;}
  const w=img.width,h=img.height,k=s(w,h);
  if(k>=1&&src.type=="image/jpeg"&&quality>0.9){img.close();return src;}
  const c=document.createElement("canvas");
  c.width=Math.max(1,Math.round(w*Math.min(1,k)));c.height=Math.max(1,Math.round(h*Math.min(1,k)));
  const x=c.getContext("2d");x.imageSmoothingQuality="high";
  x.drawImage(img,0,0,c.width,c.height);img.close();
  return await new Promise(r=>c.toBlob(r,"image/jpeg",quality));
}
// The frame decodes in software at about 1-2 MP/s, so a 12 MP original
// takes several seconds per slide. Shrinking here to what the screen can
// show (short side 1280, long side at most 4096 for panoramas) makes that
// well under a second. createImageBitmap applies the EXIF orientation, so
// the result is stored upright.
async function shrink(file){
  return (await scaled(file,(w,h)=>Math.min(SHORT/Math.min(w,h),LONG/Math.max(w,h)),0.92))||file;
}
function makeThumb(src){return scaled(src,(w,h)=>THUMB/Math.min(w,h),0.8);}
// Drawing on a canvas drops the EXIF data, and with it the date the frame
// sorts by, so upload() puts the date back.
const TAKEN=0x9003,DIGITIZED=0x9004,CHANGED=0x0132,EXIF_IFD=0x8769;
async function readDates(file){
  const out={exif:false};
  try{
    const v=new DataView(await file.slice(0,262144).arrayBuffer());
    if(v.getUint16(0)!=0xffd8)return out;
    let p=2;
    while(!(v.getUint16(p)==0xffe1&&v.getUint32(p+4)==0x45786966)){
      if(v.getUint8(p)!=0xff||v.getUint16(p)==0xffda)return out;
      p+=2+v.getUint16(p+2);
    }
    out.exif=true;
    const t=p+10,le=v.getUint16(t)==0x4949,dirs=[v.getUint32(t+4,le)];
    for(const d of dirs){
      const n=v.getUint16(t+d,le);
      for(let i=0;i<n;i++){
        const e=t+d+2+12*i,tag=v.getUint16(e,le),at=v.getUint32(e+8,le);
        if(tag==EXIF_IFD&&dirs.length==1)dirs.push(at);
        else if(tag==TAKEN||tag==DIGITIZED||tag==CHANGED){
          let s="";for(let k=0;k<19;k++)s+=String.fromCharCode(v.getUint8(t+at+k));
          if(/^[12]\d{3}:\d\d:\d\d \d\d:\d\d:\d\d$/.test(s))out[tag]=s;
        }
      }
    }
  }catch(e){}  // cut-off or damaged EXIF: keep what was found
  return out;
}
function localDate(ms){
  const d=new Date(ms),z=n=>String(n).padStart(2,"0");
  return d.getFullYear()+":"+z(d.getMonth()+1)+":"+z(d.getDate())+" "+z(d.getHours())+":"+z(d.getMinutes())+":"+z(d.getSeconds());
}
function withDate(jpeg,dates,file){
  const taken=dates[TAKEN]||dates[DIGITIZED];
  // Not known to be when the photo was taken, so not labelled as that.
  const s=taken||dates[CHANGED]||localDate(file.lastModified);
  const text=taken?44:26,b=new Uint8Array(10+text+20),v=new DataView(b.buffer),t=10;
  const dir=(at,tag,type,n,value)=>{v.setUint16(t+at,1);v.setUint16(t+at+2,tag);v.setUint16(t+at+4,type);v.setUint32(t+at+6,n);v.setUint32(t+at+10,value);};
  v.setUint16(0,0xffe1);v.setUint16(2,b.length-2);v.setUint32(4,0x45786966);
  v.setUint32(t,0x4d4d002a);v.setUint32(t+4,8);
  if(taken){dir(8,EXIF_IFD,4,1,26);dir(26,TAKEN,2,20,text);}
  else dir(8,CHANGED,2,20,text);
  for(let i=0;i<19;i++)b[t+text+i]=s.charCodeAt(i);
  return new Blob([jpeg.slice(0,2),b,jpeg.slice(2)],{type:"image/jpeg"});
}
function put(url,body,label){
  return new Promise(res=>{
    const x=new XMLHttpRequest();
    x.open("PUT",url);
    x.setRequestHeader("X-Frame-Request","1");
    x.upload.onprogress=e=>say(label+" "+Math.round(100*e.loaded/e.total)+"%");
    x.onload=()=>res({ok:x.status==201,status:x.status,text:x.responseText});
    x.onerror=()=>res({ok:false,text:"connection lost"});
    x.send(body);
  });
}
async function upload(files){
  let ok=0;const errs=[];
  for(let i=0;i<files.length;i++){
    const f=files[i],name=clean(f.name),label="Uploading "+(i+1)+"/"+files.length+": "+name;
    say(label);
    let body=$("full").checked?f:await shrink(f);
    const dates=await readDates(f);
    if(body.type=="image/jpeg"&&(body!==f||!dates.exif))body=withDate(body,dates,f);
    const r=await put("/api/photos/"+enc(name),body,label);
    if(!r.ok){let m=r.text;try{m=JSON.parse(m).error}catch(e){}errs.push(name+": "+m);continue;}
    ok++;
    const t=await makeThumb(body);
    if(t){await put("/api/thumbs/"+enc(name),t,label);thumbs.set(name+"|"+body.size,URL.createObjectURL(t));}
  }
  say(ok+" uploaded"+(errs.length?"; failed: "+errs.join("; "):""),errs.length>0);
  refresh();
}
async function delSelected(){
  const names=photos.map(p=>p.name).filter(n=>sel.has(n));
  if(!names.length||!confirm("Delete "+names.length+" photo"+(names.length>1?"s":"")+" from the frame?"))return;
  let ok=0;const errs=[];
  for(let i=0;i<names.length;i++){
    say("Deleting "+(i+1)+"/"+names.length);
    const r=await fetch("/api/photos/"+enc(names[i])+"/delete",{method:"POST",headers:H});
    if(r.ok||r.status==404){ok++;sel.delete(names[i]);}
    else{let m=await r.text();try{m=JSON.parse(m).error}catch(e){}errs.push(names[i]+": "+m);}
  }
  say(ok+" deleted"+(errs.length?"; failed: "+errs.join("; "):""),errs.length>0);
  refresh();
}
$("all").onclick=()=>{
  const all=photos.length&&sel.size==photos.length;
  sel.clear();if(!all)for(const p of photos)sel.add(p.name);
  render();
};
$("delsel").onclick=delSelected;
$("files").onchange=e=>{upload([...e.target.files]);e.target.value="";};
const d=$("drop");
d.ondragover=e=>{e.preventDefault();d.className="over";};
d.ondragleave=()=>d.className="";
d.ondrop=e=>{e.preventDefault();d.className="";upload([...e.dataTransfer.files]);};
refresh();
</script></body></html>
"""

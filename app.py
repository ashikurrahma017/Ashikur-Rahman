import os, secrets, time
import segno
from flask import Flask, request, session, redirect, abort, render_template, Response
from flask_sqlalchemy import SQLAlchemy
from jinja2 import DictLoader

app = Flask(__name__)
url = os.environ.get("DATABASE_URL", "sqlite:///site.db")
for p in ("postgres://", "postgresql://"):
    if url.startswith(p): url = "postgresql+psycopg://" + url[len(p):]
app.config.update(SQLALCHEMY_DATABASE_URI=url, MAX_CONTENT_LENGTH=10*1024*1024,
    SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True},
    SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_SECURE=bool(os.environ.get("RENDER")))
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
db = SQLAlchemy(app)

class Item(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    kind = db.Column(db.String(20), index=True)
    data = db.Column(db.JSON)
    filename = db.Column(db.String(200))
    blob = db.deferred(db.Column(db.LargeBinary))

# field: (name, label, type)
def F(s):
    return [tuple((x.split(":") + ["text"])[:3]) for x in s.split("|")]
SKILL = F("name:Name|score:Skill out of 10:number")
SCHEMA = {
 "profile": ("Profile, photo and all headings", F("name:Name|headline:Headline:area|about:About me:area|location:Location|h_about:About heading|h_exp:Experience heading|h_paper:Research heading|h_skill:Skills heading|footer:Footer text|file:Photo (JPG or PNG):file")),
 "cvphoto": ("CV photo (optional, otherwise the profile photo is used)", F("file:CV photo (JPG or PNG):file")),
 "contact": ("Contact and social media", F("email:Gmail / email|phone:Phone|whatsapp:WhatsApp number with country code|facebook:Facebook link|linkedin:LinkedIn link|github:GitHub link|scholar:Google Scholar link|instagram:Instagram link|youtube:YouTube link|other:Other link")),
 "education": ("About: Education", F("school:School or college name|degree:Degree or exam|years:Years|result:Result|details:Other details:area")),
 "other": ("About: Other (club or institution)", F("school:Club or institution name|details:Details:area|years:Duration")),
 "experience": ("Experience", F("type:Job or internship:select|company:Company name|title:Project or job title|duration:Duration|details:Project details:area|report:Report as text:area|file:Report file (PDF, Word, etc.):file")),
 "paper": ("Research paper", F("title:Title|authors:Authors|abstract:Abstract:area|year:Publishing year|venue:Where published|link:Link to publication (optional)")),
 "software": ("Skills: Engineering and design software", SKILL),
 "office": ("Skills: Office", SKILL),
 "programming": ("Skills: Programming", SKILL),
 "language": ("Skills: Languages", F("name:Name of language|read:Read:check|write:Write:check|speak:Speak:check")),
}

def items(kind):
    return sorted(Item.query.filter_by(kind=kind).all(), key=lambda i: (i.data.get("order", 10**9), i.id))
def profile():
    return items("profile")[0]

SINGLE = ("profile", "cvphoto", "contact")
def single(kind):
    it = Item.query.filter_by(kind=kind).order_by(Item.id).first()
    if not it:
        it = Item(kind=kind, data={}); db.session.add(it); db.session.commit()
    return it

@app.context_processor
def shared():
    ct = single("contact").data
    web = lambda u: u if u.startswith(("https://", "http://")) else "https://" + u
    socials = [(n, web(ct[k])) for k, n in [("facebook","Facebook"),("linkedin","LinkedIn"),("github","GitHub"),("scholar","Google Scholar"),("instagram","Instagram"),("youtube","YouTube"),("other","Website")] if ct.get(k)]
    wa = "".join(x for x in ct.get("whatsapp", "") if x.isdigit())
    return dict(ct=ct, socials=socials, wa=wa, items=items)

def seed():
    db.session.add(Item(kind="profile", data=dict(name="Your Name", headline="", about="", location="", email="", phone="", links="",
        h_about="About me", h_exp="Experience", h_paper="Research papers", h_skill="Skills", footer="")))
    db.session.commit()

@app.before_request
def csrf():
    session.setdefault("csrf", secrets.token_hex(16))
    if request.method == "POST" and request.form.get("csrf") != session["csrf"]: abort(400)

@app.route("/")
def home():
    return render_template("home.html", p=profile())

@app.route("/<any(about, research, experience, skills, contact):page>")
def public(page):
    return render_template("experience_list.html" if page == "experience" else page + ".html", p=profile())

@app.route("/<any(experience, paper):kind>/<int:i>", methods=["GET","POST"])
def detail(kind, i):
    it = Item.query.filter_by(id=i, kind=kind).first_or_404()
    sent = False
    if request.method == "POST" and kind == "paper":
        f = request.form
        db.session.add(Item(kind="request", data={"paper": it.data["title"], "name": f["name"][:100], "email": f["email"][:200], "message": f["message"][:1000]}))
        db.session.commit(); sent = True
    return render_template(kind + ".html", p=profile(), it=it, d=it.data, sent=sent)

SAFE = {"pdf":"application/pdf","jpg":"image/jpeg","jpeg":"image/jpeg","png":"image/png","txt":"text/plain; charset=utf-8"}
@app.route("/file/<int:i>")
def file(i):
    it = db.get_or_404(Item, i)
    if not it.blob: abort(404)
    ext = it.filename.rsplit(".",1)[-1].lower()
    r = Response(it.blob, mimetype=SAFE.get(ext, "application/octet-stream"))
    r.headers.set("Content-Disposition", "inline" if ext in SAFE else "attachment", filename=it.filename)
    r.headers["X-Content-Type-Options"] = "nosniff"
    return r

@app.route("/cv")
def cv():
    site = os.environ.get("SITE_URL", "https://ashikurrahman.onrender.com/")
    cp = single("cvphoto")
    return render_template("cv.html", p=profile(), site=site, qr=segno.make(site).svg_data_uri(scale=4),
        photo=cp if cp.filename else profile())

@app.route("/login", methods=["GET","POST"])
def login():
    if request.method == "POST":
        pw = os.environ.get("ADMIN_PASSWORD", "")
        if pw and secrets.compare_digest(request.form["password"].encode(), pw.encode()):
            session["admin"] = True; return redirect("/admin")
        time.sleep(2)
    return render_template("login.html", p=profile())

PAGES = {"profile": ["profile", "cvphoto"], "contact": ["contact"], "about": ["education", "other"], "experience": ["experience"],
         "research": ["paper"], "skills": ["software", "office", "programming", "language"], "requests": []}

@app.route("/admin")
def admin_start():
    return redirect("/admin/profile" if session.get("admin") else "/login")

@app.route("/admin/<page>", methods=["GET","POST"])
def admin(page):
    if not session.get("admin"): return redirect("/login")
    if page not in PAGES: abort(404)
    kinds = PAGES[page]
    edit = request.args.get("edit", type=int)
    it = db.get_or_404(Item, edit) if edit else None
    kind = it.kind if it else request.args.get("kind", kinds[0] if kinds else "")
    if kinds and kind not in kinds: abort(404)
    if kind in SINGLE: it = single(kind)
    if request.method == "POST":
        if "delete" in request.form:
            x = db.get_or_404(Item, int(request.form["delete"]))
            if x.kind not in SINGLE: db.session.delete(x)
        elif "move" in request.form:
            mid, way = request.form["move"].split(":")
            rows = items(kind)
            n = next((k for k, x in enumerate(rows) if x.id == int(mid)), None)
            if n is not None:
                m = n - 1 if way == "up" else n + 1
                if 0 <= m < len(rows): rows[n], rows[m] = rows[m], rows[n]
                for k, x in enumerate(rows): x.data = {**x.data, "order": k}
        elif kind in kinds:
            it = it or Item(kind=kind)
            old = it.data or {}
            it.data = {n: request.form.get(n, "").strip() for n,_,t in SCHEMA[kind][1] if t != "file"}
            if "order" in old: it.data["order"] = old["order"]
            up = request.files.get("file")
            if up and up.filename:
                name = up.filename[-200:]
                if kind in ("profile", "cvphoto") and name.rsplit(".",1)[-1].lower() not in ("jpg","jpeg","png"): abort(400)
                it.filename, it.blob = name, up.read()
            db.session.add(it)
        db.session.commit()
        return redirect("/admin/" + page + ("?kind=" + kind if kind else ""))
    return render_template("admin.html", p=profile(), schema=SCHEMA, page=page, pages=PAGES, kinds=kinds,
        kind=kind, it=it, rows=items(kind), reqs=items("request"))

T = {}
T["base.html"] = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{{p.data.name}}</title><style>
*{box-sizing:border-box}html{-webkit-text-size-adjust:100%}body{margin:0;background:#000;color:#eee;font:17px/1.65 system-ui,sans-serif;overflow-x:hidden;overflow-wrap:anywhere}
canvas{position:fixed;inset:0;z-index:-1}img{max-width:100%}a{color:#d9b978}
header,main,.wrap{max-width:960px;margin:auto;padding:18px 20px}main{min-height:75vh}
header{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between}header b{font:700 1.25rem Georgia,serif}
nav a{color:#bbb;text-decoration:none;margin-left:22px}nav a.on{color:#d9b978;border-bottom:1px solid}
#mb{display:none}h1,h2,h3{font-family:Georgia,serif;line-height:1.2}h1{font-size:clamp(2.2rem,8vw,4rem);margin:20px 0 8px}
.hero{text-align:center}.item{border:1px solid #262626;border-radius:14px;background:#0a0a0acc;padding:18px;margin:14px 0}.pre{white-space:pre-line}
input,select,textarea{width:100%;padding:11px;margin:4px 0 14px;background:#0d0d10;color:#fff;border:1px solid #333;border-radius:8px;font:inherit}
button,.btn{display:inline-block;margin:4px;padding:10px 22px;border:1px solid #d9b978;border-radius:99px;background:#d9b978;color:#000;font:inherit;text-decoration:none;cursor:pointer}
.stage{position:relative;width:min(320px,86vw);aspect-ratio:1;margin:10px auto}
.stage img{position:absolute;inset:14%;width:72%;height:72%;object-fit:cover;border-radius:50%;border:2px solid #d9b978}
.orbit{position:absolute;inset:0;animation:spin 18s linear infinite}
.orbit i{position:absolute;inset:0;transform:rotate(var(--r))}
.orbit i::after{content:"";position:absolute;left:calc(50% - 1.5px);top:3%;width:3px;height:9%;border-radius:3px;background:linear-gradient(#3fd8ff,#d9b978);transform-origin:bottom;animation:beat 1.2s ease-in-out infinite alternate;animation-delay:var(--d)}
@keyframes spin{to{transform:rotate(360deg)}}@keyframes beat{from{transform:scaleY(.2)}to{transform:scaleY(1)}}
meter{width:100%}iframe{width:100%;height:70vh;border:0}
footer{margin-top:70px;border-top:1px solid #d9b97855;background:linear-gradient(#0c0a07,#000);text-align:center;font-family:Georgia,serif}
footer h2{color:#d9b978;letter-spacing:.08em;margin:18px 0 6px}footer p{color:#999}footer a{display:inline-block;margin:6px 12px;text-decoration:none}
.line{width:70px;height:1px;background:#d9b978;margin:18px auto}
@media(max-width:720px){ #mb{display:block}nav{display:none;width:100%}nav.open{display:block}nav a{display:block;margin:0;padding:10px 0}}
@media(prefers-reduced-motion:reduce){.orbit,.orbit i::after{animation:none}}
</style><canvas id="c"></canvas>
<header><b>{{p.data.name}}</b><button id="mb" onclick="document.querySelector('nav').classList.toggle('open')">Menu</button>
<nav>{% for u,l in [("/","Home"),("/about","About"),("/research","Research"),("/experience","Experience"),("/skills","Skills"),("/contact","Contact"),("/cv","CV")] %}<a href="{{u}}" class="{{'on' if request.path==u}}">{{l}}</a>{% endfor %}</nav></header>
<main>{% block m %}{% endblock %}</main>
<footer><div class="wrap"><h2>{{p.data.name}}</h2><p>{{p.data.footer}}</p><div class="line"></div>
<div><a href="/about">About</a><a href="/research">Research</a><a href="/experience">Experience</a><a href="/contact">Contact</a></div>
<div>{% for n,u in socials %}<a href="{{u}}">{{n}}</a>{% endfor %}</div><p><small>© {{p.data.name}} · {{p.data.location}}</small></p></div></footer>
<script>
const c=document.getElementById('c'),x=c.getContext('2d');let P=[],m={x:-999,y:-999};
function size(){c.width=innerWidth;c.height=innerHeight;P=Array.from({length:Math.min(80,innerWidth*innerHeight/15000|0)},()=>[Math.random()*c.width,Math.random()*c.height,Math.random()*.4-.2,Math.random()*.4-.2])}
function draw(){x.clearRect(0,0,c.width,c.height);P.forEach((a,i)=>{a[0]=(a[0]+a[2]+c.width)%c.width;a[1]=(a[1]+a[3]+c.height)%c.height;x.fillStyle='#8b7bff';x.fillRect(a[0],a[1],2,2);
for(const b of [...P.slice(i+1),[m.x,m.y]]){const d=Math.hypot(a[0]-b[0],a[1]-b[1]);if(d<120){x.strokeStyle=`rgba(90,110,220,${1-d/120})`;x.beginPath();x.moveTo(a[0],a[1]);x.lineTo(b[0],b[1]);x.stroke()}}});requestAnimationFrame(draw)}
onresize=size;onpointermove=e=>m={x:e.clientX,y:e.clientY};size();draw()
</script></html>"""

T["home.html"] = """{% extends "base.html" %}{% block m %}<div class="hero">
{% if p.filename %}<div class="stage"><div class="orbit">{% for n in range(60) %}<i style="--r:{{n*6}}deg;--d:-{{(n*7)%12/10}}s"></i>{% endfor %}</div><img src="/file/{{p.id}}" alt="{{p.data.name}}"></div>{% endif %}
<h1>{{p.data.name}}</h1><p class="pre">{{p.data.headline}}</p><a class="btn" href="/research">My research</a><a class="btn" href="/contact">Contact me</a></div>{% endblock %}"""
T["about.html"] = """{% extends "base.html" %}{% block m %}<h2>{{p.data.h_about}}</h2><p class="pre">{{p.data.about}}</p>
{% for k in ["education","other"] %}{% for i in items(k) %}<div class="item"><b>{{i.data.school}}</b><br>{{i.data.degree}} {{i.data.years}} {{i.data.result}}<div class="pre">{{i.data.details}}</div></div>{% endfor %}{% endfor %}{% endblock %}"""
T["research.html"] = """{% extends "base.html" %}{% block m %}<h2>{{p.data.h_paper}}</h2>{% for i in items("paper") %}<div class="item"><a href="/paper/{{i.id}}">{{i.data.title}}</a><br>{{i.data.authors}} · {{i.data.year}}</div>{% else %}<p>Coming soon.</p>{% endfor %}{% endblock %}"""
T["experience_list.html"] = """{% extends "base.html" %}{% block m %}<h2>{{p.data.h_exp}}</h2>{% for i in items("experience") %}<div class="item"><a href="/experience/{{i.id}}">{{i.data.title}}</a><br>{{i.data.company}} · {{i.data.type}} {{i.data.duration}}</div>{% else %}<p>Coming soon.</p>{% endfor %}{% endblock %}"""
T["skills.html"] = """{% extends "base.html" %}{% block m %}<h2>{{p.data.h_skill}}</h2>
{% for k,l in [("software","Engineering and design software"),("office","Office"),("programming","Programming")] %}<div class="item"><h3>{{l}}</h3>{% for i in items(k) %}<div>{{i.data.name}}{% if i.data.score %} · {{i.data.score}}/10<meter max="10" value="{{i.data.score}}"></meter>{% endif %}</div>{% endfor %}</div>{% endfor %}
<div class="item"><h3>Languages</h3>{% for i in items("language") %}<div><b>{{i.data.name}}</b>: {% for x in ["read","write","speak"] %}{{"☑" if i.data[x] else "☐"}} {{x|title}} &nbsp;{% endfor %}</div>{% endfor %}</div>{% endblock %}"""
T["contact.html"] = """{% extends "base.html" %}{% block m %}<div class="hero"><h2>Contact me</h2>
{% if ct.email %}<div class="item">Email<br><a href="mailto:{{ct.email}}">{{ct.email}}</a></div>{% endif %}
{% if ct.phone %}<div class="item">Phone<br><a href="tel:{{ct.phone}}">{{ct.phone}}</a></div>{% endif %}
{% if wa %}<div class="item">WhatsApp<br><a href="https://wa.me/{{wa}}">{{ct.whatsapp}}</a></div>{% endif %}
{% for n,u in socials %}<a class="btn" href="{{u}}">{{n}}</a>{% endfor %}</div>{% endblock %}"""
T["paper.html"] = """{% extends "base.html" %}{% block m %}<h2>{{d.title}}</h2><p>{{d.authors}}</p><p>{{d.venue}} · {{d.year}}</p><h3>Abstract</h3><p class="pre">{{d.abstract}}</p>
{% if d.link.startswith("https://") or d.link.startswith("http://") %}<p><a href="{{d.link}}">View publication</a></p>{% endif %}
{% if sent %}<p><b>Your request has been sent.</b></p>{% else %}<details><summary class="btn">Request for full paper</summary>
<form method="post"><input type="hidden" name="csrf" value="{{session.csrf}}"><input name="name" placeholder="Your name" required><input name="email" type="email" placeholder="Your email" required><textarea name="message" placeholder="Message"></textarea><button>Send request</button></form></details>{% endif %}{% endblock %}"""

T["experience.html"] = """{% extends "base.html" %}{% block m %}<h2>{{d.title}}</h2><p>{{d.company}} · {{d.type}} {{d.duration}}</p><p class="pre">{{d.details}}</p>
<h3>Report</h3><p class="pre">{{d.report}}</p>{% if it.filename %}<p><a href="/file/{{it.id}}">Open or download {{it.filename}}</a></p>{% if it.filename.lower().endswith(".pdf") %}<iframe src="/file/{{it.id}}" title="Report"></iframe>{% endif %}{% elif not d.report %}<p>No report added yet.</p>{% endif %}{% endblock %}"""

T["login.html"] = """{% extends "base.html" %}{% block m %}<form method="post"><input type="hidden" name="csrf" value="{{session.csrf}}"><input type="password" name="password" placeholder="Admin password" required><button>Log in</button></form>{% endblock %}"""

T["admin.html"] = """{% extends "base.html" %}{% block m %}<h2>Dashboard: {{page|title}}</h2>
<p>{% for n in pages %}<a class="btn" href="/admin/{{n}}" {% if n==page %}style="background:#3fd8ff"{% endif %}>{{n|title}}</a> {% endfor %}</p>
{% if kinds|length > 1 %}<form><select name="kind" onchange="this.form.submit()">{% for k in kinds %}<option value="{{k}}" {{"selected" if k==kind}}>{{schema[k][0]}}</option>{% endfor %}</select></form>{% endif %}
{% if kind %}<form method="post" enctype="multipart/form-data"><input type="hidden" name="csrf" value="{{session.csrf}}">
{% for n,l,t in schema[kind][1] %}{% set v = it.data.get(n,"") if it else "" %}<label>{{l}}
{% if t=="check" %}<input type="checkbox" name="{{n}}" value="yes" style="width:auto;margin:0 16px 14px 8px" {{"checked" if v}}>{% elif t=="area" %}<textarea name="{{n}}" rows="4">{{v}}</textarea>{% elif t=="select" %}<select name="{{n}}">{% for o in ["Internship","Job"] %}<option {{"selected" if o==v}}>{{o}}</option>{% endfor %}</select>
{% elif t=="file" %}<input type="file" name="file">{% if it and it.filename %}<small>Current: {{it.filename}}</small>{% endif %}
{% else %}<input name="{{n}}" type="{{t}}" value="{{v}}" {% if t=="number" %}min="0" max="10" step="0.5" required{% endif %}>{% endif %}</label>{% endfor %}
<button>Save</button></form>{% if kind not in ["profile","cvphoto","contact"] %}{% for i in rows %}<div class="item"><a href="/admin/{{page}}?edit={{i.id}}">Edit: {{i.data.title or i.data.company or i.data.school or i.data.name}}</a>
<form method="post" action="/admin/{{page}}?kind={{kind}}"><input type="hidden" name="csrf" value="{{session.csrf}}"><button name="move" value="{{i.id}}:up">↑ Up</button><button name="move" value="{{i.id}}:down">↓ Down</button><button name="delete" value="{{i.id}}" onclick="return confirm('Delete?')">Delete</button></form></div>{% endfor %}{% endif %}
{% else %}{% for r in reqs %}<div class="item">{{r.data.paper}}<br>{{r.data.name}}, {{r.data.email}}<br>{{r.data.message}}
<form method="post"><input type="hidden" name="csrf" value="{{session.csrf}}"><button name="delete" value="{{r.id}}">Delete</button></form></div>{% else %}<p>No requests yet.</p>{% endfor %}{% endif %}{% endblock %}"""

T["cv.html"] = """<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>CV {{p.data.name}}</title>
<style>body{max-width:780px;margin:auto;padding:24px;font:15px/1.5 Georgia,serif;background:#fff;color:#111}h2{border-bottom:1px solid #111;font-size:1.1rem}.pre{white-space:pre-line}@media print{button{display:none}}</style>
<style>.top{display:flex;gap:16px;align-items:flex-start}.top>div{flex:1}.top img{width:110px;height:130px;object-fit:cover}.top .qr img{width:100px;height:100px}.qr{text-align:center;font-size:10px;width:110px}.top .qr{flex:none}@media(max-width:560px){.top{flex-wrap:wrap;justify-content:flex-end}.top>div:first-child{flex:1 1 100%}}@page{margin:14mm}</style>
<button onclick="print()">Save as PDF / Print</button><div class="top"><div><h1>{{p.data.name}}</h1><p>{{p.data.location}}<br>{{ct.email}}<br>{{ct.phone}}</p><p>{% for n,u in socials %}{{n}}: {{u}}<br>{% endfor %}</p><p>{{p.data.headline}}</p></div>
{% if photo.filename %}<img src="/file/{{photo.id}}" alt="Photo">{% endif %}<div class="qr"><img src="{{qr}}" alt="QR code for my website"><br>Scan to visit my website</div></div>
<h2>Education</h2>{% for i in items("education") %}<p><b>{{i.data.school}}</b>, {{i.data.degree}} {{i.data.years}} {{i.data.result}}<br>{{i.data.details}}</p>{% endfor %}
{% if items("paper") %}<h2>Publications</h2>{% for i in items("paper") %}<p>{{i.data.authors}} ({{i.data.year}}). <b>{{i.data.title}}</b>. {{i.data.venue}}</p>{% endfor %}{% endif %}
<h2>Experience</h2>{% for i in items("experience") %}<p><b>{{i.data.title}}</b>, {{i.data.company}} {{i.data.duration}}<br>{{i.data.details}}</p>{% endfor %}
<h2>Skills</h2>{% for k in ["software","office","programming"] %}<p>{% for i in items(k) %}{{i.data.name}}{{", " if not loop.last}}{% endfor %}</p>{% endfor %}
{% if items("language") %}<h2>Languages</h2>{% for i in items("language") %}<p>{{i.data.name}}: {% for x in ["read","write","speak"] if i.data[x] %}{{x|title}}{{", " if not loop.last}}{% endfor %}</p>{% endfor %}{% endif %}
{% if items("other") %}<h2>Activities</h2>{% for i in items("other") %}<p><b>{{i.data.school}}</b> {{i.data.years}}<br>{{i.data.details}}</p>{% endfor %}{% endif %}"""
app.jinja_loader = DictLoader(T)

with app.app_context():
    db.create_all()
    if not items("profile"): seed()

if __name__ == "__main__":
    app.run()

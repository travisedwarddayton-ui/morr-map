"""mor.realtimedata.ai: the rescue link for Matt's Off Road Recovery.

The pain point the corpus ranked first: the caller's position and the facts of the job reach
the operator as a phone description, a hand-dropped pin that is off, or a postal-address form.
This service replaces the typed text "this is Matt please send me your location and a picture
of the situation" with a link.

  /                  the call for help: position, pictures, details, one Send (no token needed)
  /locate/<token>    the same form, already bound to a job a dispatcher made and texted
  /dispatch          the operator: jobs as they land, pictures, navigation, text the driver, make a link

Data: LanceDB tables rescue_jobs and rescue_pins in the matts_off_road_recovery tenant, written
with merge_insert so a retried send converges. Photos on disk under data/pins/<token>/. A new pin
is emailed to MORR_NOTIFY_EMAIL through Proton Bridge when that address is configured.

Configuration (environment; secrets never in code):
  MORR_DISPATCH_TOKEN   required, 16+ chars; bearer for the operator side
  MORR_BASE_URL         public origin for the links
  MORR_MAP_LAKE         LanceDB directory (default: the tenant)
  MORR_PINS_DIR         photo directory (default: data/pins)
  MORR_BASE_LAT/LON     the yard; distance from base is omitted until set
  MORR_NOTIFY_EMAIL     where a job card goes when a pin lands; off until set
  MORR_SMTP_HOST/PORT/USER/PASSWORD_FILE/FROM   Proton Bridge SMTP; only read when NOTIFY_EMAIL is set
  MORR_CALLBACK_PHONE   the number shown to a caller who has no link; blank until Matt gives it
"""
from __future__ import annotations

import hashlib
import hmac
import json
import math
import os
import pathlib
import secrets
import smtplib
import ssl
import threading
import time
import urllib.parse
from datetime import datetime, timezone
from email.message import EmailMessage
from typing import Optional

import lancedb
import pyarrow as pa
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
LAKE = pathlib.Path(os.environ.get("MORR_MAP_LAKE", "/mnt/projects/Deathstar-Lakehouse/lance/matts_off_road_recovery"))
PINS_DIR = pathlib.Path(os.environ.get("MORR_PINS_DIR", ROOT / "data" / "pins"))
BASE_URL = os.environ.get("MORR_BASE_URL", "http://127.0.0.1:8452").rstrip("/")
DISPATCH_TOKEN = os.environ.get("MORR_DISPATCH_TOKEN", "")
BASE_LAT = os.environ.get("MORR_BASE_LAT")
BASE_LON = os.environ.get("MORR_BASE_LON")
NOTIFY_EMAIL = os.environ.get("MORR_NOTIFY_EMAIL", "")
CALLBACK_PHONE = os.environ.get("MORR_CALLBACK_PHONE", "")
SMTP = {"host": os.environ.get("MORR_SMTP_HOST", "127.0.0.1"), "port": int(os.environ.get("MORR_SMTP_PORT", "1025")),
        "user": os.environ.get("MORR_SMTP_USER", ""), "password_file": os.environ.get("MORR_SMTP_PASSWORD_FILE", ""),
        "from": os.environ.get("MORR_SMTP_FROM", "")}
MAX_PHOTO_BYTES = 8 * 1024 * 1024
MAX_PHOTOS = 3
LAST_KNOWN_AFTER_S = 15 * 60

if not DISPATCH_TOKEN or len(DISPATCH_TOKEN) < 16:
    raise SystemExit("FAIL: MORR_DISPATCH_TOKEN must be set (16+ chars); refusing to start without it")

JOBS_SCHEMA = pa.schema([
    ("token", pa.string()), ("job_ref", pa.string()), ("caller_phone", pa.string()), ("note", pa.string()),
    ("created_at", pa.string()), ("status", pa.string()),   # open | found | closed
    ("source", pa.string()),                                 # self | link
    ("client_id", pa.string()),                              # idempotency key from the caller's page
])
PINS_SCHEMA = pa.schema([
    ("pin_id", pa.string()), ("token", pa.string()), ("seq", pa.int64()),
    ("lat", pa.float64()), ("lon", pa.float64()), ("accuracy_m", pa.float64()),
    ("fixed_at", pa.string()), ("received_at", pa.string()),
    ("fix_source", pa.string()),            # device | described | none
    ("described_location", pa.string()),
    ("vehicle", pa.string()), ("drivetrain", pa.string()), ("fwd_works", pa.string()),
    ("stuck_in", pa.string()), ("runs", pa.string()),
    ("distance_from_pavement", pa.string()), ("road_in", pa.string()),
    ("people", pa.string()), ("children", pa.string()), ("water", pa.string()), ("exposure", pa.string()),
    ("stuck_since", pa.string()), ("trailer", pa.string()), ("attended", pa.string()), ("keys", pa.string()),
    ("tried", pa.string()), ("callback", pa.string()), ("sms_consent", pa.bool_()),
    ("reported_by", pa.string()),           # self | relay
    ("photo_paths", pa.string()),           # JSON list
    ("user_agent", pa.string()),
])
FACT_FIELDS = ("vehicle", "drivetrain", "fwd_works", "stuck_in", "runs", "distance_from_pavement", "road_in",
               "people", "children", "water", "exposure", "stuck_since", "trailer", "attended", "keys", "tried",
               "callback", "reported_by")
FACT_LABELS = {"vehicle": "Vehicle", "drivetrain": "Drive", "fwd_works": "4WD works", "stuck_in": "Stuck in",
               "runs": "Runs", "distance_from_pavement": "From pavement", "road_in": "Road in",
               "people": "People", "children": "Children", "water": "Water", "exposure": "Conditions",
               "stuck_since": "Since", "trailer": "Trailer", "attended": "Staying", "keys": "Keys",
               "tried": "Tried", "callback": "Callback", "reported_by": "Reported by"}

app = FastAPI(title="Matt's Off Road Recovery rescue link", docs_url=None, redoc_url=None)
templates = Jinja2Templates(directory=str(HERE / "templates"))
templates.env.globals["static_v"] = hashlib.sha256((HERE / "static" / "morr.css").read_bytes()).hexdigest()[:10]
app.mount("/static", StaticFiles(directory=str(HERE / "static")), name="static")

_lock = threading.Lock()
_rate: dict[str, list[float]] = {}

CSP = ("default-src 'self'; img-src 'self' data: blob: https://tile.openstreetmap.org; "
       "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://unpkg.com; "
       "font-src https://fonts.gstatic.com; script-src 'self' https://unpkg.com; "
       "connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers["Content-Security-Policy"] = CSP
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Permissions-Policy"] = "geolocation=(self), camera=(self)"
    return resp


# ------------------------------------------------------------------ storage

def db():
    LAKE.mkdir(parents=True, exist_ok=True)
    return lancedb.connect(LAKE)


_DEFAULTS = {pa.string(): "''", pa.bool_(): "false", pa.float64(): "0.0", pa.int64(): "0"}
_checked: set[str] = set()


def table(name: str, schema: pa.Schema):
    """Open a table, creating it if absent and adding any column the schema gained since the
    table was made (additive only: the lakehouse is a no-drop zone, so a schema change is a
    new column with a default, never a rebuild)."""
    d = db()
    if name not in set(d.list_tables().tables):
        d.create_table(name, schema=schema)
    t = d.open_table(name)
    if name not in _checked:
        have = set(t.schema.names)
        missing = {f.name: _DEFAULTS.get(f.type, "''") for f in schema if f.name not in have}
        if missing:
            t.add_columns(missing)
            print(f"[schema] {name}: added {sorted(missing)}", flush=True)
        _checked.add(name)
    return t


def q(s: str) -> str:
    return s.replace("'", "''")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def get_job(token: str) -> Optional[dict]:
    if not token or not token.isalnum() or len(token) > 40:
        return None
    rows = table("rescue_jobs", JOBS_SCHEMA).search().where(f"token = '{q(token)}'").limit(1).to_list()
    return rows[0] if rows else None


def make_job(job_ref: str, caller_phone: str, note: str, source: str, client_id: str = "") -> dict:
    """Create a job; with a client_id, a retried creation returns the existing job (NFR5)."""
    t = table("rescue_jobs", JOBS_SCHEMA)
    if client_id:
        cid = "".join(ch for ch in client_id if ch.isalnum() or ch in "-_")[:64]
        if cid:
            hit = t.search().where(f"client_id = '{q(cid)}'").limit(1).to_list()
            if hit:
                return hit[0]
    else:
        cid = ""
    token = secrets.token_urlsafe(9).replace("-", "a").replace("_", "b")[:12]
    row = {"token": token, "job_ref": (job_ref or "")[:120], "caller_phone": (caller_phone or "")[:40],
           "note": (note or "")[:1000], "created_at": now_iso(), "status": "open", "source": source,
           "client_id": cid}
    t.merge_insert("token").when_not_matched_insert_all().execute(pa.Table.from_pylist([row], schema=JOBS_SCHEMA))
    return row


def pins_for(token: str) -> list[dict]:
    rows = table("rescue_pins", PINS_SCHEMA).search().where(f"token = '{q(token)}'").limit(10000).to_list()
    return sorted(rows, key=lambda r: r["seq"])


# ------------------------------------------------------------------ auth, limits, geometry

def dispatcher(authorization: str = Header(default=""), qtoken: str = Query(default="", alias="token")) -> str:
    supplied = authorization[7:] if authorization.lower().startswith("bearer ") else qtoken
    if not supplied or not hmac.compare_digest(supplied, DISPATCH_TOKEN):
        raise HTTPException(401, "dispatcher token required")
    return "dispatcher"


def rate_limit(request: Request, key: str, per_minute: int = 30) -> None:
    ip = request.headers.get("cf-connecting-ip") or (request.client.host if request.client else "?")
    now = time.time()
    with _lock:
        hits = [t for t in _rate.get(f"{key}:{ip}", []) if now - t < 60]
        if len(hits) >= per_minute:
            raise HTTPException(429, "slow down")
        hits.append(now)
        _rate[f"{key}:{ip}"] = hits


def haversine_km(lat1, lon1, lat2, lon2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(a))


def sms_link(phone: str, body: str) -> str:
    """An sms: URL that opens the phone's messaging app with the text prefilled (iOS and Android
    both accept the '?&body=' form)."""
    num = "".join(ch for ch in (phone or "") if ch.isdigit() or ch == "+")
    return f"sms:{num}?&body={urllib.parse.quote(body)}"


def caller_text(link: str) -> str:
    return ("This is Matt's Off Road Recovery. Please open this link so we can see exactly where you are, "
            f"and add pictures of the situation: {link}")


# ------------------------------------------------------------------ the job card

def job_view(job: dict, pins: list[dict]) -> dict:
    fixes = [p for p in pins if p["fix_source"] == "device"]
    latest = fixes[-1] if fixes else None
    facts, photos, described = {}, [], []
    for p in pins:                                   # later sends refine earlier ones
        for k in FACT_FIELDS:
            v = p.get(k)
            if v not in (None, ""):
                facts[k] = v
        if p.get("sms_consent"):
            facts["sms_consent"] = True
        photos += [f"/photo/{x}" for x in json.loads(p.get("photo_paths") or "[]")]
        if p.get("described_location"):
            described.append(p["described_location"])
    out = {"token": job["token"], "job_ref": job["job_ref"], "caller_phone": job["caller_phone"],
           "note": job["note"], "created_at": job["created_at"], "status": job["status"],
           "source": job.get("source", "link"),
           "link": f"{BASE_URL}/locate/{job['token']}",
           "sms_link": sms_link(job["caller_phone"], caller_text(f"{BASE_URL}/locate/{job['token']}")),
           "n_fixes": len(fixes), "n_sends": len(pins), "latest": None, "described": described,
           "photos": photos, "facts": facts,
           "trail": [{"lat": p["lat"], "lon": p["lon"], "accuracy_m": p["accuracy_m"], "fixed_at": p["fixed_at"]}
                     for p in fixes]}
    if latest:
        age_s = None
        try:
            age_s = int((datetime.now(timezone.utc) - datetime.fromisoformat(latest["fixed_at"].replace("Z", "+00:00"))).total_seconds())
        except Exception:
            pass
        out["latest"] = {"lat": latest["lat"], "lon": latest["lon"], "accuracy_m": latest["accuracy_m"],
                         "fixed_at": latest["fixed_at"], "received_at": latest["received_at"], "age_s": age_s,
                         "last_known": age_s is not None and age_s > LAST_KNOWN_AFTER_S,
                         "google_maps": f"https://www.google.com/maps/dir/?api=1&destination={latest['lat']},{latest['lon']}",
                         "apple_maps": f"https://maps.apple.com/?daddr={latest['lat']},{latest['lon']}",
                         "geo_uri": f"geo:{latest['lat']},{latest['lon']}"}
        if BASE_LAT and BASE_LON:
            out["latest"]["distance_from_base_km"] = round(haversine_km(float(BASE_LAT), float(BASE_LON), latest["lat"], latest["lon"]), 1)
    out["summary"] = driver_summary(out)
    return out


def driver_summary(v: dict) -> str:
    """One text for the truck: who, what, where, how to get there."""
    f = v["facts"]
    parts = [f"MORR job {v['job_ref'] or v['token']}"]
    if f.get("vehicle"):
        parts.append(f["vehicle"] + (f" ({f['drivetrain']})" if f.get("drivetrain") else ""))
    if f.get("fwd_works") == "no":
        parts.append("4WD not working")
    for k in ("stuck_in", "runs", "distance_from_pavement", "road_in", "people", "children", "water", "exposure",
              "stuck_since", "trailer", "attended", "keys", "tried"):
        if f.get(k):
            parts.append(f"{FACT_LABELS[k]}: {f[k]}")
    if v["latest"]:
        l = v["latest"]
        age = f", {l['age_s'] // 60} min old" if l.get("age_s") is not None else ""
        parts.append(f"Pin {l['lat']:.5f},{l['lon']:.5f} ±{int(l['accuracy_m'])} m{age}"
                     + (" (LAST KNOWN, no newer fix)" if l["last_known"] else ""))
        parts.append(l["google_maps"])
    elif v["described"]:
        parts.append("No phone fix. Described: " + " / ".join(v["described"]))
    if f.get("callback"):
        parts.append(f"Callback {f['callback']}")
    if v["photos"]:
        parts.append(f"{len(v['photos'])} photo(s) on the dispatch page")
    return ". ".join(parts)


# ------------------------------------------------------------------ email to Matt

def _smtp_password() -> str:
    pf = SMTP["password_file"]
    return pathlib.Path(os.path.expanduser(pf)).read_text().strip() if pf else ""


def notify(view: dict, photo_files: list[pathlib.Path]) -> None:
    """Email the job card the moment a pin lands. Runs in a thread; never blocks the caller."""
    if not NOTIFY_EMAIL:
        return

    def send():
        try:
            print(f"[notify] sending {view['token']} to {NOTIFY_EMAIL} via {SMTP['host']}:{SMTP['port']}", flush=True)
            msg = EmailMessage()
            l = view["latest"]
            where = (f"{l['lat']:.5f},{l['lon']:.5f} ±{int(l['accuracy_m'])} m" if l else "no phone fix yet")
            msg["Subject"] = f"MORR call for help: {view['job_ref'] or view['token']} at {where}"
            msg["From"] = SMTP["from"] or SMTP["user"]
            msg["To"] = NOTIFY_EMAIL
            lines = [view["summary"], "", f"Dispatch page: {BASE_URL}/dispatch", f"Caller link: {view['link']}"]
            if l:
                lines += [f"Google Maps: {l['google_maps']}", f"Apple Maps: {l['apple_maps']}"]
            for d in view["described"]:
                lines.append(f"Described location: {d}")
            for k in FACT_FIELDS:
                if view["facts"].get(k):
                    lines.append(f"{FACT_LABELS[k]}: {view['facts'][k]}")
            msg.set_content("\n".join(lines))
            for pth in photo_files[:MAX_PHOTOS]:
                blob = pth.read_bytes()
                msg.add_attachment(blob, maintype="image", subtype="jpeg" if pth.suffix == ".jpg" else "png",
                                   filename=pth.name)
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            with smtplib.SMTP(SMTP["host"], SMTP["port"], timeout=30) as s:
                s.starttls(context=ctx)
                if SMTP["user"]:
                    s.login(SMTP["user"], _smtp_password())
                s.send_message(msg)
            print(f"[notify] sent {view['token']}", flush=True)
        except Exception as e:                        # a mail failure must never lose a pin
            print(f"[notify] failed: {e!r}", flush=True)

    threading.Thread(target=send, daemon=True).start()


# ------------------------------------------------------------------ routes: public

@app.get("/health")
def health():
    open_jobs = len(table("rescue_jobs", JOBS_SCHEMA).search().where("status = 'open'").limit(10000).to_list())
    return {"ok": True, "open_jobs": open_jobs, "base_url": BASE_URL, "notify": bool(NOTIFY_EMAIL),
            "base_set": bool(BASE_LAT and BASE_LON)}


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    return templates.TemplateResponse(request, "help.html", {"token": "", "status": "open",
                                                            "callback_phone": CALLBACK_PHONE})


@app.get("/locate/{token}", response_class=HTMLResponse)
def locate_page(request: Request, token: str):
    job = get_job(token)
    if not job:
        raise HTTPException(404, "this link is not valid")
    return templates.TemplateResponse(request, "help.html", {"token": token, "status": job["status"],
                                                            "callback_phone": CALLBACK_PHONE})


@app.get("/r/{token}", response_class=HTMLResponse)
def received_page(request: Request, token: str):
    job = get_job(token)
    if not job:
        raise HTTPException(404, "no such request")
    return templates.TemplateResponse(request, "received.html", {"token": token, "callback_phone": CALLBACK_PHONE})


async def store_send(request: Request, job: dict, form: dict, photos: list[UploadFile]) -> dict:
    """Validate and store one send from the caller's page: a fix, a description, pictures, facts."""
    lat, lon = form.get("lat", ""), form.get("lon", "")
    have_fix = bool(lat and lon)
    try:
        latf, lonf = (float(lat), float(lon)) if have_fix else (0.0, 0.0)
        accf = float(form.get("accuracy_m") or 0.0)
    except ValueError:
        raise HTTPException(422, "lat, lon and accuracy_m must be numbers")
    if have_fix and not (-90 <= latf <= 90 and -180 <= lonf <= 180):
        raise HTTPException(422, "coordinates out of range")
    facts = {k: (form.get(k) or "")[:300] for k in FACT_FIELDS if k != "reported_by"}
    facts["tried"] = (form.get("tried") or "")[:1000]
    described = (form.get("described_location") or "")[:1000]
    photos = [ph for ph in photos if ph is not None and ph.filename][:MAX_PHOTOS]
    if not have_fix and not described.strip() and not any(facts.values()) and not photos:
        raise HTTPException(422, "send a position, a description, a picture or the details")
    token = job["token"]
    prev = pins_for(token)
    seq = (prev[-1]["seq"] + 1) if prev else 1
    digest = hashlib.sha256(json.dumps({"t": token, "f": form.get("fixed_at", ""), "lat": lat, "lon": lon,
                                        "d": described, "facts": facts, "n": len(photos)},
                                       sort_keys=True).encode()).hexdigest()[:20]
    if any(p["pin_id"] == digest for p in prev):
        return {"pin_id": digest, "seq": next(p["seq"] for p in prev if p["pin_id"] == digest), "duplicate": True}
    saved, files = [], []
    for i, ph in enumerate(photos):
        blob = await ph.read()
        if len(blob) > MAX_PHOTO_BYTES:
            raise HTTPException(413, "a picture is over 8 MB")
        kind = "jpg" if blob[:3] == b"\xff\xd8\xff" else "png" if blob[:8] == b"\x89PNG\r\n\x1a\n" else ""
        if not kind:
            raise HTTPException(415, "pictures must be JPEG or PNG")
        d = PINS_DIR / token
        d.mkdir(parents=True, exist_ok=True)
        pth = d / f"{digest}-{i}.{kind}"
        pth.write_bytes(blob)
        saved.append(f"{token}/{pth.name}")
        files.append(pth)
    row = {"pin_id": digest, "token": token, "seq": seq, "lat": latf, "lon": lonf, "accuracy_m": accf,
           "fixed_at": (form.get("fixed_at") or "")[:40], "received_at": now_iso(),
           "fix_source": "device" if have_fix else ("described" if described.strip() else "none"),
           "described_location": described, **facts,
           "sms_consent": (form.get("sms_consent") or "").lower() in ("on", "true", "1", "yes"),
           "reported_by": "relay" if form.get("reported_by") == "relay" else "self", "photo_paths": json.dumps(saved),
           "user_agent": request.headers.get("user-agent", "")[:200]}
    t = table("rescue_pins", PINS_SCHEMA)
    t.merge_insert("pin_id").when_not_matched_insert_all().execute(pa.Table.from_pylist([row], schema=PINS_SCHEMA))
    notify(job_view(job, prev + [row]), files)
    return {"pin_id": digest, "seq": seq, "duplicate": False}


def _form_fields(form) -> dict:
    return {k: v for k, v in form.multi_items() if isinstance(v, str)}


def _wants_html(request: Request) -> bool:
    return request.headers.get("sec-fetch-mode", "") == "navigate" or (
        "text/html" in request.headers.get("accept", "") and "application/json" not in request.headers.get("accept", ""))


@app.post("/api/requests")
async def create_request(request: Request):
    """The public call for help (FR1, FR5). One multipart post creates the job and stores the
    first send. `website` is a honeypot: a filled value is a bot and gets a fake success (NFR4).
    `client_id` makes a retried Send return the same job (NFR5)."""
    rate_limit(request, "request", 5)
    form = await request.form()
    fields = _form_fields(form)
    photos = [v for k, v in form.multi_items() if k == "photos" and not isinstance(v, str)]
    if fields.get("website"):
        return {"token": "", "ref": "", "ok": True}
    job = make_job(fields.get("name", ""), fields.get("phone", ""), fields.get("story", ""), "self",
                   fields.get("client_id", ""))
    fields.setdefault("callback", fields.get("phone", ""))
    existing = pins_for(job["token"])
    if not existing or fields.get("lat") or fields.get("described_location") or photos:
        try:
            await store_send(request, job, fields, photos)
        except HTTPException as e:
            if e.status_code == 422 and existing:
                pass
            else:
                raise
    if _wants_html(request):
        return templates.TemplateResponse(request, "received.html", {"token": job["token"],
                                                                     "callback_phone": CALLBACK_PHONE})
    return {"token": job["token"], "ref": job["token"], "ok": True}


@app.post("/api/pins/{token}")
async def post_pin(request: Request, token: str):
    """A later send on an existing request: a fresh fix, more pictures, more details."""
    rate_limit(request, "pin", 60)
    job = get_job(token)
    if not job:
        raise HTTPException(404, "this link is not valid")
    if job["status"] == "closed":
        raise HTTPException(410, "this request is closed")
    form = await request.form()
    photos = [v for k, v in form.multi_items() if k == "photos" and not isinstance(v, str)]
    return await store_send(request, job, _form_fields(form), photos)


# ------------------------------------------------------------------ routes: operator

@app.post("/api/jobs")
def create_job(body: dict, who: str = Depends(dispatcher)):
    row = make_job(str(body.get("job_ref", "")), str(body.get("caller_phone", "")), str(body.get("note", "")), "link")
    token = row["token"]
    link = f"{BASE_URL}/locate/{token}"
    text = caller_text(link)
    return {"token": token, "link": link, "text": text, "sms_link": sms_link(row["caller_phone"], text)}


@app.get("/api/jobs")
def list_jobs(status: str = "open", who: str = Depends(dispatcher)):
    t = table("rescue_jobs", JOBS_SCHEMA)
    rows = t.search().where(f"status = '{q(status)}'" if status != "all" else "token IS NOT NULL").limit(10000).to_list()
    return {"jobs": [job_view(r, pins_for(r["token"])) for r in sorted(rows, key=lambda r: r["created_at"], reverse=True)],
            "base": {"lat": float(BASE_LAT), "lon": float(BASE_LON)} if BASE_LAT and BASE_LON else None}


@app.get("/api/jobs/{token}/summary", response_class=PlainTextResponse)
def job_summary(token: str, who: str = Depends(dispatcher)):
    job = get_job(token)
    if not job:
        raise HTTPException(404, "no such job")
    return job_view(job, pins_for(token))["summary"]


@app.post("/api/jobs/{token}/status")
def set_status(token: str, body: dict, who: str = Depends(dispatcher)):
    job = get_job(token)
    if not job:
        raise HTTPException(404, "no such job")
    status = body.get("status", "")
    if status not in ("open", "found", "closed"):
        raise HTTPException(422, "status must be open, found or closed")
    row = {**{"source": "link", "client_id": ""}, **job, "status": status}
    t = table("rescue_jobs", JOBS_SCHEMA)
    t.merge_insert("token").when_matched_update_all().execute(pa.Table.from_pylist([row], schema=JOBS_SCHEMA))
    return {"token": token, "status": status}


@app.get("/photo/{token}/{name}")
def photo(token: str, name: str, who: str = Depends(dispatcher)):
    if not token.isalnum() or "/" in name or ".." in name:
        raise HTTPException(404)
    p = PINS_DIR / token / name
    if not p.exists():
        raise HTTPException(404)
    return FileResponse(p)


@app.get("/dispatch", response_class=HTMLResponse)
def dispatch_page(request: Request, who: str = Depends(dispatcher)):
    return templates.TemplateResponse(request, "dispatch.html", {"base_url": BASE_URL, "notify": bool(NOTIFY_EMAIL)})

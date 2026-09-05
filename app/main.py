"""mor.realtimedata.ai: the stuck-vehicle map for Matt's Off Road Recovery.

Three surfaces, one service:
  /            public hotspot map built from the channel archive (R01 R02 R03 R04 R05 R06 R07 R15 R16)
  /locate/<t>  the caller's page: replaces "send me your location and a picture" (R08 R09 R10 R11 R12 R14)
  /dispatch    the operator's page: open pins, accuracy, distance, navigation links (R13), place curation (R07)

Data: data/map.json (exported by pipeline/run.py export, reloaded when its mtime changes) for the
archive; LanceDB tables map_intake_tokens and map_pins for live intake, written with merge_insert
so a retried POST converges. Photos live on disk under data/pins/<token>/.

Configuration (environment, read once at startup, fails closed when a secret is missing):
  MORR_DISPATCH_TOKEN   required; bearer for /dispatch and the dispatcher API
  MORR_MAP_LAKE         LanceDB directory for the live tables (default: the tenant)
  MORR_MAP_DATA         path to map.json (default: data/map.json)
  MORR_PINS_DIR         photo directory (default: data/pins)
  MORR_BASE_URL         public origin, used to build the link texted to callers
  MORR_BASE_LAT/LON     the yard, for distance on the dispatch page; omitted if unset (never assumed)
"""
from __future__ import annotations

import hashlib
import hmac
import json
import math
import os
import pathlib
import secrets
import threading
import time
from datetime import datetime, timezone
from typing import Optional

import lancedb
import pyarrow as pa
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
DATA_PATH = pathlib.Path(os.environ.get("MORR_MAP_DATA", ROOT / "data" / "map.json"))
LAKE = pathlib.Path(os.environ.get("MORR_MAP_LAKE", "/mnt/projects/Deathstar-Lakehouse/lance/matts_off_road_recovery"))
PINS_DIR = pathlib.Path(os.environ.get("MORR_PINS_DIR", ROOT / "data" / "pins"))
BASE_URL = os.environ.get("MORR_BASE_URL", "http://127.0.0.1:8452").rstrip("/")
DISPATCH_TOKEN = os.environ.get("MORR_DISPATCH_TOKEN", "")
BASE_LAT = os.environ.get("MORR_BASE_LAT")
BASE_LON = os.environ.get("MORR_BASE_LON")
MAX_PHOTO_BYTES = 8 * 1024 * 1024

if not DISPATCH_TOKEN or len(DISPATCH_TOKEN) < 16:
    raise SystemExit("FAIL: MORR_DISPATCH_TOKEN must be set (16+ chars); refusing to start without it")

TOKENS_SCHEMA = pa.schema([
    ("token", pa.string()), ("job_ref", pa.string()), ("note", pa.string()),
    ("created_at", pa.string()), ("status", pa.string()),   # open | found | closed
])
PINS_SCHEMA = pa.schema([
    ("pin_id", pa.string()), ("token", pa.string()), ("seq", pa.int64()),
    ("lat", pa.float64()), ("lon", pa.float64()), ("accuracy_m", pa.float64()),
    ("fixed_at", pa.string()), ("received_at", pa.string()), ("last_known", pa.bool_()),
    ("fix_source", pa.string()),      # device | described
    ("described_location", pa.string()),
    ("vehicle", pa.string()), ("drivetrain", pa.string()), ("stuck_in", pa.string()),
    ("callback", pa.string()), ("reported_by", pa.string()),   # self | relay
    ("photo_path", pa.string()), ("user_agent", pa.string()),
])

app = FastAPI(title="Matt's Off Road Recovery map", docs_url=None, redoc_url=None)
templates = Jinja2Templates(directory=str(HERE / "templates"))
# Cloudflare caches static files; version the URL by content so a CSS change is never stale at the edge.
templates.env.globals["static_v"] = hashlib.sha256((HERE / "static" / "morr.css").read_bytes()).hexdigest()[:10]
app.mount("/static", StaticFiles(directory=str(HERE / "static")), name="static")

_lock = threading.Lock()
_data = {"mtime": 0.0, "payload": None, "etag": ""}
_rate: dict[str, list[float]] = {}


# ------------------------------------------------------------------ archive data

def load_data() -> dict:
    try:
        mtime = DATA_PATH.stat().st_mtime
    except FileNotFoundError:
        return {"generated_at": "", "counts": {}, "places": [], "jobs": [], "missing": True}
    with _lock:
        if mtime != _data["mtime"]:
            payload = json.loads(DATA_PATH.read_text())
            _data.update(mtime=mtime, payload=payload,
                         etag=hashlib.sha256(f"{mtime}:{len(payload.get('jobs', []))}".encode()).hexdigest()[:16])
        return _data["payload"]


def place_index(data: dict) -> dict:
    return {p["place_key"]: p for p in data.get("places", [])}


# ------------------------------------------------------------------ live tables

def db():
    LAKE.mkdir(parents=True, exist_ok=True)
    return lancedb.connect(LAKE)


def table(name: str, schema: pa.Schema):
    d = db()
    if name not in set(d.list_tables().tables):
        d.create_table(name, schema=schema)
    return d.open_table(name)


def q(s: str) -> str:
    return s.replace("'", "''")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def get_token_row(token: str) -> Optional[dict]:
    if not token or not token.isalnum() or len(token) > 40:
        return None
    rows = table("map_intake_tokens", TOKENS_SCHEMA).search().where(f"token = '{q(token)}'").limit(1).to_list()
    return rows[0] if rows else None


def pins_for(token: str) -> list[dict]:
    rows = table("map_pins", PINS_SCHEMA).search().where(f"token = '{q(token)}'").limit(10000).to_list()
    return sorted(rows, key=lambda r: r["seq"])


# ------------------------------------------------------------------ auth + rate limit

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
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


# ------------------------------------------------------------------ public map

@app.get("/health")
def health():
    d = load_data()
    open_tokens = len(table("map_intake_tokens", TOKENS_SCHEMA).search().where("status = 'open'").limit(10000).to_list())
    return {"ok": not d.get("missing"), "generated_at": d.get("generated_at"), "counts": d.get("counts"),
            "open_intakes": open_tokens, "base_url": BASE_URL}


@app.get("/api/map.json")
def api_map(request: Request):
    d = load_data()
    etag = _data["etag"]
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304)
    return JSONResponse(d, headers={"ETag": etag, "Cache-Control": "public, max-age=300"})


@app.get("/api/places")
def api_places():
    d = load_data()
    return {"places": d.get("places", []), "generated_at": d.get("generated_at")}


@app.get("/api/places/review")
def api_places_review(who: str = Depends(dispatcher)):
    """Places worth an operator's eye: unplaced, low or medium, most jobs first. Declared before
    the /api/places/{place_key} route so 'review' is never read as a key."""
    d = load_data()
    rows = [p for p in d.get("places", []) if not p["geocoded"] or p["confidence"] != "high"]
    rows.sort(key=lambda p: -p["jobs"])
    return {"places": rows[:200]}


@app.get("/api/places/{place_key}")
def api_place(place_key: str):
    d = load_data()
    p = place_index(d).get(place_key)
    if not p:
        raise HTTPException(404, "no such place")
    jobs = [j for j in d.get("jobs", []) if j["place_key"] == place_key]
    return {"place": p, "jobs": sorted(jobs, key=lambda j: j["upload_iso"], reverse=True)}


@app.get("/api/jobs")
def api_jobs(place: str = "", surface: str = "", vehicle_class: str = "", cause: str = "",
             year: int = 0, state: str = "", q_: str = Query(default="", alias="q")):
    d = load_data()
    out = []
    for j in d.get("jobs", []):
        if place and j["place_key"] != place:
            continue
        if surface and j["surface"] != surface:
            continue
        if vehicle_class and j["vehicle_class"] != vehicle_class:
            continue
        if cause and cause not in j["causes"]:
            continue
        if year and j["year"] != year:
            continue
        if state and j["state"] != state:
            continue
        if q_ and q_.lower() not in (j["title"] + " " + j["place_name"] + " " + j["region"]).lower():
            continue
        out.append(j)
    return {"jobs": out, "n": len(out)}


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    d = load_data()
    return templates.TemplateResponse(request, "index.html", {"counts": d.get("counts", {}),
                                                             "generated_at": d.get("generated_at", "")})


@app.get("/p/{place_key}", response_class=HTMLResponse)
def place_page(request: Request, place_key: str):
    d = load_data()
    p = place_index(d).get(place_key)
    if not p:
        raise HTTPException(404, "no such place")
    jobs = sorted([j for j in d.get("jobs", []) if j["place_key"] == place_key],
                  key=lambda j: j["upload_iso"], reverse=True)
    months = [p["months"].get(str(m), p["months"].get(m, 0)) for m in range(1, 13)]
    return templates.TemplateResponse(request, "place.html", {"place": p, "jobs": jobs, "months": months})


# ------------------------------------------------------------------ intake (caller side)

@app.post("/api/intake")
def create_intake(body: dict, who: str = Depends(dispatcher)):
    token = secrets.token_urlsafe(9).replace("-", "a").replace("_", "b")[:12]
    row = {"token": token, "job_ref": str(body.get("job_ref", ""))[:120], "note": str(body.get("note", ""))[:500],
           "created_at": now_iso(), "status": "open"}
    t = table("map_intake_tokens", TOKENS_SCHEMA)
    t.merge_insert("token").when_not_matched_insert_all().execute(pa.Table.from_pylist([row], schema=TOKENS_SCHEMA))
    link = f"{BASE_URL}/locate/{token}"
    return {"token": token, "link": link,
            "text": f"This is Matt's Off Road Recovery. Please open this link so we can see exactly where you are, "
                    f"and add a picture of the situation: {link}"}


@app.get("/locate/{token}", response_class=HTMLResponse)
def locate_page(request: Request, token: str):
    row = get_token_row(token)
    if not row:
        raise HTTPException(404, "this link is not valid")
    return templates.TemplateResponse(request, "locate.html", {"token": token, "status": row["status"]})


@app.post("/api/pins/{token}")
async def post_pin(request: Request, token: str,
                   lat: str = Form(default=""), lon: str = Form(default=""), accuracy_m: str = Form(default=""),
                   fixed_at: str = Form(default=""), fix_source: str = Form(default="device"),
                   described_location: str = Form(default=""), vehicle: str = Form(default=""),
                   drivetrain: str = Form(default=""), stuck_in: str = Form(default=""),
                   callback: str = Form(default=""), reported_by: str = Form(default="self"),
                   photo: UploadFile | None = File(default=None)):
    rate_limit(request, "pin", 30)
    row = get_token_row(token)
    if not row:
        raise HTTPException(404, "this link is not valid")
    if row["status"] == "closed":
        raise HTTPException(410, "this job is closed")
    have_fix = bool(lat and lon)
    try:
        latf, lonf = (float(lat), float(lon)) if have_fix else (0.0, 0.0)
        accf = float(accuracy_m) if accuracy_m else 0.0
    except ValueError:
        raise HTTPException(422, "lat, lon and accuracy_m must be numbers")
    if have_fix and not (-90 <= latf <= 90 and -180 <= lonf <= 180):
        raise HTTPException(422, "coordinates out of range")
    if not have_fix and not described_location.strip():
        raise HTTPException(422, "send a fix or describe where you are")
    prev = pins_for(token)
    seq = (prev[-1]["seq"] + 1) if prev else 1
    pin_id = hashlib.sha256(f"{token}|{fixed_at}|{lat}|{lon}|{described_location}".encode()).hexdigest()[:20]
    if any(p["pin_id"] == pin_id for p in prev):
        return {"pin_id": pin_id, "seq": next(p["seq"] for p in prev if p["pin_id"] == pin_id), "duplicate": True}
    photo_path = ""
    if photo is not None and photo.filename:
        blob = await photo.read()
        if len(blob) > MAX_PHOTO_BYTES:
            raise HTTPException(413, "photo too large (8 MB max)")
        kind = "jpg" if blob[:3] == b"\xff\xd8\xff" else "png" if blob[:8] == b"\x89PNG\r\n\x1a\n" else ""
        if not kind:
            raise HTTPException(415, "photo must be a JPEG or PNG")
        d = PINS_DIR / token
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{pin_id}.{kind}").write_bytes(blob)
        photo_path = f"{token}/{pin_id}.{kind}"
    prow = {"pin_id": pin_id, "token": token, "seq": seq, "lat": latf, "lon": lonf, "accuracy_m": accf,
            "fixed_at": fixed_at[:40], "received_at": now_iso(), "last_known": False,
            "fix_source": "device" if have_fix else "described",
            "described_location": described_location[:1000], "vehicle": vehicle[:120],
            "drivetrain": drivetrain[:20], "stuck_in": stuck_in[:60], "callback": callback[:60],
            "reported_by": "relay" if reported_by == "relay" else "self", "photo_path": photo_path,
            "user_agent": request.headers.get("user-agent", "")[:200]}
    t = table("map_pins", PINS_SCHEMA)
    t.merge_insert("pin_id").when_not_matched_insert_all().execute(pa.Table.from_pylist([prow], schema=PINS_SCHEMA))
    return {"pin_id": pin_id, "seq": seq, "duplicate": False}


# ------------------------------------------------------------------ dispatch (operator side)

def _pin_view(token_row: dict, pins: list[dict]) -> dict:
    fixes = [p for p in pins if p["fix_source"] == "device"]
    latest = fixes[-1] if fixes else None
    described = [p["described_location"] for p in pins if p["described_location"]]
    photos = [f"/photo/{p['photo_path']}" for p in pins if p["photo_path"]]
    info = {}
    for p in pins:
        for k in ("vehicle", "drivetrain", "stuck_in", "callback", "reported_by"):
            if p.get(k):
                info[k] = p[k]
    out = {"token": token_row["token"], "job_ref": token_row["job_ref"], "note": token_row["note"],
           "created_at": token_row["created_at"], "status": token_row["status"], "n_fixes": len(fixes),
           "latest": None, "described": described, "photos": photos, "info": info,
           "trail": [{"lat": p["lat"], "lon": p["lon"], "accuracy_m": p["accuracy_m"], "fixed_at": p["fixed_at"],
                      "received_at": p["received_at"]} for p in fixes]}
    if latest:
        age_s = None
        try:
            age_s = int((datetime.now(timezone.utc) - datetime.fromisoformat(latest["fixed_at"].replace("Z", "+00:00"))).total_seconds())
        except Exception:
            pass
        out["latest"] = {"lat": latest["lat"], "lon": latest["lon"], "accuracy_m": latest["accuracy_m"],
                         "fixed_at": latest["fixed_at"], "received_at": latest["received_at"], "age_s": age_s,
                         "last_known": age_s is not None and age_s > 900,
                         "google_maps": f"https://www.google.com/maps/dir/?api=1&destination={latest['lat']},{latest['lon']}",
                         "apple_maps": f"https://maps.apple.com/?daddr={latest['lat']},{latest['lon']}",
                         "geo_uri": f"geo:{latest['lat']},{latest['lon']}"}
        if BASE_LAT and BASE_LON:
            out["latest"]["distance_from_base_km"] = round(haversine_km(float(BASE_LAT), float(BASE_LON), latest["lat"], latest["lon"]), 1)
    return out


@app.get("/api/pins")
def api_pins(status: str = "open", who: str = Depends(dispatcher)):
    t = table("map_intake_tokens", TOKENS_SCHEMA)
    rows = t.search().where(f"status = '{q(status)}'" if status != "all" else "token IS NOT NULL").limit(10000).to_list()
    return {"intakes": [_pin_view(r, pins_for(r["token"])) for r in sorted(rows, key=lambda r: r["created_at"], reverse=True)],
            "base": {"lat": float(BASE_LAT), "lon": float(BASE_LON)} if BASE_LAT and BASE_LON else None}


@app.post("/api/pins/{token}/status")
def set_status(token: str, body: dict, who: str = Depends(dispatcher)):
    row = get_token_row(token)
    if not row:
        raise HTTPException(404, "no such intake")
    status = body.get("status", "")
    if status not in ("open", "found", "closed"):
        raise HTTPException(422, "status must be open, found or closed")
    row = {**row, "status": status}
    t = table("map_intake_tokens", TOKENS_SCHEMA)
    t.merge_insert("token").when_matched_update_all().execute(pa.Table.from_pylist([row], schema=TOKENS_SCHEMA))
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
    return templates.TemplateResponse(request, "dispatch.html", {"base_url": BASE_URL})


@app.post("/api/places/{place_key}")
def curate_place(place_key: str, body: dict, who: str = Depends(dispatcher)):
    """Operator sets or corrects a place: coordinates, the local name, aliases. Source becomes manual."""
    d = db()
    if "map_places" not in set(d.list_tables().tables):
        raise HTTPException(404, "no gazetteer yet")
    t = d.open_table("map_places")
    rows = t.search().where(f"place_key = '{q(place_key)}'").limit(1).to_list()
    if not rows:
        raise HTTPException(404, "no such place")
    row = rows[0]
    try:
        if "lat" in body and "lon" in body:
            row["lat"], row["lon"] = float(body["lat"]), float(body["lon"])
            row["geocoded"], row["confidence"], row["source"] = True, "high", "manual"
            row["display_name"] = str(body.get("display_name", row.get("display_name", "")))[:200]
    except (TypeError, ValueError):
        raise HTTPException(422, "lat and lon must be numbers")
    if "merged_into" in body:
        target = str(body["merged_into"] or "")
        if target and target != place_key:
            if not t.search().where(f"place_key = '{q(target)}'").limit(1).to_list():
                raise HTTPException(404, "merge target does not exist")
        if "merged_into" not in t.schema.names:
            t.add_columns({"merged_into": "''"})
            row = t.search().where(f"place_key = '{q(place_key)}'").limit(1).to_list()[0]
        row["merged_into"] = target
    if "known_as" in body:
        row["known_as"] = str(body["known_as"])[:200]
    if "aliases" in body and isinstance(body["aliases"], list):
        row["aliases"] = json.dumps([str(a)[:80] for a in body["aliases"]][:20])
    row["curated_by"] = who
    row["geocoded_at"] = now_iso()
    t.merge_insert("place_key").when_matched_update_all().execute(pa.Table.from_pylist([row], schema=t.schema))
    _export_async()
    return {"place_key": place_key, "source": row["source"], "lat": row["lat"], "lon": row["lon"],
            "known_as": row["known_as"], "aliases": json.loads(row["aliases"] or "[]"),
            "merged_into": row.get("merged_into", ""),
            "note": "the public map is being re-exported now; reload it in a few seconds"}


def _export_async():
    """Re-export data/map.json in the background so a curation shows up without an operator step."""
    import subprocess
    subprocess.Popen([str(ROOT / ".venv" / "bin" / "python"), str(ROOT / "pipeline" / "run.py"), "export"],
                     cwd=str(ROOT), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)




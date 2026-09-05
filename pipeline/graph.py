"""Job-record graph: one recovery-job video -> one grounded, geocoded job record.

    select -> extract -> ground -+-> geocode -> write
                 ^               |
                 +--- retry <----+   (place not verbatim in the transcript, one retry with the issue)

Every field that names something in the world (place, region, vehicle make,
the quotes) must be copied verbatim from the video's own text, and the ground
node checks that. A record that fails the gate twice is written with
grounded=false and no place, so it is listed but never placed. Geocoding is a
lookup in the gazetteer table first and Nominatim second; a place Nominatim
does not know is stored as ungeocoded, never guessed.

Idempotent: keyed on video_id, and a video whose transcript hash and pipeline
version are unchanged is skipped by the selector.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import re
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import TypedDict

import lancedb
import pyarrow as pa
from langgraph.graph import END, StateGraph

LAKE = pathlib.Path("/mnt/projects/Deathstar-Lakehouse/lance/matts_off_road_recovery")
LLM_URL = "http://127.0.0.1:8000/v1/chat/completions"
LLM_MODEL = "qwen3-30b"
PIPELINE_VERSION = "map-v1.1"
NOMINATIM = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "morr-map/0.1 (travisedwarddayton@gmail.com)"
HEAD_CHARS = 7000
MAX_ATTEMPTS = 2

STATES = ["UT", "AZ", "NV", "CA", "CO", "ID", "OR", "NM", "WY", "TX", "other", "unknown"]
STATE_NAMES = {"UT": "Utah", "AZ": "Arizona", "NV": "Nevada", "CA": "California", "CO": "Colorado",
               "ID": "Idaho", "OR": "Oregon", "NM": "New Mexico", "WY": "Wyoming", "TX": "Texas"}
PLACE_KINDS = ["dunes", "beach", "wash", "trail", "road", "mountain", "river", "lake_bed", "cliff",
               "canyon", "parking_or_camp", "town", "unknown"]
SURFACES = ["sand", "mud", "snow", "ice", "water", "rock", "dirt", "pavement", "unknown"]
VEHICLE_CLASSES = ["car", "suv", "pickup", "jeep", "sxs_atv", "van_rv", "commercial_truck", "trailer",
                   "ev", "other", "unknown"]
DRIVETRAINS = ["2wd", "4wd", "awd", "unknown"]
CAUSES = ["navigation_app", "weather", "vehicle_capability", "driver_decision", "mechanical",
          "water_crossing", "terrain_softer_than_expected", "other", "unknown"]
LOCATION_HOW = ["pin", "coordinates", "description", "photo", "third_party", "not_stated"]

JOB_SCHEMA = {
    "type": "object",
    "properties": {
        "is_recovery_job": {"type": "boolean"},
        "n_jobs_in_video": {"type": "integer"},
        "place_name": {"type": "string"},
        "place_kind": {"type": "string", "enum": PLACE_KINDS},
        "region": {"type": "string"},
        "state": {"type": "string", "enum": STATES},
        "surface": {"type": "string", "enum": SURFACES},
        "vehicle_make": {"type": "string"},
        "vehicle_model": {"type": "string"},
        "vehicle_class": {"type": "string", "enum": VEHICLE_CLASSES},
        "drivetrain": {"type": "string", "enum": DRIVETRAINS},
        "rental": {"type": "string", "enum": ["yes", "no", "unknown"]},
        "causes": {"type": "array", "items": {"type": "string", "enum": CAUSES}},
        "location_given_how": {"type": "string", "enum": LOCATION_HOW},
        "location_problem": {"type": "string", "enum": ["yes", "no", "not_stated"]},
        "place_quote": {"type": "string"},
        "cause_quote": {"type": "string"},
        "summary": {"type": "string"},
    },
    "required": ["is_recovery_job", "n_jobs_in_video", "place_name", "place_kind", "region", "state",
                 "surface", "vehicle_make", "vehicle_model", "vehicle_class", "drivetrain", "rental",
                 "causes", "location_given_how", "location_problem", "place_quote", "cause_quote", "summary"],
    "additionalProperties": False,
}

SYSTEM = """You turn one video of a vehicle recovery business into one job record.

Read the title, the description and the opening of the transcript. The first job in the video is the record (n_jobs_in_video says how many jobs the video seems to contain).

Rules that decide whether the record is accepted:
- place_name is the PROPER NAME of the place where the vehicle was stuck (a named park, dune field, wash, trail, road, lake, canyon, pass or town), copied VERBATIM from the text (title, description or transcript). A description such as "the mountain", "a dry lake bed" or "the sand" is not a place name: then place_name is "". If no place is named anywhere, place_name is "".
- region is the nearest town, park or area named in the text (never a state name), copied verbatim, or "".
- vehicle_make and vehicle_model are copied verbatim from the text, or "".
- place_quote is 8 to 30 consecutive words copied verbatim from the transcript that contain the place name; "" if no place.
- cause_quote is 8 to 30 consecutive words copied verbatim that state why they got stuck; "" if the text does not say.
- state is the US state if the text or the place makes it certain; otherwise "unknown". Do not guess.
- surface is what the vehicle was stuck in; "unknown" if not said.
- causes lists only causes the text supports; ["unknown"] if none.
- location_given_how is how the caller's location reached the operator, if the text says (pin, coordinates, description, photo, third_party); else not_stated.
- location_problem is "yes" only if the text says the location given was wrong, off, vague or missing.
- is_recovery_job is false for videos that are builds, events, shop work, live streams or promotions with no recovery.
Return JSON only. Never invent a place, a vehicle or a quote."""

JOBS_SCHEMA = pa.schema([
    ("video_id", pa.string()), ("title", pa.string()), ("upload_iso", pa.string()), ("url", pa.string()),
    ("transcript_sha256", pa.string()), ("pipeline_version", pa.string()),
    ("is_recovery_job", pa.bool_()), ("n_jobs_in_video", pa.int64()),
    ("place_name", pa.string()), ("place_key", pa.string()), ("region", pa.string()), ("state", pa.string()),
    ("place_kind", pa.string()), ("surface", pa.string()),
    ("vehicle_make", pa.string()), ("vehicle_model", pa.string()), ("vehicle_class", pa.string()),
    ("drivetrain", pa.string()), ("rental", pa.string()), ("causes", pa.string()),
    ("location_given_how", pa.string()), ("location_problem", pa.string()),
    ("place_quote", pa.string()), ("place_quote_url", pa.string()),
    ("cause_quote", pa.string()), ("cause_quote_url", pa.string()), ("summary", pa.string()),
    ("grounded", pa.bool_()), ("issues", pa.string()), ("attempts", pa.int64()),
    ("extracted_at", pa.string()), ("extractor_model", pa.string()),
])

PLACES_SCHEMA = pa.schema([
    ("place_key", pa.string()), ("place_name", pa.string()), ("region", pa.string()), ("state", pa.string()),
    ("query", pa.string()), ("lat", pa.float64()), ("lon", pa.float64()), ("display_name", pa.string()),
    ("osm_type", pa.string()), ("osm_id", pa.string()), ("importance", pa.float64()),
    ("geocoded", pa.bool_()), ("source", pa.string()), ("aliases", pa.string()), ("known_as", pa.string()),
    ("geocoded_at", pa.string()), ("curated_by", pa.string()), ("confidence", pa.string()),
])

_WS = re.compile(r"\s+")
_geo_lock = threading.Lock()
_geo_last = [0.0]


def norm(s: str) -> str:
    return _WS.sub(" ", (s or "")).strip().lower()


def place_key(name: str, region: str, state: str) -> str:
    """Region is deliberately not part of the key: the same dune field is described with
    different nearby towns from one video to the next, and one gazetteer row per place is the point."""
    return norm(name) + "|" + (state or "unknown").lower()


class JobState(TypedDict, total=False):
    video_id: str
    title: str
    description: str
    upload_iso: str
    url: str
    transcript: str
    transcript_sha256: str
    segments: list          # [{start_s, text}]
    attempt: int
    issues: list
    record: dict
    grounded: bool
    place: dict             # gazetteer row or None
    model: str
    area: dict
    written: bool


# ------------------------------------------------------------------ LLM

def llm_json(system: str, user: str, schema: dict, max_tokens: int = 700) -> dict:
    body = {"model": LLM_MODEL,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "max_tokens": max_tokens, "temperature": 0.0,
            "chat_template_kwargs": {"enable_thinking": False},
            "response_format": {"type": "json_schema",
                                "json_schema": {"name": "job", "schema": schema, "strict": True}}}
    req = urllib.request.Request(LLM_URL, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    last = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=900) as r:
                out = json.load(r)
            return json.loads(out["choices"][0]["message"]["content"] or "{}")
        except (TimeoutError, OSError, json.JSONDecodeError) as e:
            last = e
            time.sleep(5 * (attempt + 1))
    raise last


# ------------------------------------------------------------------ nodes

def extract(state: JobState) -> JobState:
    issues = state.get("issues") or []
    feedback = ""
    if issues:
        feedback = ("\n\nYour previous answer was rejected for these reasons; fix them, copying words "
                    "exactly from the text or leaving the field empty:\n- " + "\n- ".join(issues))
    user = (f"Title: {state['title']}\nUploaded: {state['upload_iso']}\n\n"
            f"Description:\n{(state.get('description') or '')[:1500]}\n\n"
            f"Transcript (opening):\n{state['transcript'][:HEAD_CHARS]}{feedback}")
    rec = llm_json(SYSTEM, user, JOB_SCHEMA)
    return {"record": rec, "attempt": (state.get("attempt") or 0) + 1}


def _in_text(needle: str, hay: str) -> bool:
    n = norm(needle)
    return bool(n) and n in hay


def ground(state: JobState) -> JobState:
    rec = state["record"]
    hay = norm(state["title"] + " " + (state.get("description") or "") + " " + state["transcript"])
    tr = norm(state["transcript"])
    issues = []
    if rec.get("place_name") and not _in_text(rec["place_name"], hay):
        issues.append(f"place_name '{rec['place_name']}' does not appear verbatim in the text")
    if rec.get("region") and not _in_text(rec["region"], hay):
        issues.append(f"region '{rec['region']}' does not appear verbatim in the text")
    if rec.get("region") and norm(rec["region"]) in {n.lower() for n in STATE_NAMES.values()}:
        issues.append(f"region '{rec['region']}' is a state, not a town, park or area; use the nearest one named or leave it empty")
    if rec.get("vehicle_make") and not _in_text(rec["vehicle_make"], hay):
        issues.append(f"vehicle_make '{rec['vehicle_make']}' does not appear verbatim in the text")
    if rec.get("place_name") and rec.get("place_quote"):
        if not _in_text(rec["place_quote"], tr):
            issues.append("place_quote is not a verbatim substring of the transcript")
        elif norm(rec["place_name"]) not in norm(rec["place_quote"]):
            issues.append("place_quote does not contain place_name")
    if rec.get("place_name") and not rec.get("place_quote"):
        issues.append("place_quote is empty although a place is named")
    if rec.get("cause_quote") and not _in_text(rec["cause_quote"], tr):
        issues.append("cause_quote is not a verbatim substring of the transcript")
    # Corrections that do not need a retry: a state the text never names becomes unknown, and a
    # region that is just the place name again is dropped (it would make the geocoder's constraint
    # trivially true and let a same-named place in another state through).
    rec["state"] = state_in_text(rec.get("state", "unknown"), hay)
    if rec.get("region") and norm(rec["region"]) in norm(rec.get("place_name", "")) or \
            (rec.get("place_name") and norm(rec.get("place_name", "")) in norm(rec.get("region", "") or "\x00")):
        rec["region"] = ""
    return {"issues": issues, "grounded": not issues, "record": rec}


def state_in_text(state: str, hay: str) -> str:
    """Keep a state only when the text names it (full name or the two-letter code as a word)."""
    if state not in STATE_NAMES:
        return "unknown"
    name = STATE_NAMES[state].lower()
    if name in hay or re.search(r"\b" + state.lower() + r"\b", hay):
        return state
    return "unknown"


def route_after_ground(state: JobState) -> str:
    if state["grounded"]:
        return "geocode"
    if state["attempt"] < MAX_ATTEMPTS:
        return "extract"
    return "geocode"     # give up: record is written ungrounded, without a place


GEOCODER_VERSION = "nominatim:v2"
BAD_ADDRESSTYPES = {"residential", "house", "building", "mobile_home", "shop", "office", "amenity",
                    "commercial", "industrial", "retail", "school", "hotel", "restaurant"}


def _nominatim(query: str, area: dict | None = None) -> list[dict]:
    with _geo_lock:                                   # the public API allows one request per second
        wait = 1.1 - (time.time() - _geo_last[0])
        if wait > 0:
            time.sleep(wait)
        params = {"q": query, "format": "jsonv2", "limit": 5, "countrycodes": "us", "addressdetails": 1}
        if area:                                      # prefer results inside the operating area
            import math
            dlat = area["radius_km"] / 111.0
            dlon = area["radius_km"] / (111.0 * max(0.2, math.cos(math.radians(area["lat"]))))
            params["viewbox"] = f"{area['lon'] - dlon},{area['lat'] + dlat},{area['lon'] + dlon},{area['lat'] - dlat}"
            params["bounded"] = 0
        url = NOMINATIM + "?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                out = json.load(r)
        except Exception:
            out = []
        _geo_last[0] = time.time()
    return out or []


CATEGORY_RANK = {"leisure": 0, "natural": 0, "boundary": 0, "place": 0, "tourism": 0, "landuse": 0,
                 "water": 0, "waterway": 1, "highway": 1, "railway": 2, "man_made": 1, "aeroway": 2}


def _area_ok(c: dict, area: dict | None) -> bool:
    if not area:
        return True
    try:
        return haversine_km(area["lat"], area["lon"], float(c["lat"]), float(c["lon"])) <= area["radius_km"]
    except (KeyError, ValueError, TypeError):
        return False


def haversine_km(lat1, lon1, lat2, lon2) -> float:
    import math
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(a))


def choose(cands: list[dict], place_name: str, state_name: str, region: str,
           area: dict | None = None) -> tuple[dict | None, str]:
    """Pick the candidate for a place name under a real constraint.

    A state constraint is met only when the candidate's address.state is that state (so
    "Texas" never matches Texas County, Missouri). A region constraint is met when the region
    is one of the candidate's address parts or in its display name, and a region that is the
    place name itself is ignored. With neither a state nor a region, the operating area derived
    from the corpus (see operating_area) is the constraint, and nothing is accepted without one.

    high    own name is the place name, state matched, region matched or absent
    medium  exact name but only the region or the area matched; or the place name heads a
            park, natural feature or settlement in the right state
    low     any other partial match in the right state or region"""
    want = norm(place_name)
    st = norm(state_name)
    rg = norm(region) if region and norm(region) not in want and want not in norm(region) else ""
    if not st and not rg and not area:
        return None, "none"
    scored = []
    for c in cands:
        if (c.get("addresstype") or "") in BAD_ADDRESSTYPES:
            continue
        if (c.get("category") or "") in ("shop", "amenity", "office", "building"):
            continue
        addr = c.get("address") or {}
        parts = {norm(v) for v in addr.values() if isinstance(v, str)}
        dn = norm(c.get("display_name", ""))
        state_ok = bool(st) and norm(addr.get("state", "")) == st
        region_ok = bool(rg) and (rg in parts or any(rg in x for x in parts) or rg in dn)
        area_ok = bool(area) and _area_ok(c, area)
        if not (state_ok or region_ok or area_ok):
            continue
        head = norm((c.get("display_name") or "").split(",")[0])
        own = norm(c.get("name", "")) == want or head == want
        rank = CATEGORY_RANK.get(c.get("category") or "", 2)
        prefix = head.startswith(want) and rank == 0
        partial = want in head or head in want
        if own and state_ok and (region_ok or not rg):
            conf, score = "high", 0
        elif own and (state_ok or region_ok or area_ok):
            conf, score = "medium", 1
        elif prefix and (state_ok or region_ok or area_ok):
            conf, score = "medium", 2
        elif partial:
            conf, score = "low", 3
        else:
            continue
        scored.append((score, rank, -float(c.get("importance") or 0.0), c, conf))
    if not scored:
        return None, "none"
    scored.sort(key=lambda t: (t[0], t[1], t[2]))
    _, _, _, c, conf = scored[0]
    return c, conf


def geocode_key(place_name: str, region: str, state: str, area: dict | None = None,
                regions: list[str] | None = None) -> dict:
    """One gazetteer row for a place. Constraints are tried from strongest to weakest: the stated
    state with each region the jobs mention, the state alone, each region alone, and finally the
    corpus-derived operating area (medium at best, and `source` says so). A region that is the
    place name itself is ignored."""
    key = place_key(place_name, region, state)
    st = STATE_NAMES.get(state or "", "")
    rgs = []
    for r in [region or ""] + list(regions or []):
        r = (r or "").strip()
        if r and norm(r) not in norm(place_name) and norm(place_name) not in norm(r) and r not in rgs:
            rgs.append(r)
    order = {"high": 0, "medium": 1, "low": 2, "none": 3}
    best = (None, "none", "", "")
    attempts = []                      # (query, state constraint, region constraint, area)
    for rg in rgs:
        if st:
            attempts.append((f"{place_name}, {rg}, {st}", st, rg, None))
    if st:
        attempts.append((f"{place_name}, {st}", st, "", None))
    for rg in rgs:
        attempts.append((f"{place_name}, {rg}", "", rg, None))
    if area:
        attempts.append((place_name, "", "", area))
    used_area = False
    for qq, cst, crg, car in attempts:
        cand, c = choose(_nominatim(qq, car), place_name, cst, crg, car)
        if car and cand and c == "high":
            c = "medium"
        if cand and order[c] < order[best[1]]:
            best = (cand, c, qq, "area" if car else "text")
        if cand and c == "high":
            break
        if cand and c == "medium" and not car:
            break
    found, conf, used, how = best
    return {"place_key": key, "place_name": place_name, "region": region or "",
            "state": state or "unknown", "query": used,
            "lat": float(found["lat"]) if found else 0.0, "lon": float(found["lon"]) if found else 0.0,
            "display_name": found.get("display_name", "") if found else "",
            "osm_type": f"{found.get('osm_type', '')}:{found.get('category', '')}:{found.get('type', '')}" if found else "",
            "osm_id": str(found.get("osm_id", "")) if found else "",
            "importance": float(found.get("importance", 0.0)) if found else 0.0,
            "geocoded": bool(found),
            "source": (GEOCODER_VERSION + ("+operating_area" if how == "area" else "")) if found else "none",
            "aliases": "[]", "known_as": "",
            "geocoded_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
            "curated_by": "", "confidence": conf}


def operating_area(db) -> dict | None:
    """Where the operator works, read from the corpus: the job-weighted centre of the places that
    were geocoded under a STATED state or region (high or medium), and the radius that holds 90%
    of those jobs. Needs at least 15 such places; otherwise no area, and unstated places stay
    unplaced."""
    names = set(db.list_tables().tables)
    if "map_places" not in names or "map_jobs" not in names:
        return None
    # Only places whose geocode was constrained by something verbatim in the text (a stated state
    # or a stated region) count; area-derived and low matches never feed back into the area.
    pl = db.open_table("map_places").search().where("confidence IN ('high', 'medium')") \
        .limit(100000).select(["place_key", "lat", "lon", "source"]).to_list()
    pl = [p for p in pl if p["source"] == GEOCODER_VERSION]
    if len(pl) < 15:
        return None
    jobs = db.open_table("map_jobs").search().where("place_key <> ''").limit(100000).select(["place_key"]).to_list()
    w = {}
    for j in jobs:
        w[j["place_key"]] = w.get(j["place_key"], 0) + 1
    pts = [(p["lat"], p["lon"], w.get(p["place_key"], 0)) for p in pl if w.get(p["place_key"], 0) > 0]
    if len(pts) < 15:
        return None
    tot = sum(n for _, _, n in pts)
    lat = sum(a * n for a, _, n in pts) / tot
    lon = sum(b * n for _, b, n in pts) / tot
    d = sorted([haversine_km(lat, lon, a, b) for a, b, n in pts for _ in range(n)])
    radius = d[min(len(d) - 1, int(0.9 * len(d)))]
    return {"lat": lat, "lon": lon, "radius_km": radius, "n_places": len(pts), "n_jobs": tot}


def geocode(state: JobState) -> JobState:
    rec = state["record"]
    if not state["grounded"] or not rec.get("place_name"):
        return {"place": None}
    key = place_key(rec["place_name"], rec.get("region", ""), rec.get("state", "unknown"))
    db = lancedb.connect(LAKE)
    names = set(db.list_tables().tables)
    if "map_places" in names:
        t = db.open_table("map_places")
        if "confidence" not in t.schema.names:
            t.add_columns({"confidence": "'unknown'"})
        hit = t.search().where(f"place_key = '{key.replace(chr(39), chr(39) * 2)}'").limit(1).to_list()
        if hit and (hit[0]["source"].startswith(GEOCODER_VERSION) or hit[0]["source"] == "manual"):
            return {"place": hit[0]}
    row = geocode_key(rec["place_name"], rec.get("region", ""), rec.get("state", "unknown"),
                      state.get("area"))
    if "map_places" not in names:
        db.create_table("map_places", schema=PLACES_SCHEMA)
    t = db.open_table("map_places")
    if "confidence" not in t.schema.names:
        t.add_columns({"confidence": "'unknown'"})
    (t.merge_insert("place_key").when_matched_update_all().when_not_matched_insert_all()
      .execute(pa.Table.from_pylist([row], schema=t.schema)))
    return {"place": row}


def _locate(quote: str, segments: list) -> float | None:
    words = norm(quote).split()
    if len(words) < 4:
        return None
    head = " ".join(words[:4])
    joined, starts = "", []
    for s in segments:
        starts.append((len(joined), s["start_s"]))
        joined += norm(s["text"]) + " "
    pos = joined.find(head)
    if pos < 0:
        return None
    best = None
    for off, st in starts:
        if off <= pos:
            best = st
        else:
            break
    return best


def write(state: JobState) -> JobState:
    rec = state["record"]
    grounded = state["grounded"]
    base_url = state["url"].split("&t=")[0]

    def url_for(q):
        s = _locate(q, state["segments"]) if q else None
        return f"{base_url}&t={int(s)}s" if s is not None else ""

    keep_place = grounded and bool(rec.get("place_name"))
    row = {
        "video_id": state["video_id"], "title": state["title"], "upload_iso": state["upload_iso"],
        "url": state["url"], "transcript_sha256": state["transcript_sha256"],
        "pipeline_version": PIPELINE_VERSION,
        "is_recovery_job": bool(rec.get("is_recovery_job")), "n_jobs_in_video": int(rec.get("n_jobs_in_video") or 0),
        "place_name": rec.get("place_name", "") if keep_place else "",
        "place_key": place_key(rec["place_name"], rec.get("region", ""), rec.get("state", "unknown")) if keep_place else "",
        "region": rec.get("region", "") if grounded else "",
        "state": rec.get("state", "unknown"), "place_kind": rec.get("place_kind", "unknown"),
        "surface": rec.get("surface", "unknown"),
        "vehicle_make": rec.get("vehicle_make", "") if grounded else "",
        "vehicle_model": rec.get("vehicle_model", "") if grounded else "",
        "vehicle_class": rec.get("vehicle_class", "unknown"), "drivetrain": rec.get("drivetrain", "unknown"),
        "rental": rec.get("rental", "unknown"), "causes": json.dumps(rec.get("causes") or ["unknown"]),
        "location_given_how": rec.get("location_given_how", "not_stated"),
        "location_problem": rec.get("location_problem", "not_stated"),
        "place_quote": rec.get("place_quote", "") if keep_place else "",
        "place_quote_url": url_for(rec.get("place_quote")) if keep_place else "",
        "cause_quote": rec.get("cause_quote", "") if grounded else "",
        "cause_quote_url": url_for(rec.get("cause_quote")) if grounded else "",
        "summary": rec.get("summary", ""), "grounded": grounded, "issues": json.dumps(state.get("issues") or []),
        "attempts": int(state.get("attempt") or 0),
        "extracted_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "extractor_model": state.get("model", LLM_MODEL),
    }
    db = lancedb.connect(LAKE)
    if "map_jobs" not in set(db.list_tables().tables):
        db.create_table("map_jobs", schema=JOBS_SCHEMA)
    t = db.open_table("map_jobs")
    (t.merge_insert("video_id").when_matched_update_all().when_not_matched_insert_all()
      .execute(pa.Table.from_pylist([row], schema=JOBS_SCHEMA)))
    return {"written": True}


def build_graph():
    g = StateGraph(JobState)
    g.add_node("extract", extract)
    g.add_node("ground", ground)
    g.add_node("geocode", geocode)
    g.add_node("write", write)
    g.set_entry_point("extract")
    g.add_edge("extract", "ground")
    g.add_conditional_edges("ground", route_after_ground, {"extract": "extract", "geocode": "geocode"})
    g.add_edge("geocode", "write")
    g.add_edge("write", END)
    return g.compile()


# ------------------------------------------------------------------ selection

def select_jobs(limit: int = 0, refresh: bool = False) -> list[JobState]:
    """Recovery-job videos (at least one job chunk) whose record is missing or stale."""
    db = lancedb.connect(LAKE)
    names = set(db.list_tables().tables)
    vids = db.open_table("videos").to_lance().to_table(
        columns=["video_id", "title", "description", "upload_iso", "url", "transcript", "transcript_sha256",
                 "harvest_status"]).to_pandas()
    vids = vids[vids["harvest_status"] == "ok"]
    # Recovery-job videos = the job half of the research clustering, plus any video that has no
    # cluster assignment yet (a new upload since the research pass); the graph's own
    # is_recovery_job flag decides for those, so a refresh needs no re-clustering.
    cc = db.open_table("research_chunk_clusters").to_lance().to_table().to_pandas()
    emb = db.open_table("embeddings").to_lance().to_table(columns=["embedding_id", "source_id"]).to_pandas()
    merged = emb.merge(cc, on="embedding_id", how="left")
    job_ids = set(merged.query("cluster_kind == 'job'")["source_id"])
    unclustered = set(vids["video_id"]) - set(merged.dropna(subset=["cluster_kind"])["source_id"])
    vids = vids[vids["video_id"].isin(job_ids | unclustered)]
    done = {}
    if "map_jobs" in names and not refresh:
        for r in db.open_table("map_jobs").search().where("video_id IS NOT NULL").limit(100000) \
                .select(["video_id", "transcript_sha256", "pipeline_version"]).to_list():
            done[r["video_id"]] = (r["transcript_sha256"], r["pipeline_version"])
    segs = db.open_table("transcript_segments").to_lance().to_table(
        columns=["video_id", "seg_index", "start_s", "text"]).to_pandas().sort_values(["video_id", "seg_index"])
    by_vid = {v: g[["start_s", "text"]].to_dict("records") for v, g in segs.groupby("video_id", sort=False)}
    area = operating_area(db)
    todo = []
    for _, v in vids.sort_values("upload_iso", ascending=False).iterrows():
        if done.get(v["video_id"]) == (v["transcript_sha256"], PIPELINE_VERSION):
            continue
        todo.append({"video_id": v["video_id"], "title": v["title"], "description": v["description"] or "",
                     "upload_iso": v["upload_iso"], "url": v["url"], "transcript": v["transcript"],
                     "transcript_sha256": v["transcript_sha256"], "segments": by_vid.get(v["video_id"], []),
                     "attempt": 0, "issues": [], "model": LLM_MODEL, "area": area})
        if limit and len(todo) >= limit:
            break
    return todo

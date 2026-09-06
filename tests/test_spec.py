"""One test per functional and non-functional requirement in docs/SPEC.md (FR1 to FR9, NFR1 to NFR9)."""
from __future__ import annotations

import io
import os
import pathlib
import struct
import zlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
TOKEN = "test-dispatcher-token-0123456789"


@pytest.fixture(scope="session")
def client(tmp_path_factory):
    os.environ.update({"MORR_DISPATCH_TOKEN": TOKEN, "MORR_MAP_LAKE": str(tmp_path_factory.mktemp("lake")),
                       "MORR_PINS_DIR": str(tmp_path_factory.mktemp("pins")),
                       "MORR_BASE_URL": "https://mor.example.test", "MORR_NOTIFY_EMAIL": ""})
    for k in ("MORR_BASE_LAT", "MORR_BASE_LON", "MORR_CALLBACK_PHONE"):
        os.environ.pop(k, None)
    from fastapi.testclient import TestClient
    import importlib
    import app.main as m
    importlib.reload(m)
    return TestClient(m.app, headers={"Accept": "application/json"})


@pytest.fixture(scope="session")
def auth():
    return {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture(autouse=True)
def fresh_rate_limit():
    """Every test is its own caller: the per-IP limit is a real control, not a test artefact."""
    import app.main as m
    m._rate.clear()
    yield


def png() -> bytes:
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"\x00\xff\xff\xff")) + chunk(b"IEND", b""))


def job(client, auth, token):
    return next(j for j in client.get("/api/jobs?status=all", headers=auth).json()["jobs"] if j["token"] == token)


FIX = {"lat": "37.11296", "lon": "-113.37480", "accuracy_m": "14", "fixed_at": "2026-09-06T09:00:00Z"}


# ---------------------------------------------------------------- functional

def test_fr1_root_is_the_call_for_help(client):
    r = client.get("/")
    assert r.status_code == 200
    assert 'action="/api/requests"' in r.text and 'name="photos"' in r.text and 'id="locate"' in r.text
    assert "texted a link" not in r.text


def test_fr2_position_button_accuracy_time_and_refresh(client):
    page = client.get("/").text
    js = client.get("/static/help.js").text
    assert "Share my location" in page
    assert "getCurrentPosition" in js and "watchPosition" in js and "enableHighAccuracy" in js
    assert "accuracy_m" in js and "fixed_at" in js and "sendFix" in js


def test_fr3_pictures_from_camera_or_gallery_with_previews(client):
    page = client.get("/").text
    assert 'accept="image/*"' in page and 'capture="environment"' in page and "multiple" in page
    js = client.get("/static/help.js").text
    assert "renderPreviews" in js and "Remove" in js


def test_fr4_details_travel_and_nothing_but_position_or_description_is_required(client, auth):
    r = client.post("/api/requests", data={**FIX, "name": "Kristen", "phone": "435-555-0100", "vehicle": "Ford Explorer 2WD",
                                            "stuck_in": "sand", "runs": "runs but cannot move", "people": "3, one child",
                                            "story": "followed Google Maps down a dirt road, tried digging", "sms_consent": "on"})
    assert r.status_code == 200
    v = job(client, auth, r.json()["token"])
    assert v["job_ref"] == "Kristen" and v["caller_phone"] == "435-555-0100" and v["source"] == "self"
    assert v["facts"]["vehicle"] == "Ford Explorer 2WD" and v["facts"]["people"] == "3, one child" and v["facts"]["sms_consent"] is True
    assert "followed Google Maps" in v["note"]
    assert client.post("/api/requests", data={"name": "only a name"}).status_code == 422
    assert client.post("/api/requests", data={"described_location": "past the beach parking"}).status_code == 200


def test_fr5_one_send_creates_the_request_then_updates_go_to_it(client, auth):
    r = client.post("/api/requests", data={**FIX, "name": "Update me", "client_id": "fr5-client"})
    t = r.json()["token"]
    assert client.post(f"/api/pins/{t}", data={"lat": "37.11300", "lon": "-113.37490", "accuracy_m": "9", "fixed_at": "2026-09-06T09:01:00Z"}).status_code == 200
    assert client.post(f"/api/pins/{t}", files=[("photos", ("later.png", io.BytesIO(png()), "image/png"))]).status_code == 200
    v = job(client, auth, t)
    assert v["n_fixes"] == 2 and len(v["photos"]) == 1 and v["latest"]["lat"] == 37.113


def test_fr6_job_card_reaches_the_operator(client, auth):
    r = client.post("/api/requests", data={**FIX, "name": "Card", "phone": "555-0100", "vehicle": "Jeep", "stuck_in": "mud"},
                    files=[("photos", ("a.png", io.BytesIO(png()), "image/png"))])
    t = r.json()["token"]
    v = job(client, auth, t)
    assert v["latest"]["google_maps"].startswith("https://www.google.com/maps/dir/?api=1&destination=37.11296,-113.3748")
    assert v["photos"] and client.get(v["photos"][0], headers=auth).status_code == 200
    s = client.get(f"/api/jobs/{t}/summary", headers=auth).text
    assert s.startswith("MORR job Card") and "Jeep" in s and "Stuck in: mud" in s and "37.11296,-113.37480" in s
    assert client.get("/dispatch", headers=auth).status_code == 200


def test_fr7_confirmation_keeps_the_page_live(client):
    page = client.get("/").text
    assert 'id="received"' in page and "Keep this page open" in page and "add more pictures" in page
    js = client.get("/static/help.js").text
    assert "Send an update" in js


def test_fr8_dispatcher_link_still_works(client, auth):
    j = client.post("/api/jobs", json={"job_ref": "Phone caller", "caller_phone": "+14355550100"}, headers=auth).json()
    assert j["sms_link"].startswith("sms:+14355550100?&body=") and j["link"].endswith(f"/locate/{j['token']}")
    page = client.get(f"/locate/{j['token']}")
    assert page.status_code == 200 and f'action="/api/pins/{j["token"]}"' in page.text
    assert job(client, auth, j["token"])["source"] == "link"


def test_fr9_no_position_still_makes_a_request(client, auth):
    r = client.post("/api/requests", data={"described_location": "two miles past the cattle guard, no signal"})
    v = job(client, auth, r.json()["token"])
    assert v["latest"] is None and v["described"] == ["two miles past the cattle guard, no signal"]
    assert "Read the two numbers out loud" in client.get("/").text


# ---------------------------------------------------------------- non-functional

def test_nfr1_mobile_first(client):
    page = client.get("/").text
    css = client.get("/static/morr.css").text
    assert 'name="viewport"' in page and 'capture="environment"' in page
    assert "min-height: 44px" in css and "min-height: 48px" in css


def test_nfr2_light_page_and_client_side_downscale(client):
    page = client.get("/").text
    assert "leaflet" not in page.lower()
    assert len(page.encode()) < 100_000
    js = client.get("/static/help.js").text
    assert "max = 1600" in js and "image/jpeg" in js


def test_nfr3_resilient_sending(client):
    js = client.get("/static/help.js").text
    assert "withRetry" in js and "navigator.onLine" in js and "'online'" in js
    assert "one by one" in client.get("/").text or "one by one" in js


def test_nfr4_abuse_controls(client, auth):
    assert client.post("/api/requests", data={**FIX, "website": "http://spam"}).json()["token"] == ""     # honeypot
    bad = client.post("/api/requests", data=FIX, files=[("photos", ("x.png", io.BytesIO(b"nope"), "image/png"))])
    assert bad.status_code == 415
    csp = client.get("/").headers.get("content-security-policy", "")
    assert "script-src 'self'" in csp and "frame-ancestors 'none'" in csp
    assert client.get("/api/jobs").status_code == 401 and client.get("/dispatch").status_code == 401
    # 5 new requests a minute per IP, the sixth is refused
    for i in range(6):
        r = client.post("/api/requests", data={"described_location": f"burst {i}"}, headers={"cf-connecting-ip": "203.0.113.9"})
    assert r.status_code == 429


def test_nfr5_idempotent_send_and_update(client, auth):
    a = client.post("/api/requests", data={**FIX, "name": "Twice", "client_id": "same-client-abc"}).json()
    b = client.post("/api/requests", data={**FIX, "name": "Twice", "client_id": "same-client-abc"}).json()
    assert a["token"] == b["token"]
    assert job(client, auth, a["token"])["n_sends"] == 1
    upd = {"lat": "37.2", "lon": "-113.2", "accuracy_m": "5", "fixed_at": "2026-09-06T09:05:00Z"}
    assert client.post(f"/api/pins/{a['token']}", data=upd).json()["duplicate"] is False
    assert client.post(f"/api/pins/{a['token']}", data=upd).json()["duplicate"] is True


def test_nfr6_operable(client):
    unit = (ROOT / "ops" / "morr-map.service").read_text()
    assert "Restart=always" in unit and "127.0.0.1" in unit
    h = client.get("/health").json()
    assert h["ok"] is True and "open_jobs" in h and "notify" in h


def test_nfr7_plain_html_post_gets_a_confirmation_page(client):
    r = client.post("/api/requests", data={"described_location": "no javascript here", "name": "Plain"},
                    headers={"Accept": "text/html,application/xhtml+xml", "Sec-Fetch-Mode": "navigate"})
    assert r.status_code == 200 and "Received" in r.text and "Reference" in r.text


def test_nfr8_private(client):
    page = client.get("/").text
    assert "only the recovery crew" in page
    assert "locate/" not in page.split('id="received"')[0]       # nothing public lists requests


def test_nfr9_nothing_assumed(client):
    h = client.get("/health").json()
    assert h["notify"] is False and h["base_set"] is False
    assert "tel:" not in client.get("/").text                    # no phone number invented

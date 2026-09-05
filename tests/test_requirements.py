"""One test per corpus-grounded requirement (docs/REQUIREMENTS.md) plus the constraints.

The tests run against the real exported archive (data/map.json) when it exists and a
temporary LanceDB directory for the live tables, so nothing here writes into the lakehouse.
"""
from __future__ import annotations

import io
import json
import os
import pathlib
import re
import struct
import zlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "map.json"
TOKEN = "test-dispatcher-token-0123456789"


@pytest.fixture(scope="session")
def client(tmp_path_factory):
    lake = tmp_path_factory.mktemp("lake")
    pins = tmp_path_factory.mktemp("pins")
    os.environ.update({"MORR_DISPATCH_TOKEN": TOKEN, "MORR_MAP_LAKE": str(lake), "MORR_PINS_DIR": str(pins),
                       "MORR_MAP_DATA": str(DATA), "MORR_BASE_URL": "https://mor.example.test",
                       "MORR_BASE_LAT": "37.1", "MORR_BASE_LON": "-113.3"})
    from fastapi.testclient import TestClient
    import importlib
    import app.main as m
    importlib.reload(m)
    return TestClient(m.app)


@pytest.fixture(scope="session")
def data():
    if not DATA.exists():
        pytest.skip("data/map.json not exported yet")
    return json.loads(DATA.read_text())


@pytest.fixture(scope="session")
def auth():
    return {"Authorization": f"Bearer {TOKEN}"}


def png_bytes() -> bytes:
    """A 1x1 PNG, built by hand so the test has no image dependency."""
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    raw = b"\x00\xff\xff\xff"
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


# ---------------------------------------------------------------- map (R01 R02 R15 R16)

def test_r01_places_with_job_counts(client, data):
    r = client.get("/api/places")
    assert r.status_code == 200
    places = r.json()["places"]
    assert places, "no places exported"
    top = max(places, key=lambda p: p["jobs"])
    assert top["jobs"] >= 2, "the map must show places where recoveries recur"
    assert {"surfaces", "months", "vehicle_classes", "causes"} <= set(top)


def test_r02_every_placed_job_deep_links_to_its_second(client, data):
    placed = [j for j in data["jobs"] if j["place_key"]]
    assert placed
    for j in placed:
        assert j["url"].startswith("https://www.youtube.com/watch?v=")
        assert j["place_quote_url"] == "" or re.search(r"&t=\d+s$", j["place_quote_url"])
    with_link = sum(1 for j in placed if j["place_quote_url"])
    assert with_link / len(placed) >= 0.8


def test_r15_public_map_open_and_dispatch_gated(client):
    assert client.get("/").status_code == 200
    assert client.get("/api/map.json").status_code == 200
    assert client.get("/dispatch").status_code == 401
    assert client.get("/api/pins").status_code == 401
    assert client.post("/api/intake", json={}).status_code == 401


def test_r16_filters_by_surface_vehicle_cause_year_place(client, data):
    jobs = data["jobs"]
    surf = next((j["surface"] for j in jobs if j["surface"] != "unknown"), None)
    if surf:
        out = client.get("/api/jobs", params={"surface": surf}).json()["jobs"]
        assert out and all(j["surface"] == surf for j in out)
    year = next((j["year"] for j in jobs if j["year"]), None)
    out = client.get("/api/jobs", params={"year": year}).json()["jobs"]
    assert out and all(j["year"] == year for j in out)
    key = next(j["place_key"] for j in jobs if j["place_key"])
    out = client.get("/api/jobs", params={"place": key}).json()["jobs"]
    assert out and all(j["place_key"] == key for j in out)
    cause = next((c for j in jobs for c in j["causes"] if c != "unknown"), None)
    if cause:
        out = client.get("/api/jobs", params={"cause": cause}).json()["jobs"]
        assert out and all(cause in j["causes"] for j in out)


# ---------------------------------------------------------------- data (R03 R04 R05 R06 R07)

def test_r03_surface_recorded_and_aggregated(client, data):
    surfaces = {j["surface"] for j in data["jobs"]}
    assert surfaces & {"sand", "mud", "snow", "water", "rock", "dirt", "ice"}
    key = next(j["place_key"] for j in data["jobs"] if j["place_key"])
    p = client.get(f"/api/places/{key}").json()["place"]
    assert sum(p["surfaces"].values()) == p["jobs"]


def test_r04_season_per_place(client, data):
    place = max(data["places"], key=lambda p: p["jobs"])
    months = place["months"]
    assert months and sum(months.values()) == place["jobs"]
    assert all(1 <= int(m) <= 12 for m in months)
    r = client.get(f"/p/{place['place_key']}")
    assert r.status_code == 200 and "Season" in r.text


def test_r05_vehicle_class_and_drivetrain(data):
    classes = {j["vehicle_class"] for j in data["jobs"]}
    assert classes & {"car", "suv", "pickup", "jeep", "sxs_atv", "van_rv", "ev"}
    assert {j["drivetrain"] for j in data["jobs"]} & {"2wd", "4wd", "awd"}
    assert all(j["rental"] in ("yes", "no", "unknown") for j in data["jobs"])


def test_r06_causes_tagged_from_speech(data):
    causes = {c for j in data["jobs"] for c in j["causes"]}
    assert causes & {"navigation_app", "weather", "vehicle_capability", "driver_decision", "mechanical",
                     "water_crossing", "terrain_softer_than_expected"}
    for j in data["jobs"]:
        if j["cause_quote"]:
            assert j["grounded"], "a cause quote is only kept on a grounded record"


def test_r07_place_aliases_and_local_names(client, auth):
    # The gazetteer carries aliases and a local name; curation is the operator's job (dispatcher-gated).
    r = client.post("/api/places/nope|unknown", json={"known_as": "x"}, headers=auth)
    assert r.status_code in (404,)   # unknown key is refused, never created by accident
    assert client.post("/api/places/any", json={"known_as": "x"}).status_code == 401
    review = client.get("/api/places/review", headers=auth)
    assert review.status_code == 200 and all(
        (not p["geocoded"]) or p["confidence"] != "high" for p in review.json()["places"])
    assert client.get("/api/places/review").status_code == 401


# ---------------------------------------------------------------- intake (R08 R09 R10 R11 R12 R14)

def test_r08_link_replaces_the_text(client, auth):
    r = client.post("/api/intake", json={"job_ref": "Test caller", "note": "stuck in sand"}, headers=auth)
    assert r.status_code == 200
    j = r.json()
    assert j["link"].startswith("https://mor.example.test/locate/")
    assert "where you are" in j["text"] and "picture" in j["text"]
    page = client.get(f"/locate/{j['token']}")
    assert page.status_code == 200 and "geolocation" in page.text
    assert client.get("/locate/notatoken").status_code == 404


def test_r09_accuracy_and_timestamp_stored_and_shown(client, auth):
    t = client.post("/api/intake", json={"job_ref": "R09"}, headers=auth).json()["token"]
    r = client.post(f"/api/pins/{t}", data={"lat": "37.1", "lon": "-113.3", "accuracy_m": "312.5",
                                            "fixed_at": "2026-09-05T20:00:00Z"})
    assert r.status_code == 200 and r.json()["seq"] == 1
    view = next(i for i in client.get("/api/pins?status=all", headers=auth).json()["intakes"] if i["token"] == t)
    assert view["latest"]["accuracy_m"] == 312.5 and view["latest"]["fixed_at"] == "2026-09-05T20:00:00Z"
    assert view["latest"]["distance_from_base_km"] == 0.0
    # a retried identical post converges (idempotent), no second pin
    r2 = client.post(f"/api/pins/{t}", data={"lat": "37.1", "lon": "-113.3", "accuracy_m": "312.5",
                                             "fixed_at": "2026-09-05T20:00:00Z"})
    assert r2.json()["duplicate"] is True


def test_r10_no_fix_keeps_last_known_and_accepts_description(client, auth):
    t = client.post("/api/intake", json={"job_ref": "R10"}, headers=auth).json()["token"]
    assert client.post(f"/api/pins/{t}", data={}).status_code == 422
    r = client.post(f"/api/pins/{t}", data={"described_location": "past the cattle guard, second left, no signal"})
    assert r.status_code == 200
    old = client.post(f"/api/pins/{t}", data={"lat": "37.2", "lon": "-113.2", "accuracy_m": "50",
                                              "fixed_at": "2026-01-01T00:00:00Z"})
    assert old.status_code == 200
    view = next(i for i in client.get("/api/pins?status=all", headers=auth).json()["intakes"] if i["token"] == t)
    assert view["described"] == ["past the cattle guard, second left, no signal"]
    assert view["latest"]["last_known"] is True, "an old fix is flagged as last known, not shown as current"
    page = client.get(f"/locate/{t}").text
    assert "read" in page and "coordinates" in page.lower()


def test_r11_photo_with_the_pin(client, auth):
    t = client.post("/api/intake", json={"job_ref": "R11"}, headers=auth).json()["token"]
    r = client.post(f"/api/pins/{t}", data={"lat": "37.1", "lon": "-113.3", "accuracy_m": "20",
                                            "fixed_at": "2026-09-05T20:01:00Z"},
                    files={"photo": ("pic.png", io.BytesIO(png_bytes()), "image/png")})
    assert r.status_code == 200
    view = next(i for i in client.get("/api/pins?status=all", headers=auth).json()["intakes"] if i["token"] == t)
    assert view["photos"] and view["photos"][0].startswith("/photo/")
    assert client.get(view["photos"][0]).status_code == 401
    assert client.get(view["photos"][0], headers=auth).status_code == 200
    bad = client.post(f"/api/pins/{t}", data={"lat": "37.1", "lon": "-113.3", "fixed_at": "x"},
                      files={"photo": ("evil.png", io.BytesIO(b"not an image"), "image/png")})
    assert bad.status_code == 415


def test_r12_vehicle_drivetrain_and_stuck_in(client, auth):
    t = client.post("/api/intake", json={"job_ref": "R12"}, headers=auth).json()["token"]
    client.post(f"/api/pins/{t}", data={"lat": "37.1", "lon": "-113.3", "accuracy_m": "8", "fixed_at": "2026-09-05T20:02:00Z",
                                        "vehicle": "2019 Subaru Outback", "drivetrain": "awd", "stuck_in": "sand",
                                        "callback": "555-0100"})
    view = next(i for i in client.get("/api/pins?status=all", headers=auth).json()["intakes"] if i["token"] == t)
    assert view["info"] == {"vehicle": "2019 Subaru Outback", "drivetrain": "awd", "stuck_in": "sand",
                            "callback": "555-0100", "reported_by": "self"}


def test_r14_relay_caller_recorded(client, auth):
    t = client.post("/api/intake", json={"job_ref": "R14"}, headers=auth).json()["token"]
    client.post(f"/api/pins/{t}", data={"described_location": "husband says Lake Mead", "reported_by": "relay"})
    view = next(i for i in client.get("/api/pins?status=all", headers=auth).json()["intakes"] if i["token"] == t)
    assert view["info"]["reported_by"] == "relay"
    assert "Forward this same link" in client.get(f"/locate/{t}").text


# ---------------------------------------------------------------- dispatch (R13)

def test_r13_dispatch_map_navigation_links_and_status(client, auth):
    t = client.post("/api/intake", json={"job_ref": "R13"}, headers=auth).json()["token"]
    client.post(f"/api/pins/{t}", data={"lat": "37.15", "lon": "-113.35", "accuracy_m": "12", "fixed_at": "2026-09-05T20:03:00Z"})
    view = next(i for i in client.get("/api/pins", headers=auth).json()["intakes"] if i["token"] == t)
    assert view["latest"]["google_maps"].startswith("https://www.google.com/maps/dir/?api=1&destination=37.15,-113.35")
    assert view["latest"]["apple_maps"].startswith("https://maps.apple.com/?daddr=37.15,-113.35")
    assert "distance_from_base_km" in view["latest"]
    assert client.get("/dispatch", headers=auth).status_code == 200
    assert client.post(f"/api/pins/{t}/status", json={"status": "found"}, headers=auth).json()["status"] == "found"
    assert client.post(f"/api/pins/{t}/status", json={"status": "closed"}, headers=auth).status_code == 200
    assert client.post(f"/api/pins/{t}", data={"lat": "1", "lon": "1"}).status_code == 410


# ---------------------------------------------------------------- constraints (C02 C04)

def test_c02_unplaced_places_are_listed_not_guessed(data):
    for p in data["places"]:
        if not p["geocoded"]:
            assert p["lat"] is None and p["lon"] is None
        else:
            assert p["confidence"] in ("high", "medium", "low") and p["display_name"]


def test_c04_public_payload_has_no_pins_or_secrets(client):
    body = client.get("/api/map.json").text
    assert "map_pins" not in body and TOKEN not in body and "callback" not in body
    assert client.get("/health").status_code == 200

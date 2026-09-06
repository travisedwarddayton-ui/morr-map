"""One test per corpus-grounded requirement (docs/REQUIREMENTS.md, P01 to P16) plus the constraints.

Runs against a temporary LanceDB directory and photo directory, so nothing here writes into the
lakehouse. Email is off (no MORR_NOTIFY_EMAIL) so no mail is attempted.
"""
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
                       "MORR_BASE_URL": "https://mor.example.test", "MORR_BASE_LAT": "37.1", "MORR_BASE_LON": "-113.3",
                       "MORR_NOTIFY_EMAIL": ""})
    from fastapi.testclient import TestClient
    import importlib
    import app.main as m
    importlib.reload(m)
    return TestClient(m.app)


@pytest.fixture(scope="session")
def auth():
    return {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture(autouse=True)
def fresh_rate_limit():
    """Every test is its own caller: the per-IP limit is a real control, not a test artefact."""
    import app.main as m
    m._rate.clear()
    yield


def png_bytes() -> bytes:
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"\x00\xff\xff\xff")) + chunk(b"IEND", b""))


def new_job(client, auth, ref="Job", phone="+14355550100"):
    return client.post("/api/jobs", json={"job_ref": ref, "caller_phone": phone, "note": "test"}, headers=auth).json()


def view(client, auth, token):
    return next(j for j in client.get("/api/jobs?status=all", headers=auth).json()["jobs"] if j["token"] == token)


# ---------------------------------------------------------------- location (P01 P02 P03 P04)

def test_p01_link_captures_the_phones_own_fix(client, auth):
    j = new_job(client, auth)
    page = client.get(f"/locate/{j['token']}")
    assert page.status_code == 200
    js = client.get("/static/help.js").text
    assert "navigator.geolocation" in js and "enableHighAccuracy" in js
    assert "Street" not in page.text and "Postal" not in page.text          # no address form
    r = client.post(f"/api/pins/{j['token']}", data={"lat": "37.1", "lon": "-113.3", "accuracy_m": "9",
                                                      "fixed_at": "2026-09-06T00:00:00Z"})
    assert r.status_code == 200
    assert view(client, auth, j["token"])["latest"]["lat"] == 37.1
    assert client.get("/locate/notatoken").status_code == 404


def test_p02_accuracy_time_trail_and_last_known(client, auth):
    j = new_job(client, auth)
    t = j["token"]
    client.post(f"/api/pins/{t}", data={"lat": "37.10", "lon": "-113.30", "accuracy_m": "300", "fixed_at": "2026-01-01T00:00:00Z"})
    client.post(f"/api/pins/{t}", data={"lat": "37.11", "lon": "-113.31", "accuracy_m": "12", "fixed_at": "2026-01-01T00:01:00Z"})
    v = view(client, auth, t)
    assert v["n_fixes"] == 2 and len(v["trail"]) == 2
    assert v["latest"]["accuracy_m"] == 12 and v["latest"]["fixed_at"] == "2026-01-01T00:01:00Z"
    assert v["latest"]["last_known"] is True                              # an old fix is flagged, never shown as current
    assert v["latest"]["distance_from_base_km"] >= 0


def test_p03_first_fix_auto_sent_before_typing(client, auth):
    j = new_job(client, auth)
    js = client.get("/static/help.js").text
    assert "locate();" in js and "watchPosition" in js and "sendFix" in js   # ask on load, keep sending
    # the auto-send carries only the fix; that alone must be accepted
    r = client.post(f"/api/pins/{j['token']}", data={"lat": "37.1", "lon": "-113.3", "accuracy_m": "20", "fixed_at": "2026-09-06T00:00:00Z"})
    assert r.status_code == 200 and r.json()["seq"] == 1


def test_p04_no_fix_description_and_read_aloud(client, auth):
    j = new_job(client, auth)
    t = j["token"]
    assert client.post(f"/api/pins/{t}", data={}).status_code == 422
    r = client.post(f"/api/pins/{t}", data={"described_location": "past the cattle guard, second left"})
    assert r.status_code == 200
    v = view(client, auth, t)
    assert v["latest"] is None and v["described"] == ["past the cattle guard, second left"]
    assert "No phone fix. Described:" in v["summary"]
    page = client.get(f"/locate/{t}").text
    assert "Read the two numbers out loud" in page


# ---------------------------------------------------------------- information (P05 to P12)

def test_p05_up_to_three_photos_travel_with_the_pin(client, auth):
    j = new_job(client, auth)
    t = j["token"]
    files = [("photos", (f"p{i}.png", io.BytesIO(png_bytes()), "image/png")) for i in range(4)]
    r = client.post(f"/api/pins/{t}", data={"lat": "37.1", "lon": "-113.3", "fixed_at": "2026-09-06T00:00:00Z"}, files=files)
    assert r.status_code == 200
    v = view(client, auth, t)
    assert len(v["photos"]) == 3                                            # capped at three, like his form
    assert client.get(v["photos"][0]).status_code == 401
    assert client.get(v["photos"][0], headers=auth).status_code == 200
    bad = client.post(f"/api/pins/{t}", data={"lat": "37.1", "lon": "-113.3", "fixed_at": "x"},
                      files=[("photos", ("evil.png", io.BytesIO(b"not an image"), "image/png"))])
    assert bad.status_code == 415


def _facts_job(client, auth, **facts):
    j = new_job(client, auth)
    r = client.post(f"/api/pins/{j['token']}", data={"lat": "37.1", "lon": "-113.3", "fixed_at": "2026-09-06T00:00:00Z", **facts})
    assert r.status_code == 200
    return view(client, auth, j["token"])


def test_p06_vehicle_drivetrain_and_whether_4wd_works(client, auth):
    v = _facts_job(client, auth, vehicle="2019 Ford F-150", drivetrain="4WD", fwd_works="no")
    assert v["facts"]["vehicle"] == "2019 Ford F-150" and v["facts"]["drivetrain"] == "4WD" and v["facts"]["fwd_works"] == "no"
    assert "4WD not working" in v["summary"]


def test_p07_what_it_is_stuck_in(client, auth):
    page = client.get(f"/locate/{new_job(client, auth)['token']}").text
    for opt in ("sand", "mud", "snow", "water", "rocks", "a wash", "high-centered", "rolled over", "off the edge"):
        assert f"<option>{opt}</option>" in page
    v = _facts_job(client, auth, stuck_in="sand")
    assert "Stuck in: sand" in v["summary"]


def test_p08_does_it_run(client, auth):
    v = _facts_job(client, auth, runs="will not start")
    assert v["facts"]["runs"] == "will not start" and "Runs: will not start" in v["summary"]


def test_p09_distance_from_pavement_and_road_in(client, auth):
    v = _facts_job(client, auth, distance_from_pavement="1 to 5 miles", road_in="Sand Hollow beach road")
    assert "From pavement: 1 to 5 miles" in v["summary"] and "Road in: Sand Hollow beach road" in v["summary"]


def test_p10_people_water_exposure_since(client, auth):
    v = _facts_job(client, auth, people="4", children="children", water="running low", exposure="very hot, no shade", stuck_since="noon")
    f = v["facts"]
    assert f["people"] == "4" and f["children"] == "children" and f["water"] == "running low"
    assert "Conditions: very hot, no shade" in v["summary"] and "Since: noon" in v["summary"]


def test_p11_trailer_attended_keys(client, auth):
    v = _facts_job(client, auth, trailer="trailer", attended="already left", keys="in the vehicle")
    assert "Trailer: trailer" in v["summary"] and "Staying: already left" in v["summary"] and "Keys: in the vehicle" in v["summary"]


def test_p12_what_they_tried(client, auth):
    v = _facts_job(client, auth, tried="dug and spun the wheels, now deeper")
    assert v["facts"]["tried"].startswith("dug and spun") and "Tried:" in v["summary"]


# ---------------------------------------------------------------- relay and sending (P13 to P16)

def test_p13_relay_caller_recorded_and_forwardable(client, auth):
    j = new_job(client, auth)
    client.post(f"/api/pins/{j['token']}", data={"described_location": "husband says Lake Mead", "reported_by": "relay"})
    assert view(client, auth, j["token"])["facts"]["reported_by"] == "relay"
    assert "Calling for someone else" in client.get(f"/locate/{j['token']}").text


def test_p14_one_tap_text_with_prefilled_link(client, auth):
    j = new_job(client, auth, phone="+1 (435) 555-0100")
    assert j["link"].startswith("https://mor.example.test/locate/")
    assert j["sms_link"].startswith("sms:+14355550100?&body=")
    assert "where you are" in j["text"] and "pictures of the situation" in j["text"] and j["link"] in j["text"]
    assert client.post("/api/jobs", json={}).status_code == 401


def test_p15_job_card_reaches_matt(client, auth):
    j = new_job(client, auth, ref="Kristen")
    t = j["token"]
    client.post(f"/api/pins/{t}", data={"lat": "37.15", "lon": "-113.35", "accuracy_m": "12", "fixed_at": "2026-09-06T00:00:00Z",
                                        "vehicle": "Ford Explorer", "stuck_in": "sand", "callback": "555-0100"})
    v = view(client, auth, t)
    assert v["latest"]["google_maps"].startswith("https://www.google.com/maps/dir/?api=1&destination=37.15,-113.35")
    assert v["latest"]["apple_maps"].startswith("https://maps.apple.com/?daddr=37.15,-113.35")
    s = client.get(f"/api/jobs/{t}/summary", headers=auth).text
    assert s.startswith("MORR job Kristen") and "Ford Explorer" in s and "37.15000,-113.35000" in s and "Callback 555-0100" in s
    assert client.get(f"/api/jobs/{t}/summary").status_code == 401
    assert client.get("/dispatch", headers=auth).status_code == 200 and client.get("/dispatch").status_code == 401
    assert client.post(f"/api/jobs/{t}/status", json={"status": "found"}, headers=auth).json()["status"] == "found"
    assert client.post(f"/api/jobs/{t}/status", json={"status": "closed"}, headers=auth).status_code == 200
    assert client.post(f"/api/pins/{t}", data={"lat": "1", "lon": "1"}).status_code == 410


def test_p16_callback_and_sms_consent(client, auth):
    v = _facts_job(client, auth, callback="435-555-0199", sms_consent="on")
    assert v["facts"]["callback"] == "435-555-0199" and v["facts"]["sms_consent"] is True
    page = client.get(f"/locate/{new_job(client, auth)['token']}").text
    assert 'name="sms_consent"' in page and 'name="phone"' in page


# ---------------------------------------------------------------- constraints (C02 C03 C04)

def test_c02_nothing_assumed_without_configuration(client):
    h = client.get("/health").json()
    assert h["notify"] is False                                             # no address given, no mail attempted
    assert "tel:" not in client.get("/").text


def test_c03_idempotent_pin_posts(client, auth):
    t = new_job(client, auth)["token"]
    body = {"lat": "37.1", "lon": "-113.3", "accuracy_m": "312.5", "fixed_at": "2026-09-05T20:00:00Z", "vehicle": "Jeep"}
    a = client.post(f"/api/pins/{t}", data=body).json()
    b = client.post(f"/api/pins/{t}", data=body).json()
    assert a["duplicate"] is False and b["duplicate"] is True and a["seq"] == b["seq"]
    assert view(client, auth, t)["n_sends"] == 1


def test_c04_nothing_public_lists_jobs(client, auth):
    assert client.get("/api/jobs").status_code == 401
    assert client.get("/").status_code == 200 and "/locate/" not in client.get("/").text.split('id="received"')[0]

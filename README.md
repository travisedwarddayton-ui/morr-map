# morr-map: the stuck-vehicle map for Matt's Off Road Recovery

Live at **https://mor.realtimedata.ai** (origin `127.0.0.1:8452` on deathstar, published
through the persistent `apostles` Cloudflare named tunnel).

Three surfaces in one service:

| surface | who | what |
|---|---|---|
| `/` and `/p/<place>` | public | hotspot map from the channel archive: every place named on the channel, how many recoveries, surface, season, vehicles, causes, and every job linked to the second the place was named |
| `/locate/<token>` | the caller | replaces the text "please send me your location and a picture of the situation": the phone's own fix with its accuracy radius and time, a photo, vehicle, drivetrain, what it is stuck in, callback, self or relay; coordinates shown to read aloud; a described location when there is no fix |
| `/dispatch` | the operator (bearer token) | open pins with accuracy circles, the trail of fixes, last-known flag, distance from base, one-tap Google/Apple/geo navigation, photos, status; make a caller link; fix a place on the public map |

## Grounding

`docs/REQUIREMENTS.md` lists the 16 requirements the map implements. Each one was
admitted only with evidence from the `matts_off_road_recovery` lakehouse tenant (quote-verified
events, titles or transcript matches, with a link to the second), and each names the feature and
the test that satisfies it. `tests/test_requirements.py` has one test per requirement plus the
constraints; 18 tests. Four constraints come from the ask and the engineering rules rather than the
corpus and are marked as such.

The data on the map is produced by a LangGraph (`pipeline/graph.py`): one recovery-job video
becomes one job record through extract -> ground -> (retry once) -> geocode -> write. Every
place, region, vehicle make and quote must be a verbatim substring of the video's own text or the
record is written ungrounded and never placed. Geocoding (Nominatim, one request per second,
`addressdetails` on) accepts a candidate only under a real constraint: the address's state field
equals a state the video text names, or a region the text names appears in the address, or, when
the text names neither, the candidate lies inside the operating area derived from the corpus (the
job-weighted centre and 90th-percentile radius of the places that WERE constrained by text; 35
places, centre in southern Utah, radius about 480 km at first build). Confidence is `high` (own
name is the place name, state matched), `medium` (exact name under a region or the area, or the
place name heads a park, natural feature or settlement in the right state; drawn with a hollow
marker and labelled "matched to ..., confirm on dispatch") or `low` (hidden unless switched on).
Unplaced places are listed on the map page, never guessed. The dispatch page lists places to
confirm, most jobs first: pick one, click the map to set it, add the local name and aliases, or
merge a misspelling into the right place. Manual rows are never overwritten by the geocoder and the
public map re-exports itself after each save.

## Layout

    pipeline/requirements.py   requirements with evidence -> docs/REQUIREMENTS.md + map_requirements
    pipeline/graph.py          the job-record graph (LangGraph) + geocoder
    pipeline/run.py            extract | reground | regeocode | export | status
    app/main.py                FastAPI service; templates in app/templates, CSS in app/static
    tests/test_requirements.py one test per requirement
    ops/morr-map.service       user systemd unit (enabled; linger is on)
    ops/add_subdomain.py       idempotent Cloudflare ingress + DNS for mor.realtimedata.ai
    ops/refresh.sh             harvest -> (embed) -> extract -> regeocode -> export

Lakehouse tables written (tenant `matts_off_road_recovery`): `map_requirements`, `map_jobs`,
`map_places`, `map_intake_tokens`, `map_pins`. Photos: `data/pins/<token>/`. Public payload:
`data/map.json` (reloaded by mtime).

## Configuration

`~/.config/morr-map/env` (chmod 600; the dispatcher token is also in Proton Pass as
"morr-map dispatcher token (mor.realtimedata.ai)" and cached in `pass` as `morr-map/dispatch-token`):

    MORR_DISPATCH_TOKEN   required, 16+ chars; the service refuses to start without it
    MORR_BASE_URL         https://mor.realtimedata.ai
    MORR_MAP_DATA         data/map.json
    MORR_PINS_DIR         data/pins
    MORR_BASE_LAT/LON     the yard; unset until given, so distance is omitted rather than assumed

## Run

    systemctl --user status morr-map.service
    .venv/bin/python -m pytest -q tests
    .venv/bin/python pipeline/run.py status
    ops/refresh.sh [--embed]

Open the dispatch page once as `https://mor.realtimedata.ai/dispatch?token=<token>`; the browser
keeps it for the session.

## Security

Public surface exposes only the archive. Intake pages are per-job tokens (12 random characters,
404 otherwise, 410 when closed). Dispatcher routes and photos require the bearer token (constant-time
compare). Pin posts are rate limited per IP (Cloudflare's connecting IP), photos are checked by
magic bytes and capped at 8 MB, and the zone's geo rules (EU, North America, Turkey) apply at the
edge. The service binds 127.0.0.1; only cloudflared reaches it.

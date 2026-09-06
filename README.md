# morr-map: the rescue link for Matt's Off Road Recovery

Live at **https://mor.realtimedata.ai** (origin `127.0.0.1:8452` on deathstar, published through
the persistent `apostles` Cloudflare named tunnel).

## The pain point it solves

The research over the channel's 860 recovery-job videos ranked one information gap first: the
caller's position. In 60% of jobs the operator is working out where the vehicle is, and in 24%
the location given was vague, wrong, or a pin that was off. Today the handoff is a typed text
("this is Matt please send me your location and a picture of the situation"), a hand-dropped pin,
or a web form that asks for a postal address of a vehicle in the desert. The site itself is
the call for help: open it, share the phone's position, add pictures, send.

| surface | who | what |
|---|---|---|
| `/` | anyone who is stuck | the call for help: one button shares the phone's current position (shown with accuracy and time, refreshed while the page is open), pictures from the camera or gallery with previews (shrunk on the phone before upload), short details, one Send. Then a reference, the position keeps updating, more pictures can be added |
| `/locate/<token>` | a caller Matt is on the phone with | the same form, already bound to a job a dispatcher made and texted |
| `/dispatch` | the operator (bearer token) | requests as they land with accuracy circle and trail, pictures, details, one-tap navigation, one-tap "text the driver" with the whole job in one text, status; and "make a link" to text someone on the phone |
| email | Matt | every send lands as a job card (summary, navigation links, details, pictures attached) at `MORR_NOTIFY_EMAIL` the moment it arrives |

`docs/SPEC.md` is the approved functional and non-functional spec (FR1 to FR9, NFR1 to NFR9),
each traced to a test in `tests/test_spec.py`.

## Grounding

`docs/REQUIREMENTS.md` lists the 16 requirements (P01 to P16), each admitted only with evidence
from the `matts_off_road_recovery` lakehouse tenant (transcript matches in recovery-job videos,
every example linked to its second) and, where it applies, Matt's own request page
morrrescue.com (Utah callers phone; others fill a form with a street address, three pictures, a
vehicle condition description and an SMS consent box). Each requirement names the field or route
and the test that satisfies it. `tests/test_requirements.py` has one test per requirement plus the
constraints, and `tests/test_spec.py` one per FR and NFR; 37 tests. The table `map_requirements` also still holds the superseded R01 to R16 of
the earlier map build; P supersedes R.

What the caller is asked, and why (evidence counts are job videos out of 860):

| field | why | videos |
|---|---|---|
| position, accuracy, time, trail | pins off by hundreds of yards or a mile; descriptions of the wrong place | 93 |
| pictures, up to three | "sent me some pictures", his form asks for three | 39 |
| vehicle, drive, does 4WD work | "four-wheel drive is not working", "two wheel drive are you kidding me" | 322 |
| stuck in (sand, mud, snow, water, rocks, wash, high-centered, rolled, off the edge) | what the job is | 564 |
| does it run and move | tow versus pull | 167 |
| distance from pavement, road in | which truck goes | 90 |
| people, children or elderly, water, heat or cold, since when | urgency | 247 |
| trailer, staying with it, keys | what to bring, whether anyone is there | 60 |
| what they tried | digging and spinning change the job | 69 |
| relay flag | the caller is often not the person with the vehicle | 5 |
| callback, SMS consent | his form requires both | 46 |

## Layout

    app/main.py                FastAPI service; templates in app/templates, CSS in app/static
    pipeline/requirements.py   requirements with evidence -> docs/REQUIREMENTS.md + map_requirements
    tests/test_requirements.py one test per requirement
    ops/morr-map.service       user systemd unit (enabled; linger is on)
    ops/add_subdomain.py       idempotent Cloudflare ingress + DNS for mor.realtimedata.ai

Lakehouse tables (tenant `matts_off_road_recovery`): `rescue_jobs`, `rescue_pins`,
`map_requirements`. Photos: `data/pins/<token>/`. The earlier map build's tables `map_jobs` and
`map_places` remain in the tenant untouched (the lakehouse is a no-drop zone) but nothing reads them.

## Configuration

`~/.config/morr-map/env` (chmod 600; the dispatcher token is in Proton Pass as
"morr-map dispatcher token (mor.realtimedata.ai)" and cached in `pass` as `morr-map/dispatch-token`):

    MORR_DISPATCH_TOKEN     required; the service refuses to start without it
    MORR_BASE_URL           https://mor.realtimedata.ai
    MORR_PINS_DIR           data/pins
    MORR_NOTIFY_EMAIL       job cards go here the moment a pin lands (Proton Bridge SMTP on 127.0.0.1:1025)
    MORR_SMTP_*             host, port, user, password file, from
    MORR_BASE_LAT/LON       the yard; distance from base is omitted until set
    MORR_CALLBACK_PHONE     shown to a caller without a link; blank until Matt gives it

## Run

    systemctl --user status morr-map.service
    .venv/bin/python -m pytest -q tests

Open the dispatch page once as `https://mor.realtimedata.ai/dispatch?token=<token>`; the browser
keeps it for the session.

## Security and resilience

The form is public, so: per-IP rate limits (5 new requests a minute, 60 updates), a honeypot field,
pictures checked by magic bytes and capped at 8 MB each and three per send, a Content-Security-Policy
with no inline scripts, per-request tokens (404 otherwise, 410 when closed), the operator side and
the photos behind a bearer token (constant-time compare), and the zone's geo rules at the edge. A
retried Send returns the same request (client id) and a retried update the same pin (content hash).
On the phone, the position goes first as its own small post, pictures upload one at a time with
retry and backoff, and the page waits for signal when offline and resumes. A plain HTML post without
JavaScript still creates the request and gets a confirmation page. Schema changes are additive
columns with defaults; the lakehouse is never rebuilt. The service binds 127.0.0.1; only cloudflared
reaches it.

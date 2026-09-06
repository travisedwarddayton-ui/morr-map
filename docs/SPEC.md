# Rescue link: functional and non-functional requirements

Approved by Travis 2026-09-06 ("exactly, this is a link for help"). The corpus evidence behind the
fields is in REQUIREMENTS.md (P01 to P16); this file is the product spec the build and the tests
are traced to.

## Functional

| id | requirement | satisfied by | test |
|---|---|---|---|
| FR1 | Opening mor.realtimedata.ai puts the person on the call-for-help form. No texted link, token or dispatcher step is needed first. | `GET /` renders `help.html` unbound | test_fr1 |
| FR2 | One button shares the phone's current position. The page shows the coordinates, the accuracy radius and the time of the fix, and keeps refreshing the position while it stays open. | location box, `navigator.geolocation` on load and on tap, `watchPosition`, update posts to `/api/pins/{token}` | test_fr2 |
| FR3 | The person attaches pictures from the camera or the gallery, several at once, with previews and the ability to remove one before sending. | `<input type=file multiple accept=image/* capture>`, preview list, per-photo upload | test_fr3 |
| FR4 | Short details travel with the request: name, callback phone, vehicle, what it is stuck in, whether it runs, how many people, what happened, text consent. None of them blocks the send; only a position or a description is required. | fields on the form, `POST /api/requests` | test_fr4 |
| FR5 | One Send creates the request, returns a reference, and the page then keeps sending position updates and can add pictures to the same request. | `POST /api/requests` returns token, page binds to it | test_fr5 |
| FR6 | Everything sent reaches Matt as one job card: on the dispatch page live, by email with the pictures attached the moment it lands, and as a one-tap text for the driver with the navigation link. | `job_view`, `notify`, `/api/jobs/{token}/summary`, dispatch page | test_fr6 |
| FR7 | After sending, the page confirms receipt with the reference, keeps the position live, allows more pictures, and shows the callback number when one is configured. | received state on `help.html` | test_fr7 |
| FR8 | A dispatcher on the phone with someone can still make a link and text it; that link opens the same form already bound to the job. | `/dispatch`, `POST /api/jobs`, `/locate/{token}` | test_fr8 |
| FR9 | When the phone gives no position, the person can describe where they are and read their coordinates aloud, and the request still exists. | described_location, read-aloud line | test_fr9 |

## Non-functional

| id | requirement | satisfied by | test |
|---|---|---|---|
| NFR1 | Mobile first: iOS Safari and Android Chrome, large touch targets, camera capture, nothing to install. | responsive CSS, `capture="environment"`, 44 px targets | test_nfr1 |
| NFR2 | Light on the wire: the caller page loads no map library and no framework; pictures are downscaled on the phone before upload (longest side 1600 px, JPEG) so a send works on one bar of signal. | no Leaflet on `help.html`, canvas resize in `help.js` | test_nfr2 |
| NFR3 | Resilient to poor signal: the position goes first as its own small request, each picture uploads separately with retry and backoff, the page queues while offline and resumes when online, and every step shows its state. | `help.js` queue, `online` event, per-photo status | test_nfr3 |
| NFR4 | Abuse controls on a public form: per-IP rate limits (5 new requests a minute, 60 updates a minute), a honeypot field, picture magic-byte checks and size caps, per-request tokens, bearer token on the operator side, a Content-Security-Policy header. | `rate_limit`, `website` honeypot, CSP middleware | test_nfr4 |
| NFR5 | Idempotent: a retried Send does not create a second request (client id), and a retried update does not create a second pin (content hash). | `client_id` on `/api/requests`, pin digest | test_nfr5 |
| NFR6 | Operable: systemd user unit with restart, health endpoint, journal logs, email failure never loses a request, Cloudflare tunnel with watchdog. | `ops/morr-map.service`, `/health`, `notify` thread | test_nfr6 |
| NFR7 | Works without JavaScript for the essentials: the form posts as plain HTML and gets a plain confirmation page (position requires JavaScript; description and pictures do not). | `POST /api/requests` answers HTML to a navigating browser | test_nfr7 |
| NFR8 | Private: the page says who sees the data; nothing public lists requests or people; photos need the operator token. | copy on the page, gated routes | test_nfr8 |
| NFR9 | Nothing about Matt's operation is assumed: his email, phone and yard position are configuration; features that need them stay off until set. | env, `/health` flags | test_nfr9 |

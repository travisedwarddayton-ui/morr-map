#!/usr/bin/env python3
"""Pin-drop requirements, each one grounded in the matts_off_road_recovery corpus.

A requirement is admitted only if the lakehouse can show evidence for it: gated
events from `research_events` (verbatim quotes with deep links), titles from
`videos`, or transcript matches in `transcript_segments`. The evidence query is
stored beside the requirement, so the count is re-derivable and a reader can
check every quote at its second. Constraints that come from the ask or from the
engineering rules (not from the corpus) are listed separately and say so.

Writes docs/REQUIREMENTS.md and the lakehouse table `map_requirements`.

    .venv/bin/python pipeline/requirements.py
"""
from __future__ import annotations

import json
import pathlib
import re
from datetime import datetime, timezone

import lancedb
import pandas as pd
import pyarrow as pa

LAKE = pathlib.Path("/mnt/projects/Deathstar-Lakehouse/lance/matts_off_road_recovery")
HERE = pathlib.Path(__file__).resolve().parent.parent
DOC = HERE / "docs" / "REQUIREMENTS.md"

SCHEMA = pa.schema([
    ("requirement_id", pa.string()),
    ("kind", pa.string()),        # data | map | intake | dispatch
    ("statement", pa.string()),
    ("evidence_query", pa.string()),
    ("n_events", pa.int64()),
    ("n_videos", pa.int64()),
    ("examples", pa.string()),    # JSON list of {quote,title,date,url}
    ("satisfied_by", pa.string()),  # feature / test id
    ("built_at", pa.string()),
])

# (id, kind, statement, satisfied_by, evidence spec)
# evidence spec: dict with any of
#   events: {category|theme|who, quote_regex}   -> rows of research_events (job chunks only)
#   titles: regex                                -> rows of videos
#   segments: regex                              -> rows of transcript_segments (counted per video)
REQUIREMENTS = [
    ("P01", "location",
     "The location reaches Matt as the caller's phone's own fix, not as a street address, a description or a hand-dropped pin: callers describe the wrong place, pins land hundreds of yards to a mile off, and his own request form asks for a postal address of a vehicle in the desert.",
     "GET /locate/{token} captures navigator.geolocation; POST /api/pins; test_p01",
     {"segments": r"pin (was|is) (a little )?off|pin.{0,40}(off by|not correct|not exactly|miles away|generic)|(bad|wrong) (pin|pen)|coordinates.{0,30}(off|misled|weren't there)|really bad description|struggling to send (us|me) a pin|never could send (us|me) a pin|wasn't able to send (us|me) a (pin|location)|how to drop a pin"}),
    ("P02", "location",
     "Every fix is stored with its accuracy radius and time; later fixes form a trail; a fix older than fifteen minutes is shown as last known, not as current.",
     "pin.accuracy_m, pin.fixed_at, trail, latest.last_known; test_p02",
     {"segments": r"where he had service|pin.{0,30}(a little )?off|off by (a mile|like a mile|two 300 yards)|first pin .{0,40}second pin|pin again"}),
    ("P03", "location",
     "The first fix goes out the moment the page has it, before any typing, and the page keeps sending while it stays open, because signal is lost in the places people get stuck.",
     "locate page auto-send on first fix + watchPosition; test_p03",
     {"segments": r"no signal|no cell (service|reception)|not good cell reception|didn't have (good enough )?service|lost (signal|service)|(one|two) bars?"}),
    ("P04", "location",
     "When the phone gives no fix, the caller can describe where they are and read their coordinates aloud, and the job still exists.",
     "described_location, coordinates read-out, 422 only when both are missing; test_p04",
     {"segments": r"verbal gps coordinates|gave (us|me) .{0,20}coordinates|read (me|us) .{0,20}coordinates|(said|told us) they('re| were) (near|by|at|up|down|past)"}),
    ("P05", "information",
     "Pictures of the situation travel with the pin, up to three per send, the way his own form asks for three; the picture is how he judges the job before driving.",
     "up to 3 photos per POST, magic-byte checked, 8 MB each; test_p05",
     {"segments": r"picture of the situation|couple of pictures|sent (us|me) (a|some|the) (picture|pictures|photo|photos)|from the picture|(they|he|she) sent (me|us) (a|some) (photo|picture)"}),
    ("P06", "information",
     "The caller states the vehicle (year, make, model), its drivetrain, and whether four-wheel drive actually works; the job is planned from that.",
     "fields vehicle, drivetrain, fwd_works; test_p06",
     {"segments": r"(two|2)[- ]wheel drive|four[- ]wheel drive (is|isn't|is not|not) working|4x4 (is|isn't|not) working|(is it|does it have) (four|4)[- ]wheel drive|transfer case (is|was)? ?(broke|broken)|got a call for (a|an) (\\d{4} )?(ford|chevy|toyota|jeep|dodge|ram|nissan|subaru|honda|hyundai|kia|gmc|tesla|rivian)"}),
    ("P07", "information",
     "The caller states what the vehicle is in and how it sits: sand, mud, snow, water, rocks, a wash, high-centered, rolled, off the edge.",
     "field stuck_in with the corpus's own categories; test_p07",
     {"segments": r"stuck in (the )?(sand|mud|snow|water|a wash|a ditch|the river|ice)|buried|high[- ]centered|sunk|rolled (over|down)|off (the|a) cliff|hanging"}),
    ("P08", "information",
     "The caller states whether the vehicle runs and can move under its own power, because a tow and a pull are different jobs.",
     "field runs; test_p08",
     {"segments": r"(does it|did it|it still|it doesn't|it won't|won't) (run|start|drive|move)|(is it|it's) (drivable|driveable|running)|blew (the|a) (engine|motor|transmission)|broke (down|an axle|a driveshaft)|no brakes"}),
    ("P09", "information",
     "The caller states how far they are from pavement and which road or trail they came in on, because the way in decides which truck goes.",
     "fields distance_from_pavement, road_in; test_p09",
     {"segments": r"how far (off|from|in|down)|miles (off|from|down|into) the (pavement|highway|road|trail)|(off|from|to) the pavement|hike (a mile|two miles|back to the (main )?road)|(which|what) (road|way|trail) (did|do) (you|they)|came in (on|from)"}),
    ("P10", "safety",
     "The caller states who is with the vehicle (how many, children, elderly), whether they have water and shade or heat, and how long they have been there, so the dispatcher can judge urgency.",
     "fields people, children, water, exposure, stuck_since; test_p10",
     {"segments": r"(how many|there are|there's|there were) (people|kids|children|passengers)|(his|her|their) (family|kids|wife|husband|children|baby)|elderly|(no|out of|have|got) water|(too|really|so) hot|heat stroke|(freezing|cold|snowing) out|spent the night|stranded (all night|for|since)|been (there|stuck|out here) (for|since)"}),
    ("P11", "information",
     "The caller states whether there is a trailer or load and whether someone stays with the vehicle and where the keys are.",
     "fields trailer, attended, keys; test_p11",
     {"segments": r"(pulling|towing|with) a (trailer|camper|boat)|(trailer|camper|boat) (is|was|got) stuck|fifth wheel|where (are|is) the key|keys are|not with the vehicle|left (the|their|his) (vehicle|truck|car|jeep)|nobody('s| is) (there|with it)"}),
    ("P12", "information",
     "The caller states what they already tried, because digging, jacking and wheel-spinning change what gear is needed and how deep it now is.",
     "field tried; test_p12",
     {"segments": r"(tried to|they tried|we tried|been trying) (to )?(dig|jack|pull|push|drive|back)|(dug|digging) (it )?out|(jacked|jack) it up|spinning (the )?(wheels|tires)|(got|getting) (it )?more stuck|kept doing it"}),
    ("P13", "relay",
     "The person on the phone is often not the person with the vehicle: the link can be forwarded and each pin records who set it.",
     "reported_by self|relay, forward instruction on the page; test_p13",
     {"segments": r"came in through a third party|talked to (their|his|her) (wife|husband|mom|dad|son|daughter|friend)|(her husband|his wife|their (son|daughter)) (told|said|called)|(wife|husband|mom|dad) (called|made the call)|first pin .{0,40}(husband|wife)"}),
    ("P14", "send",
     "Sending the link is one tap for the dispatcher: the text is prefilled and opens the phone's messaging app, replacing the typed 'this is Matt please send me your location and a picture of the situation'.",
     "POST /api/intake returns text + sms: deep link; dispatch page one-tap; test_p14",
     {"segments": r"send me your location|please send me your location|send me (a|your) pin|send (us|me) (a|the) (pin|location)|this is matt"}),
    ("P15", "send",
     "What the caller sends reaches Matt as one job card: on the dispatch page live, by email the moment a pin lands when an address is configured, and as a one-tap text for the driver with the navigation link, because the operator drives to the pin.",
     "GET /dispatch, email notification, GET /api/pins/{token}/summary; test_p15",
     {"segments": r"driving to the pin|drive straight to (you|them|him)|drive to the pin|gps says we|getting close to where the pin|arrived at the pin|head(ed|ing) to the pin|came in on our (morr|more) rescue page"}),
    ("P16", "send",
     "The caller leaves a callback number and consents to texts, the two things his existing form already requires.",
     "fields callback, sms_consent; test_p16",
     {"segments": r"call(ed)? (him|her|them) back|(get|got) (a )?hold of (him|her|them)|not able to get a hold|(his|her|their) (phone|number)|text(ed)? (him|her|them|me|us)"}),
]

CONSTRAINTS = [
    ("C01", "Persistent public hostname mor.realtimedata.ai through the existing named Cloudflare tunnel (from the ask)."),
    ("C02", "Nothing about Matt's operation is assumed: the yard position, the notification address and the dispatcher phone are configuration he supplies; features that need them stay off until set (NEVER ASSUME rule)."),
    ("C03", "Every pin post is idempotent (same fix, same content, one row) and a job survives a lost connection or a retried send (architecture rule 1)."),
    ("C04", "Caller pages are per-job tokens; the dispatcher side and photos are behind a bearer token; nothing public lists jobs or people (architecture rule 6)."),
]

# External grounding, quoted from Matt's own request page https://www.morrrescue.com (read 2026-09-06):
# Utah callers are told to call (435) 260-5636; everyone else fills a form with Full Name, Phone,
# Email, "Vehicle Location address (Street Address, City, State, Country, Postal Code)", Picture #1,
# #2, #3, "Vehicle condition description" and an SMS consent box, under the instruction "For us to
# be able to do a rescue we need to know where you are located. Please submit pictures of where
# it's currently stuck." P01, P05 and P16 cite it beside the corpus.


def load():
    db = lancedb.connect(LAKE)
    ev = db.open_table("research_events").to_lance().to_table().to_pandas()
    ev = ev[ev["quote_verified"]]
    th = db.open_table("research_themes").to_lance().to_table().to_pandas()
    tmap = {e: t["theme"] for _, t in th.iterrows() for e in json.loads(t["event_ids"])}
    ev["theme"] = ev["event_id"].map(tmap).fillna("")
    cc = db.open_table("research_chunk_clusters").to_lance().to_table().to_pandas().set_index("embedding_id")
    ev["kind"] = ev["embedding_id"].map(cc["cluster_kind"])
    ev = ev[ev["kind"] == "job"]
    vids = db.open_table("videos").to_lance().to_table(
        columns=["video_id", "title", "upload_iso", "url", "harvest_status"]).to_pandas()
    vids = vids[vids["harvest_status"] == "ok"]
    segs = db.open_table("transcript_segments").to_lance().to_table(
        columns=["video_id", "seg_index", "start_s", "text"]).to_pandas().sort_values(["video_id", "seg_index"])
    return db, ev, vids.set_index("video_id"), segs


def evidence(spec, ev, vids, segs):
    rows = []
    if "events" in spec:
        s = spec["events"]
        m = ev
        for col in ("category", "theme", "who"):
            if col in s:
                m = m[m[col].str.fullmatch(s[col], case=False)]
        m = m[m["quote"].str.contains(s["quote_regex"], case=False, regex=True)]
        for _, r in m.iterrows():
            rows.append({"quote": r["quote"], "title": r["title"], "date": r["occurred_at"],
                         "url": r["quote_url"], "video_id": r["video_id"], "source": "event"})
    if "titles" in spec:
        m = vids[vids["title"].str.contains(spec["titles"], case=False, regex=True)]
        for vid, r in m.iterrows():
            rows.append({"quote": r["title"], "title": r["title"], "date": r["upload_iso"],
                         "url": r["url"], "video_id": vid, "source": "title"})
    if "segments" in spec:
        pat = re.compile(spec["segments"], re.I)
        recs = segs.to_dict("records")
        for i, r in enumerate(recs):
            if pat.search(r["text"]) and r["video_id"] in vids.index:
                ctx = " ".join(x["text"] for x in recs[max(0, i - 1):i + 2] if x["video_id"] == r["video_id"])
                rows.append({"quote": ctx[:220], "title": vids.loc[r["video_id"], "title"],
                             "date": vids.loc[r["video_id"], "upload_iso"],
                             "url": f"{vids.loc[r['video_id'], 'url']}&t={int(r['start_s'])}s",
                             "video_id": r["video_id"], "source": "transcript"})
    return rows


def main() -> int:
    db, ev, vids, segs = load()
    out_rows, md = [], []
    md.append("# Pin-drop requirements, grounded in the corpus\n")
    md.append(f"Generated {datetime.now(timezone.utc).astimezone().isoformat(timespec='seconds')} by "
              "`pipeline/requirements.py`. A requirement is admitted only with evidence from the "
              "`matts_off_road_recovery` tenant; counts are of transcript matches in recovery-job videos "
              "(860), each linked to its second. The pain point they serve is the one the research ranked "
              "first: the caller's position and the facts of the job reaching Matt intact. Matt's own "
              "request page (morrrescue.com) is quoted where it applies.\n")
    md.append("| id | kind | requirement | evidence | videos | satisfied by |")
    md.append("|---|---|---|---|---|---|")
    details = []
    for rid, kind, statement, satisfied, spec in REQUIREMENTS:
        rows = evidence(spec, ev, vids, segs)
        n_videos = len({r["video_id"] for r in rows})
        if not rows:
            raise SystemExit(f"FAIL: {rid} has no evidence in the corpus; it cannot be admitted")
        # longest distinct-video examples first
        seen, examples = set(), []
        for r in sorted(rows, key=lambda r: -len(r["quote"])):
            if r["video_id"] in seen:
                continue
            seen.add(r["video_id"])
            examples.append(r)
            if len(examples) >= 4:
                break
        out_rows.append({"requirement_id": rid, "kind": kind, "statement": statement,
                         "evidence_query": json.dumps(spec), "n_events": len(rows), "n_videos": n_videos,
                         "examples": json.dumps(examples), "satisfied_by": satisfied,
                         "built_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")})
        md.append(f"| {rid} | {kind} | {statement} | {len(rows)} | {n_videos} | {satisfied} |")
        details.append(f"\n### {rid}. {statement}\n")
        details.append(f"Evidence: {len(rows)} matches in {n_videos} videos. Satisfied by: {satisfied}.\n")
        for r in examples:
            q = r["quote"].replace("\n", " ")
            details.append(f"- \"{q}\" [{r['title'][:60]} ({r['date']})]({r['url']})")
    md.append("\n## Constraints from the ask and the engineering rules (not from the corpus)\n")
    for cid, text in CONSTRAINTS:
        md.append(f"- **{cid}** {text}")
    md.append("\n## Evidence per requirement\n")
    md.extend(details)
    DOC.parent.mkdir(parents=True, exist_ok=True)
    DOC.write_text("\n".join(md) + "\n")
    name = "map_requirements"
    if name not in set(db.list_tables().tables):
        db.create_table(name, schema=SCHEMA)
    t = db.open_table(name)
    (t.merge_insert("requirement_id").when_matched_update_all().when_not_matched_insert_all()
      .execute(pa.Table.from_pylist(out_rows, schema=SCHEMA)))
    print(f"{len(out_rows)} requirements admitted, all with evidence; table rows={t.count_rows()}; wrote {DOC}")
    for r in out_rows:
        print(f"  {r['requirement_id']} {r['kind']:8s} events={r['n_events']:4d} videos={r['n_videos']:4d}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

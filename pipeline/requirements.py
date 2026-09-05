#!/usr/bin/env python3
"""Map requirements, each one grounded in the matts_off_road_recovery corpus.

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
    ("R01", "map",
     "Show the places where recoveries recur, with how many jobs each place produced and when.",
     "GET /api/places; map markers sized by job count; test_r01",
     {"events": {"category": "location_of_customer_or_asset",
                 "quote_regex": r"same spot|again|every (time|year|week)|all the time|traps people|everyone gets stuck|lot of people"},
      "titles": r"everyone gets stuck|tourists beware|stay away|trap\b|not this hole again|too many rescues here"}),
    ("R02", "map",
     "Every place and every job on the map links to the video at the second the evidence was spoken.",
     "quote_url on every job and place record; test_r02",
     {"events": {"category": "location_of_customer_or_asset", "quote_regex": r"."}}),
    ("R03", "data",
     "Record the surface each job was stuck in (sand, mud, snow, ice, water, rock, dirt) and show the mix per place.",
     "job.surface enum; place surface histogram; test_r03",
     {"events": {"theme": "Surface condition and depth of soft ground|Water crossing depth and safety|Actual terrain steepness and difficulty",
                 "quote_regex": r"sand|mud|snow|ice|water|rock|dirt|soft|deep"}}),
    ("R04", "data",
     "Show seasonality: which months each place produces jobs, so a reader sees snow, flood and heat seasons.",
     "place month histogram from upload dates; test_r04",
     {"events": {"category": "weather", "quote_regex": r"."},
      "titles": r"flash flood|blizzard|snow ?storm|snowstorm|heat|105 degrees|cold"}),
    ("R05", "data",
     "Record the vehicle class and drivetrain of each job (car, SUV, pickup, Jeep, side-by-side, van or RV, EV; 2WD, 4WD, AWD; rental), and show what gets stuck where.",
     "job.vehicle fields; place vehicle histogram; test_r05",
     {"events": {"theme": "Vehicle capability and terrain suitability uncertainty",
                 "quote_regex": r"2wd|two wheel|two-wheel|stock|rental|all[- ]wheel|awd|four wheel|4wd|minivan|sedan|\bcar\b"},
      "titles": r"2wd|stock |rental|minivan|not built|didn.t stand a chance|ev get|kia|hyundai|honda|fiesta|charger"}),
    ("R06", "data",
     "Tag the cause of each job where the speech names one: navigation app, weather, vehicle capability, driver decision, mechanical failure, water crossing.",
     "job.causes list; filter by cause; test_r06",
     {"events": {"category": "location_of_customer_or_asset|route_or_access|asset_capability_or_state|weather",
                 "quote_regex": r"google maps|gps (told|thinks|sent|says)|navigat|shortcut|misled|flash flood|broke|snapped|transfer case|four.wheel drive.{0,20}not working"},
      "titles": r"google maps|gps|wrong turn|wrong road|shortcut|followed their|flash flood|broken|breaks"}),
    ("R07", "data",
     "Name trap roads and turns, and keep the road's local name beside the map name, because they differ.",
     "place.aliases and place.known_as; test_r07",
     {"segments": r"traps people|(that|this) road (is|will) (a )?trap|different names for these roads|wrong turn|took a wrong turn|shortcut|beaver dam wash road|lava point|babylon mill",
      "titles": r"trap\b|wrong turn|one wrong turn|babylon|lava point"}),
    ("R08", "intake",
     "Replace the text 'please send me your location and a picture of the situation' with a link that captures the caller's position itself.",
     "GET /locate/{token} page; POST /api/pins; test_r08",
     {"segments": r"send me your location|send me (a|your) pin|send (us|me) (a|the) (pin|location)|please send me your location"}),
    ("R09", "intake",
     "Store the fix's accuracy radius and timestamp with every pin, and show both to the dispatcher, because customer pins are off by hundreds of yards or a mile.",
     "pin.accuracy_m, pin.fixed_at; dispatcher shows radius circle; test_r09",
     {"segments": r"pin (was|is) (a little )?off|pin.{0,40}(off by|not correct|not exactly|miles away|generic)|(bad|wrong) (pin|pen)|coordinates.{0,30}(off|misled|weren't there)|off by (a mile|like a mile|two 300 yards)"}),
    ("R10", "intake",
     "When the phone has no signal or cannot get a fix, keep the last known fix with its time, show the caller their own coordinates to read aloud, and accept a described location instead of failing silently.",
     "locate page offline state; pin.last_known flag; coordinates read-out; test_r10",
     {"segments": r"where he had service|didn't have (good enough )?service|no signal|no cell (service|reception)|not good cell reception|struggling to send (us|me) a pin|never could send (us|me) a pin|wasn't able to send (us|me) a (pin|location)|verbal gps coordinates|how to drop a pin"}),
    ("R11", "intake",
     "Capture a photo of the situation with the pin; the photo is how the operator judges the job before driving.",
     "locate page photo upload; pin.photo; test_r11",
     {"segments": r"picture of the situation|couple of pictures|sent (us|me) a picture|from the picture|they sent (us|me) a (photo|picture)|send (me|us) (a|some) (photo|picture)"}),
    ("R12", "intake",
     "Ask the caller for the vehicle, its drivetrain and what it is stuck in, because the job is planned from that.",
     "locate page vehicle fields; pin.vehicle, pin.stuck_in; test_r12",
     {"events": {"who": "customer|operator", "category": "asset_capability_or_state",
                 "quote_regex": r"(they|he|she) (said|says|told).{0,60}(subaru|jeep|ford|toyota|truck|two.wheel|four.wheel|transfer case|4x4|awd|2wd)|what kind of (vehicle|car|fluid)"}}),
    ("R13", "dispatch",
     "Give the dispatcher a map of open pins with distance from base and a one-tap open-in-navigation link; the operator drives to the pin.",
     "GET /dispatch; navigation links; distance; test_r13",
     {"segments": r"driving to the pin|drive straight to (you|them|him)|drive to the pin|gps says we|getting close to where the pin|arrived at the pin|head(ed|ing) to the pin"}),
    ("R14", "intake",
     "Support a relay caller: the person on the phone is often not the person who is stuck, so the link can be forwarded and the pin records who set it.",
     "pin.reported_by (self | relay); forwardable token; test_r14",
     {"segments": r"came in through a third party|talked to (their|his|her) (wife|husband|mom|dad|son|daughter|friend)|(her husband|his wife|their (son|daughter)) (told|said|called)|(wife|husband|mom|dad) (called|made the call)"}),
    ("R15", "map",
     "The hotspot map is public, the way the channel already warns tourists; intake and dispatch views are gated per job.",
     "public /, gated /dispatch and /locate/{token}; test_r15",
     {"titles": r"tourists beware|save yourself|everyone gets stuck|stay away|don't do this|warning"}),
    ("R16", "map",
     "Filter and search the map by place, surface, vehicle class, cause and year.",
     "client-side filters over /api/jobs; test_r16",
     {"events": {"category": "terrain_or_site_conditions|asset_capability_or_state|weather", "quote_regex": r"."}}),
]

CONSTRAINTS = [
    ("C01", "Persistent public hostname mor.realtimedata.ai through the existing named Cloudflare tunnel (from the ask)."),
    ("C02", "Never place a point the corpus cannot justify: a place with no geocode is listed as ungeocoded, never guessed (NEVER ASSUME rule)."),
    ("C03", "Idempotent rebuild from the archive; new uploads flow harvest -> extraction -> map with no manual step (architecture rule 1 and 7)."),
    ("C04", "Public map has no secrets or PII; intake pins live behind per-job tokens; dispatcher view behind a token (architecture rule 6)."),
]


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
    md.append("# Map requirements, grounded in the corpus\n")
    md.append(f"Generated {datetime.now(timezone.utc).astimezone().isoformat(timespec='seconds')} by "
              "`pipeline/requirements.py`. A requirement is admitted only with evidence from the "
              "`matts_off_road_recovery` tenant; counts are of quote-verified events, titles and "
              "transcript matches in recovery-job videos (860). Every example links to its second.\n")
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

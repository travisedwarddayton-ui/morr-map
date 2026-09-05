#!/usr/bin/env python3
"""Run the job-record graph over the recovery-job videos, then export the map data.

    .venv/bin/python pipeline/run.py extract [--limit N] [--concurrency 6] [--refresh]
    .venv/bin/python pipeline/run.py export            # -> data/map.json for the web service
    .venv/bin/python pipeline/run.py status

Resumable: the selector skips videos whose record matches the current transcript
hash and pipeline version, so a killed run continues where it stopped.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import pathlib
import sys
import time
from datetime import datetime, timezone

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import graph as G  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent.parent
DATA = HERE / "data"


def log(msg):
    print(f"[map] {datetime.now().strftime('%H:%M:%S')} {msg}", flush=True)


def cmd_extract(args):
    todo = G.select_jobs(limit=args.limit, refresh=args.refresh)
    log(f"videos to process: {len(todo)}")
    if not todo:
        return 0
    app = G.build_graph()
    t0, done, grounded, placed, errors = time.time(), 0, 0, 0, 0

    def one(st):
        return app.invoke(st, config={"recursion_limit": 12})

    with cf.ThreadPoolExecutor(max_workers=args.concurrency) as ex:
        futs = {ex.submit(one, st): st["video_id"] for st in todo}
        for fut in cf.as_completed(futs):
            vid = futs[fut]
            try:
                out = fut.result()
            except Exception as e:
                errors += 1
                log(f"  error {vid}: {e!r}"[:200])
                continue
            done += 1
            grounded += bool(out.get("grounded"))
            placed += bool(out.get("place") and out["place"].get("geocoded"))
            if done % 25 == 0 or done == len(todo):
                rate = done / (time.time() - t0)
                log(f"  {done}/{len(todo)} done, {grounded} grounded, {placed} placed, {errors} errors, "
                    f"{rate * 60:.0f}/min, ~{(len(todo) - done) / rate / 60:.0f} min left")
    log(json.dumps({"processed": done, "grounded": grounded, "placed": placed, "errors": errors,
                    "seconds": round(time.time() - t0)}))
    return 0


def cmd_export(args):
    import lancedb
    db = lancedb.connect(G.LAKE)
    jobs = db.open_table("map_jobs").to_lance().to_table().to_pandas()
    places = db.open_table("map_places").to_lance().to_table().to_pandas() \
        if "map_places" in set(db.list_tables().tables) else None
    jobs = jobs[jobs["is_recovery_job"]]
    merged = {}
    if places is not None and "merged_into" in places.columns:
        merged = {r["place_key"]: r["merged_into"] for _, r in places.iterrows() if r.get("merged_into")}
        # follow chains, never loop
        for k in list(merged):
            seen, cur = set(), k
            while cur in merged and cur not in seen:
                seen.add(cur)
                cur = merged[cur]
            merged[k] = cur
        jobs = jobs.copy()
        jobs["place_key"] = jobs["place_key"].map(lambda k: merged.get(k, k))
    pl = {}
    if places is not None:
        for _, p in places.iterrows():
            pl[p["place_key"]] = {k: (None if k in ("lat", "lon") and not p["geocoded"] else p[k])
                                  for k in ("place_key", "place_name", "region", "state", "lat", "lon",
                                            "display_name", "geocoded", "source", "known_as", "confidence")}
            pl[p["place_key"]]["aliases"] = json.loads(p["aliases"] or "[]")
            pl[p["place_key"]]["jobs"] = 0
            pl[p["place_key"]]["surfaces"] = {}
            pl[p["place_key"]]["months"] = {}
            pl[p["place_key"]]["vehicle_classes"] = {}
            pl[p["place_key"]]["causes"] = {}
    out_jobs = []
    for _, j in jobs.iterrows():
        causes = json.loads(j["causes"] or "[]")
        rec = {k: (j[k].item() if hasattr(j[k], "item") else j[k]) for k in
               ("video_id", "title", "upload_iso", "url", "place_name", "place_key", "region", "state",
                "place_kind", "surface", "vehicle_make", "vehicle_model", "vehicle_class", "drivetrain",
                "rental", "location_given_how", "location_problem", "place_quote", "place_quote_url",
                "cause_quote", "cause_quote_url", "summary", "grounded")}
        rec["causes"] = causes
        rec["month"] = int(j["upload_iso"][5:7]) if j["upload_iso"] else 0
        rec["year"] = int(j["upload_iso"][:4]) if j["upload_iso"] else 0
        out_jobs.append(rec)
        p = pl.get(j["place_key"])
        if p:
            p["jobs"] += 1
            p["surfaces"][j["surface"]] = p["surfaces"].get(j["surface"], 0) + 1
            p["months"][rec["month"]] = p["months"].get(rec["month"], 0) + 1
            p["vehicle_classes"][j["vehicle_class"]] = p["vehicle_classes"].get(j["vehicle_class"], 0) + 1
            for c in causes:
                p["causes"][c] = p["causes"].get(c, 0) + 1
    # A place seen with an unknown state inherits the geocode of the same name with a known
    # state when exactly one exists; the source says so, so nothing is silently guessed.
    by_name = {}
    for k, p in pl.items():
        if p["geocoded"] and not k.endswith("|unknown"):
            by_name.setdefault(k.split("|")[0], []).append(p)
    for k, p in pl.items():
        if k.endswith("|unknown") and not p["geocoded"]:
            cands = by_name.get(k.split("|")[0], [])
            if len(cands) == 1:
                src = cands[0]
                p.update({"lat": src["lat"], "lon": src["lon"], "display_name": src["display_name"],
                          "geocoded": True, "confidence": src["confidence"],
                          "source": f"inherited:{src['place_key']}", "state": src["state"]})
    for src, dst in merged.items():
        if dst in pl and src in pl:
            name = pl[src]["place_name"]
            if name and name not in pl[dst]["aliases"] and name != pl[dst]["place_name"]:
                pl[dst]["aliases"].append(name)
    places_out = [p for k, p in pl.items() if p["jobs"] > 0 and k not in merged]
    data = {"generated_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
            "pipeline_version": G.PIPELINE_VERSION,
            "counts": {"jobs": len(out_jobs), "grounded": int(sum(1 for j in out_jobs if j["grounded"])),
                       "with_place": int(sum(1 for j in out_jobs if j["place_key"])),
                       "places": len(places_out),
                       "places_geocoded": int(sum(1 for p in places_out if p["geocoded"]))},
            "places": places_out, "jobs": out_jobs}
    DATA.mkdir(exist_ok=True)
    tmp = DATA / "map.json.tmp"
    tmp.write_text(json.dumps(data, default=str))
    tmp.replace(DATA / "map.json")
    log(json.dumps(data["counts"]))
    return 0


def cmd_reground(args):
    """Apply the grounding corrections to records already written: a state the text never names
    becomes unknown, a region equal to the place is dropped, and place_key is recomputed."""
    import lancedb
    import pyarrow as pa
    db = lancedb.connect(G.LAKE)
    t = db.open_table("map_jobs")
    jobs = t.to_lance().to_table().to_pandas()
    vids = db.open_table("videos").to_lance().to_table(columns=["video_id", "title", "description", "transcript"]).to_pandas().set_index("video_id")
    changed = []
    for _, j in jobs.iterrows():
        v = vids.loc[j["video_id"]]
        hay = G.norm(v["title"] + " " + (v["description"] or "") + " " + v["transcript"])
        st = G.state_in_text(j["state"], hay)
        rg = j["region"]
        if rg and (G.norm(rg) in G.norm(j["place_name"] or "") or (j["place_name"] and G.norm(j["place_name"]) in G.norm(rg))):
            rg = ""
        key = G.place_key(j["place_name"], rg, st) if j["place_name"] else ""
        if st != j["state"] or rg != j["region"] or key != j["place_key"]:
            row = j.to_dict()
            row.update({"state": st, "region": rg, "place_key": key})
            changed.append(row)
    if changed:
        (t.merge_insert("video_id").when_matched_update_all()
          .execute(pa.Table.from_pylist(changed, schema=t.schema)))
    log(json.dumps({"records": len(jobs), "corrected": len(changed)}))
    return 0


def cmd_regeocode(args):
    """Re-run the geocoder for every place that jobs reference and that is not curated.
    Idempotent: a place already at high confidence from the current geocoder is left alone
    unless --all is given."""
    import lancedb
    import pyarrow as pa
    db = lancedb.connect(G.LAKE)
    jobs = db.open_table("map_jobs").to_lance().to_table(columns=["place_key", "place_name", "region", "state"]).to_pandas()
    jobs = jobs[jobs["place_key"] != ""]
    t = db.open_table("map_places")
    if "confidence" not in t.schema.names:
        t.add_columns({"confidence": "'unknown'"})
    existing = {r["place_key"]: r for r in t.search().where("place_key IS NOT NULL").limit(100000).to_list()}
    area = G.operating_area(db)
    log(f"operating area from the corpus: {json.dumps(area) if area else 'none (not enough stated-state places yet)'}")
    regions_by_key = {k: sorted({x for x in g["region"].tolist() if x}) for k, g in jobs.groupby("place_key")}
    keys = jobs.drop_duplicates("place_key")
    n_done = n_skip = 0
    for _, j in keys.iterrows():
        cur = existing.get(j["place_key"])
        if cur and cur.get("source") == "manual":
            n_skip += 1
            continue
        if cur and not args.refresh and cur.get("source", "").startswith(G.GEOCODER_VERSION) \
                and cur.get("confidence") in ("high", "medium"):
            n_skip += 1
            continue
        row = G.geocode_key(j["place_name"], j["region"], j["state"], area, regions_by_key.get(j["place_key"], []))
        if cur:
            row["aliases"], row["known_as"] = cur.get("aliases", "[]"), cur.get("known_as", "")
        (t.merge_insert("place_key").when_matched_update_all().when_not_matched_insert_all()
          .execute(pa.Table.from_pylist([row], schema=t.schema)))
        n_done += 1
        if n_done % 25 == 0:
            log(f"  {n_done} geocoded, {n_skip} skipped")
    log(json.dumps({"geocoded": n_done, "skipped": n_skip, "operating_area": area}))
    return 0


def cmd_status(args):
    import lancedb
    db = lancedb.connect(G.LAKE)
    names = set(db.list_tables().tables)
    for n in ("map_jobs", "map_places", "map_pins", "map_requirements"):
        print(f"{n}: {db.open_table(n).count_rows() if n in names else 'absent'}")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["extract", "reground", "regeocode", "export", "status"])
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--concurrency", type=int, default=6)
    ap.add_argument("--refresh", action="store_true")
    args = ap.parse_args()
    return {"extract": cmd_extract, "reground": cmd_reground, "regeocode": cmd_regeocode, "export": cmd_export, "status": cmd_status}[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())

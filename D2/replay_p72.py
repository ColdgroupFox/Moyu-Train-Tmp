"""Normalize offline Moyu JSONL into one anonymous, versioned record per match."""
import argparse
import hashlib
import json
import struct
import zipfile
from copy import deepcopy
from collections import Counter
from pathlib import Path

from moyu_frames import Frame, SIDES

SCHEMA = "rocolab.match.v1"
PANEL = "bagHp bagMaxHp panelAttack panelDefense panelMagic panelMagicDefense panelSpeed natureId effortAvailable".split()


def settlements(match):
    return [e for e in match["events"] if e["kind"] == "settlement"]


def candidate(first, second):
    """A matching trace only nominates a pair. Never copy panels or assume uniqueness."""
    def trace(match, sides):
        teams = match["opening"]["teams"]
        roster = tuple(tuple((p["slot"], p["id"], p["level"], p["maxHp"])
                             for p in teams[s]["pets"]) for s in sides)
        actions = [(e["round"], sides.index(b["actor"]["side"]), b["actor"]["slot"],
                    b["skillType"], b["skillId"]) for e in settlements(match)
                   for b in e["blocks"] if b["kind"] == "action"]
        return (match["opening"]["mode"], roster, actions,
                tuple(e["round"] for e in settlements(match)))

    for match in (first, second):
        if (match["schema"] != SCHEMA or not match["finished"] or match["issues"]
                or match["evidence"] in ("rejected", "unverified")):
            return None
    left = trace(first, SIDES)
    if not left[2] or left != trace(second, SIDES[::-1]) or left == trace(second, SIDES):
        return None
    return {"status": "candidate_only", "secondToFirst": {"self": "rival", "rival": "self"}}


def attach(match, data):
    """Validate order, action identity and opening roster before accepting any panel."""
    if (data["schema"] != "moyu.local.v1" or data["dropped"] != 0 or data["omitted"] != 0
            or data.get("complete") is False):
        raise ValueError()
    events = data["events"]
    if not events or events[0]["phase"] != "start" or sum(e["phase"] == "start" for e in events) != 1:
        raise ValueError()
    observed = [e for e in events if e["phase"] == "result"]
    raw = settlements(match)
    if not raw or len(observed) != len(raw):
        raise ValueError()
    for view, event in zip(observed, raw):
        actions = [dict(block=b["block"], mine=b["actor"]["side"] == "self",
                        offenseIndex=b["actor"]["slot"], skillId=b["skillId"],
                        weather=b["weather"], skillBgFlag=b["skillBgFlag"])
                   for b in event["blocks"] if b["kind"] == "action"]
        seen = view["rawActions"]
        if event["round"] != view["resultRound"] or len(actions) != len(seen):
            raise ValueError()
        for expected, recorded in zip(actions, seen):
            if any(recorded[k] != v for k, v in expected.items()):
                raise ValueError()
            if "skillType" in recorded and recorded["skillType"] != event["blocks"][expected["block"]]["skillType"]:
                raise ValueError()

    pets = match["opening"]["teams"]["self"]["pets"]
    snapshots = []
    for view in events:
        phase = view["phase"]
        if phase not in ("start", "team", "switch", "result", "ready"):
            raise ValueError()
        snap = {k: view[k] for k in ("phase", "modelRound", "resultRound")}
        field = view["clientField"]
        snap["field"] = {k: field.get(k) for k in ("weatherId", "weatherEndRound", "weatherLeft",
                                                  "visible", "myHolyBlessingLock", "rivalHolyBlessingLock")}
        for key in ("clientOwn", "clientRival"):
            active = view.get(key)
            if active is not None:
                snap[key] = {k: active.get(k) for k in
                             "index id hp maxHp stages stageLockTurns stageLockUntilTargetLeaves sealTurns".split()}
                for group, fields in (("skills", "id pp"), ("buffs", "id buffType cause"),
                                      ("guards", "skillId turns permanent countdownUnknown minimumTurns maximumTurns")):
                    snap[key][group] = [{k: item.get(k) for k in fields.split()} for item in active[group]]
        if phase in ("start", "team") and data.get("panelEnabled", True):
            panel = view["panel"]
            if panel["source"] != "ownTeamSnapshot":
                raise ValueError()
            age = panel["ageMs"]
            own = panel["pets"]
            if [(p["index"], p["id"]) for p in own] != [(p["slot"], p["id"]) for p in pets]:
                raise ValueError()
            snap["ownPanels"] = []
            for p in own:
                row = None
                if panel["fresh"] is True and p["matched"] is True and type(age) is int and 0 <= age <= 300000:
                    row = {k: p.get(k) for k in PANEL}
                    for key, limit in (("talents", 31), ("efforts", 255)):
                        values = p.get(key)
                        if values is not None and (len(values) != 6 or any(type(v) is not int or not 0 <= v <= limit for v in values)):
                            raise ValueError()
                        row[key] = values
                    row.update(source="ownTeamSnapshot", ageMs=age)
                snap["ownPanels"].append(row)
        snapshots.append(snap)
    # No free text from the companion, including nicknames and device labels.
    def numeric(value):
        if isinstance(value, dict):
            return all(numeric(v) for v in value.values())
        if isinstance(value, list):
            return all(numeric(v) for v in value)
        return value is None or type(value) in (int, bool)
    for snap in snapshots:
        if not numeric({k: v for k, v in snap.items() if k not in ("phase", "ownPanels")}):
            raise ValueError()
        for row in snap.get("ownPanels", []):
            if row and not all(row[k] is None or type(row[k]) is int for k in PANEL):
                raise ValueError()
    for pet, row in zip(pets, snapshots[0].get("ownPanels", [])):
        pet["panel"] = row
    match["clientSnapshots"] = snapshots
    match["evidence"] = "aligned"


def normalize(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        matches, errors = _decode(stream, digest)
    for match in matches:
        match["sourceSha256"] = digest.hexdigest()
        if not match["finished"]:
            match["issues"].append(dict(reason="missing_finish"))
    side = path.with_suffix(".evidence.json")
    if side.exists():
        for match in matches:
            match["evidence"] = "unverified"
        if len(matches) == 1 and not errors and not matches[0]["issues"]:
            try:
                data = json.loads(side.read_text(encoding="utf-8-sig"))
                if data.get("roundsEnabled", True):
                    attach(matches[0], data)
            except (OSError, KeyError, ValueError, TypeError, AttributeError, RecursionError):
                matches[0]["evidence"] = "rejected"
    return matches, errors


def _decode(stream, digest):
    matches, errors = [], []
    current = field = last = None
    for line_no, line in enumerate(stream, 1):
        digest.update(line)
        try:
            row = json.loads(line.decode("utf-8-sig"))
            if not isinstance(row, dict):
                raise ValueError()
            if row.get("t") == "meta":
                current = None
                continue
            cmd = int(str(row["cmd"]), 0) - 0x0B0000
            if cmd not in (1, 3, 4, 7):
                continue
            direction = row["dir"]
            if type(direction) is int and direction in (0, 1):
                direction = ("r", "s")[direction]
            if direction not in ("r", "s"):
                raise ValueError()
            sent = direction == "s"
            if sent and cmd != 3:
                continue
            if cmd == 1:
                current = None
            r = Frame(bytes.fromhex(row["hex"]))
            if cmd == 1:
                start = r.start()
                if not start:
                    errors.append(dict(line=line_no, reason="rejected_opening"))
                    continue
                ids, opening = start
                current = dict(schema=SCHEMA, match=len(matches) + 1, view="self",
                               openingLine=line_no, opening=opening, events=[], issues=[],
                               finished=False, evidence="absent", clientSnapshots=[])
                matches.append(current)
                field, last = (0, 0), None
            elif current is None or current["finished"]:
                errors.append(dict(line=line_no, reason="outside_match"))
                continue
            else:
                event = r.event(ids, cmd, sent)
                event["line"] = line_no
                if type(row.get("ts")) is int:
                    event["ts"] = row["ts"]
                if r.unresolved:
                    current["issues"].append(dict(line=line_no, reason="unknown_side"))
                if cmd == 4:
                    n = event["round"]
                    if (last is None and n > 1) or (last is not None and n != last + 1):
                        current["issues"].append(dict(line=line_no, reason="round_discontinuity"))
                        field = None
                    last = n
                    for block in event["blocks"]:
                        if block["kind"] == "action" and block["weather"]:
                            field = block["weather"], n + block["skillBgFlag"]
                        if block["kind"] == "result":
                            current["finished"] = bool(block["finished"])
                    if event["blocks"][-1]["kind"] != "result":
                        current["issues"].append(dict(line=line_no, reason="missing_result"))
                    event["derivedField"] = None
                    if field:
                        code, end = field
                        event["derivedField"] = dict(weatherId=code, weatherEndRound=end,
                                                     weatherLeft=max(0, end-n), visible=code not in (0, 100) and end > n)
                current["events"].append(event)
            if r.pos != len(r.data):
                current["issues"].append(dict(line=line_no, reason="extra_bytes"))
        except (ValueError, TypeError, KeyError, struct.error, RecursionError):
            issue = dict(line=line_no, reason="invalid_frame")
            errors.append(issue)
            if current and not current["finished"]:
                current["issues"].append(issue)
                field = None
    return matches, errors


def exported_attachments(path, replays=None):
    """Verify the export manifest, without extracting archive paths."""
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        if (len(names) > 51 or len(set(names)) != len(names) or
                any(i.file_size > 4194304 for i in archive.infolist())):
            raise ValueError("invalid export size")
        manifest = json.loads(archive.read("manifest.json"))
        v2 = manifest["schema"] == "moyu.research.export.v2"
        if len(manifest["records"]) > 25 or not (v2 or manifest["schema"] == "moyu.research.export.v1"):
            raise ValueError("unsupported export")
        results = {}
        paired_raw = {}
        for entry in manifest["records"]:
            key = entry["sha256"]
            if key in results or len(key) != 64:
                raise ValueError("invalid digest")
            data = archive.read(key + ".evidence.json")
            if hashlib.sha256(data).hexdigest().upper() != key:
                raise ValueError("digest mismatch")
            item = json.loads(data)
            if (item.get("complete") is not True or item["resultCount"] != entry["rounds"]
                    or item["roundsEnabled"] != entry["timeline"]):
                raise ValueError("manifest mismatch")
            if "replaySha256" in entry:
                if not v2 or not entry["timeline"]:
                    raise ValueError("unexpected replay")
                replay = archive.read(key + ".jsonl")
                if not replay or hashlib.sha256(replay).hexdigest().upper() != entry["replaySha256"]:
                    raise ValueError("replay digest mismatch")
                paired_raw[key] = replay
            results[key] = item
        if len(names) != len(results) + len(paired_raw) + 1 or not results or v2 != bool(paired_raw):
            raise ValueError("unexpected archive entries")
        if replays is not None:
            replays.update(paired_raw)
        return results


def align_export(folder, files, items):
    # Check both directions before assigning any panel. Local attachments take priority.
    options = {key: [] for key in items}
    collisions = Counter()
    for group in files:
        if group["errors"]:
            continue
        for row in group["records"]:
            if row["issues"]:
                continue
            match = json.loads((folder / row["path"]).read_text(encoding="utf8"))
            for key, data in items.items():
                if not data["roundsEnabled"] or data["resultCount"] != row["settlements"]:
                    continue
                try:
                    if not any(b["kind"] == "action" for e in settlements(match) for b in e["blocks"]):
                        continue
                    attach(deepcopy(match), data)
                except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
                    continue
                options[key].append(row)
                collisions[row["path"]] += 1
    report = {}
    for key, rows in options.items():
        if not rows:
            status = "no_match"
        elif len(rows) != 1 or collisions[rows[0]["path"]] != 1:
            status = "ambiguous"
        elif rows[0]["evidence"] != "absent":
            status = "local_preserved"
        else:
            row = rows[0]
            target = folder / row["path"]
            match = json.loads(target.read_text(encoding="utf8"))
            attach(match, items[key])
            match["exportSha256"] = key
            row["evidence"] = "aligned"
            target.write_text(json.dumps(match, indent=2), encoding="utf8")
            status = "aligned"
        report[key] = dict(status=status, candidates=[r["path"] for r in rows])
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", type=Path, nargs="+")
    parser.add_argument("--research-zip", type=Path, help="optional admin export")
    parser.add_argument("-o", "--output", type=Path, required=True, help="new directory")
    args = parser.parse_args()
    paths = sorted({p.resolve() for src in args.sources
                    for p in (src.rglob("*.jsonl") if src.is_dir() else [src])})
    if not paths or any(not p.is_file() or p.suffix.lower() != ".jsonl" for p in paths):
        parser.error("provide existing JSONL files or directories")
    if args.output.exists():
        parser.error("choose a new output directory")
    try:
        items = exported_attachments(args.research_zip) if args.research_zip else {}
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError, zipfile.BadZipFile) as ex:
        parser.error("invalid research export: " + type(ex).__name__)
    args.output.mkdir(parents=True)
    counts = Counter()
    report = []
    for i, path in enumerate(paths, 1):
        try:
            matches, errors = normalize(path)
        except OSError:
            matches, errors = [], [dict(reason="read_error")]
        report.append(dict(file=i, errors=errors, matches=len(matches), records=[],
                           sourceSha256=matches[0]["sourceSha256"] if matches else None))
        counts["errors"] += len(errors)
        for match in matches:
            match["file"] = i
            name = f"file{i:04}-match{match['match']:03}.json"
            (args.output / name).write_text(json.dumps(match, indent=2), encoding="utf8")
            report[-1]["records"].append(dict(path=name, mode=match["opening"]["mode"],
                openingLine=match["openingLine"], settlements=len(settlements(match)),
                finished=match["finished"], issues=match["issues"], evidence=match["evidence"]))
            counts["matches"] += 1
            counts["finished"] += match["finished"]
            counts["settlements"] += len(settlements(match))
            counts["flagged"] += bool(match["issues"])
    exports = align_export(args.output, report, items) if items else {}
    counts.update(row["evidence"] for group in report for row in group["records"])
    (args.output / "index.json").write_text(json.dumps(dict(totals=counts, files=report, exports=exports), indent=2), encoding="utf8")
    print(json.dumps(counts))


if __name__ == "__main__":
    main()

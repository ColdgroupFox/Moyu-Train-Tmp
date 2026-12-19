import json
import hashlib
import zipfile
import tempfile
import unittest
from pathlib import Path
from struct import pack

from replay_p72 import normalize, candidate, settlements, exported_attachments, align_export


def frame(cmd, data, direction="r"):
    return dict(cmd=hex(720896 + cmd), dir=direction, hex=data.hex(), uin=123456789)


def team(uid, species, other=0):
    actor = pack(">BIH", 17, uid ^ other, 6) + b"secret"
    pet = pack(">IBBHHHH", species, 100, 1, 600, 600, 100 + 384, 1)
    pet += pack(">HBB", 33, 5, 0) + bytes(12) + bytes([60, 7, 90, 1]) * 3
    return actor + pack(">BH", 1, 1) + pet + pack(">5H", *([50] * 5))


def sample(reverse=False, finished=1):
    a, b = 123456789, 987654321
    left, right = ((b, 22), (a, 11)) if reverse else ((a, 11), (b, 22))
    start = bytes(6) + bytes([17, 1]) + team(*left) + team(*right, left[0]) + bytes(168)
    actor, target = (pack(">IBB", uid, 17, 1) for uid in (a, b))
    action = actor + target + pack(">BIBBBBBB", 1, 33, 0, 15, 6, 1, 1, 0) + bytes(16)
    impact = target + bytes([1, 3, 4, 5, 6]) + pack(">BhH", 1, -90, 510) + bytes(16)
    impact += bytes(14) + pack(">HBBHHBBB", 1, 2, 3, 4, 1, 5, 6, 7)
    result = pack(">IB", 1, 1) + action + bytes([0, 1]) + impact
    result += bytes([2]) + actor + bytes([9]) + bytes(21) + bytes([1, 0])
    result += bytes([3, 1, finished]) + bytes(56)
    return [dict(t="meta", device="private"), frame(1, start),
            frame(3, pack(">BBI", 1, 1, 33), "s"), frame(3, bytes(6) + bytes([1, 1, 1, 4])),
            frame(4, result)]


def evidence():
    panel = dict(source="ownTeamSnapshot", ageMs=0, fresh=True, pets=[
        dict(index=1, id=11, matched=True, panelAttack=489, efforts=[252, 0, 0, 0, 0, 0])])
    action = dict(block=0, mine=True, offenseIndex=1, skillId=33, weather=15, skillBgFlag=6)
    return dict(schema="moyu.local.v1", dropped=0, omitted=0, events=[
        dict(phase="start", modelRound=1, resultRound=None, panel=panel, clientField={}),
        dict(phase="result", modelRound=1, resultRound=1, rawActions=[action], clientField={"weatherLeft": 6})])


class OfflineTest(unittest.TestCase):
    def scan(self, rows, companion=None):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.jsonl"
            path.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8-sig")
            original = path.read_bytes()
            if companion:
                path.with_suffix(".evidence.json").write_text(json.dumps(companion), encoding="utf8")
            matches, errors = normalize(path)
            self.assertEqual(original, path.read_bytes())
            return matches, errors

    def test_native_and_privacy(self):
        (m,), errors = self.scan(sample())
        self.assertFalse(errors or m["issues"])
        for text in ("123456789", "987654321", "secret", "private", '"hex"'):
            self.assertNotIn(text, json.dumps(m))
        self.assertEqual([e["kind"] for e in m["events"]], ["request", "ack", "settlement"])
        pet = m["opening"]["teams"]["rival"]["pets"][0]
        self.assertEqual((pet["relation"], pet["equipment"][0]["subValue"]), (3, 60))
        event, = settlements(m)
        act, buff, end = event["blocks"]
        self.assertEqual(act["target"]["side"], "rival")
        hit, = act["impacts"]
        self.assertEqual((hit["hpDelta"], hit["hpLeft"], hit["pp"][0]), (-90, 510, 3))
        self.assertIsNone(hit["teamHp"])
        self.assertEqual((hit["immunities"][0]["typeId"], hit["buffs"][0]["id"]), (4, 5))
        self.assertEqual((buff["remove"], end["finished"], event["derivedField"]["weatherLeft"]), (1, 1, 6))

    def test_legacy_split_switch(self):
        rows = sample()
        rows.insert(2, frame(7, pack(">IBBBBH", 123456789, 17, 1, 1, 2, 0), 0))
        for row in rows[1:]:
            row["dir"] = int(row["dir"] == "s")
        (a, b), errors = self.scan(rows + sample(finished=0), evidence())
        self.assertFalse(errors)
        self.assertEqual(a["events"][0]["newSlot"], 2)
        self.assertEqual(a["evidence"], "unverified")
        self.assertEqual(b["issues"][0]["reason"], "missing_finish")

    def test_companion(self):
        (m,), _ = self.scan(sample(), evidence())
        teams = m["opening"]["teams"]
        self.assertEqual(teams["self"]["pets"][0]["panel"]["panelAttack"], 489)
        self.assertIsNone(teams["rival"]["pets"][0]["panel"])
        self.assertEqual(m["clientSnapshots"][-1]["field"]["weatherLeft"], 6)

    def test_recording_options(self):
        data = evidence()
        data.update(panelEnabled=False, complete=True)
        data["events"][0]["panel"] = None
        (m,), _ = self.scan(sample(), data)
        self.assertEqual(m["evidence"], "aligned")
        self.assertIsNone(m["opening"]["teams"]["self"]["pets"][0]["panel"])
        data["complete"] = False
        (m,), _ = self.scan(sample(), data)
        self.assertEqual(m["evidence"], "rejected")
        data.update(roundsEnabled=False, complete=True)
        (m,), _ = self.scan(sample(), data)
        self.assertEqual(m["evidence"], "unverified")

    def test_mismatch_and_stale(self):
        for key in ("skillId", "offenseIndex", "weather"):
            data = evidence()
            data["events"][1]["rawActions"][0][key] = 88
            (m,), _ = self.scan(sample(), data)
            self.assertEqual(m["evidence"], "rejected")
            self.assertIsNone(m["opening"]["teams"]["self"]["pets"][0]["panel"])
        data = evidence()
        data["events"][0]["panel"]["ageMs"] = 300001
        (m,), _ = self.scan(sample(), data)
        self.assertIsNone(m["opening"]["teams"]["self"]["pets"][0]["panel"])

    def test_pair_nomination_only(self):
        (a,), _ = self.scan(sample(), evidence())
        (b,), _ = self.scan(sample(True))
        before = json.dumps(b)
        self.assertEqual(candidate(a, b)["status"], "candidate_only")
        self.assertEqual(before, json.dumps(b))
        self.assertIsNone(candidate(a, a))
        settlements(b)[0]["blocks"][0]["skillId"] += 1
        self.assertIsNone(candidate(a, b))

    def test_export_pairing(self):
        (match,), _ = self.scan(sample())
        data = evidence()
        data.update(complete=True, roundsEnabled=True, resultCount=1)
        data["events"][1]["rawActions"][0].update(skillType=1, actorSpecies=11)
        raw = json.dumps(data).encode()
        key = hashlib.sha256(raw).hexdigest().upper()
        manifest = dict(schema="moyu.research.export.v1", records=[dict(sha256=key, rounds=1, timeline=True)])
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            archive = folder / "export.zip"
            for payload in (b"{}", raw):
                with zipfile.ZipFile(archive, "w") as z:
                    z.writestr("manifest.json", json.dumps(manifest))
                    z.writestr(key + ".evidence.json", payload)
                if payload != raw:
                    with self.assertRaises(ValueError):
                        exported_attachments(archive)
            items = exported_attachments(archive)
            rows = [dict(path=f"{n}.json", issues=[], evidence="absent", settlements=1) for n in range(2)]
            for row in rows:
                (folder / row["path"]).write_text(json.dumps(match))
            files = [dict(errors=[], records=rows)]
            self.assertEqual(align_export(folder, files, items)[key]["status"], "ambiguous")
            rows.pop()
            items[key]["events"][1]["rawActions"][0]["skillType"] = 2
            self.assertEqual(align_export(folder, files, items)[key]["status"], "no_match")
            items[key]["events"][1]["rawActions"][0]["skillType"] = 1
            self.assertEqual(align_export(folder, files, items)[key]["status"], "aligned")
            self.assertEqual(align_export(folder, files, items)[key]["status"], "local_preserved")
            aligned = json.loads((folder / "0.json").read_text())
            self.assertEqual(aligned["opening"]["teams"]["self"]["pets"][0]["panel"]["panelAttack"], 489)
            self.assertIsNone(aligned["opening"]["teams"]["rival"]["pets"][0]["panel"])

    def test_corrupt_and_gap(self):
        rows = sample()
        rows.insert(2, frame(4, b"x"))
        rows[-1]["hex"] = "00000003" + rows[-1]["hex"][8:]
        (m,), errors = self.scan(rows, evidence())
        self.assertEqual(len(errors), 1)
        self.assertEqual(m["evidence"], "unverified")
        self.assertIn("round_discontinuity", [i["reason"] for i in m["issues"]])

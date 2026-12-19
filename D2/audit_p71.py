"""Read-only field coverage audit. Never emit payloads or account identifiers."""
import argparse
import json
import struct
from collections import Counter
from pathlib import Path


class Reader:
    def __init__(self, body):
        self.data = body
        self.pos = 0
        self.count = Counter()
        self.field_actions = []

    def take(self, fmt):
        values = struct.unpack_from(">" + fmt, self.data, self.pos)
        self.pos += struct.calcsize(">" + fmt)
        return values

    def skip(self, n):
        self.pos += n
        if self.pos > len(self.data):
            raise ValueError("short frame")

    def n(self):
        return self.take("H")[0]

    def code(self):
        code, size = self.take("iH")
        self.skip(size)
        return code

    def opening(self):
        if self.code():
            self.count["rejected"] += 1
            return
        mode, _ = self.take("BB")
        self.count[f"mode_{mode}"] += 1
        for side in ("self", "rival"):
            self.skip(5)
            self.skip(self.n() + 1)
            for _ in range(self.n()):
                _, level, _, hp, maximum, affinity, skills = self.take("IBBHHHH")
                c = self.count
                c[side + "_pets"] += 1
                c[side + "_lv100"] += level == 100
                c[side + "_hp_max_positive"] += maximum > 0
                c[side + "_closeness"] += bool(affinity & 127)
                c[side + "_relation"] += bool((affinity >> 7) & 7)
                c[side + "_unknown_high_bits"] += bool(affinity >> 10)
                for _ in range(skills):
                    skill, pp, _ = self.take("HBB")
                    c[side + "_skill_slots"] += 1
                    c[side + "_skill_id"] += bool(skill)
                    c[side + "_pp_positive"] += bool(pp)
                self.skip(12)
                for _ in range(3):
                    special_value, special, base_value, base = self.take("4B")
                    c[side + "_main"] += bool(base and base_value)
                    c[side + "_sub"] += bool(special and special_value)
                    if special and special_value:
                        c[f"{side}_sub_{special}_{special_value}"] += 1
            guardian = self.take("5H")
            self.count[side + "_guardian_nonzero"] += any(guardian)
            self.count[side + "_guardian_all50"] += guardian == (50,) * 5
        for side in ("self", "rival"):
            for _ in range(6):
                talent, level = self.take("HH")
                self.count[side + "_blood_id"] += bool(talent)
        self.skip(24 + 96)  # skins and equipment references

    def health(self):
        hits, delta, left = self.take("BhH")
        self.count["hp_change"] += bool(delta)
        self.count["multi_hit"] += hits > 1
        self.count["props_nonzero"] += any(self.take("8h"))

    def attack(self, block):
        self.skip(12)
        kind, skill, form, weather, bg, hurt, crit, miss = self.take("BIBBBBBB")
        if weather or bg:
            self.field_actions.append(dict(block=block, skillId=skill, weather=weather, skillBgFlag=bg))
        self.count["attack"] += 1
        self.count["skill_nonzero"] += bool(skill)
        self.count["crit"] += crit == 1
        self.count["miss"] += miss == 1
        self.count["weather_nonzero"] += bool(weather)
        self.skip(16)
        for _ in range(self.n()):
            self.count["affects"] += 1
            self.skip(6)
            self.count["pp_flag"] += self.take("B")[0] == 1
            self.skip(4)
            self.health()
            self.count["all_hp"] += self.take("B")[0] == 1
            self.skip(12)
            self.count["restrain_nonzero"] += bool(self.take("b")[0])
            immunities = self.n()
            self.count["immunities"] += immunities
            self.skip(4 * immunities)
            buffs = self.n()
            self.count["buff_entries"] += buffs
            self.skip(3 * buffs)

    def result(self):
        self.round, = self.take("I")
        block = -1
        while self.pos < len(self.data):
            block += 1
            tag, = self.take("B")
            if tag == 1:
                self.attack(block)
            elif tag == 2:
                self.count["buff_blocks"] += 1
                self.skip(7)
                self.health()
                if self.take("BB")[1] == 1:
                    self.skip(7)
                    self.health()
            elif tag == 3:
                self.count["result_blocks"] += 1
                self.count["finished_nonzero"] += bool(self.take("BBI")[1])
                for _ in range(self.n()):
                    self.count["props_rows"] += 1
                    self.skip(13 + 28 + 16)
                    self.skip(self.n() * 4 + 2)
                self.skip(self.n() * 6)
                self.skip(self.n() * 30)
                self.skip(14 + 32)
                break
            else:
                raise ValueError("unknown block")

    def ack(self):
        self.count["ack_error"] += bool(self.code())
        self.skip(4)

    def replace(self):
        self.skip(8)
        self.skip(3 * self.n())


DECODERS = {1: Reader.opening, 3: Reader.ack, 4: Reader.result, 7: Reader.replace}


def audit(paths):
    totals = Counter()
    for path in paths:
        totals["files"] += 1
        with path.open(encoding="utf-8-sig", errors="replace") as source:
            for line in source:
                try:
                    obj = json.loads(line)
                    if not isinstance(obj, dict):
                        raise ValueError()
                    if obj.get("t") == "meta":
                        totals["meta"] += 1
                        continue
                    cmd = int(str(obj.get("cmd")), 0) - 0x0B0000
                    if cmd not in DECODERS:
                        continue
                    direction = obj.get("dir")
                    if type(direction) is int and direction in (0, 1):
                        totals["legacy_frames"] += 1
                        direction = ("r", "s")[direction]
                    if direction not in ("r", "s"):
                        raise ValueError()
                    totals[f"{direction}{cmd}"] += 1
                    if direction == "s":
                        continue
                    reader = Reader(bytes.fromhex(obj["hex"]))
                except (KeyError, TypeError, ValueError):
                    totals["invalid"] += 1
                    continue
                try:
                    DECODERS[cmd](reader)
                except (struct.error, ValueError):
                    totals[f"decode_error_{cmd}"] += 1
                    continue
                if reader.pos != len(reader.data):
                    totals[f"trailing_{cmd}"] += 1
                totals.update(reader.count)
    return dict(sorted(totals.items()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", nargs="+", type=Path)
    args = parser.parse_args()
    files = {p.resolve() for root in args.sources
             for p in (root.rglob("*.jsonl") if root.is_dir() else [root])}
    if not files:
        parser.error("no JSONL files")
    print(json.dumps(audit(sorted(files)), indent=2))

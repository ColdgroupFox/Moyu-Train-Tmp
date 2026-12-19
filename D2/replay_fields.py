"""Read a single local evidence file or reconstruct the shared field from legacy JSONL."""
import json
import sys
import struct
from pathlib import Path
from audit_p71 import Reader


def timeline(path):
    if path.name.endswith(".evidence.json"):
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if data.get("schema") != "moyu.local.v1":
            raise ValueError("unsupported evidence schema")
        for event in data["events"]:
            yield dict(source="client", phase=event["phase"], modelRound=event["modelRound"],
                       resultRound=event["resultRound"], field=event["clientField"],
                       actions=event["rawActions"], dropped=data["dropped"], omitted=data["omitted"])
        return
    match = 0
    current = last = None
    with path.open(encoding="utf-8-sig") as source:
        for number, line in enumerate(source, 1):
            try:
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError()
                if row.get("dir") not in ("r", 0):
                    continue
                cmd = int(str(row["cmd"]), 0)
                if cmd not in (0x0B0001, 0x0B0004):
                    continue
                reader = Reader(bytes.fromhex(row["hex"]))
                if cmd == 0x0B0001:
                    reader.opening()
                    if reader.count["rejected"]:
                        continue
                    match += 1
                    last = None
                    current = (0, 0)
                    continue
                reader.result()
                if reader.pos != len(reader.data) or (last is not None and reader.round < last):
                    raise ValueError()
            except (ValueError, TypeError, KeyError, struct.error):
                current = last = None
                yield dict(line=number, error="invalid or out-of-order frame")
                continue
            if last is not None and reader.round > last + 1:
                current = None
            last = reader.round
            for action in reader.field_actions:
                if action["weather"]:
                    current = action["weather"], last + action["skillBgFlag"]
            field = None
            if current is not None:
                code, end = current
                left = max(0, end - last)
                field = dict(weatherId=code, weatherEndRound=end, weatherLeft=left,
                             visible=code not in (0, 100) and left > 0)
            yield dict(source="reconstructed", match=match, line=number, resultRound=last,
                       field=field, actions=reader.field_actions)


if __name__ == "__main__":
    for event in timeline(Path(sys.argv[1])):
        print(json.dumps(event, ensure_ascii=False))

import json
import tempfile
import unittest
from pathlib import Path

from audit_p71 import audit


class FieldAuditTest(unittest.TestCase):
    def scan(self, *rows):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.jsonl"
            path.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf8")
            return audit([path])

    def test_opening(self):
        side = bytes(10) + bytes(10)  # empty name, no pets, guardian
        body = bytes(6) + bytes([17, 1]) + side * 2 + bytes(168)
        stats = self.scan({"t": "meta", "device": "private"},
                          {"cmd": "0x0B0001", "dir": "r", "hex": body.hex()})
        self.assertEqual(stats["mode_17"], 1)
        self.assertNotIn("trailing_1", stats)
        self.assertNotIn("private", str(stats))

    def test_direction(self):
        rows = [{"cmd": "0x0B0003", "dir": d, "hex": "00" * 10}
                for d in ("s", "r", 1, 0)]
        stats = self.scan(*rows)
        self.assertEqual((stats["s3"], stats["r3"], stats["legacy_frames"]), (2, 2, 2))
        self.assertEqual(stats["ack_error"], 0)

    def test_incomplete_and_extra(self):
        stats = self.scan(*[{"cmd": "0x0B0004", "dir": "r", "hex": body}
                            for body in ("0000000101", "00000001ff", "ZZ",
                                         "0000000103" + "00" * 59)])
        self.assertEqual(stats["decode_error_4"], 2)
        self.assertEqual(stats["invalid"], 1)
        self.assertEqual(stats["trailing_4"], 1)
        self.assertNotIn("attack", stats)

from unittest import TestCase
import json
from sources import validate, fixture, names


class Inputs(TestCase):
    def test_round_trip(self):
        files = fixture()
        decisions = [
            dict(id=n, topic=f"Sample {n}", answer=f"Choice {n}", status="proposed")
            for n in range(1, 95)
        ]
        files[names[1]] = json.dumps(dict(decisions=decisions))
        imported = validate(files)
        for d in decisions:
            with self.subTest(id=d["id"]):
                self.assertEqual(imported["config"]["decisions"][d["id"] - 1], d)
        self.assertEqual(len(imported["modules"]), 52)
        self.assertFalse(any("DTA" in v for v in fixture().values()))

    def test_invalid(self):
        f = fixture()
        for change in [
            {"unknown": "file"},
            {names[0]: ""},
            {names[1]: "{"},
            {names[2]: f[names[2]].replace("02 ", "01 ")},
            {names[4]: f[names[4]].replace("P52", "P01")},
            {names[1]: f[names[1]].replace('"id": 94', '"id": 1')},
        ]:
            with self.subTest(source=next(iter(change))), self.assertRaises(ValueError):
                validate(f | change)

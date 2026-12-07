"""Tests of the PC-1350 / PC-1360 SXBIN receiver and its BASIC stub, in PokeComWin's emulator core (no real hardware).

    python tests/test_sxbin.py [-k name]        (unittest; ~5 min, the ROM tests boot the real ROM once per model)

Part 1 runs the receiver as a bare routine against a serial bit stream on the RD pin of Port B (model "1350" / "1360").
Part 2 types the generated BASIC stub into the real ROM BASIC, lets it install the receiver, CALL it and show the result.
What the emulator can and cannot say: the bit width is in PokeComWin ticks (see CAL below); a clean run is no proof of real
hardware. Needs node + sc61860-asm.js, java 17+, PokeComWin.jar + ROMs (see sxrun.py).
Part of SharpFastBinaryReceiver, MIT License.
"""
import os
import random
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import make_sxbin  # noqa: E402
import sxrun  # noqa: E402

MODELS = ("1360", "1350")
CAL = 53.4          # ticks per bit that PokeComWin's core needs for the BINRX bit loop (4800 baud at ~256 kHz is 53.3)


def need():
    try:
        sxrun.classpath()
        sxrun.find_roms()
        sxrun.image("1360")
    except (sxrun.Unavailable, FileNotFoundError, OSError) as e:
        raise unittest.SkipTest(str(e))


class ReceiverTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        need()

    def go(self, model, sxb, n=0, **kw):
        L = sxrun.LAYOUT[model]
        info = sxrun.run(model, sxb, bit=kw.pop("bit", CAL), dump=[(L["lo"], n + 4)], **kw)
        return info, L

    def test_sizes_and_data(self):
        random.seed(7)
        for model in MODELS:
            for n in (1, 2, 253, 254, 255, 256, 257, 700):         # N = n + 2 around the 256 boundary of the nested loops
                with self.subTest(model=model, n=n):
                    data = bytes(random.randrange(256) for _ in range(n))
                    info, L = self.go(model, sxrun.make_sxb(L0(model), data), n)
                    self.assertEqual(info["status"], "returned")
                    self.assertEqual(info["res"]["status"], 0)
                    self.assertEqual(info["mem"][L["lo"]][:n], data)

    def test_errors(self):
        data = bytes(range(40))
        for model in MODELS:
            L = sxrun.LAYOUT[model]
            lo, ad = L["lo"], L["ad"]
            cases = [("crc", sxrun.make_sxb(lo, data, crc=0x1234), 2, True),
                     ("header sum", sxrun.make_sxb(lo, data, hdr_bad=True), 4, False),
                     ("empty", sxrun.make_sxb(lo, b""), 4, False),
                     ("below lowest", sxrun.make_sxb(lo - 1, data), 3, False),
                     ("one byte past limit", sxrun.make_sxb(ad - 41, data), 3, False),
                     ("wraps past FFFF", sxrun.make_sxb(0xFFF0, data), 3, False)]
            bad = bytearray(sxrun.make_sxb(lo, data))
            bad[0] = 0x58
            cases.append(("marker", bytes(bad), 4, False))
            for name, sxb, status, stored in cases:
                with self.subTest(model=model, case=name):
                    info, _ = self.go(model, sxb, 40)
                    self.assertEqual(info["status"], "returned")
                    self.assertEqual(info["res"]["status"], status)
                    self.assertEqual(info["mem"][lo][:40] == data, stored)
            with self.subTest(model=model, case="ends exactly at the limit"):
                info, _ = self.go(model, sxrun.make_sxb(ad - 42, data), 0)
                self.assertEqual(info["res"]["status"], 0)

    def test_brk(self):
        for model in MODELS:
            with self.subTest(model=model):
                L = sxrun.LAYOUT[model]
                data = bytes(range(40))
                at = int(300 + (9 + 20) * 10 * CAL + 400)
                info, _ = self.go(model, sxrun.make_sxb(L["lo"], data), 40, brk_at=at)
                self.assertEqual(info["res"]["status"], 7)
                self.assertTrue(10 < info["res"]["missing"] < 42, info["res"])

    def test_registers_and_internal_ram_are_kept(self):
        for model in MODELS:
            with self.subTest(model=model):
                L = sxrun.LAYOUT[model]
                info, _ = self.go(model, sxrun.make_sxb(L["lo"], bytes(range(40))), 40, pattern=True)
                exp = bytes((j * 7 + 3) & 0xFF for j in range(0x40))
                self.assertEqual(info["res"]["status"], 0)
                self.assertEqual(info["iram"][:12], exp[:12])          # I J A B X Y K L M N
                self.assertEqual(info["iram"][0x30:0x40], exp[0x30:0x40])   # the area that must not be touched
                self.assertIn("R=5C", info["reg"])                       # R as at entry

    def test_timing_window(self):
        """Bit widths around 4800 baud at 256..259 kHz, and the silence the header check needs."""
        random.seed(2)
        data = bytes(random.randrange(256) for _ in range(300))
        for model in MODELS:
            L = sxrun.LAYOUT[model]
            sxb = sxrun.make_sxb(L["lo"], data)
            for bit in (52.8, 53.3, 53.8, 54.3):
                with self.subTest(model=model, bit=bit):
                    info, _ = self.go(model, sxb, 300, bit=bit)
                    self.assertEqual(info["res"]["status"], 0)
                    self.assertEqual(info["mem"][L["lo"]][:300], data)
            with self.subTest(model=model, case="stop bit 0.8 in the data"):
                info = sxrun.run(model, sxb, bit=CAL, stop_data=0.8, dump=[(L["lo"], 304)])
                self.assertEqual(info["res"]["status"], 0)
            with self.subTest(model=model, case="no pause after the header"):   # documented: the header check needs a pause
                info = sxrun.run(model, sxb, bit=CAL, pause=0, dump=[(L["lo"], 304)], max_steps=400_000)
                self.assertTrue(info["status"] == "timeout" or info["res"]["status"] != 0, info["res"])   # lost sync


def L0(model):
    return sxrun.LAYOUT[model]["lo"]


class StubTest(unittest.TestCase):
    """The BASIC stub typed into the real ROM BASIC of PokeComWin (PC-1360 with a 32 KB card, PC-1350 with a 16 KB card)."""

    @classmethod
    def setUpClass(cls):
        need()

    def stub(self, model, damage=False):
        img = sxrun.image(model)
        text = make_sxbin.stub_text(model, img).rstrip("\x1a")
        lines = [ln for ln in text.split("\r") if ln]
        if damage:
            i = next(k for k, ln in enumerate(lines) if ln.startswith("1010 DATA"))
            lines[i] = lines[i].replace("&83", "&84", 1)
        return lines, img

    def run_stub(self, model, sxb_of, reserve=0xE00, damage=False, preload=False, brk_at=-1):
        lines, img = self.stub(model, damage)
        b = sxrun.BASIC[model]
        ad = b["start"]
        lomin = ad + len(img["code"])
        sxb = sxb_of(lomin) if sxb_of else None
        pre = []
        if preload:
            code, _ = sxrun.installed(model, ad, lomin, lomin + reserve)
            pre = [(code, ad)]
        info = sxrun.run_rom(model, lines, sxb=sxb, new_start=lomin + reserve if reserve else None, preload=pre,
                             brk_at=brk_at, dump=[(lomin, 204), (ad, 8), (ad + 0x1EC, 12)])
        info["screen"] = sxrun.screen_text(model, info["lcd"])
        info["lomin"], info["ad"], info["img"] = lomin, ad, img
        return info

    def shown(self, info):
        rows = info["screen"]
        if rows is None:
            self.skipTest("SBC-Studio checkout next to this one is needed to read the LCD")
        return [r.rstrip() for r in rows]

    def test_receive_and_done(self):
        random.seed(5)
        data = bytes(random.randrange(256) for _ in range(200))
        for model in MODELS:
            with self.subTest(model=model):
                info = self.run_stub(model, lambda lo: sxrun.make_sxb(lo, data))
                self.assertEqual(info["mem"][info["lomin"]][:200], data)
                rows = self.shown(info)
                self.assertTrue(rows[0].startswith("OK 200"), rows)
                self.assertTrue(rows[0].endswith("AT %04X" % info["lomin"]), rows)
                self.assertEqual(rows[1], "DONE")

    def test_run_prompt(self):
        for model in MODELS:
            with self.subTest(model=model):
                info = self.run_stub(model, lambda lo: sxrun.make_sxb(lo, b"\x37", exec_addr=lo))
                rows = self.shown(info)
                self.assertEqual(rows[1], "RUN %04X? (Y/N)" % info["lomin"], rows)

    def test_error_messages(self):
        data = bytes(range(60))
        cases = [("crc", lambda lo: sxrun.make_sxb(lo, data, crc=1), "ERR2 CRC - SEND AGAIN"),
                 ("address", lambda lo: sxrun.make_sxb(lo - 5, data), "ERR3 ADDRESS REFUSED"),
                 ("header", lambda lo: sxrun.make_sxb(lo, data, hdr_bad=True), "ERR4 BAD HEADER")]
        for model in MODELS:
            for name, f, text in cases:
                with self.subTest(model=model, case=name):
                    info = self.run_stub(model, f)
                    self.assertEqual(self.shown(info)[0], text)

    def test_brk(self):
        data = bytes(range(100))
        for model in MODELS:
            with self.subTest(model=model):
                at = int(300 + (9 + 40) * 10 * 53.4 + 1000)
                info = self.run_stub(model, lambda lo: sxrun.make_sxb(lo, data), brk_at=at)
                res = info["mem"][info["ad"] + 0x1EC]
                self.assertEqual(res[9], 7)                                 # the receiver stopped on BRK ...
                self.assertGreater(res[10] + 256 * res[11], 0)              # ... with bytes missing
                rows = self.shown(info)
                if any(r.startswith("BREAK IN") for r in rows):                          # the ROM keeps the ON/BRK key too (PC-1350)
                    return
                self.assertEqual(rows[0], "ERR7 STOPPED (BRK)", rows)
                self.assertIn("BYTES MISSING", rows[1])

    def test_reserve_first(self):
        for model in MODELS:
            with self.subTest(model=model):
                info = self.run_stub(model, None, reserve=0)
                self.assertEqual(self.shown(info)[0], "RESERVE MORE:")

    def test_already_installed_is_not_installed_again(self):
        # the DATA is damaged on purpose: only an install would notice
        data = bytes(range(30))
        for model in MODELS:
            with self.subTest(model=model):
                info = self.run_stub(model, lambda lo: sxrun.make_sxb(lo, data), damage=True, preload=True)
                self.assertTrue(self.shown(info)[0].startswith("OK 30"))

    def test_damaged_data_is_found(self):
        for model in MODELS:
            with self.subTest(model=model):
                info = self.run_stub(model, None, damage=True)
                self.assertIn("DATA DAMAGED", self.shown(info))
                self.assertEqual(info["mem"][info["ad"]][2], 0)         # the signature is wiped: no half install is trusted


if __name__ == "__main__":
    unittest.main(verbosity=2)

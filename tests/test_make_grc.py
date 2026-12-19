"""tools/make_grc.py --add-cw-rx: adds the CW Decoder to an existing flowgraph, keeping it."""

import contextlib
import importlib.util
import io
import os
import shutil
import tempfile
import unittest

import yaml

HERE = os.path.dirname(__file__)
ROOT = os.path.join(HERE, "..")

try:
    from gnuradio.grc.core.utils import epy_block_io  # noqa: F401
except ImportError:  # pragma: no cover
    epy_block_io = None

spec = importlib.util.spec_from_file_location("make_grc", os.path.join(ROOT, "tools", "make_grc.py"))
make_grc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(make_grc)


@unittest.skipIf(epy_block_io is None, "GNU Radio not installed")
class TestAddCwRx(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "fg.grc")
        shutil.copy(os.path.join(ROOT, "ICOM_station_control.grc"), self.path)
        with open(self.path) as f:
            self.before = yaml.safe_load(f)

    def tearDown(self):
        shutil.rmtree(self.dir)

    def run_add(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            rc = make_grc.add_cw_rx(self.path)
        with open(self.path) as f:
            return rc, yaml.safe_load(f), out.getvalue()

    def without_cw_decoder(self):
        fg = self.before
        fg["blocks"] = [b for b in fg["blocks"]
                        if make_grc._epy_name(b, epy_block_io) != "CW Decoder"
                        and b["name"] not in ("cw_pitch", "cw_squelch")]
        fg["connections"] = [c for c in fg["connections"] if "cw_decoder" not in (c[0], c[2])]
        with open(self.path, "w") as f:
            yaml.safe_dump(fg, f, sort_keys=False)
        return fg

    def test_adds_block_and_connections_keeping_the_rest(self):
        before = self.without_cw_decoder()
        rc, fg, _ = self.run_add()
        self.assertEqual(rc, 0)
        self.assertEqual(fg["blocks"][:len(before["blocks"])], before["blocks"])
        dec = [b for b in fg["blocks"] if make_grc._epy_name(b, epy_block_io) == "CW Decoder"]
        self.assertEqual(len(dec), 1)
        name = dec[0]["name"]
        self.assertEqual(dec[0]["parameters"]["pitch_hz"], "cw_pitch")
        self.assertEqual(dec[0]["parameters"]["wpm"], "cw_wpm")
        self.assertIn("cw_pitch", [b["name"] for b in fg["blocks"]])
        self.assertEqual(dec[0]["parameters"]["squelch"], "cw_squelch")
        sq = [b for b in fg["blocks"] if b["name"] == "cw_squelch"]
        self.assertEqual(len(sq), 1)
        self.assertEqual(sq[0]["id"], "variable_qtgui_range")
        self.assertEqual(sq[0]["parameters"]["value"], "8.0")
        self.assertEqual(sq[0]["parameters"]["gui_hint"], "3,1,1,1")   # free in this layout
        self.assertEqual(fg["connections"][:len(before["connections"])], before["connections"])
        self.assertEqual(fg["connections"][len(before["connections"]):], [
            [name, "text", "console", "rx_cw"],
            ["icom_ptt", "status", name, "status"],
            ["audio_in", "0", name, "0"],
        ])
        self.assertTrue(os.path.exists(self.path + ".bak"))

    def test_second_run_changes_nothing(self):
        self.without_cw_decoder()
        self.run_add()
        with open(self.path) as f:
            once = f.read()
        rc, _, out = self.run_add()
        self.assertEqual(rc, 0)
        self.assertIn("already has a CW Decoder", out)
        with open(self.path) as f:
            self.assertEqual(f.read(), once)

    def test_older_decoder_gets_the_squelch_slider(self):
        # a flowgraph from the earlier --add-cw-rx: decoder with a fixed squelch, no slider
        self.without_cw_decoder()
        self.run_add()
        with open(self.path) as f:
            fg = yaml.safe_load(f)
        fg["blocks"] = [b for b in fg["blocks"] if b["name"] != "cw_squelch"]
        dec = [b for b in fg["blocks"] if make_grc._epy_name(b, epy_block_io) == "CW Decoder"]
        dec[0]["parameters"]["squelch"] = "6.5"
        with open(self.path, "w") as f:
            yaml.safe_dump(fg, f, sort_keys=False)
        rc, after, out = self.run_add()
        self.assertEqual(rc, 0)
        self.assertIn("added cw_squelch", out)
        name = [b for b in fg["blocks"]
                if make_grc._epy_name(b, epy_block_io) == "CW Decoder"][0]["name"]
        self.assertEqual([b for b in after["blocks"][:-1] if b["name"] != name],
                         [b for b in fg["blocks"] if b["name"] != name])
        self.assertEqual(len(after["blocks"]), len(fg["blocks"]) + 1)
        self.assertEqual(after["blocks"][-1]["name"], "cw_squelch")
        dec = [b for b in after["blocks"] if make_grc._epy_name(b, epy_block_io) == "CW Decoder"]
        self.assertEqual(dec[0]["parameters"]["squelch"], "cw_squelch")
        self.assertEqual(after["connections"], fg["connections"])

    def test_gui_cell_free(self):
        blocks = [{"parameters": {"gui_hint": "4,0,1,2"}}, {"parameters": {"gui_hint": "tab@0:1,1"}},
                  {"parameters": {"gui_hint": ""}},
                  {"parameters": {"gui_hint": "3,1"}, "states": {"state": "disabled"}}]
        self.assertFalse(make_grc._gui_cell_free(blocks, 4, 1))
        self.assertFalse(make_grc._gui_cell_free(blocks, 1, 1))
        self.assertTrue(make_grc._gui_cell_free(blocks, 3, 1))

    def test_missing_router_is_an_error(self):
        fg = self.without_cw_decoder()
        fg["blocks"] = [b for b in fg["blocks"]
                        if make_grc._epy_name(b, epy_block_io) != "Console Router"]
        with open(self.path, "w") as f:
            yaml.safe_dump(fg, f, sort_keys=False)
        with open(self.path) as f:
            text = f.read()
        rc, _, out = self.run_add()
        self.assertEqual(rc, 1)
        self.assertIn("Console Router", out)
        with open(self.path) as f:
            self.assertEqual(f.read(), text)


if __name__ == "__main__":
    unittest.main()

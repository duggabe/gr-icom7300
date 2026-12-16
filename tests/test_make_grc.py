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
                        and b["name"] != "cw_pitch"]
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

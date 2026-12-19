#!/usr/bin/env python3
"""Generate ICOM_station_control.grc with icom_ptt_epy.py, rtty_mod_epy.py, rtty_demod_epy.py,
cw_demod_epy.py and console_router_epy.py embedded as Embedded Python Blocks.

Three modes:
    python3 tools/make_grc.py [--with-cw-rx]  build the .grc from scratch
                                              (overwrites it: any GRC edits are lost);
                                              --with-cw-rx adds the CW Decoder
    python3 tools/make_grc.py --update-code [FILE.grc]
                                              copy the current block files
                                              (see BLOCK_FILES) into the Embedded Python
                                              Blocks of an existing flowgraph (default
                                              ICOM_station_control.grc), keeping everything else
    python3 tools/make_grc.py --add-cw-rx [FILE.grc]
                                              add the CW Decoder (and a cw_pitch variable) to
                                              an existing flowgraph, wired to its Audio Source,
                                              Icom CI-V PTT and Console Router; keeps your layout

--update-code finds the blocks by what their code says they are ("Icom CI-V PTT",
"RTTY AFSK Mod", "RTTY Demod", "CW Decoder", "Console Router"), so renamed blocks and extra copies are updated too. Parameter values
you set in GRC are kept; parameters new in the code get their defaults. The previous
file is saved as FILE.grc.bak. Close the flowgraph in GRC first, or GRC may save its
old copy over the update.

Station flowgraph:
    test tone (checkbox) --+
                           +--> Add -> Mute -> Audio Sink (radio USB codec)
    [RTTY AFSK Mod] -------+
    PTT button ------------> [Icom CI-V PTT] -> mute msg -> Mute.set_mute
                             [Icom CI-V PTT] -> status msg -> status box, RTTY Mod, Router
    gr-webserver -> ZMQ SUB -> [Console Router] -> cw -> [Icom CI-V PTT]
                               [Console Router] -> rtty -> [RTTY AFSK Mod] -> ptt -> [Icom CI-V PTT]
    gr-webserver <- ZMQ PUB <- [Console Router] <- notices (PTT block, RTTY Mod)
    [Console Router] -> radio -> [Icom CI-V PTT]   (/cw: set up the radio's CW DECODE screen)
    Audio Source (radio USB codec) -> [RTTY Demod] -> text -> [Console Router] rx_rtty
    Audio Source (radio USB codec) -> [CW Decoder] -> text -> [Console Router] rx_cw
                                      (--with-cw-rx; ICOM_station_control.grc has it)
                                                    -> preview -> RTTY RX box (scrolling)
                                   -> Resampler /8 -> Waterfall (tuning, 0-3 kHz)
                                   -> [CW Decoder] -> text -> [Console Router] rx_cw
                                      (--with-cw-rx or --add-cw-rx only; CW is read on the radio's screen)
"""

import argparse
import os
import shutil
import sys

import yaml

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)


# finds the radio's CI-V port at run time, whatever its serial number
SERIAL_PORT_EXPR = ("(sorted(glob.glob('/dev/serial/by-id/usb-Icom_Inc._IC-7300MK2_*-if00'))"
                    " or ['/dev/ttyACM0'])[0]")


def block(block_name, id_, coord, **params):
    return {"name": block_name, "id": id_, "parameters": {k: str(v) for k, v in params.items()},
            "states": {"coordinate": list(coord), "rotation": 0, "state": "enabled"}}


BLOCK_FILES = ("icom_ptt_epy.py", "rtty_mod_epy.py", "rtty_demod_epy.py", "cw_demod_epy.py",
               "console_router_epy.py")


def update_code(path):
    """Replace the embedded code of our epy blocks in an existing .grc. Returns 0 if ok."""
    from gnuradio.grc.core.utils import epy_block_io

    sources = {}
    for fn in BLOCK_FILES:
        src = open(os.path.join(ROOT, fn)).read()
        io = epy_block_io.extract(src)
        sources[io.name] = (fn, src, io)

    with open(path) as f:
        fg = yaml.safe_load(f)
    updated = 0
    for b in fg.get("blocks", []):
        if b.get("id") != "epy_block":
            continue
        params = b.setdefault("parameters", {})
        try:
            old_name = epy_block_io.extract(params.get("_source_code", "")).name
        except Exception:
            continue                                 # someone else's / broken epy block
        if old_name not in sources:
            continue
        fn, src, io = sources[old_name]
        if params.get("_source_code") == src:
            print(f"{b['name']}: already current ({fn})")
            continue
        params["_source_code"] = src
        b.setdefault("states", {})["_io_cache"] = repr(tuple(io))
        notes = []
        for key, default in io.params:
            if key not in params:
                params[key] = repr(default)
                notes.append(f"added {key}={params[key]}")
        for key in [k for k in params if k.isidentifier() and not k.startswith("_")]:
            if key not in dict(io.params) and key not in ("alias", "comment", "affinity",
                                                          "minoutbuf", "maxoutbuf"):
                del params[key]
                notes.append(f"removed {key}")
        print(f"{b['name']}: updated from {fn}" + (f" ({', '.join(notes)})" if notes else ""))
        updated += 1

    if updated:
        shutil.copy2(path, path + ".bak")
        with open(path, "w") as f:
            yaml.safe_dump(fg, f, sort_keys=False, width=100)
        print(f"wrote {path} (previous version in {path}.bak)")
    else:
        print("nothing to update")
    return 0

def cw_squelch_block(coord, gui_hint="3,1,1,1"):
    """The on-screen CW squelch slider (default 8.0, which keeps band noise from printing)."""
    return block("cw_squelch", "variable_qtgui_range", coord, label="CW squelch",
                 rangeType="float", start=4, stop=15, step=0.5, value=8.0,
                 widget="counter_slider", gui_hint=gui_hint,
                 comment="CW Decoder squelch: raise it if noise prints, lower it "
                         "if weak signals are missed")


def cw_rx_blocks_for(src, io, name, coord, pitch_coord, wpm="cw_wpm", samp_rate="samp_rate",
                     with_pitch=True, with_squelch=True, squelch_hint="3,1,1,1"):
    """The CW Decoder block (and its cw_pitch variable and cw_squelch slider) as used by
    --with-cw-rx."""
    blocks = []
    if with_pitch:
        blocks.append(block("cw_pitch", "variable", pitch_coord, value=600,
                            comment="Radio CW Pitch (FUNCTION > CW pitch knob, or MENU); the "
                                    "CW decoder follows tones within 150 Hz of it"))
    if with_squelch:
        blocks.append(cw_squelch_block((pitch_coord[0], pitch_coord[1] + 100), squelch_hint))
    dec = block(name, "epy_block", coord, _source_code=src,
                samp_rate=samp_rate, pitch_hz="cw_pitch", afc_hz=150.0, wpm=wpm,
                squelch="cw_squelch", line_width=64, holdoff_s=0.5, lib_dir="''")
    dec["states"]["_io_cache"] = repr(tuple(io))
    blocks.append(dec)
    return blocks


def cw_rx_connections_for(decoder, audio_in, ptt, router):
    return [
        [decoder, "text", router, "rx_cw"],
        [ptt, "status", decoder, "status"],
        [audio_in, "0", decoder, "0"],
    ]


def _gui_cell_free(blocks, row, col):
    """True if no enabled block's gui_hint ("[tab@n:]row,col[,rowspan,colspan]") covers
    the cell. An empty hint means the widget is added below the grid, so it's ignored."""
    for b in blocks:
        if b.get("states", {}).get("state") == "disabled":
            continue
        hint = str(b.get("parameters", {}).get("gui_hint", "")).split(":")[-1]
        try:
            n = [int(float(v)) for v in hint.split(",")]
        except ValueError:
            continue
        if len(n) == 2:
            n += [1, 1]
        if len(n) == 4 and n[0] <= row < n[0] + n[2] and n[1] <= col < n[1] + n[3]:
            return False
    return True


def _epy_name(b, epy_block_io):
    """What an epy block's code says it is ("CW Decoder", ...), or None."""
    if b.get("id") != "epy_block":
        return None
    try:
        return epy_block_io.extract(b.get("parameters", {}).get("_source_code", "")).name
    except Exception:
        return None


def add_cw_rx(path):
    """Add the CW Decoder (and cw_pitch) to an existing .grc, keeping everything else.
    Returns 0 if ok (or already there), 1 if the flowgraph lacks what it needs."""
    from gnuradio.grc.core.utils import epy_block_io

    with open(path) as f:
        fg = yaml.safe_load(f)
    blocks = fg.setdefault("blocks", [])
    names = {b["name"] for b in blocks}

    def find(what, test):
        found = [b for b in blocks if test(b) and b.get("states", {}).get("state") != "disabled"]
        if len(found) != 1:
            print(f"{path}: need exactly one enabled {what}, found {len(found)}")
            return None
        return found[0]

    decoders = [b for b in blocks if _epy_name(b, epy_block_io) == "CW Decoder"]
    if decoders:
        dec = decoders[0]
        if "cw_squelch" in names or len(decoders) != 1:
            print(f"{path}: already has a CW Decoder (use --update-code to refresh its code)")
            return 0
        # added by an older --add-cw-rx: give it the squelch slider
        x, y = dec.get("states", {}).get("coordinate", [0, 0])
        blocks.append(cw_squelch_block(
            (x + 400, y + 100), "3,1,1,1" if _gui_cell_free(blocks, 3, 1) else ""))
        dec["parameters"]["squelch"] = "cw_squelch"
        shutil.copy2(path, path + ".bak")
        with open(path, "w") as f:
            yaml.safe_dump(fg, f, sort_keys=False, width=100)
        print(f"added cw_squelch -> {dec['name']}.squelch "
              "(run --update-code too, so the decoder can follow the slider)")
        print(f"wrote {path} (previous version in {path}.bak)")
        return 0
    ptt = find('"Icom CI-V PTT" block', lambda b: _epy_name(b, epy_block_io) == "Icom CI-V PTT")
    router = find('"Console Router" block',
                  lambda b: _epy_name(b, epy_block_io) == "Console Router")
    audio_in = find("Audio Source", lambda b: b.get("id") == "audio_source")
    if not (ptt and router and audio_in):
        return 1
    router_io = epy_block_io.extract(router["parameters"]["_source_code"])
    if "rx_cw" not in [k for k, _, _ in router_io.sinks]:
        print(f"{path}: the Console Router has no rx_cw input; run --update-code first")
        return 1

    src = open(os.path.join(ROOT, "cw_demod_epy.py")).read()
    io = epy_block_io.extract(src)
    name = "cw_decoder"
    i = 0
    while name in names:
        name = f"cw_decoder_{i}"
        i += 1
    # below the lowest block, lined up with the Audio Source
    ys = [b.get("states", {}).get("coordinate", [0, 0])[1] for b in blocks]
    ax, ay = audio_in.get("states", {}).get("coordinate", [0, 0])
    coord = (ax + 320, max(ys + [ay]) + 120)
    pitch_coord = (coord[0] + 400, coord[1])
    new = cw_rx_blocks_for(src, io, name, coord, pitch_coord,
                           wpm="cw_wpm" if "cw_wpm" in names else "20",
                           samp_rate="samp_rate" if "samp_rate" in names else "48000",
                           with_pitch="cw_pitch" not in names,
                           with_squelch="cw_squelch" not in names,
                           squelch_hint="3,1,1,1" if _gui_cell_free(blocks, 3, 1) else "")
    blocks.extend(new)
    fg.setdefault("connections", []).extend(
        cw_rx_connections_for(name, audio_in["name"], ptt["name"], router["name"]))

    shutil.copy2(path, path + ".bak")
    with open(path, "w") as f:
        yaml.safe_dump(fg, f, sort_keys=False, width=100)
    added = ", ".join(b["name"] for b in new)
    print(f"added {added}: {audio_in['name']} -> {name} -> {router['name']}.rx_cw, "
          f"{ptt['name']}.status -> {name}")
    print(f"wrote {path} (previous version in {path}.bak)")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--update-code", nargs="?", const=os.path.join(ROOT, "ICOM_station_control.grc"),
                    metavar="FILE.grc", help="update embedded block code in an existing .grc")
    ap.add_argument("--with-cw-rx", action="store_true",
                    help="also build the flowgraph's CW Decoder (CW is normally read on the "
                         "radio's CW DECODE screen)")
    ap.add_argument("--add-cw-rx", nargs="?", const=os.path.join(ROOT, "ICOM_station_control.grc"),
                    metavar="FILE.grc", help="add the CW Decoder to an existing .grc, keeping "
                                             "your layout")
    args = ap.parse_args()
    if args.add_cw_rx:
        sys.exit(add_cw_rx(args.add_cw_rx))
    if args.update_code:
        sys.exit(update_code(args.update_code))
    build(args.with_cw_rx)


def build(with_cw_rx=False):
    from gnuradio.grc.core.utils import epy_block_io

    src = open(os.path.join(ROOT, "icom_ptt_epy.py")).read()
    io = epy_block_io.extract(src)
    rtty_src = open(os.path.join(ROOT, "rtty_mod_epy.py")).read()
    rtty_io = epy_block_io.extract(rtty_src)
    router_src = open(os.path.join(ROOT, "console_router_epy.py")).read()
    router_io = epy_block_io.extract(router_src)
    demod_src = open(os.path.join(ROOT, "rtty_demod_epy.py")).read()
    demod_io = epy_block_io.extract(demod_src)
    cwdec_src = open(os.path.join(ROOT, "cw_demod_epy.py")).read()
    cwdec_io = epy_block_io.extract(cwdec_src)
    small = dict(maxoutbuf=1024)   # keep audio buffering (and so PTT release delay) short

    blocks = [
        block("samp_rate", "variable", (200, 12), value=48000),
        block("import_glob", "import", (200, 100), imports="import glob"),
        block("serial_port", "variable", (320, 12), value=SERIAL_PORT_EXPR,
              comment="First IC-7300MK2 CI-V port (-if00), else /dev/ttyACM0. "
                      "Or set a fixed path: ls -l /dev/serial/by-id/"),
        block("radio_addr", "variable", (480, 12), value="0xB6",
              comment="MENU > SET > Connectors > CI-V > CI-V Address"),
        block("audio_dev", "variable", (620, 12), value="'plughw:CARD=Device,DEV=0'",
              comment="aplay -L  (MK2 codec shows as C-Media USB Audio Device)"),
        # GUI rows: 0 PTT | status   1 USB MOD | tone Hz   2 tone on | CW WPM
        #           3 RX reverse   4 RTTY RX preview   5 waterfall
        # (text in and out goes through the gr-webserver browser console)
        block("ptt", "variable_qtgui_toggle_button_msg", (16, 120), label="PTT", type="bool",
              value="False", pressed="True", released="False", initPressed="False",
              outputmsgname="value", pressBackgroundColor="red", pressFontColor="white",
              gui_hint="0,0,1,1"),
        block("status_box", "qtgui_edit_box_msg", (900, 300), type="string", value="'RX'",
              label="'Status'", is_pair="False", is_static="False", key="''",
              gui_hint="0,1,1,1"),
        block("usb_mod_level", "variable_qtgui_range", (16, 600), label="USB MOD Level % (-1 = radio's)",
              rangeType="int", value=-1, start=-1, stop=100, step=1,
              widget="counter_slider", gui_hint="1,0,1,1",
              comment="-1 keeps the radio's level. Moving it sets the radio. Adjust "
                      "while the test tone transmits until ALC barely moves."),
        block("tone_freq", "variable_qtgui_range", (16, 360), label="Test tone Hz",
              rangeType="float", value=1500, start=300, stop=2700, step=10,
              widget="counter_slider", gui_hint="1,1,1,1"),
        block("tone_on", "variable_qtgui_check_box", (16, 720), label="Test tone", type="bool",
              value="False", **{"true": "True", "false": "False"}, gui_hint="2,0,1,1"),
        block("cw_wpm", "variable_qtgui_range", (16, 240), label="CW WPM", rangeType="int",
              value=20, start=6, stop=48, step=1, widget="counter_slider",
              gui_hint="2,1,1,1"),
        block("console_in", "zeromq_sub_msg_source", (16, 860),
              address="'tcp://127.0.0.1:50251'", timeout=100, bind="False",
              comment="Text typed in gr-webserver (v2.1, PUB/SUB)."),
        block("console", "epy_block", (420, 900), _source_code=router_src, mode="'CW'"),
        block("console_out", "zeromq_pub_msg_sink", (900, 900),
              address="'tcp://127.0.0.1:50252'", timeout=100, bind="True",
              comment="Lines shown in gr-webserver."),
        block("icom_ptt", "epy_block", (420, 260),
              _source_code=src, port="serial_port", baud=115200, radio_addr="radio_addr",
              lead_ms=50, tail_ms=50, tx_timeout_s=180, cw_wpm="cw_wpm",
              usb_mod_level="usb_mod_level", error_hold_s=5, lib_dir="''"),
        block("rtty_mod", "epy_block", (420, 700),
              _source_code=rtty_src, samp_rate="samp_rate", baud=45.45, mark_hz=2125.0,
              space_hz=2295.0, amplitude=0.3, preamble_s=0.3, postamble_s=0.2,
              release_delay_s=0.5, lib_dir="''", **small),
        block("tone", "analog_sig_source_x", (420, 520), type="float", samp_rate="samp_rate",
              waveform="analog.GR_COS_WAVE", freq="tone_freq", amp="0.3 if tone_on else 0",
              offset=0, phase=0, **small),
        block("audio_sum", "blocks_add_xx", (700, 600), type="float", num_inputs=2, vlen=1,
              **small),
        block("tx_mute", "blocks_mute_xx", (860, 600), type="float", mute="True", **small),
        block("audio_out", "audio_sink", (1040, 600), samp_rate="samp_rate",
              device_name="audio_dev", ok_to_block="True", num_inputs=1),
    ]
    # RTTY receive: the radio's RTTY DECODE screen needs RTTY mode, but we transmit AFSK in LSB-D
    rx_blocks = [
        block("rx_reverse", "variable_qtgui_check_box", (16, 1000), label="RX Reverse",
              type="bool", value="False", **{"true": "True", "false": "False"},
              gui_hint="3,0,1,1"),
        block("audio_in", "audio_source", (16, 1100), samp_rate="samp_rate",
              device_name="audio_dev", ok_to_block="True", num_outputs=1,
              comment="Radio RX audio: SET > Connectors > USB AF/IF Output "
                      "(Output Select AF, AF Output Level, AF SQL)"),
        block("rtty_demod", "epy_block", (420, 1100), _source_code=demod_src,
              samp_rate="samp_rate", baud=45.45, mark_hz=2125.0, space_hz=2295.0,
              reverse="rx_reverse", squelch=0.6, usos="True", line_width=64,
              holdoff_s=0.5, preview_chars=80, lib_dir="''"),
        block("rx_decim", "rational_resampler_xxx", (420, 1260), type="fff", interp=1,
              decim=8, taps="[]", fbw=0),
        block("rx_waterfall", "qtgui_waterfall_sink_x", (700, 1260), type="float",
              name="'RX audio (RTTY: 2125/2295 Hz, CW: pitch)'", fftsize=1024,
              freqhalf="False", fc=0, bw="samp_rate/8", int_min=-110, int_max=-30,
              update_time=0.10, grid="True", legend="True", axislabels="True",
              showports="False", gui_hint="5,0,1,2"),
        block("rx_preview", "qtgui_edit_box_msg", (900, 1100), type="string", value="''",
              label="'RTTY RX'", is_pair="False", is_static="False", key="''",
              gui_hint="4,0,1,2",
              comment="Scrolling preview: the last 80 received RTTY characters as they "
                      "arrive. Whole lines also go to the gr-webserver console."),
    ]
    # CW receive (--with-cw-rx): the radio's own CW DECODE screen is used instead
    cw_rx_blocks = cw_rx_blocks_for(cwdec_src, cwdec_io, "cw_decoder", (420, 1180), (780, 12))
    next(b for b in blocks if b["name"] == "icom_ptt")["states"]["_io_cache"] = repr(tuple(io))
    next(b for b in blocks if b["name"] == "rtty_mod")["states"]["_io_cache"] = repr(tuple(rtty_io))
    next(b for b in blocks if b["name"] == "console")["states"]["_io_cache"] = repr(tuple(router_io))
    next(b for b in rx_blocks if b["name"] == "rtty_demod")["states"]["_io_cache"] = repr(tuple(demod_io))
    rx_connections = [
        ["rtty_demod", "text", "console", "rx_rtty"],
        ["rtty_demod", "preview", "rx_preview", "val"],
        ["icom_ptt", "status", "rtty_demod", "status"],
        ["audio_in", "0", "rtty_demod", "0"],
        ["audio_in", "0", "rx_decim", "0"],
        ["rx_decim", "0", "rx_waterfall", "0"],
    ]
    cw_rx_connections = cw_rx_connections_for("cw_decoder", "audio_in", "icom_ptt", "console")

    fg = {
        "options": {
            "parameters": {"id": "ICOM_station_control", "title": "ICOM Station Control",
                           "generate_options": "qt_gui", "output_language": "python",
                           "run": "True", "run_options": "prompt", "catch_exceptions": "True",
                           "window_size": "(600,300)", "placement": "(0,0)",
                           # GRC's canvas fails on a missing (null) author etc.
                           "author": "", "copyright": "", "description": "",
                           "hier_block_src_path": ".:"},
            "states": {"coordinate": [16, 12], "rotation": 0, "state": "enabled"},
        },
        "blocks": blocks + rx_blocks + (cw_rx_blocks if with_cw_rx else []),
        "connections": [
            ["ptt", "state", "icom_ptt", "ptt"],
            ["console_in", "out", "console", "in"],
            ["console", "cw", "icom_ptt", "cw"],
            ["console", "radio", "icom_ptt", "radio"],
            ["icom_ptt", "info", "console", "info"],
            ["console", "rtty", "rtty_mod", "text"],
            ["console", "display", "console_out", "in"],
            ["icom_ptt", "status", "console", "status"],
            ["rtty_mod", "info", "console", "info"],
            ["icom_ptt", "status", "status_box", "val"],
            ["icom_ptt", "mute", "tx_mute", "set_mute"],
            ["icom_ptt", "status", "rtty_mod", "status"],
            ["rtty_mod", "ptt", "icom_ptt", "ptt"],
            ["tone", "0", "audio_sum", "0"],
            ["rtty_mod", "0", "audio_sum", "1"],
            ["audio_sum", "0", "tx_mute", "0"],
            ["tx_mute", "0", "audio_out", "0"],
        ],
        "metadata": {"file_format": 1, "grc_version": "3.10.12.0"},
    }
    fg["connections"] += rx_connections + (cw_rx_connections if with_cw_rx else [])
    out = os.path.join(ROOT, "ICOM_station_control.grc")
    with open(out, "w") as f:
        yaml.safe_dump(fg, f, sort_keys=False, width=100)
    print("wrote", out)


if __name__ == "__main__":
    main()

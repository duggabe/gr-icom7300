# gr-icom7300

T/R (PTT) switching and CW keying for an Icom IC-7300 / IC-7300MK2 over CI-V on USB,
from Python and GNU Radio 3.10. It writes CI-V directly with pyserial and uses Hamlib
only as a reference.

Intended for digital data, RTTY (AFSK over USB audio, built-in modulator) and Morse code.
Not designed for voice.

## Files

| File | Purpose |
|---|---|
| `icom_civ.py` | CI-V protocol: frames, serial reader thread, PTT, CW keyer, mode, break-in. Also a CLI test tool. No GNU Radio dependency. |
| `civ_controller.py` | T/R sequencing: lead/tail timing, TX watchdog, CW state, audio mute. No GNU Radio dependency. |
| `icom_ptt_epy.py` | Source of the GNU Radio Embedded Python Block (message ports only). |
| `rtty.py` | RTTY modulator (Baudot encoder, phase-continuous AFSK, PTT coordination) and demodulator (mark/space filters, UART, Baudot decode). No GNU Radio dependency. |
| `rtty_mod_epy.py` | Source of the RTTY AFSK Mod Embedded Python Block (float audio out). |
| `rtty_demod_epy.py` | Source of the RTTY Demod Embedded Python Block (float audio in, text lines and a scrolling preview out). |
| `cw_rx.py` | CW decoder: tone filter with AFC, keying detector with squelch, adaptive speed, Morse table. No GNU Radio dependency. |
| `cw_demod_epy.py` | Source of the CW Decoder Embedded Python Block (float audio in, text lines out). Not in the station flowgraph (see "CW receive"). |
| `console_router_epy.py` | Source of the Console Router Embedded Python Block: connects the gr-webserver browser console to CW and RTTY and shows radio status there. |
| `ICOM_station_control.grc` | Station flowgraph: PTT button, WPM and USB MOD Level sliders, status, gr-webserver console for CW and RTTY text, test tone + RTTY → Mute → radio USB audio; radio USB audio → RTTY Demod → console and a scrolling RTTY RX preview, plus a tuning waterfall and RX Reverse checkbox. CW is read on the radio's own CW DECODE screen. |
| `tools/make_grc.py` | Builds `ICOM_station_control.grc` from scratch (overwrites it; `--with-cw-rx` adds the CW Decoder), or with `--update-code [FILE.grc]` copies the current block code into an existing flowgraph and keeps your GRC edits. See "Changing the flowgraph". |
| `tests/` | Tests against a simulated radio, including a pty-based GNU Radio end-to-end test. |

## Radio setup (MENU › SET › Connectors)

- **CI-V Baud Rate:** 115200 (not Auto). **CI-V Address:** MK2 default `B6` (code default); original IC-7300 is `94`.
- **CI-V USB Echo Back:** either setting works.
- **USB SEND / USB Keying (CW/RTTY):** OFF, so only CI-V keys the radio.
- **DATA MOD:** USB. Use USB-D (or LSB-D for RTTY) for audio-based modes.
- Set the USB MOD level so ALC barely moves; control power with RF power.
  RTTY and data are 100% duty cycle, so run reduced power.
- **CW via the radio's keyer:** CW mode with break-in SEMI or FULL. The `cw` CLI command sets both.

## Host setup

```
sudo usermod -aG dialout $USER     # then log out/in
ls -l /dev/serial/by-id/           # MK2: two ports; CI-V is ...IC-7300MK2_<serial>-if00 (ttyACM)
aplay -L | grep CARD=Device        # MK2 codec: C-Media "USB Audio Device" -> plughw:CARD=Device,DEV=0
amixer -c 2 set Speaker 100%       # codec playback at 0 dB; set drive with USB MOD Level instead
amixer -c 2 cset name='Mic Capture Volume' 12     # codec capture at 0 dB (default +23 dB clips)
amixer -c 2 cset name='Auto Gain Control' off     # codec capture AGC pumps between CW elements
```

The codec's capture defaulted to +23 dB with its AGC on. With the radio's USB AF Output
Level at 50%, that clipped 31% of the samples at S5 band noise, so the keying of an S9 CW
signal was flattened and the decoders printed nothing. At 0 dB with AGC off, the same
signal peaks at about 0.13 of full scale with no clipping. Adjust the level with the
radio's AF Output Level rather than the codec gain.

The codec's ALSA **Speaker** control (radio TX audio) defaulted to 38% (-23 dB), too low
to reach ALC even at 100% USB MOD Level. The card number may change between boots or
USB ports (`aplay -l`). Only one program can open the codec at a time, so close any
earlier flowgraph run before starting another.

## Command-line tests (use a dummy load)

```
python3 icom_civ.py --port /dev/serial/by-id/<radio> --debug id      # read CI-V address
python3 icom_civ.py --port ... status
python3 icom_civ.py --port ... tx 1                                    # key 1 s (max 10)
python3 icom_civ.py --port ... rx
python3 icom_civ.py --port ... cw "TEST DE N0CALL" --wpm 20
python3 icom_civ.py --port ... mode USB --data
python3 icom_civ.py --port ... usbmod          # read USB MOD Level; 'usbmod 45' sets it
```

## GNU Radio

Open `ICOM_station_control.grc` from this directory, so the generated block can import
`icom_civ.py`. Otherwise set the block's `lib_dir`. Check the `radio_addr` and `audio_dev`
variables and replace the test tone with your modulator. `serial_port` finds the first
IC-7300MK2 CI-V port (`/dev/serial/by-id/usb-Icom_Inc._IC-7300MK2_*-if00`) when the flowgraph
starts and falls back to `/dev/ttyACM0`. For an original IC-7300, or to pick one radio, set
it to a fixed path from `ls -l /dev/serial/by-id/`.

Block **Icom CI-V PTT**:

- in `ptt`: bool, or the `(name . value)` pair from QT GUI Toggle Button
- in `cw`: text for the radio's keyer; empty text aborts
- out `status`: `RX` / `LEAD` / `TX` / `TAIL` / `CW` / `ERROR: ...`
- out `mute`: connect to a Mute block's `set_mute` in the TX audio path

Sequence: key → confirm TX → `lead_ms` → un-mute → … release → mute → `tail_ms` → unkey.
The watchdog unkeys after `tx_timeout_s`. `stop()` always unkeys.

`cw_wpm` and `usb_mod_level` can be driven by GRC variables (e.g. QT GUI Range). Each is
sent to the radio on start and whenever it changes; `0` / `-1` leaves the radio's
setting alone. The flowgraph's USB MOD Level slider starts at -1, so starting the flowgraph
keeps the radio's level; other programs (e.g. JS8Call) then share the same setting. To set
it, tick **Test tone**, press PTT and move the slider until ALC barely moves; the radio
keeps that level after the flowgraph stops.

## RTTY

Block **RTTY AFSK Mod**: 45.45 baud, 170 Hz shift, 1.5 stop bits, Baudot (characters common
to ITA2 and US-TTY: letters, digits, space and `- ? : ( ) . , /`; others are skipped).

- The radio must be in **LSB-D**. `/rtty` in the console (or starting the flowgraph in RTTY
  mode) sets it: LSB with DATA on, FIL2, and Twin PBT at the top of its range. The console
  shows `* Radio: LSB-D mode, FIL2, passband shifted up (Twin PBT).` (Without the
  flowgraph: `icom_civ.py ... mode LSB --data`, which leaves the filter and PBT alone.)
- Why FIL2 with the shift: measured on an IC-7300MK2 from the noise in its USB receive
  audio, the SSB-D filters are FIL1 3.0 kHz, FIL2 1.2 kHz and FIL3 500 Hz, and with PBT
  centred FIL2 passes about 750-2200 Hz (centre about 1500 Hz), so 2295 Hz is about 20 dB
  down. PBT at the top of its range (the radio reads back 250) moves it to about
  1350-2750 Hz: both tones on the flat part, and adjacent stations still kept out. That is
  as far as it goes, so the centre (about 2030 Hz) is a little below 2210 Hz. The radio keeps
  the PBT setting per mode and filter, so CW FIL3 is unaffected. Holding TWIN PBT CLR on the
  radio re-centres it until the next `/rtty`.
  Audio mark 2125 / space 2295 Hz then gives mark on the higher RF frequency, the normal
  sense. For USB-D, swap them. To receive a station listed by its mark frequency, set the
  dial 2.125 kHz above it.
- Type in the gr-webserver console (mode RTTY) and press Enter. The modulator requests PTT, waits for the PTT
  block to report TX, sends mark idle + LTRS, the text on its own line, a mark tail, then
  releases PTT after `release_delay_s` (covers about 0.4 s of audio buffering).
- Text entered while sending is appended to the same transmission. An empty line aborts.
- If you hold PTT yourself, the modulator sends without keying or releasing.
- The RTTY amplitude (0.3) matches the test tone, so the USB MOD Level set with the tone
  carries over.

### Receive

Block **RTTY Demod** decodes the radio's USB audio (an Audio Source on the same codec). The
radio's own RTTY DECODE screen works only in RTTY mode, and we transmit AFSK in LSB-D, so
RTTY is decoded in the flowgraph. There are two outputs:

- **RTTY RX** box in the flowgraph window (QT GUI Message Edit Box): a scrolling preview
  of the last 80 received characters, updated as each one arrives, with line breaks shown
  as spaces. Read along here while listening.
- **gr-webserver console** (mode RTTY): whole lines, when a line ends, reaches 64 characters,
  or after 2 s without new characters.

- Radio: LSB-D, and SET > Connectors > USB AF/IF Output > Output Select **AF**. AF Output
  Level sets the level into the codec; AF SQL OFF (open) passes audio regardless of squelch.
- Tune with the waterfall (0–3 kHz) so the two tones sit on 2125 and 2295 Hz. Mistuning up
  to about ±25 Hz still decodes. If the text is garbage with the tones in place, tick
  **RX Reverse**.
- Method: mix to the 2210 Hz centre, low-pass ±300 Hz, decimate to 2 kHz; mark and space
  detectors each average one bit (matched filter); the decision (m − s)/(m + s) does not
  depend on signal level, so no AGC is needed. The UART starts on a mark-to-space edge and
  samples each bit at the detector peak.
- `squelch` (default 0.6) is the minimum mean decision strength over a character: clean
  signals give about 0.9 and noise about 0.4, so noise produces no garbage text. Set 0 to
  print everything.
- Figures use US-TTY (`$ ! ' " # & ;` as well as the transmit set); unshift on space is on.
- Decoding pauses while the radio transmits, and for `holdoff_s` (0.5 s) afterwards.
- In tests it copies text error-free at about +2 dB SNR (3 kHz bandwidth) and runs about
  150× faster than real time.

## CW receive

The flowgraph uses the radio's own CW decoder (next section), which shows each character as it
arrives. Block **CW Decoder** (`python3 tools/make_grc.py --with-cw-rx` only) decodes the radio's USB audio in CW mode and sends each received line
to the console (shown in console mode CW, `/cw`).

- Radio: CW mode, USB AF/IF Output as for RTTY receive. Set the flowgraph's `cw_pitch`
  variable to the radio's CW Pitch (600 Hz default); AFC follows the strongest tone within
  150 Hz of it, so zero-beating isn't critical.
- Speed: starts from the CW WPM slider and adapts to the sender (5–60 WPM) by sorting recent
  marks into dots and dashes. The first character or two can be wrong while it locks on.
  Letter and word gaps are learned from the sender, so Farnsworth spacing works.
- Squelch (`squelch`, default 6.5): over the last 2 s, the ratio of the key-down envelope
  (99th percentile) to the gap envelope (20th) must exceed it. Noise alone gives 3.8–5.8, so
  band noise prints nothing; 20 ms of signal raises it, so a new transmission's first
  element is caught.
- Prosigns print as `<AR>`, `<SK>`, `<KN>`, `<BK>`, `<HH>`; unknown patterns as `*`.
- Decoding pauses while the radio transmits. Speed and levels are kept, so the other
  station's reply decodes from its first character.
- In tests: clean copy at 13–50 WPM, ±130 Hz off pitch, 15% timing jitter, 6 dB fades, and
  about 4 dB SNR (500 Hz bandwidth); runs about 60× faster than real time.

### The radio's own CW decoder

The IC-7300MK2 has a built-in CW DECODE screen (Advanced manual, p. 2-12). It can't be
opened over CI-V, and its decoded text can't be read back, so `/cw` prepares the radio and
the screen is opened by hand:

1. Start the flowgraph (CW is the default mode) or type `/cw`. The Console Router sends `CW DECODE` to the Icom CI-V PTT block (`radio`
   input), which:
   - sets CW mode (CW-R is kept) with FIL3, the narrowest filter, which best suppresses
     adjacent stations (change it on the radio's FIL key if needed);
   - sets "CW [KEYER/DECODE] Key" in the MENU screen's own settings (MENU SET; CI-V item
     0264) to `DECODE`, so touching
     [KEYER/DECODE] opens the CW DECODE screen directly instead of the Select screen.
   The console then shows `* Radio: CW mode, FIL3. Touch MENU, then KEYER/DECODE, ...`.
2. On the radio, touch MENU › KEYER/DECODE. Decoded text appears on the radio's display.
   Its ADJ keys set threshold, filter (AUTO follows the strongest signal) and speed.

Notes:
- The setting is refused while transmitting (`* ERROR: radio setup ignored: transmitting`).
- `/rtty` switches the radio back to LSB-D for RTTY (see "RTTY").
- The 0264 change stays after the flowgraph stops. To get the Select screen back, set
  "CW [KEYER/DECODE] Key" to `Select screen` (this radio's setting before the change).
- Verified 2026-11-12: starting the flowgraph sets the radio to CW, and MENU › KEYER/DECODE
  opens CW DECODE, which decoded a live station.

## Text console (gr-webserver)

Text in and out goes through [gr-webserver](https://github.com/duggabe/gr-webserver), a
terminal-style browser page, instead of QT GUI Message Edit Boxes. The flowgraph uses gr-webserver
v2.1 (ZMQ PUB/SUB): a ZMQ SUB Message Source on `tcp://127.0.0.1:50251` (bind off) feeds the
**Console Router**, and a ZMQ PUB Message Sink on `tcp://127.0.0.1:50252` (bind on) carries its
display lines back.

1. Start gr-webserver in its own terminal: `cd ~/gr-webserver && node index.js`. A browser
   tab opens.
2. Start the flowgraph. The console shows `Mode CW. Type /help for commands.`, and the radio is set up for its CW DECODE screen as `/cw` does
3. Type a line and press Enter. It goes out in the current mode.

| Console input | Action |
|---|---|
| text | send as RTTY or CW (current mode); not sent in USB or JS8 mode |
| `/rtty`, `/cw` | switch mode (starts in the block's `mode` parameter, default CW); `/cw` also sets the radio up for its CW DECODE screen, `/rtty` puts it in LSB-D; both are refused while transmitting |
| `/usb` | put the radio back in USB for voice on its microphone: DATA off, FIL2 (the SSB filter set) set to 2.4 kHz, Icom's standard, and Twin PBT centred. Typed text is not sent in USB mode (`* USB mode: text is not sent. Type /cw or /rtty.`); `/cw` or `/rtty` switches back. The block's `mode` can also be `'USB'` at start. Refused while transmitting |
| `/js8` | ready the radio for JS8Call: USB-D, FIL1 (3.0 kHz) and Twin PBT centred, so the whole JS8 passband is heard after `/rtty` left SSB-D on FIL2 with the PBT shifted up. Then close the flowgraph and start JS8Call; the two can't share the CI-V port or the USB audio. Typed text is not sent in JS8 mode. The block's `mode` can also be `'JS8'`. Refused while transmitting |
| `/stop` or an empty line | abort the CW or RTTY transmission in progress |
| `/help` | list the commands |

Received RTTY lines appear as they are in mode RTTY (`/rtty`). CW is read on the radio's CW
DECODE screen (with a `--with-cw-rx` flowgraph, the CW Decoder's lines appear in mode CW).
The router's own lines start with `* `: errors from the PTT block, radio setup notices, and
RTTY notices such as skipped characters. Radio state changes (`TX`, `TX (CW keyer)`, `RX`)
are sent as `TRACE: TX` etc.; gr-webserver shows lines starting with `TRACE: ` on its /trace
page (localhost:50250/trace) with a timestamp, not on the console. A received line
appears when it ends, reaches 64 characters, or after 2 s without new characters. gr-webserver keeps
the last 20 lines. Its one-byte length field
limits a line to 255 ASCII characters.

## JS8Call alongside the flowgraph

[JS8Call](https://github.com/JS8Call-improved/JS8Call-improved) can use the same radio, but
not at the same time as the flowgraph: each needs the CI-V port and the radio's USB audio.

1. In the console, type `/js8`. The radio goes to USB-D, FIL1 (3.0 kHz) with Twin PBT
   centred, so the whole JS8 passband is heard even after `/rtty` left SSB-D on FIL2 with
   the PBT shifted up.
2. Close the flowgraph.
3. Start JS8Call with Qt's PulseAudio backend (PipeWire provides it):
   ```
   QT_AUDIO_BACKEND=pulseaudio ./JS8Call-v3.0.3-x86_64.AppImage
   ```
   In its settings choose rig **Icom IC-7300MK2**, PTT **CAT**, mode **Data/Pkt**, Split
   Operation **Fake It** (Hamlib can't read the IC-7300's VFO: "rig_get_vfo: no get_vfo"),
   **Tx delay 0.5 s**, and the radio's codec ("USB Audio Device") for audio in and out.
4. Quit JS8Call fully before starting the flowgraph again.

Levels:

- JS8Call goes through PipeWire; the flowgraph opens `plughw:CARD=Device` directly, so
  PipeWire's volume for the codec output affects JS8Call only. Leave the codec capture at
  0 dB (Host setup); in PipeWire that is 0.42 on "USB Audio Device Mono".
- Receive: aim for about 30 dB on JS8Call's input meter on band noise; adjust with the
  radio's AF Output Level.
- Transmit: the flowgraph sends at 0.3 of full scale (about -10.5 dB). Put the same
  -10.5 dB in PipeWire's volume for the codec output and leave JS8Call's **Pwr** at the top
  (0 dB); then the same USB MOD Level suits both. `wpctl status` lists the output
  ("USB Audio Device Digital Stereo"); `wpctl set-volume <id> 0.668` sets -10.5 dB
  (wpctl's scale is cubic). Don't use **Pwr** for the -10.5 dB: JS8Call applies it as a
  stream volume just after each transmission starts.
- Tx delay: with the default 0.2 s, ALC jumps at every key-up, before the audio starts,
  and settles within about half a second. 0.5 s lets the radio settle first.
- The flowgraph's USB MOD Level slider starts at -1, so it keeps the radio's level.
- At low RF power the IC-7300's ALC meter reads several bars even with no audio, because
  the radio holds power down through the ALC; judge drive at higher power, into a dummy
  load.
- Make the computer's own sound card PipeWire's default output, so desktop sounds don't
  go to the radio's TX audio or hold the codec busy.

## Tests

```
python3 -m unittest discover -s tests -v
```

## Hardware status

Verified on an IC-7300MK2 (2026-11-10): CI-V address `B6` on port `-if00`; `-if02` does
not answer CI-V; echo back off; audio codec is C-Media `CARD=Device`; ID and PTT status
reads work; CI-V PTT keys and unkeys with confirmed TX/RX; the CW keyer (CW mode, semi
break-in, speed) sends cleanly, and text over 30 characters sent as back-to-back chunks
has no gap. USB MOD Level is SET-menu item `1A 05 0081` on the MK2 (level 0–255,
radio shows floor(level×100/255) %); read and write verified. The flowgraph's TX
audio reaches the radio and the USB MOD Level slider changes ALC while transmitting.
Sidetone: SET > CW-KEY Set, items `0218` (level) and `0219` (limit to AF gain).

RTTY: the modulator keys the radio, sends, and unkeys automatically (verified on the radio).
gr-webserver console (2026-11-11): RTTY and CW typed in the browser console were sent, and
the radio unkeyed afterwards.
2026-11-13: RTTY receive decoded live contest stations to clear text on the console, and
the RTTY RX preview box scrolled with them; `/rtty` switched the radio to LSB-D; `/stop`
aborted an RTTY transmission (into a dummy load, 2 W); TX/RX state changes appeared on
gr-webserver's /trace page. A separate receiver (an RTL-SDR RTTY flowgraph on another
computer) decoded our transmitted RTTY correctly over the air (into a dummy load, 2 W).
2026-12-13: `/usb` set the radio to USB, DATA off, FIL2 at 2.4 kHz with Twin PBT centred;
`/js8` set USB-D, FIL1 with Twin PBT centred, and JS8Call (run after closing the
flowgraph) completed a QSO on 20 m; the USB MOD Level slider at -1 left the radio's level
unchanged.

## Changing the flowgraph

Once you edit the flowgraph in GRC, the saved `.grc` is the master copy. Don't run
`tools/make_grc.py` without options after that: it rebuilds the flowgraph from scratch.

| You changed | Do this |
|---|---|
| The flowgraph in GRC | Save in GRC. Nothing else. |
| `icom_civ.py`, `civ_controller.py`, `rtty.py` | Nothing. They are imported at run time. |
| `icom_ptt_epy.py` or `rtty_mod_epy.py` | Close the flowgraph in GRC, run `python3 tools/make_grc.py --update-code` (or `--update-code my_flowgraph.grc`), reopen in GRC. |

`--update-code` finds the blocks by their code ("Icom CI-V PTT", "RTTY AFSK Mod"), so renamed
blocks and copies in other flowgraphs work too. Parameter values set in GRC are kept; the
previous file is saved as `FILE.grc.bak`. Commit the `.grc` before regenerating, so
`git checkout ICOM_station_control.grc` can undo anything.

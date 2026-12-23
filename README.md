# gr-icom7300

The `ICOM_station_control` flowgraph handles CW, RTTY, and SSB, and coordinates with JS8Call. It uses a single USB cable for CI-V control and USB audio. All settings are the same in all modes. The flowgraph handles CW transmission, RTTY transmit and receive, mode control, and filter selection. CW is decoded twice at the same time: by the radio, on its CW DECODE screen, and by the flowgraph's software decoder, on the gr-webserver console.

Although the current program is tied to an ICOM-7300MK2, it uses values from Hamlib and should be easy to convert to another radio. JS8Call allows selection of rigs from Hamlib directly.

## Radio setup

The following settings are made in MENU › SET › Connectors:

- **CI-V Baud Rate:** 115200 (not Auto). **CI-V Address:** MK2 default `B6` (code default); original IC-7300 is `94`.
- **CI-V USB Echo Back:** either setting works.
- **USB SEND / USB Keying (CW/RTTY):** OFF, so only CI-V keys the radio.
- **DATA MOD:** USB. Use USB-D (or LSB-D for RTTY) for audio-based modes.
- **USB MOD level:** set so ALC barely moves; control power with RF power. RTTY and data are 100% duty cycle, so run reduced power.
- **CW via the radio's keyer:** CW mode with break-in SEMI or FULL. The `/cw` command sets both.

## Host setup

### Software

On Ubuntu 24.04, Linux Mint 22 or Debian 12 and later:

    sudo apt install gnuradio python3-serial python3-yaml git
    git clone https://github.com/duggabe/gr-icom7300.git
    cd gr-icom7300
    grcc -o . ICOM_station_control.grc     # makes ICOM_station_control.py (not in the repo)

GNU Radio 3.10 includes the Qt GUI and ZeroMQ blocks the flowgraph uses. `python3-serial` (pyserial) opens the CI-V port; `python3-yaml` is used by `tools/make_grc.py`. Run `grcc` again after any change to the `.grc`, or open the flowgraph in GRC and press F6, which also regenerates it. The text console, gr-webserver, is installed separately (see "Text console").

### Serial port

    sudo usermod -aG dialout $USER     # then log out and back in
    ls -l /dev/serial/by-id/           # MK2: two ports; CI-V is ...IC-7300MK2_<serial>-if00 (ttyACM)

The flowgraph finds the `-if00` port by name at run time, whatever the radio's serial number. You can also give the radio's ports and the codec fixed permissions with a udev rule matching their USB IDs (`lsusb`), instead of using `dialout`.

### Audio codec

    aplay -L | grep CARD=Device                          # MK2 codec: C-Media "USB Audio Device" -> plughw:CARD=Device,DEV=0
    amixer -c Device set Speaker 100%                    # playback at 0 dB; set drive with USB MOD Level instead
    amixer -c Device cset name='Mic Capture Volume' 12   # capture at 0 dB (default +23 dB clips)
    amixer -c Device cset name='Auto Gain Control' off   # capture AGC pumps between CW elements

`-c Device` finds the codec by name; its card number can change between boots and USB ports.

The codec's capture defaulted to +23 dB with its AGC on. With the radio's USB AF Output Level at 50%, that clipped 31% of the samples at S5 band noise, so the keying of an S9 CW signal was flattened and the decoders printed nothing. At 0 dB with AGC off, the same signal peaks at about 0.13 of full scale with no clipping. Adjust the level with the radio's AF Output Level rather than the codec gain.

The codec's ALSA **Speaker** control (radio TX audio) defaulted to 38% (−23 dB), too low to reach ALC even at 100% USB MOD Level.

**PipeWire.** On current desktops, PipeWire's session manager (WirePlumber) restores its own saved volumes at boot and whenever a program opens the codec, which can undo the `amixer` settings. Check them with `amixer -c Device` after a reboot, and after running JS8Call. To make the capture level stick, set it through PipeWire as well: in `wpctl status`, find the line *USB Audio Device Mono* under **Sources**; the number before it is the ID (59 on the author's PC; it can differ, and can change after a reboot). Then run `wpctl set-volume <id> 0.42`, which is 0 dB. WirePlumber remembers it.

**"Device or resource busy".** Only one program can open the codec at a time. If the flowgraph can't open it, look for:

- an earlier flowgraph run that's still open;
- JS8Call, or another program using sound through PipeWire;
- the desktop's Sound settings with its input level meter showing.

Don't make the codec the system's default sound output or input, or system sounds or recording programs may take it.

## Operation

### Text console

Text I/O goes through [gr-webserver](https://github.com/duggabe/gr-webserver), a terminal-style browser page, instead of using a QT GUI Message Edit box. Follow the instructions in [Installation](https://github.com/duggabe/gr-webserver#installation) and [Operation](https://github.com/duggabe/gr-webserver#operation) to start it.

Once gr-webserver is started, a new browser tab (or page) will open. The following commands will be sent to the ICOM_station_control flowgraph.

| Console input | Action |
|----|----|
| text | send as RTTY or CW (current mode); not sent in USB or JS8 mode |
| `/rtty`, `/cw` | switch mode (starts in the block's `mode` parameter, default CW); `/cw` also sets the radio up for its CW DECODE screen, `/rtty` puts it in LSB-D; both are refused while transmitting |
| `/usb` | put the radio back in USB for voice on its microphone: DATA off, FIL2 (the SSB filter set) set to 2.4 kHz, Icom's standard, and Twin PBT centered. Typed text is not sent in USB mode (`* USB mode: text is not sent. Type /cw or /rtty.`); `/cw` or `/rtty` switches back. The block's `mode` can also be `'USB'` at start. Refused while transmitting |
| `/js8` | ready the radio for JS8Call: USB-D, FIL1 (3.0 kHz) and Twin PBT centered, so the whole JS8 passband is heard after `/rtty` left SSB-D on FIL2 with the PBT shifted up. Then close the flowgraph and start JS8Call; the two can't share the CI-V port or the USB audio. Typed text is not sent in JS8 mode. The block's `mode` can also be `'JS8'`. Refused while transmitting |
| `/stop` or an empty line | abort the CW or RTTY transmission in progress |
| `/help` | list the commands |

In CW or RTTY modes, entered (outgoing) text is shown in the scrolling message area preceded by a "\>". Received RTTY lines appear in the scrolling message area preceded by a "\<". A received line appears when it ends, reaches 64 characters, or after 2 seconds without new characters. gr-webserver keeps the last 20 lines. Its one-byte length field limits a line to 255 ASCII characters. Received CW lines from the flowgraph's software decoder appear the same way, while the radio shows its own decode on its CW DECODE screen (see "CW receive"). The router's own messages start with `*`: errors from the PTT block, radio setup notices, and RTTY notices such as skipped characters.

Radio state changes (`TX`, `TX (CW keyer)`, `RX`) are sent as `TRACE: TX` etc. gr-webserver shows those lines on its `/trace` page (localhost:50250/trace) with a timestamp, not on the console. The /trace page is in chronological order but does not auto refresh. The user must do a manual refresh to update the page.

### GNU Radio

1.  Open a new terminal tab or window.
2.  Enter `cd ~/gr-icom7300`
3.  Enter `python3 ICOM_station_control.py`

The "ICOM_station_control" GUI will open.

`cw_wpm` and `usb_mod_level` can be adjusted QT GUI Range variables. Each is sent to the radio on start and whenever it changes; `0` / `-1` leaves the radio's setting alone. The flowgraph's USB MOD Level slider starts at -1, so starting the flowgraph keeps the radio's level; other programs (e.g. JS8Call) then share the same setting. To set it, tick **Test tone**, press PTT and move the slider until ALC barely moves; the radio keeps that level after the flowgraph stops.

The keying sequence is: key → confirm TX → `lead_ms` → un-mute → … release → mute → `tail_ms` → unkey. The watchdog unkeys after `tx_timeout_s`. `/stop` always unkeys.

### RTTY

Block **RTTY AFSK Mod**: 45.45 baud, 170 Hz shift, 1.5 stop bits, Baudot (characters common to ITA2 and US-TTY: letters, digits, space and `- ? : ( ) . , /`; others are skipped).

- The radio must be in **LSB-D**. `/rtty` in the console (or starting the flowgraph in RTTY mode) sets it: LSB with DATA on, FIL2, and Twin PBT at the top of its range. The console shows `* Radio: LSB-D mode, FIL2, passband shifted up (Twin PBT).` (Without the flowgraph: `icom_civ.py ... mode LSB --data`, which leaves the filter and PBT alone.)
- Why FIL2 with the shift: measured on an IC-7300MK2 from the noise in its USB receive audio, the SSB-D filters are FIL1 3.0 kHz, FIL2 1.2 kHz and FIL3 500 Hz, and with PBT centered FIL2 passes about 750-2200 Hz (centre about 1500 Hz), so 2295 Hz is about 20 dB down. PBT at the top of its range (the radio reads back 250) moves it to about 1350-2750 Hz: both tones on the flat part, and adjacent stations still kept out. That is as far as it goes, so the centre (about 2030 Hz) is a little below 2210 Hz. The radio keeps the PBT setting per mode and filter, so CW FIL3 is unaffected. Holding TWIN PBT CLR on the radio re-centres it until the next `/rtty`. Audio mark 2125 / space 2295 Hz then gives mark on the higher RF frequency, the normal sense. For USB-D, swap them. To receive a station listed by its mark frequency, set the dial 2.125 kHz above it.
- Type in the gr-webserver console (mode RTTY) and press Enter. The modulator requests PTT, waits for the PTT block to report TX, sends mark idle + LTRS, the text on its own line, a mark tail, then releases PTT after `release_delay_s` (covers about 0.4 s of audio buffering).
- Text entered while sending is appended to the same transmission. An empty line aborts.
- If you hold PTT yourself, the modulator sends without keying or releasing.
- The RTTY amplitude (0.3) matches the test tone, so the USB MOD Level set with the tone applies to both.

Block **RTTY Demod** decodes the radio's USB audio (an Audio Source on the same codec). The radio's own RTTY DECODE screen works only in RTTY mode, and we transmit AFSK in LSB-D, so RTTY needs to be decoded in the flowgraph. There are two outputs:

- **RTTY RX** box in the flowgraph window (QT GUI Message Edit Box): a scrolling preview of the last 80 received characters, updated as each one arrives, with line breaks shown as spaces. Read along here while listening.
- **gr-webserver console** (mode RTTY): whole lines, when a line ends, reaches 64 characters, or after 2 s without new characters.
- Radio: LSB-D, and SET \> Connectors \> USB AF/IF Output \> Output Select **AF**. AF Output Level sets the level into the codec; AF SQL OFF (open) passes audio regardless of squelch.
- Tune with the waterfall (0–3 kHz) so the two tones sit on 2125 and 2295 Hz. Mistuning up to about ±25 Hz still decodes. If the text is garbage with the tones in place, tick **RX Reverse**.
- Method: mix to the 2210 Hz centre, low-pass ±300 Hz, decimate to 2 kHz; mark and space detectors each average one bit (matched filter); the decision (m − s)/(m + s) does not depend on signal level, so no AGC is needed. The UART starts on a mark-to-space edge and samples each bit at the detector peak.
- `squelch` (default 0.6) is the minimum mean decision strength over a character: clean signals give about 0.9 and noise about 0.4, so noise produces no garbage text. Set 0 to print everything.
- Figures use US-TTY (`$ ! ' " # & ;` as well as the transmit set); unshift on space is on.
- Decoding pauses while the radio transmits, and for `holdoff_s` (0.5 s) afterwards.
- In tests it copies text error-free at about +2 dB SNR (3 kHz bandwidth) and runs about 150× faster than real time.

### CW receive

Two decoders work on the same signal at the same time: the radio's, on its CW DECODE screen, and the flowgraph's software decoder, on the gr-webserver console. The radio shows each character as it arrives; the console shows whole lines (when a line reaches 64 characters, or after 2 seconds without new characters). Read whichever suits you. On the air, both copied well up to about 30 WPM; above that, poorly spaced hand-sent code defeats both.

#### The radio's own CW decoder

The IC-7300MK2 has a built-in CW DECODE screen (Advanced manual, p. 2-12). It can't be opened over CI-V, and its decoded text can't be read back, so `/cw` prepares the radio. Then the radio's screen is opened by hand:

1.  Start the flowgraph (CW is the default mode) or type `/cw`. The Console Router sends `CW DECODE` to the Icom CI-V PTT block (`radio` input), which:
    - sets CW mode (CW-R is kept) with FIL3, the narrowest filter, which best suppresses adjacent stations (change it on the radio's FIL key if needed);
    - sets "CW \[KEYER/DECODE\] Key" in the MENU screen's own settings (MENU SET; CI-V item 0264) to `DECODE`, so touching \[KEYER/DECODE\] opens the CW DECODE screen directly instead of the Select screen. The console then shows `* Radio: CW mode, FIL3. Touch MENU, then KEYER/DECODE, ...`.
2.  On the radio, touch MENU › KEYER/DECODE. Decoded text appears on the radio's display. Its ADJ keys set threshold, filter (AUTO follows the strongest signal) and speed.

#### The flowgraph's software decoder

The flowgraph block **CW Decoder** decodes the radio's USB audio and sends each received line to the gr-webserver console while the console is in CW mode (`/cw`, the default). It doesn't affect the radio's CW DECODE screen; both work at once. It is part of the station flowgraph. To add it to another flowgraph, keeping its layout: close the flowgraph in GRC, run `python3 tools/make_grc.py --add-cw-rx` (or `--add-cw-rx my_flowgraph.grc`), then reopen it. This adds the **CW Decoder** block, a `cw_pitch` variable and a **CW squelch** slider, and connects the Audio Source, the Icom CI-V PTT status and the Console Router's `rx_cw` input. Running it again changes nothing, except that a decoder added by an earlier version gets the squelch slider (then run `--update-code` too). To build a flowgraph from scratch, `python3 tools/make_grc.py --with-cw-rx` includes it (without the option, it's left out); either way it overwrites `ICOM_station_control.grc`.

- Radio: CW mode, USB AF/IF Output as for RTTY receive. Set the flowgraph's `cw_pitch` variable to the radio's CW Pitch (600 Hz default); AFC follows the strongest tone within 150 Hz of it, so zero-beating isn't critical.
- Speed: starts from the CW WPM slider and adapts to the sender (5–60 WPM) by sorting recent marks into dots and dashes. The first character or two can be wrong while it locks on. Letter and word gaps are learned from the sender, so Farnsworth spacing works.
- Squelch (**CW squelch** slider, default 8.0; it can be changed while the flowgraph runs): over the last 2 s, the ratio of the key-down envelope (99th percentile) to the gap envelope (20th) must exceed it. Steady noise gives 3.8–5.8, but real band noise (static crashes, fading) goes higher; on the air, 8.0 cut down the noise printed. Raise it if noise prints, lower it if weak signals are missed. 20 ms of signal raises the ratio, so a new transmission's first element is caught.
- Prosigns print as `<AR>`, `<SK>`, `<KN>`, `<BK>`, `<HH>`; unknown patterns as `*`.
- Decoding pauses while the radio transmits. Speed and levels are kept, so the other station's reply decodes from its first character.
- In tests: clean copy at 13–50 WPM, ±130 Hz off pitch, 15% timing jitter, 6 dB fades, and about 4 dB SNR (500 Hz bandwidth); runs about 60× faster than real time.

## JS8Call coordinated with the flowgraph

[JS8Call](https://github.com/JS8Call-improved/JS8Call-improved) can use the same radio, but not at the same time as the ICOM_station_control flowgraph: each needs the CI-V port and the radio's USB audio.

1.  In the console, type `/js8`. The radio goes to USB-D, FIL1 (3.0 kHz) with Twin PBT centered, so the whole JS8 passband is heard.
2.  Close the flowgraph.
3.  Change directory to the one containing JS8Call's AppImage
4.  Start JS8Call with Qt's PulseAudio backend (PipeWire provides it):

    ```
    QT_AUDIO_BACKEND=pulseaudio ./JS8Call-v3.0.3-x86_64.AppImage
    ```

    In its settings choose rig **Icom IC-7300MK2**, PTT **CAT**, mode **Data/Pkt**, Split Operation **Fake It** (Hamlib can't read the IC-7300's VFO: "rig_get_vfo: no get_vfo"), **Tx delay 0.5 s**, and the radio's codec ("USB Audio Device") for audio in and out.
5.  Quit JS8Call fully before starting the flowgraph again by clicking on File -\> Exit.

Levels:

*Both directions*

- JS8Call goes through PipeWire, while the flowgraph opens `plughw:CARD=Device` directly. PipeWire's volume for the codec therefore affects JS8Call only.
- Leave the codec capture at 0 dB (see Host setup); in PipeWire that's 0.42 on "USB Audio Device Mono".
- Keep the codec from being PipeWire's default output or input (see Host setup).

*Receive*

- Aim for about 30 dB on JS8Call's input meter on band noise.
- Adjust it with the radio's AF Output Level (MENU › SET › Connectors › USB AF/IF Output › AF Output Level). The flowgraph's RTTY and CW decoders use the same setting. If JS8Call needs a very different level from the decoders, change it when you switch between them.

*Transmit*

- The flowgraph's RTTY audio and test tone are at 0.3 of full scale (about −10.5 dB). Give JS8Call the same level, so one USB MOD Level suits both:
  - Set PipeWire's volume for the codec output to −10.5 dB. In `wpctl status`, find the line *USB Audio Device Digital Stereo* under **Sinks**; the number before it is the ID (58 on the author's PC; it can differ, and can change after a reboot). Then run `wpctl set-volume <id> 0.668`. wpctl's scale is cubic, and 0.668³ ≈ 0.3.
  - Leave JS8Call's **Pwr** at the top (0 dB). Don't use **Pwr** for the −10.5 dB: JS8Call applies it as a stream volume just after each transmission starts.
- **Tx delay 0.5 s.** With the default 0.2 s, ALC jumps at every key-up, before the audio starts. The radio settles within about half a second, so 0.5 s lets it settle first.
- The flowgraph's USB MOD Level slider starts at −1, so starting the flowgraph keeps the level you set for JS8Call.
- At low RF power the IC-7300's ALC meter reads several bars even with no audio, because the radio holds power down through the ALC. Judge drive at higher power, into a dummy load.

## Files

| File | Purpose |
|----|----|
| `icom_civ.py` | CI-V protocol: frames, serial reader thread, PTT, CW keyer, mode, break-in. Also a CLI test tool. No GNU Radio dependency. |
| `civ_controller.py` | T/R sequencing: lead/tail timing, TX watchdog, CW state, audio mute. No GNU Radio dependency. |
| `icom_ptt_epy.py` | Source of the GNU Radio Embedded Python Block (message ports only). |
| `rtty.py` | RTTY modulator (Baudot encoder, phase-continuous AFSK, PTT coordination) and demodulator (mark/space filters, UART, Baudot decode). No GNU Radio dependency. |
| `rtty_mod_epy.py` | Source of the RTTY AFSK Mod Embedded Python Block (float audio out). |
| `rtty_demod_epy.py` | Source of the RTTY Demod Embedded Python Block (float audio in, text lines and a scrolling preview out). |
| `cw_rx.py` | CW decoder: tone filter with AFC, keying detector with squelch, adaptive speed, Morse table. No GNU Radio dependency. |
| `cw_demod_epy.py` | Source of the CW Decoder Embedded Python Block (float audio in, text lines out); see "CW receive". |
| `console_router_epy.py` | Source of the Console Router Embedded Python Block: connects the gr-webserver browser console to CW and RTTY and shows radio status there. |
| `ICOM_station_control.grc` | Station flowgraph: PTT button, WPM, USB MOD Level and CW squelch sliders, status, gr-webserver console for CW and RTTY text, test tone + RTTY → Mute → radio USB audio; radio USB audio → RTTY Demod → console and a scrolling RTTY RX preview, plus a tuning waterfall and RX Reverse checkbox; radio USB audio → CW Decoder → console, while the radio's own CW DECODE screen decodes at the same time. |
| `tools/make_grc.py` | Builds `ICOM_station_control.grc` from scratch (overwrites it; `--with-cw-rx` adds the CW Decoder). With `--update-code [FILE.grc]` it copies the current block code into an existing flowgraph; with `--add-cw-rx [FILE.grc]` it adds the CW Decoder to one. Both keep your GRC edits. See "Changing the flowgraph". |
| `tests/` | Tests against a simulated radio, including a pty-based GNU Radio end-to-end test. |

## Tests

### Local Unit Tests

    python3 -m unittest discover -s tests -v

### Command-line tests (Over the Air: use a dummy load)

    python3 icom_civ.py --port /dev/serial/by-id/<radio> --debug id      # read CI-V address
    python3 icom_civ.py --port ... status
    python3 icom_civ.py --port ... tx 1                                    # key 1 s (max 10)
    python3 icom_civ.py --port ... rx
    python3 icom_civ.py --port ... cw "TEST DE N0CALL" --wpm 20
    python3 icom_civ.py --port ... mode USB --data
    python3 icom_civ.py --port ... usbmod          # read USB MOD Level; 'usbmod 45' sets it

## Hardware status

Verified on an IC-7300MK2 (2026-11-10): CI-V address `B6` on port `-if00`; `-if02` does not answer CI-V; echo back off; audio codec is C-Media `CARD=Device`; ID and PTT status reads work; CI-V PTT keys and unkeys with confirmed TX/RX; the CW keyer (CW mode, semi break-in, speed) sends cleanly, and text over 30 characters sent as back-to-back chunks has no gap. USB MOD Level is SET-menu item `1A 05 0081` on the MK2 (level 0–255, radio shows floor(level×100/255) %); read and write verified. The flowgraph's TX audio reaches the radio and the USB MOD Level slider changes ALC while transmitting. Sidetone: SET \> CW-KEY Set, items `0218` (level) and `0219` (limit to AF gain).

RTTY: the modulator keys the radio, sends, and unkeys automatically (verified on the radio). gr-webserver console (2026-11-11): RTTY and CW typed in the browser console were sent, and the radio unkeyed afterwards. 2026-11-13: RTTY receive decoded live contest stations to clear text on the console, and the RTTY RX preview box scrolled with them; `/rtty` switched the radio to LSB-D; `/stop` aborted an RTTY transmission (into a dummy load, 2 W); TX/RX state changes appeared on gr-webserver's /trace page. A separate receiver (an RTL-SDR RTTY flowgraph on another computer) decoded our transmitted RTTY correctly over the air (into a dummy load, 2 W). 2026-12-13: `/usb` set the radio to USB, DATA off, FIL2 at 2.4 kHz with Twin PBT centered; `/js8` set USB-D, FIL1 with Twin PBT centered, and JS8Call (run after closing the flowgraph) completed a QSO on 20 m; the USB MOD Level slider at -1 left the radio's level unchanged. 2026-12-19: with the CW Decoder added to the station flowgraph, it and the radio's CW DECODE screen decoded the same stations at the same time, both well up to about 30 WPM; raising the CW squelch to 8.0 cut down the noise printed on the console.

## Changing the flowgraph

Once you edit the flowgraph in GRC, the saved `.grc` is the master copy. Don't run `tools/make_grc.py` without options after that: it rebuilds the flowgraph from scratch.

| You changed | Do this |
|----|----|
| The flowgraph in GRC | Save in GRC. Nothing else. |
| `icom_civ.py`, `civ_controller.py`, `rtty.py` | Nothing. They are imported at run time. |
| `icom_ptt_epy.py`, `rtty_mod_epy.py`, `rtty_demod_epy.py`, `console_router_epy.py` or `cw_demod_epy.py` | Close the flowgraph in GRC, run `python3 tools/make_grc.py --update-code` (or `--update-code my_flowgraph.grc`), reopen in GRC. |
| You want the software CW Decoder in another flowgraph | Close the flowgraph in GRC, run `python3 tools/make_grc.py --add-cw-rx` (or `--add-cw-rx my_flowgraph.grc`), reopen in GRC. |

`--update-code` and `--add-cw-rx` find the blocks by their code ("Icom CI-V PTT", "RTTY AFSK Mod", "Console Router", ...), so renamed blocks and copies in other flowgraphs work too. Parameter values set in GRC are kept; the previous file is saved as `FILE.grc.bak`. Commit the `.grc` before running either, so `git checkout ICOM_station_control.grc` can undo anything.

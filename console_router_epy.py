"""
Console router (Embedded Python Block) for gr-webserver
(https://github.com/duggabe/gr-webserver, v2.1: ZMQ PUB/SUB).

Connect:
  ZMQ SUB Message Source (tcp://127.0.0.1:50251, bind False) -> in
  display -> ZMQ PUB Message Sink (tcp://127.0.0.1:50252, bind True)
  cw   -> Icom CI-V PTT block's cw input
  radio -> Icom CI-V PTT block's radio input (optional: /cw sets up the radio's CW decoder,
           /rtty puts the radio in LSB-D, /usb puts it back in USB for voice, /js8 readies
           it for JS8Call)
  rtty -> RTTY AFSK Mod's text input
  Icom CI-V PTT status -> status,  Icom CI-V PTT info and RTTY AFSK Mod info -> info
  RTTY Demod text -> rx_rtty,  CW Decoder text -> rx_cw (optional; the radio's own CW
  DECODE screen works at the same time)

Each line typed in the console is sent in the current mode. Commands:
  /cw  /rtty   switch mode; CW is the default. /rtty (and starting in RTTY) also puts the
               radio in LSB-D; /cw (and starting in CW) puts it in CW mode, ready for its
               CW DECODE screen.
  /usb         put the radio back in USB for voice (DATA off, FIL2 at 2.4 kHz, Twin PBT
               centered).
  /js8         ready the radio for JS8Call (USB-D, FIL1, Twin PBT centered). Then close
               the "ICOM Station Control" window and start JS8Call; they can't share the
               CI-V port or audio.
               Typed text is not sent in USB or JS8 mode; /cw or /rtty switches back.
  /stop        abort the current CW or RTTY transmission (an empty line does the same)
  /help        list the commands
If rx_rtty / rx_cw are connected, the console shows received text for the current mode as
it is. It always shows errors and notices with a "* " in front. Radio state changes (TX / RX) go
to gr-webserver's /trace page instead: they are sent as "TRACE: TX" etc., and gr-webserver
puts any line starting with "TRACE: " on /trace rather than the console.
"""

import threading

import pmt
from gnuradio import gr

MODES = ("RTTY", "CW")              # modes that send text
CONSOLE_MODES = MODES + ("USB", "JS8")   # radio setup only; typed text is not sent
HELP = ["Type a line and press Enter to send it in the current mode.",
        "/rtty or /cw: switch mode (and the radio to LSB-D or CW).",
        "/usb: radio back to USB for voice.",
        "/js8: radio to USB-D FIL1 for JS8Call; then close the \"ICOM Station Control\" window and start JS8Call.",
        "/stop or empty line: abort.  /help: this list."]
QUIET_STATES = ("LEAD", "TAIL")     # brief PTT sequencing states, not worth showing
TRACE = "TRACE: "                   # gr-webserver shows these lines on /trace, not the console
JS8_CLOSE = 'Close the "ICOM Station Control" window; then start JS8Call.'
JS8_CLOSE_WAIT_S = 3.0              # show JS8_CLOSE anyway if the radio doesn't confirm /js8


def _text(msg):
    v = pmt.to_python(msg)
    if isinstance(v, tuple) and len(v) == 2:
        v = v[1]
    if isinstance(v, (bytes, bytearray)):
        v = bytes(v).decode("utf-8", "replace")
    return v if isinstance(v, str) else str(v)


class blk(gr.basic_block):
    """Routes gr-webserver console lines to CW or RTTY and shows radio status.

    mode: 'CW', 'RTTY', 'USB' or 'JS8' at start (the radio is set up as /cw, /rtty, /usb or
          /js8 would); change it from the console with those commands.
    """

    def __init__(self, mode='CW'):
        gr.basic_block.__init__(self, name='Console Router', in_sig=None, out_sig=None)
        m = str(mode).upper()
        self._mode = m if m in CONSOLE_MODES else MODES[0]
        self._state = None
        self._error = None
        self._greet = threading.Timer(0, lambda: None)
        self._js8_lock = threading.Lock()
        self._js8_wait = None           # timer while /js8 waits for the radio's confirmation
        self._switched = False          # /cw, /rtty, /usb or /js8 typed since start
        for port, handler in (("in", self._handle_in), ("status", self._handle_status),
                              ("info", self._handle_info), ("rx_rtty", self._handle_rx_rtty),
                              ("rx_cw", self._handle_rx_cw)):
            self.message_port_register_in(pmt.intern(port))
            self.set_msg_handler(pmt.intern(port), handler)
        for port in ("display", "cw", "rtty", "radio"):
            self.message_port_register_out(pmt.intern(port))

    def start(self):
        # delayed: ZMQ PUB drops messages until the console's SUB socket has connected
        self._switched = False
        self._greet = threading.Timer(1.0, self._greeting, (self._mode,))
        self._greet.daemon = True
        self._greet.start()
        return True

    def stop(self):
        self._greet.cancel()
        self._js8_cancel()
        return True

    # /js8: the "close the window" line comes last, after the radio's USB-D confirmation (or
    # after JS8_CLOSE_WAIT_S if none comes, e.g. the radio is off or the setup failed)
    def _js8_cancel(self):
        with self._js8_lock:
            if self._js8_wait is not None:
                self._js8_wait.cancel()
                self._js8_wait = None

    def _js8_expect(self):
        self._js8_cancel()
        with self._js8_lock:
            self._js8_wait = threading.Timer(JS8_CLOSE_WAIT_S, self._js8_close)
            self._js8_wait.daemon = True
            self._js8_wait.start()

    def _js8_close(self):
        with self._js8_lock:
            if self._js8_wait is None:
                return
            self._js8_wait.cancel()
            self._js8_wait = None
        self._note(JS8_CLOSE)

    def _greeting(self, mode):
        self._note(f"Mode {mode}. Type /help for commands.")
        if not self._switched:
            self._setup_radio()

    def _setup_radio(self):
        cmd = {"CW": "CW DECODE", "RTTY": "LSB-D", "USB": "USB", "JS8": "JS8"}[self._mode]
        self.message_port_pub(pmt.intern("radio"), pmt.intern(cmd))

    def _show(self, line):
        # gr-webserver shows one line per message and renders it as HTML
        line = line.replace("\r", " ").replace("\n", " ").replace("&", "&amp;").replace("<", "&lt;")
        self.message_port_pub(pmt.intern("display"), pmt.intern(line))

    def _note(self, line):
        self._show("* " + line)

    def _trace(self, line):
        self._show(TRACE + line)

    def _send(self, mode, text):
        self.message_port_pub(pmt.intern(mode.lower()), pmt.intern(text))

    def _handle_in(self, msg):
        line = _text(msg).strip()
        cmd = line.lower()
        if cmd in ("/rtty", "/cw", "/usb", "/js8"):
            self._mode = cmd[1:].upper()
            self._switched = True
            self._note(f"Mode {self._mode}")
            if self._mode == "JS8":
                self._js8_expect()
            else:
                self._js8_cancel()
            self._setup_radio()
        elif cmd in ("", "/stop"):
            for m in MODES:
                self._send(m, "")              # empty text = abort, in both blocks
            self._note("Stop")
        elif cmd == "/help":
            for h in HELP:
                self._note(h)
        elif cmd.startswith("/"):
            self._note(f"Unknown command {line}. Type /help.")
        elif self._mode not in MODES:
            self._note(f"{self._mode} mode: text is not sent. Type /cw or /rtty.")
        else:
            self._send(self._mode, line)

    def _handle_status(self, msg):
        state, _, err = _text(msg).partition(" | ")
        if err.startswith("ERROR: "):
            err = err[len("ERROR: "):]
        if err and err != self._error:
            self._note(f"ERROR: {err}")
        self._error = err or None
        if state != self._state and state not in QUIET_STATES:
            self._trace("TX (CW keyer)" if state == "CW" else state)
            self._state = state

    def _handle_info(self, msg):
        text = _text(msg)
        self._note(text)
        if text.startswith("Radio: USB-D"):
            self._js8_close()           # does nothing unless /js8 is waiting

    def _handle_rx_rtty(self, msg):
        if self._mode == "RTTY":
            self._show(_text(msg))

    def _handle_rx_cw(self, msg):
        if self._mode == "CW":
            self._show(_text(msg))

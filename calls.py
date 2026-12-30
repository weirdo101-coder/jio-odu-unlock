#!/usr/bin/env python3
"""Runs the bridge that makes calls through the SIM in the 5G ODU, and lets it reach that SIM.

The bridge (gsm-sip-bridge, in Docker) signs in to the carrier's Wi-Fi calling. For that it needs answers from the SIM,
which sits in the ODU. This gives it a pretend modem. Only questions a sign-in needs go on to the ODU: the bridge would
otherwise switch the ODU's radio off and on when something fails, and the house's 5G with it.

  calls.py setup    make the settings and the SIP account, once
  calls.py          run, until stopped
  calls.py send ID TEXT   send one text; TEXT is {"to", "text"} in base64, and the answer looks like the ODU's own sms-send
"""
import base64, json, os, pty, re, secrets, select, shlex, signal, socket, sqlite3, subprocess, sys, threading, time, tty
from pathlib import Path

HOME = Path(os.environ.get("CALLS_DIR", Path.home() / ".local/share/jio-odu-calling"))
LINE = Path(os.environ.get("CALLS_LINE", HOME / "line.json"))  # the SIP account
SIGNED, TEXTS = LINE.with_name(LINE.name + ".sim"), LINE.with_name(LINE.name + ".texts")
STORE, AGENT = HOME / "data/store.db", ("10.99.0.1", 5071)  # what the bridge keeps, and where it takes texts to send
IMAGE = os.environ.get("CALLS_IMAGE", "relay-calls:8.29.0")
LOG = os.environ.get("CALLS_LOG")  # to see more: info,gsm_sip_bridge::ims::sip_client=trace
ODU = os.environ.get("ODU", "root@192.168.225.1")
ROUTER = os.environ.get("ODU_VIA", "local")  # a box to go through, like root@192.168.1.1. "local" when the ODU answers directly
HOSTS = Path(os.environ.get("ODU_HOSTS", Path.home() / ".ssh/known_hosts"))
AT = os.environ.get("ODU_AT", "/sbin/lux_atc")  # what sends one AT command on the ODU and prints the answer
LISTEN = os.environ.get("SIP_LISTEN", "127.0.0.1")  # this computer's LAN address, for a SIP app on another device
TOOL = os.environ.get("CALLS_BOX", "docker")  # or podman, which takes the same words
NAME = "jio-odu-calling"

# What a sign-in asks: is anyone there, who are you, is the SIM ready.
ASKS = re.compile(r"AT(I|\+CIMI|\+CGSN|\+GSN|\+CPIN\?|\+CREG\?|\+CEREG\?|\+COPS\?|\+CSQ|\+CCID|\+QCCID)", re.I)
# Answered here: the bridge greets a modem with these, and none of them is about the SIM.
HERE = {"AT": "", "ATE0": "", "AT+CMEE=1": "", "AT+CMEE=2": "", "AT+CMEE?": "+CMEE: 1\r\n\r\n", "AT+CSCS?": '+CSCS: "GSM"\r\n\r\n'}
SIM = re.compile(r'AT\+CSIM=(\d+),"?([0-9A-F]+)"?', re.I)
# Open, read, prove who you are, and look around. Nothing that writes to the SIM or tries a PIN.
READS = {0xA4, 0xB0, 0xB2, 0xC0, 0x88, 0x89, 0xF2, 0x70, 0xCA, 0xCB}


def allowed(cmd):
    """The command as the ODU wants it, or None."""
    if m := SIM.fullmatch(cmd):
        n, apdu = int(m[1]), m[2]
        if n == len(apdu) and n >= 8 and n % 2 == 0 and int(apdu[2:4], 16) in READS:
            return f'AT+CSIM={n},"{apdu}"'
        return None
    return cmd if ASKS.fullmatch(cmd) else None


def tidy(raw):
    """The ODU's answer, as a modem would have said it."""
    lines = [l.strip() for l in raw.replace("\r", "\n").split("\n")]
    lines = [l for l in lines if l and l != "Result:"]
    if not lines or not re.fullmatch(r"OK|ERROR|\+CM[ES] ERROR.*", lines[-1]):
        lines.append("ERROR")
    return "\r\n" + "\r\n".join(lines) + "\r\n"


def way(remote, router=ROUTER):
    return ["ssh", "-o", "BatchMode=yes", "-o", "LogLevel=ERROR", "-o", "ConnectTimeout=6", "-o", f"UserKnownHostsFile={HOSTS}", "-o", "ControlMaster=auto",
           "-o", f"ControlPath={HOME}/way", "-o", "ControlPersist=120", *([] if router == "local" else ["-J", router]), ODU, remote]


def ssh(remote, limit):
    return subprocess.run(way(remote), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=limit, text=True, errors="replace").stdout


ROOT, FOLDER = "00A40004023F00", "00A40004022F00"  # the SIM's front page, and its list of what's on it
OPENS = re.compile(r"00A400(04|0C)02(3F00|2F00)")  # with and without an answer wanted


class Card:
    """Remembers what the SIM's front page says. The ODU takes a second for each question, and a sign-in that starts with
    four of them is too late for the carrier. Where the SIM was opened is kept, and caught up with before anything else is asked."""

    def __init__(self, tell):
        self.tell, self.known, self.path, self.behind = tell, {}, (), False

    def ask(self, apdu):
        kind = apdu[2:4]
        if apdu.endswith("3F00") and OPENS.fullmatch(apdu) or apdu.startswith("00A404"):  # starts over, wherever it was
            self.path, self.behind = (), False
        path = self.path + (apdu,) if kind == "A4" else self.path
        key, fixed = path + (apdu,), bool(path) and all(map(OPENS.fullmatch, path)) and kind in ("A4", "C0", "B0", "B2")
        if fixed and key in self.known:
            self.path, self.behind = path, self.behind or kind == "A4"
            return self.known[key]
        if self.behind:
            for step in self.path:
                self.tell(step)
            self.behind = False
        out = self.tell(apdu)
        self.path = path
        if fixed and re.search(r'"(.*9000|61..)"', out):
            self.known[key] = out
        return out


card = Card(lambda apdu: at(f'AT+CSIM={len(apdu)},"{apdu}"'))


def ask(cmd):
    if cmd.upper() in HERE:
        return "\r\n" + HERE[cmd.upper()] + "OK\r\n"
    good = allowed(cmd)
    if not good:
        print("refused:", re.sub(r"[0-9A-F]{9,}", "…", cmd)[:40], flush=True)
        return "\r\nERROR\r\n"
    if good.startswith("AT+CSIM"):
        return card.ask(good.split('"')[1].upper())
    return at(good)


def at(good):
    try:
        return tidy(ssh(f"timeout -s KILL 16 flock -x /var/lock/lux_atc.lock timeout -s KILL 10 {AT} {shlex.quote(good)}", 18))
    except subprocess.TimeoutExpired:
        print("the ODU didn't answer in time", flush=True)
        return "\r\nERROR\r\n"


def modem(master):
    buf = b""
    while True:
        select.select([master], [], [])
        buf += os.read(master, 4096)
        *whole, buf = re.split(rb"[\r\n]+", buf)
        for c in whole:
            if c := c.decode("ascii", "replace").strip():
                os.write(master, ask(c).encode())


CONFIG = """[logging]
level = "info"

[sip]
transport = "udp"
local_port = 5062

# The SIP app signs in here.
[sip_server]
enabled = true
listen_addr = "%(listen)s"
listen_port = 5060
ring_aor = "phone"

[[sip_server.account]]
username = "phone"
password = "env:LINE_PASSWORD"

[outbound]
enabled = true

[cs]
enabled = false

[vowifi]
enabled = true
tunnel_engine = "strongswan"
# Jio needs these. "supported" isn't among the headers on purpose: with it the other phone waits for a confirmation that
# the bridge sends to the wrong place, and never rings.
register_request_uri = "home-domain"
respond_on_client = true
sms_delivery_report = true
originating_headers = ["icsi", "preferred-identity", "allow"]

[[vowifi.line]]
pcsc_reader = true
imsi_override = "%(imsi)s"
imei_override = "%(imei)s"
mcc = "%(mcc)s"
mnc = "%(mnc)s"

[sms]
enabled = true
db_path = "/data/store.db"
"""
READER = 'FRIENDLYNAME "Jio ODU SIM"\nDEVICENAME /dev/null:0x3E5B\nLIBPATH /usr/lib/pcsc/drivers/serial/libifdvpcd.so\nCHANNELID 0x3E5B\n'
ENTRY = """#!/bin/sh
B=/usr/local/bin/gsm-sip-bridge; C=/etc/gsm-sip-bridge/config.toml
(while :; do $B --config $C vowifi-usim-bridge --modem /dev/ttyODU --vpcd-host 127.0.0.1 --vpcd-port 15963; sleep 1; done) &
exec $B --config $C supervise
"""


def keep(path, text, mode=0o600):
    path.unlink(missing_ok=True)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode), "w") as f:
        f.write(text)


def setup():
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    (HOME / "data").mkdir(exist_ok=True)
    number = lambda c: (re.search(r"^\s*(\d{14,16})\s*$", ask(c), re.M) or sys.exit(f"the ODU didn't answer {c}"))[1]
    imsi, imei = number("AT+CIMI"), number("AT+CGSN")
    if not imsi.startswith(("404", "405")):
        sys.exit("this SIM isn't Indian")
    keep(HOME / "config.toml", CONFIG % dict(listen=LISTEN, imsi=imsi, imei=imei, mcc=imsi[:3], mnc=imsi[3:6] if imsi[:3] == "405" else imsi[3:5]))
    keep(HOME / "reader.conf", READER, 0o644)
    keep(HOME / "entry.sh", ENTRY, 0o755)
    word = secrets.token_urlsafe(32)
    keep(HOME / "env", f"LINE_PASSWORD={word}\n")
    keep(LINE, json.dumps({"server": f"{LISTEN}:5060", "user": "phone", "password": word}) + "\n")
    print("settings are in", HOME, "and the SIP account in", LINE)


def docker(*a, **k):
    return subprocess.run([TOOL, *a], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **k)


def signed_in(said, on=None):
    """From the bridge's own report: the carrier has the SIM, and a call can come in. While a call is on it doesn't answer,
    and on, its count of calls, says enough."""
    if re.fullmatch(r"\s*[1-9]\d*\s*", on or ""):
        return True
    return bool(re.search(r"^\s*state:\s*Registered\b", said, re.M) and re.search(r"\bcan_answer:\s*true\b", said))


def open_session(sas, tell, stuck=False):
    """Jio only hands the calling session over when the ODU has one to give, and the ODU, with its own calling off, opens none.
    sas is what the tunnel says of itself, or None when that isn't known. While the bridge has the session it's left alone:
    opening it again takes it back, and the call with it. The ODU can go on saying it's open after the carrier has let it go,
    and then no sign-in works (INT_ADDR_FAIL): when stuck, it's closed first."""
    if sas is None or "INSTALLED" in sas:
        return
    if not (m := re.search(r'\+CGDCONT: (\d+),"[^"]*","ims"', tell("AT+CGDCONT?"), re.I)):
        return
    now = tell("AT+CGACT?")
    old = stuck and re.search(rf"\+CGACT: {m[1]},1", now)
    if old or re.search(rf"\+CGACT: {m[1]},0", now):
        print("opening the calling session on the ODU" + (" anew" if old else ""), flush=True)
        if old:
            tell(f"AT+CGACT=0,{m[1]}")
        tell(f"AT+CGACT=1,{m[1]}")


def carrier(network):
    """Where the carrier's Wi-Fi calling is. network is mcc and mnc, as the SIM's own number begins."""
    return f"epdg.epc.mnc{network[3:]:0>3}.mcc{network[:3]}.pub.3gppnetwork.org"


def wait_for_carrier(network, find=socket.getaddrinfo, rest=time.sleep):
    """The bridge looks the carrier up once, and gives the line up for good when that fails. After a power cut it would start
    before the internet is there."""
    said = False
    while True:
        try:
            if find(carrier(network), 500):
                return
        except OSError:
            pass
        if not said:
            print("waiting for the internet", flush=True)
            said = True
        rest(3)


class Quiet:
    """How long the SIM hasn't been signed in."""

    def __init__(self, limit):
        self.limit, self.since = limit, None

    def too_long(self, signed, now):
        if signed:
            self.since = None
        elif self.since is None:
            self.since = now
        return self.since is not None and now - self.since >= self.limit


def inside(*cmd):
    """What a command in the bridge's container says, or None."""
    try:
        p = subprocess.run([TOOL, "exec", NAME, *cmd], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=20, text=True, errors="replace")
    except subprocess.TimeoutExpired:
        return None
    return p.stdout if p.returncode == 0 else None


def watch():
    """Keeps "yes" or "no" in line.json.sim: is the SIM signed in?"""
    quiet, waits = Quiet(300), Quiet(60)  # a sign-in takes under a minute
    while True:
        on = inside("cat", "/tmp/pcscf-0.calls")
        said = inside("gsm-sip-bridge", "--config", "/etc/gsm-sip-bridge/config.toml", "vowifi-status")
        signed = signed_in(said or "", on)
        put(SIGNED, "yes" if signed else "no")
        if quiet.too_long(signed, time.monotonic()):
            print("not signed in for 5 minutes, starting the bridge again", flush=True)
            docker("stop", "-t", "30", NAME)  # then this ends too, and the service starts both again
            return
        sas = inside("swanctl", "--list-sas")
        stuck = waits.too_long(signed or sas is None or "INSTALLED" in sas, time.monotonic())
        open_session(sas, at, stuck)
        if stuck:
            waits.since = None  # and a minute for the new one
        time.sleep(10)


def look(db, what, *with_):
    """Rows from the bridge's store, or None when it can't be read. Nothing is ever written there."""
    try:
        c = sqlite3.connect(f"{db.absolute().as_uri()}?mode=ro", uri=True, timeout=2)
        try:
            return c.execute(what, with_).fetchall()
        finally:
            c.close()
    except sqlite3.Error:
        return None


def inbox(db):
    """The texts that came in, one a line, as the ODU's own listener keeps them. None when that isn't known."""
    rows = look(db, "SELECT id, received_at, sender, body FROM sms_inbox ORDER BY id")
    if rows is None:
        return None
    clock = lambda at: re.sub(r"(\.\d+)?(Z|\+00:00)$", "Z", at)
    return "".join(json.dumps({"id": 1_000_000 + n, "received": clock(at), "from": who, "text": text}, ensure_ascii=False) + "\n" for n, at, who, text in rows)


def put(path, text):
    new = path.with_name(path.name + ".new")
    keep(new, text)
    new.replace(path)


def texts():
    last = None
    while True:
        now = inbox(STORE)
        if now is not None and now != last:
            put(TEXTS, now)
            last = now
        time.sleep(1)


def send(what, at=AGENT, db=STORE, wait=90):
    """Sends one text, once. None means nobody knows whether it went."""
    m = json.loads(base64.b64decode(what))
    try:
        s = socket.create_connection(at, 3)
    except OSError:
        return {"ok": False, "error": "the SIM isn't signed in to the carrier right now"}
    try:
        with s, s.makefile("rw", encoding="utf-8") as f:
            s.settimeout(12)
            f.write(json.dumps({"event": "send_sms", "line_id": "pcsc0", "destination": m["to"], "text": m["text"]}) + "\n")
            f.flush()
            got = json.loads(f.readline())
    except (OSError, ValueError):
        return None
    if got.get("event") == "sms_submit_rejected":
        return {"ok": False, "error": str(got.get("reason"))[:200]}
    if got.get("event") == "sms_submit_wrong_line":
        return {"ok": False, "error": "the calling program has another SIM"}
    if got.get("event") != "sms_submit_accepted":
        return None
    end = time.monotonic() + wait
    while time.monotonic() < end:
        for status, why in look(db, "SELECT send_status, send_error FROM sms_outbox WHERE id = ?", got["id"]) or []:
            if status == "sent":
                return {"ok": True}
            if status == "failed":
                return {"ok": False, "error": (why or "the network didn't take it")[:200]}
        time.sleep(0.2)
    return None


def box(tool, tty_):
    return [tool, "run", "--rm", "--name", NAME, "--privileged", "--network", "host", "--init", "--env-file", str(HOME / "env"),
            "-v", f"{HOME}/config.toml:/etc/gsm-sip-bridge/config.toml:ro", "-v", f"{HOME}/reader.conf:/etc/reader.conf.d/vpcd:ro", "-v", f"{HOME}/entry.sh:/entry.sh:ro",
            "-v", f"{HOME}/data:/data", "-v", "/var/run/netns:/var/run/netns:rshared", "-v", f"{tty_}:/dev/ttyODU", *(["-e", f"RUST_LOG={LOG}"] if LOG else []), "--entrypoint", "/entry.sh", IMAGE]


def run():
    master, slave = pty.openpty()
    tty.setraw(slave)
    for c in (ROOT, FOLDER, "00A4000C023F00", "00A4000C022F00", "00B2010400", "00B2010426", ROOT):
        card.ask(c)  # before the carrier is waiting
    threading.Thread(target=modem, args=(master,), daemon=True).start()
    docker("stop", "-t", "30", NAME)  # it says goodbye to the carrier first
    docker("rm", NAME)
    m = re.search(r'^mcc = "(\d+)"\nmnc = "(\d+)"', (HOME / "config.toml").read_text(), re.M)
    put(SIGNED, "no")
    wait_for_carrier(m[1] + m[2])
    open_session("", at, stuck=True)  # nothing holds it now: the last bridge is gone
    p = subprocess.Popen(box(TOOL, os.ttyname(slave)))

    threading.Thread(target=watch, daemon=True).start()
    threading.Thread(target=texts, daemon=True).start()

    def stop(*_):
        docker("stop", "-t", "30", NAME)

    # Run it with KillMode=mixed, so that only this hears the stop and the bridge has time to say goodbye.
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    sys.exit(p.wait())


if __name__ == "__main__":
    os.umask(0o077)
    if sys.argv[1:] == ["setup"]:
        setup()
    elif sys.argv[1:2] == ["send"] and len(sys.argv) == 4:
        if (said := send(sys.argv[3])) is not None:
            print(json.dumps(said))
    else:
        run()

# Calls and SMS through the Jio SIM in an unlocked ODU

Make and receive phone calls and texts with the Jio SIM inside an unlocked Jio ODU — without JioCall or JioJoin. This project signs the SIM in to **Jio's Wi-Fi calling (VoWiFi)** and turns that into a normal **SIP account** any SIP app can use.

Two parts: **1) unlock the ODU** (root, about 15 minutes, no opening the box), then **2) run the calling bridge**.

**Tested on:** JODU 52140 (Quectel modem, root SSH) with the bridge on a Linux PC (Docker): outgoing calls rang with sound both ways. It also signs in from a Raspberry Pi 5 (OpenWrt + Podman).
**Not yet tested:** the ODU 51643, an eSIM, this exact copy of the script end-to-end, and an off-the-shelf SIP app — a custom app is used here as the phone.

## Part 1 — Unlock the ODU

> Only do this on a unit you own — AirFiber ODUs are usually Jio's property on rental.

Full steps in [unlock.md](unlock.md) — the short version: the box dials its remote manager (the "ACS") every ~60 s and takes orders from whatever answers. The console's config restore writes `acs_url`, `fake_acs.py` in this folder plays the server and sends a "self-test" file the ODU runs as root, and `/etc/usb/boot_hsusb_comp` then runs your script as root at every boot. Tested on firmware `REL_01_18_00_S`.

## Part 2 — Calls and SMS

```mermaid
flowchart LR
    A["SIP app"] <-->|"calls + SMS"| B["gsm-sip-bridge<br/>your PC or Pi"]
    B <-->|"over the internet"| C["Jio Wi-Fi calling"]
    B -->|"SSH"| D["ODU:<br/>'SIM, answer this login question'"]
```

The SIM never leaves the ODU. `calls.py` plays a fake modem for the bridge and passes on only the questions a sign-in needs — it refuses anything that would switch the radio off or write to the SIM.

### What you need

| Thing | Why |
|---|---|
| A rooted JODU 52140 (Part 1 / [unlock.md](unlock.md)) | the SIM lives there; you answer its questions |
| Key-only SSH from this computer to `root@192.168.225.1` | how `calls.py` reaches the SIM — no password |
| `flock` and `timeout` on the ODU | stock already has both |
| Docker or Podman on this computer (or a Pi 5) | runs the bridge |

### Step 0 — Check the ODU can answer SIM questions

On the ODU, find what sends AT commands — on the 52140 it's `/sbin/lux_atc`. Then:

    /sbin/lux_atc 'AT+QCFG="ims"'       # must answer. 1 = the ODU's own calling is on, 2 = off
    /sbin/lux_atc 'AT+CGDCONT?'         # look for the line with "ims", often number 2
    /sbin/lux_atc 'AT+CSIM=14,"00A40004023F00"'   # must answer +CSIM: ... "61.." or "...9000"

**Check:** all three answer. If `AT+CSIM` doesn't work, this method can't work. If `AT+QCFG="ims"` doesn't answer, your modem needs a different command for step 1.

### Step 1 — Turn off the ODU's own calling

Jio allows one calling session per SIM. If the ODU keeps its own, your calls die after about a minute.

    /sbin/lux_atc 'AT+QCFG="ims",2'     # then reboot the ODU

Undo: `AT+QCFG="ims",1` and reboot. While it's off and the bridge isn't running, the SIM gets no calls and no SMS.

### Step 2 — Build the bridge

You need [gsm-sip-bridge](https://github.com/selvakn/gsm-sip-bridge) v8.29.0 plus the patch in this folder, which fixes how Jio updates a call while it's being set up:

    git clone --branch v8.29.0 https://github.com/selvakn/gsm-sip-bridge src
    (cd src && patch -p1 < ../jio-update-fix.patch)
    docker build --target rust-builder -t relay-calls-build -f src/docker/Dockerfile src
    docker build -t relay-calls:8.29.0 .

On a Pi, use `-f src/docker/Dockerfile.pi` in the first build (about 20 minutes).

### Step 3 — Set up and run

    export ODU=root@192.168.225.1        # your ODU
    export ODU_AT=/sbin/lux_atc          # your AT tool
    export SIP_LISTEN=192.168.1.50       # this computer's LAN address
    python3 calls.py setup               # reads the SIM's and modem's numbers from the ODU
    python3 calls.py

**Check:** `~/.local/share/jio-odu-calling/line.json.sim` says `yes` — usually within a minute — once the SIM is signed in.

Other settings you may need:

| Setting | For |
|---|---|
| `ODU_VIA=root@192.168.1.1` | reach the ODU through your router |
| `CALLS_BOX=podman` | Podman instead of Docker |
| `CALLS_LOG=info,gsm_sip_bridge::ims::sip_client=trace` | see Jio's messages — they contain phone numbers |

### Step 4 — Point a SIP app at it

Server, user and password are in `~/.local/share/jio-odu-calling/line.json`. UDP, port 5060.

> **Keep that port inside your LAN or VPN — never open it to the internet.** Anyone who reaches it can make calls on your SIM.

Send an SMS:

    python3 calls.py send 1 "$(echo '{"to":"+91XXXXXXXXXX","text":"hi"}' | base64 -w0)"

### When it doesn't work

| You see | Why | Do |
|---|---|---|
| `INT_ADDR_FAIL` | the ODU has no calling session to hand over, or only thinks it has | `AT+CGACT=0,2`, then `AT+CGACT=1,2` (your "ims" number). calls.py does this by itself |
| Signs in, cut off after a minute | the ODU took the session back | Step 1 |
| Jio answers 183, the phone never rings, 480 | `supported` is in `originating_headers` | leave it out, as calls.py does |
| `could not resolve ePDG address` | it started before the internet was up, and gives up for good | calls.py waits for the internet |
| Calls out work, calls in don't | the firewall blocks `10.99.0.1` to `10.99.0.2` (the bridge's own network) | allow it |
| Rings, no sound | the audio arrives in bursts | one packet every 20 ms |

## Keep your data private

`~/.local/share/jio-odu-calling` holds your SIM's IMSI, your IMEI, the SIP password and your texts — **never share it**, and hide those values in logs too.

## Credits

The bridge is by selvakn (GPL-3.0). `jio-update-fix.patch` is Lucifer1590's `v8.29.0-jio-update-fix.1`, for the same GPL-3.0 program.

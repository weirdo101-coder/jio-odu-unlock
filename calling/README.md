# Calls and SMS — the VoWiFi→SIP bridge

Sign the ODU's Jio SIM in to Jio's Wi-Fi calling (VoWiFi) and turn that into a normal **SIP account** — any SIP app can then make and take calls and texts on that number. No JioCall, no JioJoin, no phone involved.

```mermaid
flowchart LR
    A["SIP app"] <-->|"calls + SMS"| B["gsm-sip-bridge<br/>your PC or Pi"]
    B <-->|"over the internet"| C["Jio Wi-Fi calling"]
    B -->|"SSH"| D["ODU:<br/>'SIM, answer this login question'"]
```

The SIM never leaves the ODU. `calls.py` plays a fake modem for the bridge and passes on only the questions a sign-in needs — it refuses anything that would switch the radio off or write to the SIM.

## What you need

| Thing | Why |
|---|---|
| A rooted JODU 52140 ([unlocking](../unlocking/)) | the SIM lives there; you answer its questions |
| [SIM setup done](../sim-setup/) | the ODU's own calling must be off, or it takes the session back |
| Key-only SSH from this computer to `root@192.168.225.1` | how `calls.py` reaches the SIM — no password |
| `flock` and `timeout` on the ODU | stock already has both |
| Docker or Podman on this computer (or a Pi 5) | runs the bridge |

## Step 1 — Build the bridge

Run these **inside this folder**. You need [gsm-sip-bridge](https://github.com/selvakn/gsm-sip-bridge) v8.29.0 plus `jio-update-fix.patch` from this folder, which fixes how Jio updates a call while it's being set up:

```bash
git clone --branch v8.29.0 https://github.com/selvakn/gsm-sip-bridge src
(cd src && patch -p1 < ../jio-update-fix.patch)
docker build --target rust-builder -t relay-calls-build -f src/docker/Dockerfile src
docker build -t relay-calls:8.29.0 .
```

On a Pi, use `-f src/docker/Dockerfile.pi` in the first build (about 20 minutes). `src/` is ignored by git — it's just a build checkout.

## Step 2 — Set up and run

```bash
export ODU=root@192.168.225.1        # your ODU
export ODU_AT=/sbin/lux_atc          # your AT tool
export SIP_LISTEN=192.168.1.50       # this computer's LAN address
python3 calls.py setup               # reads the SIM's and modem's numbers from the ODU
python3 calls.py
```

**Check:** `~/.local/share/jio-odu-calling/line.json.sim` says `yes` — usually within a minute — once the SIM is signed in.

Other settings you may need:

| Setting | For |
|---|---|
| `ODU_VIA=root@192.168.1.1` | reach the ODU through your router |
| `CALLS_BOX=podman` | Podman instead of Docker |
| `CALLS_LOG=info,gsm_sip_bridge::ims::sip_client=trace` | see Jio's messages — they contain phone numbers |

## Step 3 — Point a SIP app at it

Server, user and password are in `~/.local/share/jio-odu-calling/line.json`. UDP, port 5060. It's an ordinary SIP account — Linphone, Zoiper, baresip, a desk phone or an ATA all take those three values; nothing custom is needed.

> **Keep that port inside your LAN or VPN — never open it to the internet.** Anyone who reaches it can make calls on your SIM.

Send an SMS:

```bash
python3 calls.py send 1 "$(echo '{"to":"+91XXXXXXXXXX","text":"hi"}' | base64 -w0)"
```

## When it doesn't work

| You see | Why | Do |
|---|---|---|
| `INT_ADDR_FAIL` | the ODU has no calling session to hand over, or only thinks it has | `AT+CGACT=0,2`, then `AT+CGACT=1,2` (your "ims" number). calls.py does this by itself |
| Signs in, cut off after a minute | the ODU took the session back | [sim-setup](../sim-setup/) step 2 |
| Jio answers 183, the phone never rings, 480 | `supported` is in `originating_headers` | leave it out, as calls.py does |
| `could not resolve ePDG address` | it started before the internet was up, and gives up for good | calls.py waits for the internet |
| Calls out work, calls in don't | the firewall blocks `10.99.0.1` to `10.99.0.2` (the bridge's own network) | allow it |
| Rings, no sound | the audio arrives in bursts | one packet every 20 ms |

## Keep your data private

`~/.local/share/jio-odu-calling` holds your SIM's IMSI, your IMEI, the SIP password and your texts — **never share it**, and hide those values in logs too.

## Credits

The bridge is by selvakn (GPL-3.0). `jio-update-fix.patch` is Lucifer1590's `v8.29.0-jio-update-fix.1`, for the same GPL-3.0 program.

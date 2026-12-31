# Root a Jio AirFiber ODU, then use its SIM for calls and SMS

Two things, end to end:

1. **Root a Jio AirFiber outdoor unit** over the network — no opening the box, no UART, no soldering.
2. **Use the Jio SIM inside it for calls and texts** — signed in to Jio's Wi-Fi calling (VoWiFi) and exposed as a normal **SIP account** any SIP app can use. No JioCall, no JioJoin.

> ⚠️ **For educational purposes only** — and only on a unit you own: AirFiber ODUs are usually Jio's property on rental.

## The models, each in its own folder

| Folder | Model | What it has |
|---|---|---|
| [52140/](52140/) | JODU52140 (Luxshare, Quectel modem) | The full story: root, SIM setup, the calls/SMS bridge, and post-unlock issues with fixes |
| [51643/](51643/) | JODU51643 (Sercomm, Fibocom modem) | The software-only unlock — three doors in order — plus the af-helper patch that opens door one |

## 52140 — the folders, in the order you need them

| Folder | What it's for |
|---|---|
| [52140/unlocking/](52140/unlocking/) | Get root: config restore → fake ACS → the ODU runs your file as root → stays rooted across reboots |
| [52140/sim-setup/](52140/sim-setup/) | Check the modem answers SIM questions, then switch off the ODU's own calling (one session per SIM) |
| [52140/calling/](52140/calling/) | Build the VoWiFi→SIP bridge (gsm-sip-bridge + a Jio patch) and point a SIP app at it |
| [52140/issues/](52140/issues/) | Problems seen after unlocking — above all the sudden 5G speed drops — and the fixes that worked |

```mermaid
flowchart LR
    A["unlocking/<br/>root access"] --> B["sim-setup/<br/>SIM ready for calling"]
    B --> C["calling/<br/>SIP account"]
    D["issues/<br/>speed drops + fixes"] -.->|"if 5G gets slow"| C
```

## Tested on

- **JODU52140** on firmware `REL_01_18_00_S`: rooted, calls rang with sound both ways through the bridge on a Linux PC (Docker). Also signs in from a Raspberry Pi 5 (OpenWrt + Podman).
- **JODU51643** on firmware `REL_29_00_00_S`: rooted software-only — the first known public run on real hardware. The calls/SMS bridge is **not yet tested** on this model (its modem is a Fibocom, not a Quectel).

## Keep your data private

`~/.local/share/jio-odu-calling` holds the SIM's IMSI, the modem's IMEI, the SIP password and your texts — **never share it**, and hide those values in logs too.

## Credits

The bridge is by selvakn (GPL-3.0). `jio-update-fix.patch` is Lucifer1590's `v8.29.0-jio-update-fix.1`, for the same GPL-3.0 program. The 51643 unlock is the community's `jio_odu_unlock.py` (Frozenxc/JioAF, `devices/51643/`).

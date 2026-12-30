# JODU52140 — root it, then use its SIM for calls and SMS

Two things, end to end:

1. **Root the Jio AirFiber outdoor unit (JODU52140)** over the network — no opening the box, no UART, no soldering.
2. **Use the Jio SIM inside it for calls and texts** — signed in to Jio's Wi-Fi calling (VoWiFi) and exposed as a normal **SIP account** any SIP app can use. No JioCall, no JioJoin.

> ⚠️ Only do this on a unit you own — AirFiber ODUs are usually Jio's property on rental.

## The folders, in the order you need them

| Folder | What it's for |
|---|---|
| [unlocking/](unlocking/) | Get root: config restore → fake ACS → the ODU runs your file as root → stays rooted across reboots |
| [sim-setup/](sim-setup/) | Check the modem answers SIM questions, then switch off the ODU's own calling (one session per SIM) |
| [calling/](calling/) | Build the VoWiFi→SIP bridge (gsm-sip-bridge + a Jio patch) and point a SIP app at it |
| [issues/](issues/) | Problems seen after unlocking — above all the sudden 5G speed drops — and the fixes that worked |

```mermaid
flowchart LR
    A["unlocking/<br/>root access"] --> B["sim-setup/<br/>SIM ready for calling"]
    B --> C["calling/<br/>SIP account"]
    D["issues/<br/>speed drops + fixes"] -.->|"if 5G gets slow"| C
```

## Tested on

JODU 52140 (Quectel modem) on firmware `REL_01_18_00_S`, with the bridge on a Linux PC (Docker): outgoing calls rang with sound both ways. It also signs in from a Raspberry Pi 5 (OpenWrt + Podman).

**Not yet tested:** the ODU 51643 and an eSIM. Any standard SIP app works as the phone — the bridge gives you an ordinary SIP account, nothing custom is needed.

## Keep your data private

`~/.local/share/jio-odu-calling` holds the SIM's IMSI, the modem's IMEI, the SIP password and your texts — **never share it**, and hide those values in logs too.

## Credits

The bridge is by selvakn (GPL-3.0). `jio-update-fix.patch` is Lucifer1590's `v8.29.0-jio-update-fix.1`, for the same GPL-3.0 program.

# SIM setup — get the ODU's SIM ready for calling

The [calling bridge](../calling/) signs the ODU's SIM in to Jio's Wi-Fi calling. Before that works, two things must be true:

1. **The ODU answers SIM questions** — the bridge talks to the SIM through the modem's AT commands, so they have to work.
2. **The ODU's own calling is off** — Jio allows **one calling session per SIM**. If the box keeps its own, it takes the session back and your calls die after about a minute.

Both are done on the ODU itself — root it first with the [unlocking guide](../unlocking/).

## Step 1 — Check the modem answers SIM questions

On the ODU, find what sends AT commands — on the 52140 it's `/sbin/lux_atc`. Then:

```sh
/sbin/lux_atc 'AT+QCFG="ims"'       # must answer. 1 = the ODU's own calling is on, 2 = off
/sbin/lux_atc 'AT+CGDCONT?'         # look for the line with "ims" — often number 2
/sbin/lux_atc 'AT+CSIM=14,"00A40004023F00"'   # must answer +CSIM: ... "61.." or "...9000"
```

**Check:** all three answer.

- `AT+CSIM` doesn't work → this method can't work on your box. Stop here.
- `AT+QCFG="ims"` doesn't answer → your modem needs a different command for step 2 — find yours before continuing.

> ⚠️ **Never run `AT+CLAC` on this ODU** — it froze the modem's command channel for minutes (recovery was `systemctl restart mcm-core`).

## Step 2 — Turn off the ODU's own calling

```sh
/sbin/lux_atc 'AT+QCFG="ims",2'     # then reboot the ODU
```

**Undo:** `AT+QCFG="ims",1` and reboot.

> While it's off and the bridge isn't running, the SIM gets **no calls and no SMS at all** — the number is simply offline. That's expected.

## Step 3 — nothing else by hand

`calls.py setup` (next folder) reads the SIM's IMSI and the modem's IMEI **from the ODU itself** — you never copy them.

## Good to know

- **eSIM for calling:** the calling path is tested on the physical SIM. An eSIM in the ODU is untested — if `AT+CSIM` answers, it should work the same.
- **The SIM isn't geo-fenced** — it attaches wherever Jio has coverage. Jio has no domestic roaming partner, so nothing to configure there; abroad you'd need a Jio international-roaming pack on the number.
- **Don't re-enable step 2** while the bridge is in use, and if you ever stop using the bridge, flip it back — or the SIM's number goes silent.

## A different SIM — proven on the sibling, ⚠️ untested on this unit

The ODU's eSIM chip is a standard GSMA consumer eUICC — not Jio-locked at the silicon. On **a sibling Jio ODU model** a **free non-Jio eSIM** (the Speedtest Travel profile) went all the way in: installed, enabled, and the modem adopted its foreign (Dutch) IMSI. **None of that has been tried on the 52140.**

| Question | Sibling Jio ODU | JODU52140 (this unit) |
|---|---|---|
| eUICC accepts a non-Jio profile | ✅ downloaded from the provider's server | ❓ **untested** |
| Firmware lets it enable | ✅ `esim_manager -e` → enabled | ❓ **untested** — enable path unknown |
| Modem takes the foreign IMSI | ✅ Dutch IMSI (PLMN 204) | ❓ **untested** |
| Attaches to a foreign network | ⏳ unproven — no Airtel/VI signal at the bench (it was *searching*, not locked out) | ❓ **untested** |

More things found on the sibling:

- **Not every free eSIM code works** — some activation codes are locked to one EID and the provisioning server refuses them outright; EID-open codes install fine.
- **`AT+COPS` writes are gated** — the firmware owns registration mode; read-only queries still work.
- So "other SIMs work on this box" is **plausible but not proven** — and this repo does not claim a carrier unlock anywhere. The unlock gets you root; what the modem does with a foreign SIM is its own experiment.

## Next

→ [calling/](../calling/) — build the bridge and get the SIP account.

# Issues after unlocking — mostly "5G suddenly got slow"

Problems seen on an unlocked JODU52140, in the order you're likely to hit them. The big one is speed: fine one day, down to a third or a quarter the next. Every fault below was seen live and fixed; the commands are the ones that were actually run.

## First check: is it the ODU or the tower?

During a download, on the ODU, run this twice about 10 seconds apart:

```sh
grep EXCEPTION_ /sys/kernel/debug/ipa/stats
```

If the `NAT` or `IPTYPE` numbers climb by **thousands** between the two runs, the box's fast path is bypassed — one of the faults below. If they stay near zero, the ODU is innocent and it's the tower or your test — see [Still slow with a healthy ODU](#still-slow-with-a-healthy-odu).

> **Read the counters, not the Mbps.** Every number in this doc was measured with the ODU in a poor position — "healthy" there topped out around **150–300 Mbps**. In its proper position the same line reads **~400–500 Mbps**, and where it lands in that range is the tower's traffic, not the box. So don't diagnose by the download figure — the reliable signs are the `EXCEPTION_` counters and the CPU idle, which look the same at any position.

## Why speed collapses: the fast path

The ODU has a small packet engine (Qualcomm calls it **IPA**) that forwards traffic in hardware. When it can't handle a packet, that packet falls back to the single little CPU core — and the whole line drops to a third or less of its speed.

```mermaid
flowchart LR
    A["your router"] --> B["IPA packet engine<br/>hardware speed"]
    B -->|"normal"| C["5G modem"]
    B -.->|"doesn't recognise the packet:<br/>EXCEPTION_NAT / EXCEPTION_IPTYPE"| D["single CPU core<br/>slow path"]
    D -.-> C
```

Three different things pushed traffic onto the slow path. All three give the same symptom, so check the counters, not the cause.

## Fault 1 — a factory file confuses the accelerator

**Symptom:** ~40–100 Mbps where ~200+ was normal; ODU CPU 86% busy during downloads.

**Cause:** `/etc/data/ipa_config.txt` ships containing `vlan:eth0` — it tells the accelerator to expect VLAN-tagged frames. Your router sends untagged frames, so the accelerator rejected 2901 of 2913 packets per second as `EXCEPTION_IPTYPE`.

**Fix:**

```sh
mv /etc/data/ipa_config.txt /etc/data/ipa_config.txt.factory
reboot
```

The file is only read at boot. After the restart: **204–313 Mbps** (was 41–139), CPU 72% idle under load, zero rejections — and it survives reboots because `/etc` is persistent.

> **If speed falls back after a firmware update,** check the file hasn't come back — it's stock firmware, so an update can restore it. Undo: `cp -p /etc/data/ipa_config.txt.factory /etc/data/ipa_config.txt` and reboot.

## Fault 2 — the ODU answers "who is at this address" for everyone

**Symptom:** same collapse — 49 Mbps, CPU 15% idle, 8270 of 8299 packets rejected as `EXCEPTION_NAT` in 4 seconds.

**Cause:** stock firmware sets `proxy_arp=1` on the ODU's `bridge0`. The ODU answered ARP for every free address on its LAN, so the router's MAC got learned under two different addresses — and the accelerator's NAT table refused everything (0 of 465 connections passed).

**Fix:**

```sh
echo 0 > /proc/sys/net/ipv4/conf/bridge0/proxy_arp
```

Rejections dropped to 0–3 immediately. **But the firmware turns `proxy_arp` back on at every boot** — so a watchdog does it for you: [`arp-fix.sh`](arp-fix.sh) checks every 10 s and turns it off again. Proven across a restart.

## Fault 3 — bypassed a third time, cause unknown

A few days later the same collapse came back with `proxy_arp` already off and the `ipa_config.txt` fix intact — no identified trigger.

So `arp-fix.sh` became a **guard** instead of a one-time fix: every 10 s it counts refused packets; when it's 3000+ twice in a row the ODU forgets and re-learns its neighbours. Three failed tries → it rests 10 minutes and tries again.

| Under load | Before | After it healed |
|---|---|---|
| Download | 78 Mbps | 149–175 Mbps |
| CPU idle | 19% | 80–83% |
| Refused packets, total | 1.43 million | ~0 |

**Install it:**

```sh
# on the ODU
cp arp-fix.sh /systemrw/arp-fix.sh && chmod +x /systemrw/arp-fix.sh
echo '/systemrw/arp-fix.sh &' >> /systemrw/onboot.sh
```

It logs to `/tmp/arp-fix.log` and writes `ok`, `healing` or `stuck` to `/tmp/arp-fix.state` — you can watch it work. Its neighbour flush is a nudge, not a disconnect: connections stay up while it heals.

## Still slow with a healthy ODU

After all three fixes, evenings were still slow (8–149 Mbps swinging second to second, ping 37–251 ms) with the ODU at ease: signal −82 dBm, all four antennas in use, 35 °C, zero refused or dropped packets, 1 Gbps cable — and the same download **on the ODU itself** gave 48–50 Mbps, so nothing downstream was to blame.

The day's own record made the pattern: **139–277 Mbps from 10:30 to 17:35, mostly under 110 from 19:00 to 22:40, higher again around 23:00.** A busy Jio tower in the evening fits all of it. **Not proven** — the honest answer is a timed watcher: test every 30 minutes, record speed *and* the ODU's CPU/refused/signal at that moment, and let a week of data decide between "busy tower" and "SIM deprioritised".

**And check the ODU's own position first.** Those figures came from a badly placed unit — moved to its proper position, the same line does ~400–500 Mbps, with tower traffic deciding where in that range it sits on the day. A ~150 Mbps reading on a well-placed ODU would be a red flag; on a badly placed one it's just physics.

**Ruled out while chasing this:** heat, ODU packet loss, the accelerator (0 rejections right after a restart), MTU (1372 passes), IPv4 vs IPv6, number of streams, a stuck modem (restart didn't help).

### Your speedtest can lie to you

- **The server matters.** Ookla on the ODU itself: 132 Mbps to a nearby Jio server, 116 to Airtel — but Cloudflare read **54** right after. Small local servers have shown 10–26 Mbps on a healthy line. Use a big-city server or fast.com.
- **Testing *on* the ODU understates it.** The single CPU does the TLS work: 8 HTTPS streams = 41 Mbps while 8 plain-HTTP streams = 139. Test from a device *behind* the ODU.
- Your Wi-Fi can be the limit, not the ODU: 2.4 GHz topped at ~154 Mbps where 5 GHz gave 197–289 on the same line.

## "I unlocked the bands — why no extra speed?"

Because there isn't any to unlock on this box. Verified against the modem's own tables:

- `/firmware/image/modem_pr/rf_band/rf_band.txt` lists 5G bands **n48, n77, n78 only** — the radio has no n28 at all.
- `ue_capability_band` reports n78; the 12-band `nr5g_band` list is a *preference* that never reaches the modem (the AT layer filters those writes — config saved, modem unchanged).
- Under load it's always one 100 MHz n78 carrier — no carrier aggregation ever formed.
- No network-side cap is visible either: `nr5g_ambr` reads 20 × 1 Gbps.

So: the band "unlock" fixes a UI restriction, not a speed limit. The real speed win is the accelerator fixes above.

## Smaller issues worth knowing

| Issue | What happens | Fix |
|---|---|---|
| Plain HTTP dead behind the ODU | stock firmware redirects LAN port 80 to :8888 where nothing listens | [`http-fix.sh`](http-fix.sh) — install the same way as `arp-fix.sh`; removes the rule and re-removes it if the firmware adds it back |
| `AT+CLAC` | froze the modem's command channel for minutes (data kept flowing) | **don't run it**; recovery was `systemctl restart mcm-core` |
| Telnet left open | ports 23/2329 give root with no password, and the ODU's firewall doesn't block them on the 5G side | once key-SSH works, remove the two `telnetd` lines from `onboot.sh` |
| One calling session per SIM | bridge calls die after ~a minute if the ODU's own IMS is on | covered in [../sim-setup](../sim-setup/) |

## Files in this folder

| File | Runs on the ODU as | What it does |
|---|---|---|
| [`arp-fix.sh`](arp-fix.sh) | `/systemrw/arp-fix.sh` | keeps `proxy_arp` off; relearns neighbours whenever refused-packet counts spike |
| [`http-fix.sh`](http-fix.sh) | `/systemrw/http-fix.sh` | removes the stock port-80 → :8888 redirect |

Both are started from `/systemrw/onboot.sh` (the persistence door from the [unlock guide](../unlocking/)) — one `&` line each.

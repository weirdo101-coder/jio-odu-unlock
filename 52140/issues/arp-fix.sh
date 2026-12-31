#!/bin/sh
# Runs ON THE ODU as /systemrw/arp-fix.sh, started by /systemrw/onboot.sh. Keeps its packet accelerator (IPA) at work.
# When the accelerator doesn't know who the router is, every packet goes through the small CPU and 5G drops to half or
# less. That has happened for different reasons, so this looks at the result: when it refuses many packets, the ODU
# forgets its neighbours and learns them again. That takes a moment, and connections stay up.
# It also keeps proxy_arp off, which the stock firmware turns on at every start (one of the reasons).
# What it did: /tmp/arp-fix.log. State for other tools: /tmp/arp-fix.state ("ok|healing|stuck <times healed> <last time>").
# Install: cp this file to /systemrw/arp-fix.sh on the ODU, chmod +x, then add one line to /systemrw/onboot.sh:
#          /systemrw/arp-fix.sh &
PATH=$PATH:/usr/sbin:/sbin
P=/tmp/arp-fix.pid
F=/proc/sys/net/ipv4/conf/bridge0/proxy_arp
X=/sys/kernel/debug/ipa/stats
MANY=3000 # refused packets in 10 s, twice in a row. Broken: about 20000. Healthy: a few hundred when a download starts, then 0
[ -f $P ] && kill -0 "$(cat $P)" 2>/dev/null && exit 0
echo $$ > $P

refused() { awk -F= '/EXCEPTION_(NAT|IPTYPE)\]/ { s += $2; n++ } END { if (n) print s }' $X 2>/dev/null; }
relearn() {
	for a in $(ip -4 neigh show dev bridge0 | awk '{ print $1 }'); do
		ip neigh del "$a" dev bridge0 2>/dev/null
	done
}
say() { echo "$(date '+%F %T') $*" >> /tmp/arp-fix.log; tail -n 50 /tmp/arp-fix.log > /tmp/arp-fix.new; mv /tmp/arp-fix.new /tmp/arp-fix.log; }
state() { echo "$1 $healed $last" > /tmp/arp-fix.state; }

healed=0 last=0 tries=0 rest=0 seen=0 was=$(refused)
state ok
while sleep 10; do
	v=0
	[ -r $F ] && read v < $F
	if [ "$v" = 1 ]; then
		echo 0 > $F
		relearn
		say "proxy_arp was on, turned off"
	fi
	now=$(refused)
	[ -n "$now" ] || continue
	new=$((now - ${was:-$now}))
	was=$now
	[ $rest -gt 0 ] && { rest=$((rest - 1)); continue; }
	if [ $new -ge $MANY ]; then
		seen=$((seen + 1))
		[ $seen -ge 2 ] || continue
		seen=0
		if [ $tries -ge 3 ]; then # something else is wrong: don't keep at it, look again in 10 minutes
			say "still refusing ($new in 10 s) after $tries times"
			state stuck
			tries=0 rest=60
			continue
		fi
		tries=$((tries + 1))
		relearn
		last=$(date +%s)
		state healing
		say "refused $new packets in 10 s, learned the neighbours again"
	else
		seen=0
		[ $tries -gt 0 ] || continue
		healed=$((healed + 1)) tries=0
		state ok
		say "works again"
	fi
done

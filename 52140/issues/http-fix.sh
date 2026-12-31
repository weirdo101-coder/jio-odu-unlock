#!/bin/sh
# Runs ON THE ODU as /systemrw/http-fix.sh, started by /systemrw/onboot.sh.
# Stock firmware redirects all LAN port-80 traffic to :8888, where nothing listens, so plain HTTP
# fails for everyone behind the ODU. Remove that one rule, and again if the firmware re-adds it.
# Install: cp this file to /systemrw/http-fix.sh on the ODU, chmod +x, then add one line to
#          /systemrw/onboot.sh: /systemrw/http-fix.sh &
P=/tmp/http-fix.pid
[ -f $P ] && kill -0 "$(cat $P)" 2>/dev/null && exit 0
echo $$ > $P
while :; do
	# if something ever does listen on 8888, leave the rule alone
	netstat -lnt | grep -q ':8888 ' ||
		iptables -w 5 -t nat -D PREROUTING ! -d 192.168.225.1/32 -i bridge0 -p tcp -m tcp --dport 80 -j REDIRECT --to-ports 8888 2>/dev/null
	sleep 30
done

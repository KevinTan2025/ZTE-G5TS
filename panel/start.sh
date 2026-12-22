#!/bin/sh
# G5TS 高级后台 v2 启动脚本。
# 目录里有 trial 文件时是试用模式：端口 2334，不重放 TTL，不跑自启脚本和定时任务。
DIR=$(cd "$(dirname "$0")" && pwd)
ETC=${ADV_ETC:-/etc/adv}
TMP=${ADV_TMP:-/tmp/adv2}
if [ -e "$DIR/trial" ]; then TRIAL=1; PORT=2334; else TRIAL=; PORT=2333; fi
PORT=${ADV_PORT:-$PORT}
PIDFILE=$TMP/pid.$PORT
export ADV_ETC=$ETC ADV_TMP=$TMP
mkdir -p "$TMP" && chmod 700 "$TMP"

lan_ip() { [ -n "$ADV_FIX_IP" ] && echo "$ADV_FIX_IP" || uci -q get network.lan.ipaddr | cut -d/ -f1; }

# 停掉本端口上一次启动的守护循环和监听
stop() {
	for f in "$PIDFILE" "$PIDFILE.d"; do
		[ -s "$f" ] && kill "$(cat "$f")" 2>/dev/null
		rm -f "$f"
	done
}

serve() {
	ip=
	n=0
	while :; do
		# /tmp 就是内存，日志不能一直涨
		for f in "$TMP/boot.log" "$TMP/tcpsvd.$PORT.log"; do
			[ "$(wc -c <"$f" || echo 0)" -gt 200000 ] && : >"$f"
		done
		now=$(lan_ip)
		pid=$(cat "$PIDFILE.d" 2>/dev/null)
		# 监听进程没了，或 LAN 地址改了，就重新监听。只绑 LAN 地址，不绑 0.0.0.0
		if [ -n "$now" ] && { [ "$now" != "$ip" ] || ! kill -0 "$pid" 2>/dev/null; }; then
			[ -n "$pid" ] && kill "$pid" 2>/dev/null
			ip=$now
			# 每条连接约占 4 MB。这个固件内存用光会整台重启（panic_on_oom=1），所以最多同时 8 条，多的排队
			ADV_LAN_IP=$ip ADV_NETMASK=$(uci -q get network.lan.netmask || echo 255.255.255.0) \
				busybox tcpsvd -c 8 -b 20 "$ip" "$PORT" "$DIR/advd.pl" </dev/null >/dev/null 2>>"$TMP/tcpsvd.$PORT.log" &
			echo $! >"$PIDFILE.d"
			sleep 1
			# 开机时 br-lan 可能还没有地址：绑定失败就 5 秒后再试
			kill -0 "$(cat "$PIDFILE.d")" 2>/dev/null || { ip=; sleep 5; n=$((n + 1)); [ $n -lt 60 ] && continue; }
		fi
		[ -z "$TRIAL" ] && "$DIR/advd.pl" --tick </dev/null >/dev/null 2>&1 &
		s=$(date +%S)
		sleep $((61 - ${s#0}))
	done
}

stop
if [ -z "$TRIAL" ]; then
	v=$(sed -n 's/[^0-9]*\([0-9][0-9]*\).*/\1/p' "$ETC/ttl.conf" 2>/dev/null | head -n 1)
	[ -n "$v" ] && [ -x "$ETC/ttl.sh" ] && "$ETC/ttl.sh" set "$v" >/dev/null 2>&1
	[ -x "$ETC/boot.sh" ] && boot=1
fi

# 从 rootctl 启动时会继承 firewall reload 的 fd，其中有 procd_firewall.lock。
# 不关掉它们，之后所有 firewall reload 都会卡在 flock 上，所以这段不能删。
# 放在子 shell 里做：函数已经读进内存，关掉脚本自己的 fd 也不影响。
(
	for f in /proc/self/fd/*; do
		f=${f##*/}
		[ "$f" -gt 2 ] 2>/dev/null && eval "exec $f>&-" 2>/dev/null
	done
	trap '' HUP
	[ -n "$boot" ] && { : >"$TMP/boot.log"; "$ETC/boot.sh" >>"$TMP/boot.log" 2>&1; } &
	serve
) </dev/null >/dev/null 2>&1 &
echo $! >"$PIDFILE"

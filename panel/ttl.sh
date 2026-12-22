#!/bin/sh
# 固定 TTL / Hop Limit。用法：ttl.sh set 1..255 | ttl.sh off
# 只在设备上没有 /etc/adv/ttl.sh 时才会安装；v1 已有的不覆盖。
CONF=${ADV_ETC:-/etc/adv}/ttl.conf
clear_one() {
	while $1 -t mangle -D POSTROUTING -j ADV_TTL 2>/dev/null; do :; done
	$1 -t mangle -F ADV_TTL 2>/dev/null
	$1 -t mangle -X ADV_TTL 2>/dev/null
}
clear_one iptables
clear_one ip6tables
case $1 in
set)
	case $2 in '' | *[!0-9]*) echo "TTL 无效"; exit 1 ;; esac
	[ "$2" -ge 1 ] && [ "$2" -le 255 ] || { echo "TTL 无效"; exit 1; }
	iptables -t mangle -N ADV_TTL && iptables -t mangle -A ADV_TTL -j TTL --ttl-set "$2" &&
		iptables -t mangle -A POSTROUTING -j ADV_TTL || exit 1
	ip6tables -t mangle -N ADV_TTL && ip6tables -t mangle -A ADV_TTL -j HL --hl-set "$2" &&
		ip6tables -t mangle -A POSTROUTING -j ADV_TTL || echo "IPv6 规则没有设上"
	echo "$2" >"$CONF"
	;;
off) rm -f "$CONF" ;;
*) echo "用法: $0 set N | off"; exit 1 ;;
esac
exit 0

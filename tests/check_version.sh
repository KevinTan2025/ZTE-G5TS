#!/bin/sh
# 后端的版本号要和 CHANGELOG 最上面的一致；带参数时还要和标签一致，而且写了要不要更新：tests/check_version.sh v1.0.0
cd "$(dirname "$0")/.." || exit 1
code=$(sed -n "s/^my \$VERSION = '\(.*\)';.*/\1/p" panel/advd.pl)
log=$(sed -n 's/^## \[\([0-9][^]]*\)\].*/\1/p' CHANGELOG.md | head -n 1)
[ -n "$code" ] && [ "$code" = "$log" ] || { echo "版本不一致：advd.pl 是 $code，CHANGELOG 是 $log" >&2; exit 1; }
if [ -n "$1" ]; then
	[ "$1" = "v$code" ] || { echo "标签 $1 和版本 $code 不一致" >&2; exit 1; }
	[ "$(./tests/notes.sh "$code" | grep -c '^> .')" -ge 2 ] || { echo "CHANGELOG 的 $code 下面没有写要不要更新（中英文各一行，用 > 开头）" >&2; exit 1; }
fi
echo "$code"

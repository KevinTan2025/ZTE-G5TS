#!/usr/bin/env bash
# 在 Docker 里跑测试：tests/run.sh [panel|deploy|verify|ui ...]，不带参数时四套都跑。每次最多同时跑两套
set -euo pipefail
cd "$(dirname "$0")/.."
image=${G5TS_TEST_IMAGE:-zte-g5ts-test}
docker build -q -t "$image" tests >/dev/null
logs=$(mktemp -d)
trap 'rm -rf "$logs"' EXIT

one() {
    local t=$SECONDS
    if docker run --rm --init --shm-size=512m -v "$PWD":/repo:ro "$image" python3 "tests/test_$1.py" >"$logs/$1" 2>&1; then
        echo "通过  $1  $((SECONDS - t)) 秒"
    else
        echo "失败  $1"; cat "$logs/$1"; touch "$logs/failed"
    fi
}

[ $# -gt 0 ] || set -- verify ui panel deploy
for s in "$@"; do
    case $s in panel | deploy | verify | ui) ;; *) echo "没有这套测试：$s" >&2; exit 2 ;; esac
done
while [ $# -gt 0 ]; do
    one "$1" & shift
    if [ $# -gt 0 ]; then one "$1" & shift; fi
    wait
done
[ ! -e "$logs/failed" ]

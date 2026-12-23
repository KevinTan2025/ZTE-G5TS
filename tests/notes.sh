#!/bin/sh
# 取出 CHANGELOG 里某个版本的内容，当作 Release 页面的说明；“工程”那一段只给开发者看，不要：tests/notes.sh 1.0.0
cd "$(dirname "$0")/.." || exit 1
awk -v v="$1" '/^## \[/ { on = index($0, "## [" v "]") == 1; skip = 0; next } /^\[/ { on = 0 } /^### / { skip = /工程/ } on && !skip' CHANGELOG.md

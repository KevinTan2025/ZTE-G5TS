#!/usr/bin/env python3
"""工具的双语检查：每句中文都要走 tr()，并且有英文。写法和 tests/i18n.js 对面板的检查一样。"""
import ast, json, pathlib, re, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
CJK = re.compile(r"[\u3000-\u303f\u4e00-\u9fff\uff00-\uffef]")
args = lambda s: sorted(set(re.findall(r"\{(\d)[|}]", s)))


def scan(src):
    """返回 (走了 tr() 的键, 没走的)。路由器脚本里 die 后面的话由 tr_err() 翻译，变量写成 {#}。"""
    tree, keys, bad, seen = ast.parse(src), set(), [], set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef)) and ast.get_docstring(n):
            seen.add(id(n.body[0].value))
        if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "tr" and isinstance(n.args[0], ast.Constant):
            keys.add(n.args[0].value); seen.add(id(n.args[0]))
            if len(args(n.args[0].value)) != len(n.args) - 1:
                bad.append(f"变量个数不对：{n.args[0].value}")
    for n in ast.walk(tree):
        if isinstance(n, ast.JoinedStr):
            seen.update(id(x) for x in n.values)
            text = "".join(x.value if isinstance(x, ast.Constant) else "{#}" for x in n.values)
        elif isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in seen:
            text = n.value
        else:
            continue
        text = re.sub(r"(?m)^\s*#.*$", "", text)
        for m in re.findall(r'die "([^"]*)"', text):
            keys.add(re.sub(r"\$\w+", "{#}", m)); text = text.replace(m, "")
        if CJK.search(text):
            bad.append(f"第 {n.lineno} 行没有走 tr()：{text.strip()[:60]}")
    return {k for k in keys if CJK.search(k)}, bad


def main():
    panel = json.loads((ROOT / "panel/www/index.html").read_text(encoding="utf-8").split('id="en">')[1].split("</script>")[0])
    en, used, bad = json.loads((ROOT / "tools/en.json").read_text(encoding="utf-8")), set(), []
    norm = lambda k: re.sub(r"\{\d\}", "{#}", k)
    known = {norm(k): k for k in {**panel, **en}}
    for f in sorted((ROOT / "tools").glob("*.py")):
        keys, wrong = scan(f.read_text(encoding="utf-8"))
        bad += [f"{f.name}：{w}" for w in wrong]
        for k in sorted(keys):
            used.add(known.get(norm(k)))
            if norm(k) not in known:
                bad.append(f"没有英文：{k}")
    for k, v in en.items():
        if k not in used:
            bad.append(f"对照表里多余的：{k}")
        if CJK.search(v):
            bad.append(f"英文里有中文：{v}")
        if args(k) != args(v):
            bad.append(f"变量对不上：{k}")
    print("\n".join(bad) or f"工具文案检查通过，英文 {len(en)} 条")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()

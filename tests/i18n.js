// 双语检查：面板里每句中文都要走 tr()，并且在 index.html 的英文对照表里有翻译；后端返回的提示也一样。由 ui_logic.js 调用
const fs = require("fs"), path = require("path");
const CJK = /[\u3000-\u303f\u4e00-\u9fff\uff00-\uffef]/, read = f => fs.readFileSync(path.join(__dirname, "../panel", f), "utf8");

// 找出脚本里的字符串和模板，跳过注释和正则。key 是 tr() 查表用的键，模板里的 ${} 依次写成 {0}、{1}
function strings(src) {
  const out = [];
  const code = (i, end) => {    // end 是 "}" 时，读到配对的大括号为止
    for (let depth = 0, prev = ""; i < src.length; i++) {
      const c = src[i], s = i;
      if (end && c === "}" && !depth--) return i;
      if (c === "{") depth++;
      if (src.startsWith("//", i)) { i = src.indexOf("\n", i); if (i < 0) return src.length; continue; }
      if (src.startsWith("/*", i)) { i = src.indexOf("*/", i) + 1; continue; }
      if (c === '"' || c === "'") { while (src[++i] !== c) if (src[i] === "\\") i++; const t = src.slice(s + 1, i); out.push({ s, e: i + 1, key: JSON.parse(`"${c === "'" ? t.replace(/"/g, '\\"') : t}"`), ok: /\btr\($/.test(src.slice(0, s)) }); }
      else if (c === "`") {
        let key = "", n = 0;
        for (i++; src[i] !== "`"; i++) { if (src.startsWith("${", i)) { key += `{${n++}}`; i = code(i + 2, true); } else if (src[i] === "\\") key += JSON.parse(`"\\${src[++i]}"`); else key += src[i]; }
        out.push({ s, e: i + 1, key, tpl: true, ok: /\btr$/.test(src.slice(Math.max(0, s - 3), s)) });
      } else if (c === "/" && (/[(,=:[!&|?{};+\n]/.test(prev) || !prev || /return $/.test(src.slice(s - 7, s)))) { for (let set = false; ;) { const x = src[++i]; if (x === "\\") i++; else if (x === "[") set = true; else if (x === "]") set = false; else if (x === "/" && !set) break; } }
      if (!/\s/.test(src[i]) || src[i] === "\n") prev = src[i];
    }
    return i;
  };
  code(0); return out;
}

// 页面里写死的文字和属性。带 lang 的元素是语言按钮，本来就不翻译
function statics(html) {
  const body = html.slice(html.indexOf("<body>"), html.indexOf("<script")).replace(/<(\w+)[^>]*\slang="[^>]*>[^<]*<\/\1>/g, "");
  return [...body.matchAll(/>([^<]+)</g), ...body.matchAll(/\s(?:aria-label|title|placeholder|alt)="([^"]*)"/g)].map(m => m[1].trim()).filter(t => CJK.test(t));
}

// 后端的提示。变量统一写成 {#}；拼起来的提示只能查到片段，所以按“对照表里有没有哪个键包含它”来核对
const LOCAL = /没有随机源|无法执行/;    // 只进日志，不会显示在页面上
function backend(pl) {
  return pl.split("\n").map(l => l.replace(/(^|\s)#\s.*$/, "")).filter(l => CJK.test(l)).flatMap(l => [...l.matchAll(/'([^']*)'|"((?:[^"\\]|\\.)*)"/g)].map(m => m[1] ?? m[2]))
    .map(t => (/"error":"([^"]*)"/.exec(t) || [0, t])[1]).filter(t => CJK.test(t) && !LOCAL.test(t)).map(t => t.replace(/\$\w+/g, "{#}"));
}

function check() {
  const html = read("www/index.html"), en = JSON.parse(html.split('<script type="application/json" id="en">')[1].split("</script>")[0]), js = html.split("<script>")[1].split("</script>")[0];
  const used = new Set([...statics(html), html.match(/<title>(.*?)<\/title>/)[1]]), bad = [], found = strings(js).filter(t => CJK.test(t.key));
  for (const t of found) { used.add(t.key); if (!t.ok) bad.push("没有走 tr()：" + t.key); }
  for (const k of used) if (!(k in en)) bad.push("没有英文：" + k);
  const norm = Object.keys(en).map(k => [k, k.replace(/\{\d\}/g, "{#}")]);
  for (const t of backend(read("advd.pl"))) { const hit = norm.filter(([, n]) => n.includes(t)); if (!hit.length) bad.push("后端提示没有英文：" + t); hit.forEach(([k]) => used.add(k)); }
  const args = s => [...new Set([...s.matchAll(/\{(\d)[|}]/g)].map(m => m[1]))].sort().join();
  for (const [k, v] of Object.entries(en)) { if (!used.has(k)) bad.push("对照表里多余的：" + k); if (CJK.test(v)) bad.push("英文里有中文：" + v); if (args(k) !== args(v)) bad.push("变量对不上：" + k); }
  if (/content:"[^"]*[\u4e00-\u9fff]/.test(html)) bad.push("样式里写了中文");
  return { bad, count: Object.keys(en).length };
}
module.exports = { CJK, strings, statics, backend, check };

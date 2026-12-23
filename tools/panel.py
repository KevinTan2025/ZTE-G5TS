"""后台的 HTTP 客户端和两种语言的输出，deploy.py 和 verify.py 共用。只用标准库。"""
import getpass, json, os, pathlib, re, urllib.error, urllib.parse, urllib.request

HOST, PORT = os.environ.get("G5TS_HOST", "192.168.0.1"), 2333
_open = urllib.request.build_opener(urllib.request.ProxyHandler({})).open    # 不走系统代理


# ---- 语言：系统是中文就说中文，其他说英文；G5TS_LANG=zh 或 en 可以指定
LANG = (os.environ.get("G5TS_LANG") or os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or "").lower()
EN = {}
if not LANG.startswith("zh"):    # 后端的提示用面板里的对照表，工具自己的在 en.json
    _here = pathlib.Path(__file__).resolve().parent
    EN = {**json.loads((_here.parent / "panel/www/index.html").read_text(encoding="utf-8").split('id="en">')[1].split("</script>")[0]), **json.loads((_here / "en.json").read_text(encoding="utf-8"))}


def _put(s, v):
    return re.sub(r"\{(\d)(?:\|([^|}]*)\|([^}]*))?\}", lambda m: str(v[int(m[1])]) + ("" if m[2] is None else " " + (m[2] if str(v[int(m[1])]) == "1" else m[3])), s)


def tr(s, *v):
    """中文是原文，也是对照表的键。变量写成 {0}、{1}，写法和面板里的 tr() 一样。"""
    return _put(EN.get(s, s), v)


def tr_err(s):
    """翻译后端和路由器脚本传回来的提示。拼了变量的查不到原句，就拿带变量的键去匹配。"""
    if s in EN:
        return EN[s]
    for k in EN:
        if "{0}" in k and k[0] != "{":
            m = re.fullmatch("(.*)".join(map(re.escape, re.split(r"\{\d\}", k))), s, re.S)
            if m:
                return _put(EN[k], m.groups())
    return s


class Panel:
    def __init__(self, port=PORT, host=HOST):
        self.base, self.token = f"http://{host}:{port}", ""

    def raw(self, path="/", data=None, headers=None, timeout=10):
        try:
            with _open(urllib.request.Request(self.base + path, data=data, headers=headers or {}), timeout=timeout) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()
        except OSError as e:
            return 0, str(e).encode()

    def api(self, action, timeout=60, **p):
        code, out = self.raw("/api", urllib.parse.urlencode({"action": action, "token": self.token, **p}).encode(), timeout=timeout)
        try:
            r = {**json.loads(out), "http": code}
            return {**r, "error": tr_err(r["error"])} if isinstance(r.get("error"), str) else r
        except ValueError:
            return {"ok": 0, "http": code, "error": tr("连不上后台：{0}", out.decode(errors="replace")) if not code else tr("回复不是 JSON")}

    def is_ours(self):
        code, out = self.raw()
        return code == 200 and b"G5TS" in out and b"@pure-begin" in out

    def login(self, pw):
        r = self.api("login", pw=pw)
        self.token = r.get("token", "")
        return r


def ask_password():
    return os.environ.get("ADV_PW") or getpass.getpass(tr("高级后台的口令（第一次安装是 admin）："))

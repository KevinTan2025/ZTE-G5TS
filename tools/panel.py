"""后台的 HTTP 客户端，deploy.py 和 verify.py 共用。只用标准库。"""
import getpass, json, os, urllib.error, urllib.parse, urllib.request

HOST, PORT = os.environ.get("G5TS_HOST", "192.168.0.1"), 2333
_open = urllib.request.build_opener(urllib.request.ProxyHandler({})).open    # 不走系统代理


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
            return {**json.loads(out), "http": code}
        except ValueError:
            return {"ok": 0, "http": code, "error": "连不上后台：" + out.decode(errors="replace") if not code else "回复不是 JSON"}

    def is_ours(self):
        code, out = self.raw()
        return code == 200 and "G5TS 高级后台".encode() in out and b"@pure-begin" in out

    def login(self, pw):
        r = self.api("login", pw=pw)
        self.token = r.get("token", "")
        return r


def ask_password():
    return os.environ.get("ADV_PW") or getpass.getpass("高级后台的口令（第一次安装是 admin）：")

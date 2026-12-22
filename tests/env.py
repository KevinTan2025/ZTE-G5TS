"""在本机用 busybox tcpsvd 跑起真实的后台代码，外部命令换成 tests/fakebin 里的替身。"""
import json, os, pathlib, shutil, signal, socket, subprocess, tempfile, threading, time, urllib.error, urllib.parse, urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
# 发行版自带的 busybox 常常没有 tcpsvd，可以用 BUSYBOX=/路径/busybox 指定一个有的
BUSYBOX = os.environ.get("BUSYBOX") or shutil.which("busybox")
if not BUSYBOX or "tcpsvd" not in subprocess.run([BUSYBOX, "--list"], capture_output=True, text=True).stdout.split():
    raise SystemExit("测试需要带 tcpsvd 的 busybox，请用 BUSYBOX=/路径/busybox 指定")

# 照 2026-12-23 真机的回复写的：有禁止的，有没有名字的，结尾还带着两段支持范围
COPS = '\r\n+COPS: (2,"Demo","Demo","50219",11),(1,"Other","Other","50212",7),(3,"Nope","Nope","502153",7),(1,"","","502159",11),,(0-4),(0-2)\r\n\r\nOK\r\n'

AT = {"AT+COPS=?": COPS, "AT+CSQ": "\r\n+CSQ: 20,99\r\n\r\nOK\r\n",
      "AT+CGEQOSRDP": "\r\n+CGEQOSRDP: 1,9,0,0,0,0,150000,50000\r\n\r\nOK\r\n",
      "AT+C5GQOSRDP": "\r\n+C5GQOSRDP: 1,8,0,0,0,0,500000,50000\r\n+C5GQOSRDP: 2,5\r\n\r\nOK\r\n"}


class Panel:
    def __init__(self, port, password="test-Pass-123", mode="", lan_ip="127.0.0.1", **env):
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="advtest"))
        self.port, self.token = port, ""
        self.base = f"http://{lan_ip}:{port}"
        self.etc, self.dir = self.tmp / "etc", self.tmp / "panel"
        self.etc.mkdir()
        shutil.copytree(ROOT / "panel", self.dir)
        # 路由器的 Perl 可能是裁剪版：测试时禁止加载任何模块，包括 glob() 背后的 File::Glob
        f = self.dir / "advd.pl"
        f.write_text(f.read_text().replace("\n", "\nBEGIN { @INC = (sub { print STDERR qq(需要模块 $_[1]\\n); die }) }\n", 1))
        shutil.copy(ROOT / "panel/ttl.sh", self.etc / "ttl.sh")
        self.zimei = self.tmp / "zimei"
        self.zimei.mkdir()
        shutil.copy(ROOT / "panel/zimei/apply.sh", self.zimei / "apply.sh")
        (self.zimei / "atprobe.pl").symlink_to(ROOT / "tests/fakebin/atprobe.pl")
        (self.zimei / "imei").write_text("004999010640000\n")
        (self.tmp / "state.json.imei").write_text("004999010640000\n")
        (self.etc / "password").write_text(password)
        fake = str(ROOT / "tests/fakebin")
        (self.tmp / "bin").mkdir()
        (self.tmp / "bin/busybox").symlink_to(pathlib.Path(BUSYBOX).resolve())
        self.env = {**os.environ, "PATH": f"{self.tmp}/bin:{fake}:" + os.environ["PATH"], "ADV_PATH_PREFIX": fake, "ADV_ETC": str(self.etc),
                    "ADV_TMP": str(self.tmp / "run"), "ADV_PORT": str(port), "ADV_ZIMEI": str(self.zimei),
                    "ADV_ZIMEI_LOG": str(self.tmp / "zimei.log"), "FAKE_STATE": str(self.tmp / "state.json"),
                    "FAKE_MODE": mode, "FAKE_LAN_IP": lan_ip, "ADV_AT_SOCK": str(self.tmp / "at.sock"), "ADV_OPS_IDLE": "0", **env}
        self.at_got, self.at_reply = [], {**AT, **({"AT+CESQ": "\r\n+CESQ: 99,99,255,255,20,45\r\n\r\nOK\r\n"} if mode == "roam_zero" else {})}

    def _atserver(self, srv):
        """假的 atserver：16 字节的头加正文，和真机一样；搜索要花一点时间"""
        while True:
            try:
                c, _ = srv.accept()
            except OSError:
                return
            with c:
                msg = c.recv(616, socket.MSG_WAITALL)
                cmd = msg[16:16 + int.from_bytes(msg[:2], "little")].decode().strip()
                self.at_got.append((cmd, int.from_bytes(msg[8:16], "little")))
                if cmd == "AT+COPS=?": time.sleep(1.5)
                out = self.at_reply.get(cmd, "\r\nOK\r\n").encode()
                c.sendall(len(out).to_bytes(2, "little") + bytes(14) + out)

    def start(self, **kw):
        if not hasattr(self, "srv"):
            self.srv = socket.socket(socket.AF_UNIX)
            self.srv.bind(self.env["ADV_AT_SOCK"]); self.srv.listen()
            threading.Thread(target=self._atserver, args=(self.srv,), daemon=True).start()
        subprocess.run([BUSYBOX, "ash", str(self.dir / "start.sh")], env=self.env, check=True, timeout=10, **kw)
        for _ in range(60):
            try:
                socket.create_connection((self.base[7:].split(":")[0], self.port), 1).close()
                return self
            except OSError:
                time.sleep(0.1)
        raise RuntimeError("后台没有启动：" + "".join(p.read_text() for p in (self.tmp / "run").glob("*.log")))

    def stop(self):
        self.srv.close()
        for f in (self.tmp / "run").glob("pid.*"):
            try:
                os.kill(int(f.read_text()), signal.SIGKILL)
            except (ValueError, ProcessLookupError):
                pass
        shutil.rmtree(self.tmp, ignore_errors=True)

    def raw(self, path="/api", data=None, headers=None, method=None):
        req = urllib.request.Request(self.base + path, data=data, headers=headers or {}, method=method)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(req, timeout=60) as r:
                return r.status, r.read(), dict(r.headers)
        except urllib.error.HTTPError as e:
            return e.code, e.read(), dict(e.headers)

    def api(self, action, headers=None, **p):
        body = urllib.parse.urlencode({"action": action, "token": self.token, **p}).encode()
        code, out, _ = self.raw(data=body, headers=headers)
        return {"http": code, **json.loads(out)}

    def login(self, pw="test-Pass-123"):
        r = self.api("login", pw=pw)
        self.token = r.get("token", "")
        return r

    def state(self):
        return json.loads((self.tmp / "state.json").read_text())

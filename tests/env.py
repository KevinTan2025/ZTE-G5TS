"""在本机用 busybox tcpsvd 跑起真实的后台代码，外部命令换成 tests/fakebin 里的替身。"""
import json, os, pathlib, shutil, signal, socket, subprocess, tempfile, time, urllib.error, urllib.parse, urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
# 发行版自带的 busybox 常常没有 tcpsvd，可以用 BUSYBOX=/路径/busybox 指定一个有的
BUSYBOX = os.environ.get("BUSYBOX") or shutil.which("busybox")
if not BUSYBOX or "tcpsvd" not in subprocess.run([BUSYBOX, "--list"], capture_output=True, text=True).stdout.split():
    raise SystemExit("测试需要带 tcpsvd 的 busybox，请用 BUSYBOX=/路径/busybox 指定")


class Panel:
    def __init__(self, port, password="test-Pass-123", mode="", trial=False, lan_ip="127.0.0.1", **env):
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="adv2test"))
        self.port, self.token = port, ""
        self.base = f"http://{lan_ip}:{port}"
        self.etc, self.dir = self.tmp / "etc", self.tmp / "panel"
        self.etc.mkdir()
        shutil.copytree(ROOT / "panel", self.dir)
        # 路由器的 Perl 可能是裁剪版：测试时禁止加载任何模块，包括 glob() 背后的 File::Glob
        f = self.dir / "advd.pl"
        f.write_text(f.read_text().replace("\n", "\nBEGIN { @INC = (sub { print STDERR qq(需要模块 $_[1]\\n); die }) }\n", 1))
        shutil.copy(ROOT / "panel/ttl.sh", self.etc / "ttl.sh")
        (self.etc / "v1").mkdir()
        shutil.copy(ROOT / "tests/fake_v1.pl", self.etc / "v1/advd.pl")
        self.zimei = self.tmp / "zimei"
        self.zimei.mkdir()
        shutil.copy(ROOT / "panel/zimei/apply.sh", self.zimei / "apply.sh")
        (self.zimei / "atprobe.pl").symlink_to(ROOT / "tests/fakebin/atprobe.pl")
        (self.zimei / "imei").write_text("004999010640000\n")
        (self.tmp / "state.json.imei").write_text("004999010640000\n")
        (self.etc / "password").write_text(password)
        if trial:
            (self.dir / "trial").touch()
        fake = str(ROOT / "tests/fakebin")
        (self.tmp / "bin").mkdir()
        (self.tmp / "bin/busybox").symlink_to(pathlib.Path(BUSYBOX).resolve())
        self.env = {**os.environ, "PATH": f"{self.tmp}/bin:{fake}:" + os.environ["PATH"], "ADV_PATH_PREFIX": fake, "ADV_ETC": str(self.etc),
                    "ADV_TMP": str(self.tmp / "run"), "ADV_PORT": str(port), "ADV_ZIMEI": str(self.zimei),
                    "ADV_ZIMEI_LOG": str(self.tmp / "zimei.log"), "FAKE_STATE": str(self.tmp / "state.json"),
                    "FAKE_MODE": mode, "FAKE_LAN_IP": lan_ip, **env}

    def start(self, **kw):
        subprocess.run([BUSYBOX, "ash", str(self.dir / "start.sh")], env=self.env, check=True, timeout=10, **kw)
        for _ in range(60):
            try:
                socket.create_connection((self.base[7:].split(":")[0], self.port), 1).close()
                return self
            except OSError:
                time.sleep(0.1)
        raise RuntimeError("后台没有启动：" + "".join(p.read_text() for p in (self.tmp / "run").glob("*.log")))

    def stop(self):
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

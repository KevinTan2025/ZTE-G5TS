#!/usr/bin/env python3
"""部署工具测试：假的 rootctl.py 在临时目录里执行真实的安装脚本。占用本机 2333 和 2334 端口。
BUSYBOX=/路径/busybox python3 tests/test_deploy.py"""
import os, pathlib, shutil, subprocess, sys, tarfile, tempfile, time, unittest, urllib.request
sys.path[:0] = [str(pathlib.Path(__file__).parent), str(pathlib.Path(__file__).parent.parent / "tools")]
os.environ["G5TS_HOST"] = "127.0.0.1"
from env import BUSYBOX, ROOT
from panel import Panel

ROOTCTL = '''import os, pathlib, subprocess, sys
armed = pathlib.Path(__file__).with_name("armed")
cmd = sys.argv[1]
if cmd == "root":
    armed.touch()
    s = sys.stdin.read()
    if os.environ.get("CORRUPT"): s = s.replace("1f8b08", "1f8b09")
    r = subprocess.run([os.environ["BUSYBOX"], "ash"], input=s, capture_output=True, text=True, timeout=20)
    o = r.stdout + r.stderr
    if os.environ.get("CUT"): o = o[:len(o) // 3] + o[-20:]
    print(o)
elif cmd == "restore":
    if not os.environ.get("STUCK"): armed.unlink(missing_ok=True)
elif cmd == "status":
    print("armed:", armed.exists())
'''
V1_START = '''#!/bin/sh
for f in /proc/self/fd/*; do f=${f##*/}; [ "$f" -gt 2 ] 2>/dev/null && eval "exec $f>&-" 2>/dev/null; done
busybox tcpsvd -v -c 20 -b 20 0.0.0.0 2333 "$ADV_ETC/advd.pl" </dev/null >/dev/null 2>&1 &
'''


class Deploy(unittest.TestCase):
    def setUp(self):
        self.r = pathlib.Path(tempfile.mkdtemp(prefix="adv2dep"))
        self.a, self.poc = self.r / "etc/adv", self.r / "poc"
        for d in (self.a / "www", self.r / "bin", self.r / "tmp", self.poc): d.mkdir(parents=True)
        (self.poc / "rootctl.py").write_text(ROOTCTL)
        for n in ("busybox", "sh"): (self.r / "bin" / n).symlink_to(pathlib.Path(BUSYBOX).resolve())    # 路由器的 sh 就是 busybox ash
        shutil.copy(ROOT / "tests/fake_v1.pl", self.a / "advd.pl"); shutil.copy(ROOT / "panel/ttl.sh", self.a / "ttl.sh")
        (self.a / "start.sh").write_text(V1_START); (self.a / "start.sh").chmod(0o700)
        (self.a / "www/index.html").write_text("v1 page"); (self.a / "password").write_text("admin"); (self.a / "ttl.conf").write_text("64\n")
        (self.a / "extra.bin").write_bytes(bytes(range(256)) * 40); (self.a / "empty").touch(); (self.r / "etc/rc.local").write_text("# 别人的内容\n"); (self.r / "etc/config").mkdir(); (self.r / "etc/config/wireless").write_text("key secret\n")
        fake = str(ROOT / "tests/fakebin")
        self.env = {**os.environ, "PATH": f"{self.r}/bin:{fake}:" + os.environ["PATH"], "ADV_PATH_PREFIX": fake, "ADV_ETC": str(self.a), "BUSYBOX": BUSYBOX,
                    "ADV_TMP": str(self.r / "tmp/adv2"), "ADV_ZIMEI": str(self.r / "etc/zimei"), "ADV_ZIMEI_LOG": str(self.r / "tmp/zimei.log"),
                    "FAKE_STATE": str(self.r / "state.json"), "FAKE_LAN_IP": "127.0.0.1", "ADV2_TEST_ROOT": str(self.r), "G5TS_PW": "x", "ADV_PW": "admin"}
        subprocess.run([BUSYBOX, "ash", self.a / "start.sh"], env=self.env, check=True)
        self.before = self.files()
        for _ in range(30):
            if self.page(2333) == "v1 page": break
            time.sleep(0.1)

    def tearDown(self):
        for c in pathlib.Path("/proc").glob("[0-9]*/environ"):    # 只停本次测试自己启动的进程
            try:
                if str(self.r).encode() in c.read_bytes() and int(c.parent.name) != os.getpid(): os.kill(int(c.parent.name), 9)
            except OSError: pass
        shutil.rmtree(self.r, ignore_errors=True)

    def files(self): return {str(f.relative_to(self.a)): (f.read_bytes(), f.stat().st_mode) for f in self.a.rglob("*") if f.is_file()}

    def page(self, port):
        out = Panel(port, "127.0.0.1").raw()[1].decode(errors="replace")
        return "v2" if "@pure-begin" in out else out if out == "v1 page" else None

    def backups(self): return sorted((self.r / "bk").glob("*.tar.gz"))

    def dep(self, mode, rc=0, *args, **env):
        r = subprocess.run([sys.executable, ROOT / "tools/deploy.py", mode, "--poc", self.poc, "--backup-dir", self.r / "bk", *args], env={**self.env, **env}, capture_output=True, text=True, timeout=100)
        self.assertEqual(r.returncode, rc, r.stdout + r.stderr)
        if not env.get("STUCK"): self.assertFalse((self.poc / "armed").exists())
        return r.stdout + r.stderr

    def test_trial_and_remove(self):
        self.dep("trial")
        self.assertEqual((self.page(2333), self.page(2334)), ("v1 page", "v2")); self.assertEqual(self.files(), self.before); self.assertEqual(len(self.backups()), 1)
        z = self.r / "etc/zimei"
        self.assertEqual((z / "atprobe.pl").read_bytes(), (ROOT / "panel/zimei/atprobe.pl").read_bytes())
        self.assertEqual((z / "apply.sh").read_bytes(), (ROOT / "panel/zimei/apply.sh").read_bytes())
        self.assertEqual((self.r / "etc/rc.local").read_text().count("ZIMEI_REAPPLY_START"), 1)
        self.dep("trial"); self.assertEqual(self.page(2334), "v2")
        self.assertEqual((self.r / "etc/rc.local").read_text().count("ZIMEI_REAPPLY_START"), 1, "重复安装不能重复追加 rc.local")
        p = Panel(2334, "127.0.0.1"); p.login("admin"); self.assertEqual(p.api("caps")["trial"], 1); self.assertEqual(p.api("caps")["imei"], 1); self.assertEqual(p.api("at", cmd="ATI")["data"]["ok"], 1)
        self.dep("remove"); time.sleep(0.3)
        self.assertEqual((self.page(2333), self.page(2334)), ("v1 page", None)); self.assertFalse((self.r / "etc/adv2").exists())

    def test_promote_and_rollback(self):
        self.dep("trial"); self.dep("promote")
        self.assertEqual((self.page(2333), self.page(2334)), ("v2", None))
        p = Panel(2333, "127.0.0.1"); p.login("admin")
        self.assertEqual(p.api("at", cmd="AT+CSQ")["data"]["text"], "AT+CSQ\r\nOK"); self.assertEqual(p.api("ttl")["v4"], 64)
        self.dep("promote"); self.assertEqual(self.page(2333), "v2")    # 再装一次不能把 v2 当成 v1 备份
        self.dep("rollback"); time.sleep(0.5)
        self.assertEqual(self.page(2333), "v1 page")
        now = self.files(); now.pop("token", None); self.assertEqual(now, self.before)
        self.dep("rollback", rc=1); self.assertEqual(self.page(2333), "v1 page")

    def test_backup_changes_nothing_and_restores_a_lost_panel(self):
        (self.a / "token").write_text("session"); before = self.files()
        self.assertIn("逐个校验一致", self.dep("backup")); self.assertEqual(self.files(), before); self.assertFalse((self.r / "etc/adv2").exists())
        (bk,) = self.backups(); self.assertEqual((bk.stat().st_mode & 0o777, bk.parent.stat().st_mode & 0o777), (0o600, 0o700))
        with tarfile.open(bk) as t:
            got = {m.name: (t.extractfile(m).read(), m.mode) for m in t if m.isfile()}
        self.assertEqual({k[8:]: v for k, v in got.items() if k.startswith("etc/adv/")}, {k: (d, m & 0o777) for k, (d, m) in self.before.items()})    # token 不在里面
        self.assertEqual((got["etc/rc.local"][0].decode(), got["etc/config/wireless"][0]), ("# 别人的内容\n", b"key secret\n"))
        self.dep("promote"); self.assertEqual(self.page(2333), "v2"); shutil.rmtree(self.a / "www"); (self.a / "start.sh").unlink()    # 新版被弄坏
        self.assertIn("已还原", self.dep("restore", 0, "--from", bk)); time.sleep(0.3)
        self.assertEqual(self.page(2333), "v1 page"); now = self.files(); now.pop("token", None); self.assertEqual(now, self.before)
        self.dep("promote"); self.assertEqual(self.page(2333), "v2")    # 还原之后还能再装

    def test_incomplete_backup_blocks_install(self):
        for mode in ("trial", "promote", "backup"):
            self.assertIn("备份没有成功", self.dep(mode, rc=1, CUT="1"))
        self.assertEqual((self.page(2333), self.page(2334), self.files(), self.backups()), ("v1 page", None, self.before, []))
        (self.a / "start.sh").rename(self.a / "x"); self.assertIn("缺少 /etc/adv/start.sh", self.dep("trial", rc=1)); self.assertFalse((self.r / "etc/adv2").exists())

    def test_corrupt_transfer_changes_nothing(self):
        self.assertIn("校验不符", self.dep("promote", rc=1, CORRUPT="1"))
        self.assertEqual((self.page(2333), self.files()), ("v1 page", self.before))

    def test_promote_that_cannot_start_rolls_back(self):
        self.assertIn("已换回 v1", self.dep("promote", rc=1, FAKE_LAN_IP="203.0.113.1"))    # 绑不上的地址
        now = self.files(); now.pop("token", None)
        self.assertEqual((self.page(2333), now), ("v1 page", self.before))

    def test_reports_when_root_entry_stays_open(self):
        self.assertIn("警告：不能确认", self.dep("trial", rc=2, STUCK="1"))


if __name__ == "__main__":
    unittest.main(verbosity=1)

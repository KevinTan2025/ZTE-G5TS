#!/usr/bin/env python3
"""部署工具测试：假的 rootctl.py 在临时目录里执行真实的安装脚本。占用本机 2333 端口。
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
# 路由器上原来就有的另一个后台：没有 pid 文件，监听所有地址
OLD = '''#!/usr/bin/perl
$| = 1; sysread(STDIN, my $b, 4096);
print "HTTP/1.1 200 OK\\r\\nContent-Length: 8\\r\\n\\r\\nold page";
'''
OLD_START = '''#!/bin/sh
for f in /proc/self/fd/*; do f=${f##*/}; [ "$f" -gt 2 ] 2>/dev/null && eval "exec $f>&-" 2>/dev/null; done
busybox tcpsvd -v -c 20 -b 20 0.0.0.0 2333 "$ADV_ETC/advd.pl" </dev/null >/dev/null 2>&1 &
'''


class Deploy(unittest.TestCase):
    def setUp(self):
        self.r = pathlib.Path(tempfile.mkdtemp(prefix="advdep"))
        self.a, self.poc = self.r / "etc/adv", self.r / "poc"
        for d in (self.a / "www", self.r / "bin", self.r / "tmp", self.poc): d.mkdir(parents=True)
        (self.poc / "rootctl.py").write_text(ROOTCTL)
        for n in ("busybox", "sh"): (self.r / "bin" / n).symlink_to(pathlib.Path(BUSYBOX).resolve())    # 路由器的 sh 就是 busybox ash
        (self.a / "advd.pl").write_text(OLD); (self.a / "advd.pl").chmod(0o700); (self.a / "ttl.sh").write_text("# old\n")
        (self.a / "start.sh").write_text(OLD_START); (self.a / "start.sh").chmod(0o700)
        (self.a / "www/index.html").write_text("old"); (self.a / "password").write_text("admin"); (self.a / "ttl.conf").write_text("64\n")
        (self.a / "extra.bin").write_bytes(bytes(range(256)) * 40); (self.a / "empty").touch(); (self.r / "etc/rc.local").write_text("# 别人的内容\n"); (self.r / "etc/config").mkdir(); (self.r / "etc/config/wireless").write_text("key secret\n")
        fake = str(ROOT / "tests/fakebin")
        self.env = {**os.environ, "PATH": f"{self.r}/bin:{fake}:" + os.environ["PATH"], "ADV_PATH_PREFIX": fake, "ADV_ETC": str(self.a), "BUSYBOX": BUSYBOX,
                    "ADV_TMP": str(self.r / "tmp/adv"), "ADV_ZIMEI": str(self.r / "etc/zimei"), "ADV_ZIMEI_LOG": str(self.r / "tmp/zimei.log"),
                    "FAKE_STATE": str(self.r / "state.json"), "FAKE_LAN_IP": "127.0.0.1", "ADV2_TEST_ROOT": str(self.r), "G5TS_PW": "x", "ADV_PW": "admin", "DEPLOY_MAX_WAIT": "6", "G5TS_LANG": "zh"}
        subprocess.run([BUSYBOX, "ash", self.a / "start.sh"], env=self.env, check=True)
        self.before = self.files()
        for _ in range(30):
            if self.page() == "old page": break
            time.sleep(0.1)
        else: self.fail("测试用的旧后台没有启动")

    def tearDown(self):
        for c in pathlib.Path("/proc").glob("[0-9]*/environ"):    # 只停本次测试自己启动的进程
            try:
                if str(self.r).encode() in c.read_bytes() and int(c.parent.name) != os.getpid(): os.kill(int(c.parent.name), 9)
            except OSError: pass
        while Panel(host="127.0.0.1").raw()[0]: time.sleep(0.1)    # 端口放开了，下一个测试才能用
        shutil.rmtree(self.r, ignore_errors=True)

    def files(self): return {str(f.relative_to(self.a)): (f.read_bytes(), f.stat().st_mode) for f in self.a.rglob("*") if f.is_file()}

    def page(self):
        out = Panel(host="127.0.0.1").raw()[1].decode(errors="replace")
        return "new" if "@pure-begin" in out else out if out == "old page" else None

    def boots(self):
        rc = (self.r / "etc/rc.local").read_text()
        return rc.count("ADV_PANEL_START"), rc.count("/etc/adv/start.sh ] && /etc/adv/start.sh\n"), rc.count("ZIMEI_REAPPLY_START")

    def leftovers(self): return sorted(p.name for p in (self.r / "etc").glob("*adv*") if p != self.a) + sorted(p.name for p in (self.r / "etc").glob(".adv*"))

    def backups(self): return sorted((self.r / "bk").glob("*.tar.gz"))

    def dep(self, mode, rc=0, *args, **env):
        r = subprocess.run([sys.executable, ROOT / "tools/deploy.py", mode, "--poc", self.poc, "--backup-dir", self.r / "bk", *args], env={**self.env, **env}, capture_output=True, text=True, timeout=100)
        self.assertEqual(r.returncode, rc, r.stdout + r.stderr)
        if not env.get("STUCK"): self.assertFalse((self.poc / "armed").exists())
        return r.stdout + r.stderr

    def test_install_replaces_the_old_panel_and_keeps_settings(self):
        (self.a / "token").write_text("session"); (self.a / "tasks").write_text("t|0|04:30|0|sh|74727565\n")
        self.assertIn("登录正常", self.dep("install"))
        self.assertEqual((self.page(), self.leftovers(), self.boots(), len(self.backups())), ("new", [], (1, 1, 1), 1))
        now = self.files()
        for n in ("advd.pl", "start.sh", "ttl.sh", "www/index.html"): self.assertEqual(now[n][0], (ROOT / "panel" / n).read_bytes())
        for n in ("password", "ttl.conf", "extra.bin"): self.assertEqual(now[n], self.before[n])
        self.assertIn("tasks", now); self.assertNotIn("token", now)
        for n in ("atprobe.pl", "apply.sh"): self.assertEqual((self.r / "etc/zimei" / n).read_bytes(), (ROOT / "panel/zimei" / n).read_bytes())
        p = Panel(host="127.0.0.1"); p.login("admin"); self.assertEqual((p.api("ttl")["v4"], p.api("caps")["imei"]), (64, 1))
        self.dep("install"); self.assertEqual((self.page(), self.leftovers(), self.boots()), ("new", [], (1, 1, 1)))    # 更新一次，开机命令不能重复

    def test_first_install(self):
        subprocess.run(["pkill", "-9", "-f", f"tcpsvd .*{self.a}/advd.pl"], check=True); shutil.rmtree(self.a)
        self.assertIn("2333 上没有页面", self.dep("install", rc=1, FAKE_LAN_IP="203.0.113.1")); self.assertFalse(self.a.exists())    # 装不上时不留下东西
        out = self.dep("install", G5TS_LANG="en"); self.assertEqual((self.page(), self.leftovers(), self.boots()), ("new", [], (1, 1, 1)))
        self.assertIn("login works", out); self.assertNotRegex(out, "[\u3000-\u303f\u4e00-\u9fff\uff00-\uffef]")
        self.assertEqual(((self.a / "password").read_text(), (self.a / "password").stat().st_mode & 0o777), ("admin\n", 0o600))

    def test_backup_changes_nothing_and_restores_a_lost_panel(self):
        (self.a / "token").write_text("session"); before = self.files()
        self.assertIn("逐个校验一致", self.dep("backup")); self.assertEqual((self.files(), self.leftovers()), (before, []))
        (bk,) = self.backups(); self.assertEqual((bk.stat().st_mode & 0o777, bk.parent.stat().st_mode & 0o777), (0o600, 0o700))
        with tarfile.open(bk) as t:
            got = {m.name: (t.extractfile(m).read(), m.mode) for m in t if m.isfile()}
        self.assertEqual({k[8:]: v for k, v in got.items() if k.startswith("etc/adv/")}, {k: (d, m & 0o777) for k, (d, m) in self.before.items()})    # token 不在里面
        self.assertEqual((got["etc/rc.local"][0].decode(), got["etc/config/wireless"][0]), ("# 别人的内容\n", b"key secret\n"))
        self.dep("install"); self.assertEqual(self.page(), "new"); shutil.rmtree(self.a / "www"); (self.a / "start.sh").unlink()    # 新版被弄坏
        self.assertIn("已还原", self.dep("restore", 0, "--from", bk))
        self.assertEqual((self.page(), self.files(), self.leftovers()), ("old page", self.before, []))
        self.dep("install"); self.assertEqual(self.page(), "new")    # 还原之后还能再装

    def test_incomplete_backup_blocks_install(self):
        for mode in ("install", "backup"):
            self.assertIn("备份没有成功", self.dep(mode, rc=1, CUT="1"))
        self.assertEqual((self.page(), self.files(), self.leftovers(), self.backups()), ("old page", self.before, [], []))
        (self.a / "start.sh").rename(self.a / "x"); self.assertIn("缺少 /etc/adv/start.sh", self.dep("install", rc=1)); self.assertEqual(self.page(), "old page")

    def test_corrupt_transfer_changes_nothing(self):
        self.assertIn("校验不符", self.dep("install", rc=1, CORRUPT="1"))
        self.assertIn("the checksum did not match after the transfer, nothing was changed: advd.pl", self.dep("install", rc=1, CORRUPT="1", G5TS_LANG="en"))    # 路由器脚本只说中文，由工具翻译
        self.assertEqual((self.page(), self.files(), self.leftovers()), ("old page", self.before, []))

    def test_install_that_cannot_start_puts_the_old_panel_back(self):
        self.assertIn("已换回安装前的文件，页面能打开", self.dep("install", rc=1, FAKE_LAN_IP="203.0.113.1"))    # 绑不上的地址
        self.assertEqual((self.page(), self.files(), self.leftovers()), ("old page", self.before, []))

    def test_reports_when_root_entry_stays_open(self):
        self.assertIn("警告：不能确认", self.dep("install", rc=2, STUCK="1"))


if __name__ == "__main__":
    unittest.main(verbosity=1)

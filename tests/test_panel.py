#!/usr/bin/env python3
"""后台逻辑测试：BUSYBOX=/路径/busybox python3 tests/test_panel.py（另需 perl、node）
不带参数时各组同时跑；带参数时等同 unittest，例如 T.test_ttl。"""
import os, pathlib, re, subprocess, sys, time, unittest
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from env import ROOT, Panel


class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Panel(23391)
        cls.addClassCleanup(cls.p.stop)    # 启动或登录失败时也要收尾，否则旧进程会占着端口
        cls.p.start()
        assert cls.p.login()["ok"] == 1

    def ok(self, action, **kw):
        r = self.p.api(action, **kw)
        self.assertEqual(r.get("ok"), 1, (action, kw, r))
        return r

    def bad(self, action, **kw):
        r = self.p.api(action, **kw)
        self.assertEqual(r.get("ok"), 0, (action, kw, r))
        return r

    def test_no_modules_and_clean_under_strict(self):
        src = (ROOT / "panel/advd.pl").read_text()
        self.assertIsNone(re.search(r"^\s*(use|require)\s", src, re.M))
        r = subprocess.run(["perl", "-Mstrict", "-Mwarnings", "-c", ROOT / "panel/advd.pl"], capture_output=True, text=True)
        self.assertEqual(r.stderr.strip().splitlines(), [f"{ROOT}/panel/advd.pl syntax OK"])

    def test_page_and_headers(self):
        code, body, h = self.p.raw("/")
        self.assertEqual(code, 200)
        self.assertIn("G5TS 高级后台", body.decode())
        self.assertIn("default-src 'none'", h["Content-Security-Policy"])
        self.assertNotRegex(body.decode(), r"(src|href)=\"https?://")
        for path in ("/../etc/passwd", "/start.sh", "/cgi-bin/x"):
            self.assertEqual(self.p.raw(path)[0], 404)

    def test_auth(self):
        q = Panel.__new__(Panel); q.__dict__.update(self.p.__dict__); q.token = ""
        self.assertEqual(q.api("sys")["http"], 401)
        q.token = "0" * 32
        self.assertEqual(q.api("sys")["http"], 401)
        q.token = "../../../etc/password"
        self.assertEqual(q.api("sys")["http"], 401)
        self.assertEqual(q.raw("/down?mb=1", data=b"")[0], 401)

    def test_rebinding_and_cross_origin(self):
        self.assertEqual(self.p.api("sys", headers={"Host": "evil.example:2333"})["http"], 403)
        self.assertEqual(self.p.api("sys", headers={"Origin": "http://evil.example"})["http"], 403)
        self.assertEqual(self.p.api("sys", headers={"Origin": self.p.base})["http"], 200)

    def test_peer_must_be_in_lan_subnet(self):
        def peer(ip, **env):
            r = subprocess.run([self.p.dir / "advd.pl"], input=b"GET / HTTP/1.1\r\nHost: 192.168.0.1:2333\r\n\r\n", capture_output=True,
                               env={**self.p.env, "TCPREMOTEIP": ip, "ADV_LAN_IP": "192.168.0.1", "ADV_NETMASK": "255.255.255.0", **env})
            return int(r.stdout.split()[1])
        self.assertEqual(peer("192.168.0.77"), 200)
        for ip in ("10.20.30.40", "100.64.1.2", "172.16.0.9", "192.168.1.5", "8.8.8.8", "::1", "junk"):
            self.assertEqual(peer(ip), 403, ip)
        self.assertEqual(peer("192.168.1.5", ADV_NETMASK="255.255.0.0"), 200)

    def test_caps(self):
        c = self.ok("caps")["calls"]
        self.assertEqual(c["netinfo"]["have"], 1)
        self.assertEqual(c["nbr_scan"]["have"], 0)
        self.assertEqual([k for k, v in c.items() if v["unknown_args"]], [])

    def test_sys(self):
        s = self.ok("sys")
        self.assertGreater(s["mem"]["MemTotal"], 0)
        self.assertGreaterEqual(len(s["cpu"]), 2)
        self.assertEqual(len(s["load"]), 3)
        self.assertTrue(all(len(n) == 3 for n in s["net"]))
        self.assertEqual(s["weak"], 0)

    def test_batch_reads_only(self):
        r = self.ok("batch", names="netinfo,sim,reset_locks,nosuch,offline_list")
        self.assertEqual(sorted(r["data"]), ["netinfo", "offline_list", "sim"])

    def test_bands(self):
        self.ok("band_lte", lte_band_mask=str(1 << 2 | 1 << 39))
        self.ok("band_sa", nr5g_sa_band_lock="78")
        self.ok("band_nsa", nr5g_band="28")
        n = self.ok("netinfo")["data"]
        self.assertEqual((n["lte_band_lock"], n["nr5g_sa_band_lock"], n["nr5g_nsa_band_lock"]), (hex(1 << 2 | 1 << 39), "78", "28"))
        self.assertEqual(self.p.state()["calls"][-4][2], {"is_gw_band": "0", "gw_band_mask": "0", "is_lte_band": "1", "lte_band_mask": str(1 << 2 | 1 << 39)})
        self.ok("reset_locks")
        self.assertEqual(self.ok("netinfo")["data"]["lte_band_lock"], "0xa0080800d5")

    def test_cell_lock(self):
        self.ok("cell_nr", lock_nr_pci="630", lock_nr_earfcn="634080", lock_nr_cell_band="78")
        self.assertEqual(self.ok("netinfo")["data"]["lock_nr_cell"], "630,634080,78")
        self.ok("cell_nr", lock_nr_pci="0", lock_nr_earfcn="0", lock_nr_cell_band="0")
        self.assertEqual(self.ok("netinfo")["data"]["lock_nr_cell"], "")

    def test_rejects_bad_args(self):
        for action, kw in [("band_lte", {"lte_band_mask": "0"}), ("band_lte", {"lte_band_mask": "0x5"}), ("band_lte", {}),
                           ("band_sa", {"nr5g_sa_band_lock": "78;reboot"}), ("cell_nr", {"lock_nr_pci": "1", "lock_nr_earfcn": "2", "lock_nr_cell_band": '78"'}),
                           ("set_mode", {"net_select": "Only_LTE\nx"}), ("set_mode", {"net_select": "Evil"}), ("sms_send", {"number": "$(id)"}),
                           ("apn_add", {"profilename": 'a"b', "wanapn": "x", "pdpType": "1"}), ("at", {"cmd": "ls"}), ("at", {"cmd": "AT\nAT"}),
                           ("ttl_set", {"ttl": "0"}), ("ttl_set", {"ttl": "256"}), ("ttl_set", {"ttl": "64;id"}), ("wifi_set", {"target": "x", "on": "1"}),
                           ("nosuch", {}), ("log", {"which": "../x"})]:
            self.bad(action, **kw)

    def test_missing_method_is_reported(self):
        self.assertEqual(self.bad("nbr_scan")["rc"], 3)

    def test_data_switch(self):
        self.ok("wwan_set", connect_mode="0", enable="0")
        self.assertEqual(self.ok("wwan")["data"]["connect_status"], "disconnected")
        self.ok("wwan_set", connect_mode="1", enable="1")
        self.assertEqual(self.ok("wwan")["data"]["connect_status"], "ipv4_ipv6_connected")
        self.assertEqual(self.p.state()["calls"][-2][2], {"source_module": "web", "cid": 1, "enable": 1, "connect_mode": 1})

    def test_apn(self):
        self.ok("apn_add", profilename="测试", wanapn="my.apn", pdpType="3")
        a = self.ok("apn_manu")["data"]["apnListArray"][-1]
        self.assertEqual((a["profilename"], a["pdpType"], a["pppAuthMode"], a["password"]), ("测试", 3, 0, ""))
        self.ok("apn_use", profileId=a["profileId"]); self.ok("apn_mode_set", apn_mode="1"); self.ok("apn_mode_set", apn_mode="0")
        self.ok("apn_del", profileId=a["profileId"])

    def test_sms(self):
        self.ok("sms_send", number="+60123456789", sms_time="26;12;22;21;00;00;+8", message_body="4F60597D", encode_type="UNICODE")
        m = self.ok("sms_list", mem_store="1")["data"]["messages"][0]
        self.assertEqual((m["number"], m["content"]), ("+60123456789", "4F60597D"))
        self.ok("sms_read", id=f"{m['id']};"); self.ok("sms_del", id=f"{m['id']};")
        self.assertNotIn(m["id"], [x["id"] for x in self.ok("sms_list", mem_store="1")["data"]["messages"]])

    def test_wifi(self):
        self.ok("wifi_set", target="2g", on="0")
        self.assertEqual(self.ok("wlan")["data"]["radio2_disabled"], "1")
        self.ok("wifi_set", target="2g", on="1")

    def test_ttl(self):
        r = self.ok("ttl_set", ttl="64")
        self.assertEqual((r["v4"], r["v6"], r["conf"]), (64, 64, 64))
        self.assertEqual(self.ok("ttl_set", ttl="65")["v4"], 65)
        r = self.ok("ttl_off")
        self.assertEqual((r["v4"], r["v6"], r["conf"]), (None, None, None))

    def test_at_goes_through_v1(self):
        r = self.ok("at", cmd="AT+CSQ")
        self.assertEqual(r["data"]["resp"], "AT+CSQ\r\nOK")

    def test_terminal(self):
        r = self.ok("term", cmd="cd /usr; printf '%s\\n' 'a\"b\\c 中文'; false", cwd="/")
        self.assertEqual((r["out"], r["rc"], r["cwd"]), ("a\"b\\c 中文\n", 1, "/usr"))
        r = self.ok("term", cmd="printf 'x\\377y\\001'", cwd="/")
        self.assertEqual(r["out"], "x\ufffdy\x01")
        t = time.time()
        r = self.ok("term", cmd="sleep 30 & sleep 30", cwd="/", timeout="1")
        self.assertEqual(r["timeout"], 1); self.assertLess(time.time() - t, 5)
        self.assertLessEqual(len(self.ok("term", cmd="head -c 900000 /dev/zero | tr '\\0' a", cwd="/")["out"]), 262144)

    def test_tasks(self):
        sh = f"echo hi > {self.p.tmp}/ran".encode().hex()
        lt = time.localtime()
        dow = str((lt.tm_wday + 1) % 7)
        self.bad("tasks_save", tasks="a|1|25:00|0|reboot|"); self.bad("tasks_save", tasks="a|1|05:00|0|evil|"); self.bad("tasks_save", tasks="a|1|05:00|0|sh|zz")
        now = time.strftime("%H:%M", time.localtime(time.time()))
        self.ok("tasks_save", tasks=f"t1|1|{now}|{dow}|sh|{sh}\nt2|0|{now}|0123456|reboot|\nt3|1|{now}|{(int(dow) + 1) % 7}|reboot|")
        self.assertEqual(len(self.ok("tasks")["tasks"]), 3)
        ran = self.p.tmp / "ran"
        for _ in range(2):
            subprocess.run([self.p.dir / "advd.pl", "--tick"], env=self.p.env, check=True)
        if time.strftime("%H:%M") == now:
            self.assertEqual(ran.read_text(), "hi\n")
            self.assertEqual(self.ok("tasks")["log"].count(" sh "), 1)
            self.assertNotIn("reboot", self.ok("tasks")["log"])
        self.ok("task_run", act="mode", arg="Only_LTE")
        self.assertEqual(self.ok("netinfo")["data"]["net_select"], "Only_LTE")
        self.ok("task_run", act="mode", arg="NETWORK_auto"); self.ok("tasks_save", tasks="")

    def test_boot_script(self):
        self.ok("boot_save", text="#!/bin/sh\r\necho 1\r\n")
        f = self.p.etc / "boot.sh"
        self.assertEqual(f.read_text(), "#!/bin/sh\necho 1\n"); self.assertTrue(os.access(f, os.X_OK))
        self.ok("boot_save", text=""); self.assertFalse(f.exists())

    def test_logs(self):
        self.assertIn("系统日志", self.ok("log", which="system")["text"])
        self.assertIn("login", self.ok("log", which="audit")["text"])

    def test_speed(self):
        h = {"X-Token": self.p.token}
        code, body, _ = self.p.raw("/down?mb=3", data=b"", headers=h)
        self.assertEqual((code, len(body)), (200, 3 << 20))
        code, body, _ = self.p.raw("/up", data=b"\0" * (3 << 20), headers=h)
        self.assertEqual(body, b'{"ok":1,"bytes":3145728}')

    def test_bodies(self):
        self.assertEqual(self.p.raw(data=b"x" * 70000)[0], 413)
        self.assertEqual(self.p.raw("/api")[0], 405)


class Fresh(unittest.TestCase):
    def test_weak_password_blocks_terminal_then_change(self):
        p = Panel(23392, password="admin\n").start()
        try:
            p.login("admin")
            self.assertEqual(p.api("sys")["weak"], 1)
            self.assertEqual(p.api("term", cmd="id")["ok"], 0)
            self.assertEqual(p.api("passwd", old="x", new="longenough1")["ok"], 0)
            self.assertEqual(p.api("passwd", old="admin", new="short")["ok"], 0)
            self.assertEqual(p.api("passwd", old="admin", new="longenough1")["ok"], 1)
            self.assertEqual((p.etc / "password").read_text(), "longenough1\n")
            self.assertEqual(p.api("sys")["http"], 401)
            p.login("longenough1")
            self.assertEqual(p.api("term", cmd="id -u")["out"], f"{os.getuid()}\n")
        finally:
            p.stop()

    def test_lockout(self):
        p = Panel(23393).start()
        try:
            for _ in range(8):
                self.assertEqual(p.login("nope")["http"], 403)
            self.assertEqual(p.login()["http"], 429)
        finally:
            p.stop()

    def test_start_closes_inherited_fds_and_respawns(self):
        p = Panel(23394)
        r, w = os.pipe()
        os.dup2(w, 37)    # 两位数的 fd 也要关掉
        try:
            p.start(pass_fds=(w, 37))
            os.close(w); os.close(37)
            os.set_blocking(r, False)
            self.assertEqual(os.read(r, 1), b"", "后台进程还拿着继承来的 fd")    # EOF：没有进程持有写端
            pid = int((p.tmp / f"run/pid.{p.port}.d").read_text())
            p.start()    # 重复启动要替换旧监听，不能抢端口失败
            self.assertNotEqual(pid, int((p.tmp / f"run/pid.{p.port}.d").read_text()))
            self.assertEqual(p.login()["ok"], 1)
        finally:
            os.close(r)
            p.stop()

    def test_trial_mode_replays_nothing(self):
        for trial in (True, False):
            p = Panel(23395, trial=trial)
            (p.etc / "ttl.conf").write_text("64\n")
            (p.etc / "boot.sh").write_text(f"#!/bin/sh\ntouch {p.tmp}/booted\n"); (p.etc / "boot.sh").chmod(0o700)
            try:
                p.start(); time.sleep(1); p.login()
                self.assertEqual((p.tmp / "booted").exists(), not trial)
                self.assertEqual(p.api("ttl")["v4"], None if trial else 64)
            finally:
                p.stop()


class Ui(unittest.TestCase):
    def test_logic(self):
        subprocess.run(["node", ROOT / "tests/ui_logic.js"], check=True)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        unittest.main(verbosity=1)
    groups = ["T", "Ui"] + ["Fresh." + n for n in dir(Fresh) if n.startswith("test_")]
    runs = [(g, subprocess.Popen([sys.executable, __file__, g], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)) for g in groups]
    bad = 0
    for g, r in runs:
        out = r.communicate(timeout=120)[0]
        bad += r.returncode != 0
        print(f"{'失败' if r.returncode else '通过'}  {g}" + ("\n" + out if r.returncode else ""))
    sys.exit(1 if bad else 0)

#!/usr/bin/env python3
"""后台逻辑测试：BUSYBOX=/路径/busybox python3 tests/test_panel.py（另需 perl、node）
不带参数时各组同时跑；带参数时等同 unittest，例如 T.test_ttl。"""
import os, pathlib, re, subprocess, sys, time, unittest
from concurrent.futures import ThreadPoolExecutor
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
        self.assertEqual((c["register"]["have"], c["led"]["have"], c["thermal"]["have"]), (1, 0, 0))
        self.assertEqual([k for k, v in c.items() if v["unknown_args"]], [])
        self.assertEqual(self.ok("caps")["imei"], 1)

    def test_sys(self):
        s = self.ok("sys")
        self.assertGreater(s["mem"]["MemTotal"], 0)
        self.assertGreaterEqual(len(s["cpu"]), 2)
        self.assertEqual(len(s["load"]), 3)
        self.assertTrue(all(len(n) == 3 for n in s["net"]))
        self.assertEqual(s["weak"], 0)
        self.assertEqual(s["temp"], [["t_cpu", 56]])    # 没有温度节点，要从内核日志里读最后一行
        self.assertTrue(all(0 < d[2] < d[1] for d in s["disk"]))

    def test_procs(self):
        r = self.ok("procs")
        self.assertGreater(r["count"], 0); self.assertGreaterEqual(len(r["top"][0]), 4)
        self.assertEqual(r["top"], sorted(r["top"], key=lambda t: -t[2])); self.assertGreater(r["MemTotal"], r["MemAvailable"])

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
        self.assertEqual(self.ok("netinfo")["data"]["lock_nr_cell"], "0,0,0")

    def test_rejects_bad_args(self):
        for action, kw in [("band_lte", {"lte_band_mask": "0"}), ("band_lte", {"lte_band_mask": "0x5"}), ("band_lte", {}),
                           ("band_sa", {"nr5g_sa_band_lock": "78;reboot"}), ("cell_nr", {"lock_nr_pci": "1", "lock_nr_earfcn": "2", "lock_nr_cell_band": '78"'}),
                           ("set_mode", {"net_select": "Only_LTE\nx"}), ("set_mode", {"net_select": "Evil"}), ("sms_send", {"number": "$(id)"}),
                           ("apn_add", {"profilename": 'a"b', "wanapn": "x", "pdpType": "1"}), ("at", {"cmd": "ls"}), ("at", {"cmd": "AT\nAT"}),
                           ("ttl_set", {"ttl": "0"}), ("ttl_set", {"ttl": "256"}), ("ttl_set", {"ttl": "64;id"}), ("wifi_set", {"target": "x", "on": "1"}),
                           ("imei_set", {"imei": "123"}), ("imei_set", {"imei": "123456789012345"}),
                           ("imei_set", {"imei": "004999010640000;id"}), ("nosuch", {}), ("log", {"which": "../x"})]:
            self.bad(action, **kw)

    def test_missing_method_is_reported(self):
        self.assertEqual(self.bad("led_set", switch="1", offtime="15")["rc"], 3)

    def test_data_switch(self):
        W = lambda: self.ok("wwan")["data"]
        sent = lambda: [c[2] for c in self.p.state()["calls"] if c[1] == "set_wwaniface"]
        self.ok("data_off")
        self.assertEqual((W()["connect_status"], W()["connect_mode"], sent()[-1]), ("disconnected", 1, {"source_module": "web", "cid": 1, "enable": 0}))
        n = len(sent()); self.assertIn("是关的", self.bad("data_redial")["error"]); self.assertEqual(len(sent()), n)    # 重拨不能把关着的数据打开
        self.ok("data_on"); self.assertEqual(W()["connect_status"], "ipv4_ipv6_connected")
        self.ok("data_redial"); self.assertEqual([c.get("enable") for c in sent()[-2:]], [0, 1])
        self.bad("data_set", enable="1"); self.bad("data_conf", connect_mode="1")
        self.ok("data_conf", connect_mode="0", roam_enable="0"); self.ok("data_conf", connect_mode="1", roam_enable="0")
        self.assertFalse([c for c in sent() if c.get("enable") == 0 and c.get("connect_mode") == 0], "真机会拒绝这种写法")

    def test_operator(self):
        self.ok("register", m_mcc_mnc="50212", m_rat="7"); self.assertEqual(self.ok("reg_result")["data"]["m_netselect_result"], "manual_success")
        self.bad("register_auto"); self.ok("register_auto", net_select="NETWORK_auto"); self.assertEqual(self.ok("netinfo")["data"]["net_select_mode"], "")
        self.ok("register", m_mcc_mnc="50219", m_rat="12"); self.ok("register_auto", net_select="NETWORK_auto")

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
        self.assertEqual([self.ok(k)["data"] for k in ("wifi_2g", "wifi_5g")], [{"value": "1"}, {"value": "0"}])
        self.ok("wifi_set", target="2g", on="1"); self.assertEqual(self.ok("wifi_2g")["data"]["value"], "0")
        self.ok("wifi_set", target="all", on="1")
        self.assertEqual([c for c in self.p.state()["calls"] if c[1] == "set"][-1][2]["zte_mbb"], {"wifi_onoff": "1", "lbd": "1"})
        self.assertEqual(self.p.api("wifi_2g", option="key")["data"], {"value": "0"}, "不能借这个接口读出 WiFi 密码")

    def test_ttl(self):
        r = self.ok("ttl_set", ttl="64")
        self.assertEqual((r["v4"], r["v6"], r["conf"]), (64, 64, 64))
        self.assertEqual(self.ok("ttl_set", ttl="65")["v4"], 65)
        r = self.ok("ttl_off")
        self.assertEqual((r["v4"], r["v6"], r["conf"]), (None, None, None))

    def test_at(self):
        self.assertEqual(self.ok("at", cmd="AT+CSQ")["data"], {"ok": 1, "text": "+CSQ: 20,99\n\nOK"})
        self.assertIn(("AT+CSQ", 30000), self.p.at_got); self.assertEqual(self.ok("caps")["at"], 1)

    def test_imei_set_and_retry(self):
        old, new, other = "004999010640000", "490154203237518", "356938035643809"
        i = self.ok("imei_info")
        self.assertEqual((i["current"], i["target"], i["script"], i["probe"], i["log"]), (old, old, 1, 1, ""))
        r = self.ok("imei_set", imei=new)
        self.assertEqual((r["current"], r["target"]), (new, new))
        self.assertIn("set via web: " + new, r["log"]); self.assertEqual((self.p.zimei / "imei").read_text(), new + "\n")
        at = (self.p.tmp / "state.json.atprobe").read_text().splitlines()
        self.assertEqual(at[-1], "AT+CGSN=" + new)
        audit = self.ok("log", which="audit")["text"]
        self.assertIn("imei_set", audit); self.assertNotIn(new, audit)
        # modem 拒绝时不能改目标，也不能把别的状态算成功
        (self.p.tmp / "state.json.imei_fail").write_text("1")
        try:
            bad = self.bad("imei_set", imei=other)
            self.assertIn("modem 写入未确认", bad["error"])
            self.assertEqual((self.p.zimei / "imei").read_text(), new + "\n")
            self.assertEqual(self.ok("imei_info")["target"], new)
        finally:
            (self.p.tmp / "state.json.imei_fail").unlink()
        self.ok("imei_set", imei=old)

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

    def test_qci(self):
        self.assertIn("+CGEQOSRDP: 1,9", self.ok("qci")["data"]["text"]); self.assertIn("+C5GQOSRDP: 1,8", self.ok("qci", rat="nr")["data"]["text"])
        self.assertNotIn("CGEQOSRDP", self.ok("log", which="audit")["text"])

    def test_lock_refuses_channel_zero(self):
        """真机见过：PCI 501、频点 0 会被固件收下，然后一直没有网络，自动解除也不管它"""
        for a, k in (("cell_lte", dict(lock_lte_pci=501, lock_lte_earfcn=0)), ("cell_nr", dict(lock_nr_pci=501, lock_nr_earfcn=0, lock_nr_cell_band=78))):
            r = self.p.api(a, guard=1, **k)
            self.assertEqual(r["ok"], 0); self.assertIn("频点", r["error"])
        self.ok("cell_lte", lock_lte_pci=0, lock_lte_earfcn=0)    # 解除仍然可以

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
    def test_default_password_then_change(self):
        p = Panel(23392, password="admin\n").start()
        try:
            p.login("admin")
            self.assertEqual(p.api("sys")["weak"], 1)
            self.assertEqual(p.api("term", cmd="id -u")["ok"], 1)    # 用户决定：只在自己的局域网用，默认口令也能用终端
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
            (p.tmp / "run").mkdir(parents=True, exist_ok=True); (p.tmp / "run/boot.log").write_bytes(b"x" * 300000)    # /tmp 是内存，日志过大要清掉
            p.start(pass_fds=(w, 37))
            self.assertEqual((p.tmp / "run/boot.log").stat().st_size, 0)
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

    def test_operator_search(self):
        p = Panel(23418, ADV_WAN_WAIT="4").start()
        def search():
            self.assertEqual(p.api("op_scan")["ok"], 1)
            for a, k in (("op_scan", {}), ("at", {"cmd": "AT"}), ("data_on", {}), ("set_mode", {"net_select": "Only_LTE"})):
                r = p.api(a, **k); self.assertEqual(r["ok"], 0, a); self.assertIn("搜索", r["error"])
            for _ in range(60):
                r = p.api("op_list")
                if r["state"] != "run":
                    return r
                time.sleep(0.2)
            self.fail("搜索没有结束")
        try:
            p.login(); W = lambda: p.api("wwan")["data"]
            self.assertEqual(p.api("op_list")["state"], "")
            r = search(); self.assertEqual((r["state"], r["data"], W()["enable"]), ("done", "1", 1)); self.assertIn('"50212",7', r["text"]); self.assertNotIn("OK", r["text"])
            self.assertEqual(p.at_got, [("AT+COPS=?", 300000)])    # 真机搜了 96 秒，超时要给够
            sent = [c[2]["enable"] for c in p.state()["calls"] if c[1] == "set_wwaniface"]; self.assertEqual(sent, [0, 1])
            p.api("data_off"); r = search(); self.assertEqual((r["state"], r["data"], W()["enable"]), ("done", "", 0))    # 本来关着的数据不能打开
            p.at_reply["AT+COPS=?"] = "\r\n+CME ERROR: 30\r\n"; r = search(); self.assertEqual(r["state"], "fail"); self.assertIn("CME ERROR: 30", r["text"])
            (p.tmp / "run/ops").write_text(f"run|{int(time.time()) - 900}||"); self.assertEqual(p.api("op_list")["state"], "lost"); self.assertEqual(p.api("at", cmd="AT")["ok"], 1)
            # 固件的“扫描邻区”调用一次，它自己的搜索就会坏到重启为止，所以这两个接口都不能用
            self.assertFalse({"nwinfo_scan_nbr", "nwinfo_manual_scan"} & {c[1] for c in p.state()["calls"]}); self.assertEqual((p.api("nbr_scan")["ok"], p.api("scan_start")["ok"]), (0, 0))
        finally:
            p.stop()

    def test_roaming_needs_explicit_consent(self):
        p = Panel(23411, mode="roam").start()    # 国际漫游，漫游开关关着
        try:
            p.login(); on = lambda: p.api("wwan")["data"]["enable"]
            r = p.api("data_on"); self.assertEqual((r["ok"], r["roaming"], on()), (0, 1, 0))
            self.assertEqual((p.api("task_run", act="data_on")["ok"], p.api("task_run", act="reconnect")["ok"], on()), (0, 0, 0))
            self.assertEqual((p.api("data_conf", connect_mode="0", roam_enable="0")["ok"], p.api("data_conf", connect_mode="1", roam_enable="0")["ok"], p.api("wwan")["data"]["connect_status"]), (1, 0, "disconnected"))
            self.assertEqual((p.api("data_on", roam_ok="1")["ok"], on()), (1, 1))
            self.assertIn("漫游", p.api("task_run", act="reconnect")["error"])
        finally:
            p.stop()

    def test_auto_dial_that_reconnects_by_itself(self):
        p = Panel(23412, mode="auto_sticky").start()
        try:
            p.login(); W = lambda: p.api("wwan")["data"]
            r = p.api("data_off"); self.assertEqual((r["ok"], r["manual"], W()["connect_status"], W()["connect_mode"]), (1, 1, "disconnected", 0))
            self.assertEqual((p.api("data_on")["ok"], W()["connect_status"], W()["connect_mode"]), (1, "ipv4_ipv6_connected", 1))
        finally:
            p.stop()

    def test_data_is_not_opened_without_network(self):
        p = Panel(23413, mode="limited").start()
        try:
            p.login(); p.api("data_off"); r = p.api("data_on"); self.assertEqual((r["ok"], p.api("wwan")["data"]["enable"]), (0, 0)); self.assertNotIn("roaming", r)
        finally:
            p.stop()

    def test_cell_lock_guard_runs_on_the_router(self):
        def run(port, pci, during=None):
            p = Panel(port, ADV_GUARD_SECS="13").start()
            try:
                p.login(); t = time.time()
                self.assertEqual(p.api("guard")["state"], "")
                self.assertEqual(p.api("cell_nr", lock_nr_pci=pci, lock_nr_earfcn="634080", lock_nr_cell_band="78", guard="1")["ok"], 1)
                self.assertLess(time.time() - t, 3, "请求不能等看守进程"); self.assertEqual(p.api("guard")["state"], "run")
                if during:
                    during(p)
                while p.api("guard")["state"] == "run" and time.time() - t < 25:
                    time.sleep(0.5)
                return p.api("guard")["state"], p.api("netinfo")["data"]["lock_nr_cell"]
            finally:
                p.stop()
        free = lambda p: p.api("cell_nr", lock_nr_pci="0", lock_nr_earfcn="0", lock_nr_cell_band="0")
        with ThreadPoolExecutor(3) as ex:
            r = [x.result() for x in (ex.submit(run, 23414, "630"), ex.submit(run, 23415, "112"), ex.submit(run, 23416, "112", free))]
        self.assertEqual(r, [("ok", "630,634080,78"), ("freed", "0,0,0"), ("gone", "0,0,0")])

    def test_start_replays_settings(self):
        p = Panel(23395)
        (p.etc / "ttl.conf").write_text("64\n")
        (p.etc / "boot.sh").write_text(f"#!/bin/sh\ntouch {p.tmp}/booted\n"); (p.etc / "boot.sh").chmod(0o700)
        try:
            p.start(); time.sleep(1); p.login()
            self.assertTrue((p.tmp / "booted").exists())
            self.assertEqual(p.api("ttl")["v4"], 64)
        finally:
            p.stop()

    def test_at_without_atserver(self):
        p = Panel(23419).start()
        try:
            os.unlink(p.env["ADV_AT_SOCK"]); p.login(); self.assertEqual((p.api("caps")["at"], p.api("at", cmd="AT")["error"]), (0, "找不到 atserver"))
        finally:
            p.stop()


class Ui(unittest.TestCase):
    def test_logic(self):
        subprocess.run(["node", ROOT / "tests/ui_logic.js"], check=True)

    def test_tools_text(self):
        subprocess.run([sys.executable, ROOT / "tests/check_text.py"], check=True)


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

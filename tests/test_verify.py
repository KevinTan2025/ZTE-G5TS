#!/usr/bin/env python3
"""验证工具自己的测试：BUSYBOX=/路径/busybox python3 tests/test_verify.py"""
import json, os, pathlib, re, subprocess, sys, unittest
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from env import ROOT, Panel

SECRET = ["89600000000000000000", "10.0.0.2", "192.168.0.", "2001:db8", "AA:BB:CC", "11:22:33", "60120000000", "4F60597D", "TestNet", "demo-phone", "onerror", "4660001", "004999010640000"]


def verify(port, mode="", *args, lang="zh"):
    p = Panel(port, mode=mode, ADV_WAN_WAIT="4").start()
    try:
        p.login()
        old = {k: p.api(k)["data"] for k in ("netinfo", "clearday", "limit", "led_night", "wlan", "wifi_2g", "wwan")}
        r = subprocess.run([sys.executable, ROOT / "tools/verify.py", "--port", str(port), "--yes", "--out", p.tmp / "rep", *args], capture_output=True, text=True, timeout=110,
                           env={**os.environ, "G5TS_HOST": "127.0.0.1", "ADV_PW": "test-Pass-123", "VERIFY_MAX_WAIT": "3", "G5TS_LANG": lang})
        rep = sorted((p.tmp / "rep").glob("*"))
        text = "".join(f.read_text() for f in rep)
        res = {x["name"]: x["result"] for x in json.loads(rep[0].read_text())["results"]} if rep else {}
        if rep and os.environ.get("SHOW_SLOW"):
            print(port, mode, sorted(((x["secs"], x["name"]) for x in json.loads(rep[0].read_text())["results"]), reverse=True)[:5], flush=True)
        now = {k: p.api(k)["data"] for k in old}
        return r, res, text, old, now, p.api("ttl"), p.api("tasks")["tasks"], p.api("boot")["text"], p.state()["calls"]
    finally:
        p.stop()


class V(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with ThreadPoolExecutor(11) as ex:
            f = [ex.submit(verify, 23401), ex.submit(verify, 23402, "", "--write", "--disrupt", "--wifi", "--scan", "--sms-to", "+60111111111"),
                 ex.submit(verify, 23403, "liar", "--write", "--disrupt"), ex.submit(verify, 23404, "limited", "--write", "--disrupt"),
                 ex.submit(verify, 23405, "roam", "--sim"), ex.submit(verify, 23406, "roam_on", "--sim"), ex.submit(verify, 23407, "limited", "--sim"),
                 ex.submit(verify, 23408, "roam_zero", "--sim"), ex.submit(verify, 23409, "roam_sticky", "--sim"),
                 ex.submit(verify, 23410, "", "--write", "--disrupt", "--wifi", "--scan", "--sms-to", "+60111111111", lang="en"), ex.submit(verify, 23411, "roam_zero", "--sim", lang="en")]
            cls.ro, cls.full, cls.liar, cls.lim, cls.sim, cls.sim_on, cls.sim_none, cls.sim_zero, cls.sim_sticky, cls.en, cls.en_sim = [x.result() for x in f]

    def test_read_only_changes_nothing(self):
        r, res, text, old, now, *_, calls = self.ro
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse([c for c in calls if "set" in c[1].split("_")[0:2] or "lock" in c[1] or "send" in c[1] or "delete" in c[1]])
        self.assertEqual((res["网络和信号"], res["温度"], res["AT 命令"], res["内网测速"], res["没有登录时拒绝请求"]), ("通过", "固件没有", "通过", "通过", "通过"))
        self.assertNotIn("TTL 固定", res)

    def test_full_run_restores_everything(self):
        r, res, text, old, now, ttl, tasks, boot, calls = self.full
        out = r.stdout + r.stderr
        self.assertEqual([k for k, v in res.items() if v == "失败"], ["锁 4G 小区"], out)    # 替身模拟 G5TS 不接受 4G 锁小区
        for k in ("锁 5G 小区", "4G 频段少勾一个", "切换制式 Only_LTE", "关闭再打开数据", "开关 2.4G WiFi", "搜索运营商", "夜间熄灯", "每月清零日", "流量上限", "新增和删除 APN（不启用）", "定时任务", "发短信", "设置已恢复"):
            self.assertEqual(res[k], "通过", out)
        self.assertEqual(res["4G 频段"], "同值写回通过")
        for d in (old, now):
            d["limit"] = d["limit"]["enable"]
        self.assertEqual(old, now); self.assertEqual((ttl["v4"], tasks, boot), (None, [], ""))

    def test_never_passes_when_router_only_claims_success(self):
        r, res, *_ = self.liar
        self.assertEqual(r.returncode, 1)
        for k in ("4G 频段少勾一个", "SA 频段少勾一个", "切换制式 Only_LTE", "锁 5G 小区", "锁 4G 小区", "关闭再打开数据", "每月清零日", "流量上限", "夜间熄灯", "新增和删除 APN（不启用）"):
            self.assertEqual(res[k], "失败", k)

    def test_unregistered_router(self):
        r, res, text, old, now, *_ = self.lim
        self.assertEqual(res["锁 5G 小区"], "通过", r.stdout + r.stderr); self.assertIn("没有驻网，不能确认", text); self.assertEqual(res["锁 4G 小区"], "没测")
        self.assertEqual(old["netinfo"], now["netinfo"])

    def test_sim_mode_only_touches_signal_sms_and_cell_lock(self):
        r, res, text, old, now, *_, calls = self.sim
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual([res[k] for k in ("注册网络并读到信号", "收短信并能解码", "锁 4G 小区", "设置已恢复")], ["通过"] * 4, r.stdout)
        self.assertIn("PCI 301，频点 1300，RSRP -96", text); self.assertIn("漫游状态 International", text); self.assertIn("仍然连着它", text)
        writes = {c[1] for c in calls} - {c for c in (x[1] for x in calls) if c.startswith(("get", "zte_libwms_get", "zwrt_wms_get", "nwinfo_get", "router_", "nwinfo_m_", "report"))}
        self.assertEqual(writes, {"nwinfo_lock_lte_cell", "nwinfo_lock_nr_cell"})
        self.assertEqual(old, now)

    def test_sim_mode_refuses_when_data_roaming_is_on(self):
        r, res, *_, calls = self.sim_on
        self.assertNotEqual(r.returncode, 0); self.assertIn("数据漫游开关是开着的", r.stderr); self.assertEqual(res, {})
        self.assertFalse([c for c in calls if "lock" in c[1] or "set_" in c[1] or "send" in c[1]])

    def test_sim_mode_when_card_does_not_register(self):
        r, res, *_ = self.sim_none
        self.assertEqual((r.returncode, res["注册网络并读到信号"]), (1, "失败")); self.assertIn("还没有注册上", r.stdout)

    def test_sim_mode_with_the_state_seen_on_the_real_router(self):
        r, res, text, old, now, *_ = self.sim_zero
        self.assertEqual((res["注册网络并读到信号"], res["锁 4G 小区"], res["设置已恢复"]), ("通过", "失败", "通过"), r.stdout)    # 替身不接受 4G 锁小区，要如实报告
        self.assertIn("PCI 186，频点 2850，RSRP -96 到 -96 dBm（路由器接口报 0，数值来自 AT+CESQ）", text); self.assertEqual(old["netinfo"], now["netinfo"])

    def test_sim_mode_restores_every_band_after_router_reset(self):
        r, res, text, old, now, *_, calls = self.sim_sticky
        self.assertIn("nwinfo_reset_band_cell_setting", json.dumps(calls))
        self.assertEqual(now["netinfo"], old["netinfo"]); self.assertEqual(res["设置已恢复"], "通过")

    def test_english_output_is_complete(self):
        for run, zh in ((self.en, self.full), (self.en_sim, self.sim_zero)):
            for text in (run[0].stdout + run[0].stderr, run[2]):
                self.assertEqual(re.findall(r".*[\u3000-\u303f\u4e00-\u9fff\uff00-\uffef].*", text), [])
            same = {"Passed": "通过", "Passed (wrote the same value)": "同值写回通过", "Not in firmware": "固件没有", "Failed": "失败", "Not tested": "没测"}
            self.assertEqual([same[v] for v in run[1].values()], list(zh[1].values()), run[0].stdout)    # 只是换了语言，结果要一样
        self.assertEqual(self.en[1]["Lock a 4G cell"], "Failed"); self.assertIn("PCI 186, channel 2850, RSRP -96 to -96 dBm (the router reports 0, so the value comes from AT+CESQ)", self.en_sim[2])

    def test_report_has_no_private_data(self):
        for run in (self.ro, self.full, self.lim, self.sim, self.en):
            for s in SECRET:
                self.assertNotIn(s, run[2])


if __name__ == "__main__":
    unittest.main(verbosity=1)

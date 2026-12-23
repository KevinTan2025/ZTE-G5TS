#!/usr/bin/env python3
"""在真机上逐项验证高级后台，生成脱敏报告。在能连到路由器的电脑上运行，只用标准库。

  python3 tools/verify.py                      只读检查，不改任何设置
  python3 tools/verify.py --write              加上不断网的写入测试，每项测完恢复原值
  python3 tools/verify.py --write --disrupt    再加上会断网的测试：换频段、换制式、锁小区、开关数据
  python3 tools/verify.py --sim                插卡后只测信号、短信和锁基站；数据漫游开着就拒绝运行，全程不碰数据和漫游开关
  可选：--wifi 开关一次 2.4G WiFi    --scan 搜索运营商    --sms-to 号码 真的发一条短信

报告里不含 IMEI、ICCID、IMSI、电话号码、短信内容、MAC 和 IP，写到当前目录的 reports/。
"""
import argparse, json, os, pathlib, re, sys, time
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from panel import HOST, LANG, PORT, Panel, ask_password, tr, tr_err

DOC = """Check every feature of the panel on a real router and write a report without private data.
Run it on a computer that can reach the router. Standard library only.

  python3 tools/verify.py                      read-only checks, no setting is changed
  python3 tools/verify.py --write              also write tests that keep the connection; each setting is restored
  python3 tools/verify.py --write --disrupt    also tests that drop the connection: bands, network mode, cell lock, data on/off
  python3 tools/verify.py --sim                with a SIM inserted, test only signal, SMS and cell lock; refuses to run
                                               while data roaming is on, never touches the data or roaming switches
  Optional: --wifi switches 2.4 GHz WiFi off and on once    --scan searches for operators    --sms-to NUMBER sends a real SMS

The report contains no IMEI, ICCID, IMSI, phone numbers, message text, MAC or IP addresses. It is written to reports/ in the current folder.
"""

MAX_WAIT = float(os.environ.get("VERIFY_MAX_WAIT", 600))    # 自动测试用它缩短等待
OK, SAME, NO, BAD, SKIP = tr("通过"), tr("同值写回通过"), tr("固件没有"), tr("失败"), tr("没测")
# 报告里只有这些字段写原值，其余字段只写类型和长度
SAFE = set("""net_select net_select_mode network_type signalbar simcard_roam lte_band lte_band_lock nr5g_sa_band_lock nr5g_nsa_band_lock lock_lte_cell
lock_nr_cell lte_neighbor_cell nr_neighbor_cell lte_rsrp lte_rsrq lte_snr nr5g_rsrp nr5g_rsrq nr5g_snr nr5g_action_band nr5g_action_channel nr5g_bandwidth
wan_active_channel wan_active_band bandwidth lteca nrca ltecasig rmcc rmnc connect_mode enable roam_enable connect_status ipv4_dev_name clearday type value ratio
overflow sim_states pin_status modem_main_state mdm_mcc mdm_mnc apn_mode pdpType pppAuthMode isEnable tag switch offtime starttime endtime wifi_onoff
cpuss_temp cpu_temp wa_inner_version sms_cmd_status_result m_netselect_status interface_type month_time real_time
sms_nv_total sms_sim_total sms_nv_rev_total default_lte_ext_band_lock default_nr5g_sa_band_lock default_nr5g_nsa_band_lock current_wan_status opms_wan_mode
lte_nbr_contents nr5g_nbr_contents m_netselect_result lbd_enable is_nightmode""".split())


def shape(v, key=""):
    """描述返回值的样子，不泄露内容。"""
    if isinstance(v, dict):
        return {k: shape(x, k) for k, x in v.items()}
    if isinstance(v, list):
        return [shape(v[0], key), tr("共 {0} 项", len(v))] if v else []
    if key in SAFE or v is None or isinstance(v, bool) or v == "":
        return v
    if isinstance(v, (int, float)):
        return tr("<数字 {0} 位>", len(str(v)))
    s = str(v)
    kind = tr("数字") if re.fullmatch(r"[+-]?\d+", s) else tr("十六进制") if re.fullmatch(r"[0-9A-Fa-f]+", s) else "base64" if re.fullmatch(r"[A-Za-z0-9+/]{16,}=*", s) else tr("文字")
    return tr("<{0} {1} 字符>", kind, len(s))


def bands(mask):
    n = int(str(mask or "0"), 16)
    return [b + 1 for b in range(n.bit_length()) if n >> b & 1]


def cells(s):
    return [tuple(map(int, m)) for m in re.findall(r"(?:^|;)\s*(\d+),(\d+)", s or "") if m[1] != "0" and int(m[0]) <= 1007]    # 刚注册时会报 65535,65535


class Fail(Exception):
    pass


class Skip(Exception):
    pass


class Run:
    def __init__(self, panel):
        self.p, self.rows, self.shapes, self.caps = panel, [], {}, {}

    # ---- 调用
    def call(self, action, **a):
        r = self.p.api(action, **a)
        if not r.get("ok"):
            raise Fail(r.get("error") or f"rc={r.get('rc')}")
        return r

    def read(self, name):
        return self.call(name).get("data") or {}

    def need(self, *names):
        for n in names:
            if not self.caps.get(n, {}).get("have"):
                raise NotImplementedError(self.caps.get(n, {}).get("call", n))

    def until(self, check, secs=12):
        end = time.time() + min(secs, MAX_WAIT)
        while True:
            try:
                if check():
                    return True
            except Fail:
                pass
            if time.time() > end:
                return False
            time.sleep(1)

    # ---- 记录
    def test(self, group, name, fn):
        t = time.time()
        try:
            r = fn()
            res, note = r if isinstance(r, tuple) else (OK, r or "")
        except NotImplementedError as e:
            res, note = NO, str(e)
        except Skip as e:
            res, note = SKIP, str(e)
        except Fail as e:
            res, note = BAD, str(e)
        self.rows.append({"group": group, "name": name, "result": res, "note": note, "secs": round(time.time() - t, 1)})
        print(f"{res}  {name}" + (tr("：") + note if note else ""), flush=True)

    def change(self, send, check, back, checked_back, secs=12, what=tr("读回的值没有变化，路由器没有采纳")):
        """改一个值，读回确认，再恢复。无论中间出什么错都会恢复。"""
        try:
            send()
            took = self.until(check, secs)
        finally:
            for _ in range(3):
                try:
                    back()
                    restored = self.until(checked_back, secs)
                except Fail:
                    restored = False
                if restored:
                    break
        if not restored:
            raise Fail(tr("没有恢复到原值，请手动检查"))
        if not took:
            raise Fail(what)
        return tr("已改动、读回确认并恢复")


def main():
    ap = argparse.ArgumentParser(description=__doc__ if LANG.startswith("zh") else DOC, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--disrupt", action="store_true")
    ap.add_argument("--sim", action="store_true")
    ap.add_argument("--wifi", action="store_true")
    ap.add_argument("--scan", action="store_true")
    ap.add_argument("--sms-to", metavar=tr("号码"))
    ap.add_argument("--yes", action="store_true", help=tr("会断网的测试不再询问"))
    ap.add_argument("--out", type=pathlib.Path, default=pathlib.Path("reports"))
    a = ap.parse_args()
    if a.sim and (a.write or a.disrupt or a.wifi or a.scan):
        ap.error(tr("--sim 只能单独用，或加 --sms-to"))
    a.write = a.write or a.disrupt
    if (a.disrupt or a.scan or a.wifi or a.sim) and not a.yes and input(tr("接下来的测试会断网几分钟，测完恢复原设置。继续吗？[y/N] ")).lower() != "y":
        sys.exit(tr("已取消"))

    p = Panel(a.port)
    if not p.is_ours():
        sys.exit(tr("http://{0}:{1}/ 不是高级后台，请先运行 tools/deploy.py install。", HOST, a.port))
    r = p.login(ask_password())
    if not r.get("ok"):
        sys.exit(tr("登录失败：{0}", r.get("error", "")))
    R = Run(p)
    caps = p.api("caps")
    if not caps.get("ok"):
        sys.exit(tr("读不到固件接口列表：{0}", caps.get("error", "")))
    R.caps = caps["calls"]
    net = lambda: R.read("netinfo")
    roaming = lambda: str((p.api("wwan").get("data") or {}).get("roam_enable", ""))
    now_roam = roaming()
    if a.sim and now_roam != "0":
        p.api("logout")
        sys.exit(tr("数据漫游开关是开着的，没有做任何测试。请先在原厂后台关掉数据漫游。") if now_roam == "1" else tr("数据漫游开关读不到，没有做任何测试。请先在原厂后台确认它是关的。"))
    # 真机实测：漫游开关关着也照样能用漫游流量，所以还要看数据本身有没有连着
    abroad = lambda: bool(re.match("international|roaming", str(net().get("simcard_roam") or ""), re.I))
    up = lambda: bool(re.search(r"(^|_)connected", R.read("wwan").get("connect_status", "")))
    if a.sim:
        print(tr("数据漫游是关的，测试过程中不会改它。") + (tr("注意：现在正在用国际漫游流量。") if abroad() and up() else ""))

    # ---------------------------------------------------------------- 只读
    G = tr("后台")
    def entry():
        if caps.get("entry") == 0:
            raise Fail(tr("firewall.include 或 wan_ping_enable 不是原始值，请运行 rootctl.py restore"))
        if caps.get("entry") is None:
            raise Skip(tr("读不到 firewall.include 的校验值"))
    R.test(G, tr("临时 root 入口已恢复"), entry)
    def deny(code, **kw):
        q = Panel(a.port)
        got = q.raw("/api", b"action=sys&token=" + kw.pop("token", "").encode(), **kw)[0]
        if got != code:
            raise Fail(tr("应该返回 {0}，实际 {1}", code, got))
    R.test(G, tr("没有登录时拒绝请求"), lambda: deny(401))
    R.test(G, tr("拒绝用域名访问（防 DNS 重绑定）"), lambda: deny(403, token=p.token, headers={"Host": "example.com"}))
    R.test(G, tr("拒绝跨站请求"), lambda: deny(403, token=p.token, headers={"Origin": "http://example.com"}))
    def sysinfo():
        s = R.call("sys")
        missing = [k for k, v in ((tr("处理器"), s["cpu"]), (tr("内存"), s["mem"].get("MemTotal")), (tr("温度"), s["temp"]), (tr("频率"), s["freq"]), (tr("网卡"), s["net"]), (tr("存储"), s["disk"])) if not v]
        R.shapes["sys"] = {"cpu": len(s["cpu"]), "temp": [t[0] for t in s["temp"]], "net": [n[0] for n in s["net"]], "disk": [d[0] for d in s["disk"]], "kernel": s["kernel"]}
        return tr("读不到：{0}", tr("、").join(missing)) if missing else ""
    R.test(G, tr("处理器、内存、温度"), sysinfo)
    def procs():
        r = R.call("procs")
        mb = lambda k: f"{r[k] / 1024:.0f} MB"
        top = tr("、").join(f"{t[0]} {t[2] / 1024:.1f} MB" for t in r["top"][:5])
        return tr("共 {0}，还能用 {1}。程序自己占 {2}，最多的是 {3}", mb("MemTotal"), mb("MemAvailable"), mb("anon"), top) + (tr("。有 {0} 个进程在等硬件", len(r["wait"])) if r["wait"] else "")
    R.test(G, tr("内存用在哪"), procs)
    for act, name in (("ttl", tr("读取 TTL")), ("tasks", tr("读取定时任务")), ("boot", tr("读取自启脚本"))):
        R.test(G, name, lambda act=act: R.call(act) and None)
    R.test(G, tr("系统日志"), lambda: "" if R.call("log", which="system")["text"].strip() else (_ for _ in ()).throw(Fail(tr("日志是空的"))))
    def at():
        d = R.call("at", cmd="AT+CSQ")["data"]
        if not d.get("ok"):
            raise Fail(str(d.get("error", tr("没有回应"))))
        R.shapes["at"] = {k: (type(v).__name__ if k != "ok" else v) for k, v in d.items()}
        return "" if "OK" in json.dumps(d) else tr("有回应，但里面没有 OK")
    R.test(G, tr("AT 命令"), at)
    def qci():
        if "disconnected" in str((R.call("wwan").get("data") or {}).get("connect_status")):
            raise Skip(tr("移动数据没有连上，运营商还没有分配 QCI"))
        out = "".join(json.dumps(R.call("qci", rat=r).get("data") or {}) for r in ("lte", "nr"))
        got = re.findall(r"\+(CGEQOSRDP|C5GQOSRDP): *\d+, *(\d+)", out)
        if not got:
            raise Fail(tr("模块没有返回 QCI"))
        return tr("，").join(("QCI " if k == "CGEQOSRDP" else "5QI ") + v for k, v in got)
    R.test(G, "QCI", qci)
    def speed():
        n, t = 32 << 20, time.time()
        code, body = p.raw("/down?mb=32", b"", {"X-Token": p.token}, 90)
        if code != 200 or len(body) != n:
            raise Fail(tr("下载不完整：{0} 字节", len(body)))
        d = n * 8e-6 / (time.time() - t); t = time.time()
        with ThreadPoolExecutor(4) as pool:    # 和网页一样分 4 条连接，单条会先被路由器的一个核心卡住
            got = list(pool.map(lambda _: p.raw("/up", b"\0" * (n // 4), {"X-Token": p.token}, 90), range(4)))
        if any(code != 200 or json.loads(body).get("bytes") != n // 4 for code, body in got):
            raise Fail(tr("上传不完整"))
        return tr("下载 {0} Mbps，上传 {1} Mbps", f"{d:.0f}", f"{n * 8e-6 / (time.time() - t):.0f}")
    R.test(G, tr("内网测速"), speed)

    NAMES = {"netinfo": tr("网络和信号"), "nbr_lte": tr("4G 邻区列表"), "nbr_nr": tr("5G 邻区列表"), "reg_result": tr("注册结果"), "wwan": tr("移动数据"),
             "st_month": tr("本月流量"), "st_live": tr("实时速率"), "limit": tr("流量上限"), "clearday": tr("清零日"), "sim": tr("SIM 状态"), "imei": tr("IMEI（只核对格式，不写进报告）"), "router": tr("路由器状态"), "users": tr("设备数量"), "lan_list": tr("有线设备"),
             "wifi_list": tr("无线设备"), "offline_list": tr("离线设备"), "wlan": tr("WiFi 状态"), "wifi_2g": tr("2.4G 开关"), "wifi_5g": tr("5G 开关"), "thermal": tr("温度"), "thermal_pol": tr("温控策略"), "led": tr("指示灯"), "led_night": tr("夜间熄灯"),
             "apn_mode": tr("APN 模式"), "apn_manu": tr("手动 APN"), "apn_auto": tr("自动 APN"), "sms_list": tr("短信列表"), "sms_cap": tr("短信容量"), "version": tr("固件版本"), "band_default": tr("默认频段")}
    def reader(name):
        R.need(name)
        d = R.call(name, **({"mem_store": 1} if name == "sms_list" else {})).get("data")
        R.shapes[name] = shape(d)
        odd = R.caps[name]["unknown_args"]
        return (tr("返回是空的") if not d else "") + (tr("（固件没有声明参数 {0}）", tr("、").join(odd)) if odd else "")
    for name, label in NAMES.items():
        R.test(tr("读取"), label, lambda name=name: reader(name))
    def imei_helper():
        r = R.call("imei_info")
        if not (r.get("script") and r.get("probe")):
            raise Skip(tr("没有安装 /etc/zimei 的 IMEI 写入脚本"))
        for k in ("current", "target"):
            if r.get(k) and not re.fullmatch(r"\d{15}", str(r[k])):
                raise Fail(tr("{0} 不是 15 位数字", k))
        return tr("写入脚本已安装，目标值格式正常")
    R.test(tr("读取"), tr("自定义 IMEI 写入脚本"), imei_helper)
    def sms_plain(tags=None):    # tag：0 已读，1 未读，2 已发送，3 发送失败，4 草稿
        R.need("sms_list")
        m = [x for x in (R.call("sms_list", mem_store=1).get("data") or {}).get("messages") or [] if not tags or str(x.get("tag")) in tags]
        if not m:
            raise Skip(tr("路由器里没有短信"))
        hexed = sum(bool(re.fullmatch(r"(?:[0-9A-Fa-f]{4})+", str(x.get("content", "")))) for x in m)
        if not hexed:
            raise Fail(tr("{0} 条短信的内容都不是明文编码，可能被加密", len(m)))
        return tr("{0} 条里 {1} 条能解码", len(m), hexed)
    R.test(tr("读取"), tr("短信内容能解码"), sms_plain)

    before = {}
    KEYS = ("net_select", "lte_band_lock", "nr5g_sa_band_lock", "nr5g_nsa_band_lock", "lock_lte_cell", "lock_nr_cell")
    if a.write or a.wifi or a.scan or a.sms_to or a.sim:
        before = {k: net().get(k) for k in KEYS}
        before["roam_enable"] = roaming()

    # ---------------------------------------------------------------- 不断网的写入
    if a.write:
        G = tr("写入")
        def same(name, args, key):
            R.need(name)
            old = net().get(key)
            if old in (None, ""):
                raise Skip(tr("读不到当前值"))
            R.call(name, **args(old))
            if not R.until(lambda: net().get(key) == old):
                raise Fail(tr("写回原值后，读到的值变了"))
            return SAME, ""
        R.test(G, tr("4G 频段"), lambda: same("band_lte", lambda v: {"lte_band_mask": int(v, 16)}, "lte_band_lock"))
        R.test(G, tr("5G SA 频段"), lambda: same("band_sa", lambda v: {"nr5g_sa_band_lock": v}, "nr5g_sa_band_lock"))
        R.test(G, tr("5G NSA 频段"), lambda: same("band_nsa", lambda v: {"nr5g_band": v}, "nr5g_nsa_band_lock"))
        def ttl():
            old = R.call("ttl")
            new = 65 if old["v4"] != 65 else 66
            back = (lambda: R.call("ttl_set", ttl=old["v4"])) if old["v4"] else (lambda: R.call("ttl_off"))
            both = lambda v: (lambda s: s["v4"] == v and s["v6"] == v)(R.call("ttl"))
            return R.change(lambda: R.call("ttl_set", ttl=new), lambda: both(new), back, lambda: R.call("ttl")["v4"] == old["v4"])
        R.test(G, tr("TTL 固定"), ttl)
        def clearday():
            R.need("clearday", "clearday_set")
            old = R.read("clearday")
            en, day = int(old.get("enable") or 0), int(old.get("clearday") or 1)
            new = 12 if day != 12 else 13
            return R.change(lambda: R.call("clearday_set", enable=1, clearday=new), lambda: int(R.read("clearday")["clearday"]) == new,
                            lambda: R.call("clearday_set", enable=en, clearday=day), lambda: (lambda c: int(c["enable"]) == en and int(c["clearday"]) == day)(R.read("clearday")))
        R.test(G, tr("每月清零日"), clearday)
        def limit():
            R.need("limit", "limit_set")
            old = R.read("limit")
            keep = {k: old[k] for k in ("enable", "type", "value", "ratio") if str(old.get(k, "")).isdigit()}
            if int(keep.get("ratio", 1)) < 1:
                keep["ratio"] = 90
            v = 5000 * 1024 ** 3
            return R.change(lambda: R.call("limit_set", enable=1, type=2, value=v, ratio=90), lambda: str(R.read("limit").get("value")) == str(v),
                            lambda: R.call("limit_set", **keep), lambda: str(R.read("limit").get("enable")) == str(old.get("enable")))
        R.test(G, tr("流量上限"), limit)
        def led():
            R.need("led", "led_set")
            old = R.read("led")
            if "switch" not in old:
                raise Skip(tr("读不到指示灯状态"))
            on, off = int(old["switch"]), old.get("offtime") or 15
            put = lambda v: R.call("led_set", switch=v, offtime=off)
            return R.change(lambda: put(1 - on), lambda: int(R.read("led")["switch"]) == 1 - on, lambda: put(on), lambda: int(R.read("led")["switch"]) == on)
        R.test(G, tr("指示灯"), led)
        def night():
            R.need("led_night", "led_night_set")
            old = R.read("led_night")
            if "switch" not in old:
                raise Skip(tr("读不到夜间熄灯的设置"))
            on = int(old["switch"])
            put = lambda v: R.call("led_night_set", switch=v, **({"starttime": old.get("starttime") or "22:00", "endtime": old.get("endtime") or "7:00"} if v else {}))
            return R.change(lambda: put(1 - on), lambda: int(R.read("led_night")["switch"]) == 1 - on, lambda: put(on), lambda: int(R.read("led_night")["switch"]) == on)
        R.test(G, tr("夜间熄灯"), night)
        def apn():
            R.need("apn_add", "apn_manu", "apn_del")
            mine = lambda: [x for x in (R.read("apn_manu").get("apnListArray") or []) if x.get("profilename") == "advtest"]
            return R.change(lambda: R.call("apn_add", profilename="advtest", wanapn="adv.test", pdpType=1), lambda: bool(mine()),
                            lambda: [R.call("apn_del", profileId=x["profileId"]) for x in mine()], lambda: not mine(), what=tr("新增后列表里找不到"))
        R.test(G, tr("新增和删除 APN（不启用）"), apn)
        def tasks():
            old = "\n".join("|".join(t) for t in R.call("tasks")["tasks"])
            line = "advtest|0|04:30|0|sh|" + b"true".hex()
            return R.change(lambda: R.call("tasks_save", tasks=(old + "\n" + line).strip()), lambda: any(t[0] == "advtest" for t in R.call("tasks")["tasks"]) and R.call("task_run", act="sh", arg=b"true".hex()),
                            lambda: R.call("tasks_save", tasks=old), lambda: not any(t[0] == "advtest" for t in R.call("tasks")["tasks"]))
        R.test(G, tr("定时任务"), tasks)
        def boot():
            old = R.call("boot")["text"]
            new = old.rstrip("\n") + "\n# advtest\n" if old else "#!/bin/sh\n# advtest\n"
            return R.change(lambda: R.call("boot_save", text=new), lambda: R.call("boot")["text"] == new, lambda: R.call("boot_save", text=old), lambda: R.call("boot")["text"] == old)
        R.test(G, tr("自启脚本（只写入，不执行）"), boot)
        def term():
            r = p.api("term", cmd="id -u; cd /tmp", cwd="/")
            if not r.get("ok") or r["out"].strip() != "0" or r["cwd"] != "/tmp":
                raise Fail(str(r.get("error") or r))
        R.test(G, tr("Root 终端"), term)

    # ---------------------------------------------------------------- 锁小区
    nums = lambda v: sorted(int(x) for x in re.findall(r"\d+", v or ""))
    def serving(rat):
        """正在用的小区 (PCI, 频点)，没有就返回 None。"""
        n = net()
        pci, ch = (n.get("nr5g_pci"), n.get("nr5g_action_channel")) if rat == "nr" else (n.get("lte_pci"), n.get("wan_active_channel"))
        return (int(pci or 0), int(ch)) if str(ch or "").isdigit() and int(ch) else None
    registered = lambda: not re.search("LIMIT|NO.?SERV|SEARCH|UNKNOWN|NONE|^$", str(net().get("network_type") or "").upper())

    def lock(rat):
        name, key, nbr = ("cell_nr", "lock_nr_cell", "nr_neighbor_cell") if rat == "nr" else ("cell_lte", "lock_lte_cell", "lte_neighbor_cell")
        R.need(name)
        n = net()
        if cells(n.get("lock_nr_cell")) or cells(n.get("lock_lte_cell")):
            raise Skip(tr("已经锁了小区，不去改它"))
        on = serving(rat) if registered() else None
        target = on or (cells(n.get(nbr)) or [None])[0]
        if not target:
            raise Skip(tr("没有驻网，也没有邻区可以用来测试"))
        pci, arfcn = target
        sa = nums(n.get("nr5g_sa_band_lock"))
        band = 78 if 620000 <= arfcn <= 653333 else 28 if 151600 <= arfcn <= 160600 else (nums(n.get("nr5g_action_band")) or sa or [78])[0]
        put = lambda c, f, b: R.call(name, **({"lock_nr_pci": c, "lock_nr_earfcn": f, "lock_nr_cell_band": b} if rat == "nr" else {"lock_lte_pci": c, "lock_lte_earfcn": f}))
        stayed = [False]

        def check():
            if target not in cells(net().get(key)):
                return False
            if on:
                stayed[0] = R.until(lambda: registered() and serving(rat) == target, 60)
            return True

        def back():    # 先写 0；读回还在，就用路由器自己的重置，再把频段写回去
            put(0, 0, 0)
            if not R.until(lambda: not cells(net().get(key)), 6):
                R.call("reset_locks")
                R.call("band_lte", lte_band_mask=int(n["lte_band_lock"], 16))
                R.call("band_sa", nr5g_sa_band_lock=n["nr5g_sa_band_lock"])
                if n.get("nr5g_nsa_band_lock"):
                    R.call("band_nsa", nr5g_band=n["nr5g_nsa_band_lock"])

        R.change(lambda: put(pci, arfcn, band), check, back, lambda: not cells(net().get(key)), 10, tr("路由器没有记录这个锁定，这个固件可能不支持"))
        if not on:
            why = tr("现在没有连着 {0} 小区", "5G" if rat == "nr" else "4G") if registered() else tr("没有驻网")
            return tr("写入、读回、解除都正常（{0}，不能确认真的连上这个小区）", why)
        again = R.until(registered, 120)
        if not stayed[0]:
            raise Fail(tr("锁定写进去了，但 60 秒内没有连回目标小区。锁已解除") + (tr("，网络已恢复") if again else tr("，网络还没有恢复，请稍等或重启路由器")))
        return tr("锁到 PCI {0}、频点 {1} 后仍然连着它，已解除", pci, arfcn) + ("" if again else tr("，但网络还没有恢复，请稍等或重启路由器"))

    # ---------------------------------------------------------------- 插卡测试：只有信号、短信、锁基站
    if a.sim:
        G = tr("插卡测试")
        def cesq(rat):    # 有的固件驻着网却把 RSRP 报成 0；AT+CESQ 是 3GPP 27.007 的标准读法
            m = re.search(r"\+CESQ:\s*([\d,\s]+)", json.dumps(p.api("cesq").get("data") or {}))
            v = [int(x) for x in re.findall(r"\d+", m[1])] if m else []
            i, top, base = (7, 126, 157) if rat == "nr" else (5, 97, 141)
            return float(v[i] - base) if len(v) > i and 0 < v[i] <= top else None
        def signal():
            if not R.until(registered, 180):
                n = net()
                raise Fail(tr("等了 3 分钟还没有注册上，状态是 {0}，SIM 状态是 {1}", n.get("network_type") or tr("空"), (R.read("sim") or {}).get("sim_states") or tr("未知")))
            got, via = [], ""
            for _ in range(5):
                n = net()
                rat = "nr" if serving("nr") else "lte"
                v = str(n.get("nr5g_rsrp" if rat == "nr" else "lte_rsrp") or "")
                if re.fullmatch(r"-\d+(\.\d+)?", v) and -156 <= float(v) < -1:
                    got.append(float(v))
                elif cesq(rat) is not None:
                    got.append(cesq(rat)); via = tr("（路由器接口报 0，数值来自 AT+CESQ）")
                time.sleep(min(2, MAX_WAIT / 10))
            if not got or not serving(rat):
                raise Fail(tr("已注册，但小区或 RSRP 读不到，AT+CESQ 也没有读数"))
            return tr("{0}，PCI {1}，频点 {2}，RSRP {3} 到 {4} dBm{5}，漫游状态 {6}", n.get("network_type"), serving(rat)[0], serving(rat)[1], f"{min(got):g}", f"{max(got):g}", via, n.get("simcard_roam") or tr("未知"))
        R.test(G, tr("注册网络并读到信号"), signal)
        def inbox():
            R.need("sms_list")
            got = lambda: any(str(x.get("tag")) in "01" for x in (R.call("sms_list", mem_store=1).get("data") or {}).get("messages") or [])    # 自己发出去的不算
            if not R.until(got, 60):
                raise Skip(tr("1 分钟内没有收到短信。请用另一部手机给这张卡发一条，再运行一次"))
            return sms_plain("01")
        R.test(G, tr("收短信并能解码"), inbox)
        for rat, label in (("lte", tr("锁 4G 小区")), ("nr", tr("锁 5G 小区"))):
            R.test(G, label, lambda rat=rat: lock(rat))

    # ---------------------------------------------------------------- 会断网的测试
    if a.disrupt:
        G = tr("断网测试")
        def narrow(name, key, get, args):
            R.need(name)
            old = net().get(key)
            have = get(old)
            if len(have) < 2:
                raise Skip(tr("当前只有一个频段，没法缩小"))
            return R.change(lambda: R.call(name, **args(have[1:])), lambda: get(net().get(key)) == have[1:], lambda: R.call(name, **args(have)), lambda: get(net().get(key)) == have, 20)
        R.test(G, tr("4G 频段少勾一个"), lambda: narrow("band_lte", "lte_band_lock", bands, lambda b: {"lte_band_mask": sum(1 << x - 1 for x in b)}))
        R.test(G, tr("SA 频段少勾一个"), lambda: narrow("band_sa", "nr5g_sa_band_lock", nums, lambda b: {"nr5g_sa_band_lock": ",".join(map(str, b))}))
        R.test(G, tr("NSA 频段少勾一个"), lambda: narrow("band_nsa", "nr5g_nsa_band_lock", nums, lambda b: {"nr5g_band": ",".join(map(str, b))}))
        def mode(m):
            R.need("set_mode")
            old = net()["net_select"]
            if m == old:
                raise Skip(tr("现在就是这个制式"))
            seen = {}
            def check():
                seen.update(net()); return seen["net_select"] == m
            out = R.change(lambda: R.call("set_mode", net_select=m), check, lambda: R.call("set_mode", net_select=old), lambda: net()["net_select"] == old, 20)
            return out
        for m in ("Only_LTE", "Only_5G", "LTE_AND_5G", "4G_AND_5G", "NETWORK_auto"):
            R.test(G, tr("切换制式 {0}", m), lambda m=m: mode(m))
        R.test(G, tr("锁 5G 小区"), lambda: lock("nr"))
        R.test(G, tr("锁 4G 小区"), lambda: lock("lte"))
        def data():
            R.need("wwan", "data_set", "data_conf")
            if abroad():
                raise Skip(tr("正在国际漫游，不碰数据开关"))
            if not up():
                raise Skip(tr("数据本来就没有连上，不去打开它"))
            mode0 = int(R.read("wwan").get("connect_mode") or 0)
            R.change(lambda: R.call("data_off"), lambda: not up(), lambda: R.call("data_on", timeout=90), up, 40)
            if int(R.read("wwan").get("connect_mode") or 0) != mode0:
                raise Fail(tr("数据已恢复，但拨号方式和测试前不一样"))
            R.call("data_redial", timeout=90)
            return tr("断开、重连、重新拨号都正常")
        R.test(G, tr("关闭再打开数据"), data)
    if a.wifi:
        def wifi():
            R.need("wifi_2g")
            off = lambda: str(R.read("wifi_2g").get("value"))
            if off() != "0":
                raise Skip(tr("2.4G 本来就是关的"))
            return R.change(lambda: R.call("wifi_set", target="2g", on=0), lambda: off() == "1", lambda: R.call("wifi_set", target="2g", on=1), lambda: off() == "0", 40)
        R.test(tr("断网测试"), tr("开关 2.4G WiFi"), wifi)
    if a.scan:
        def scan():
            R.call("op_scan")
            while True:    # 后台最长 420 秒会自己报告中断，所以这里不另外设时限
                r = R.call("op_list")
                if r["state"] != "run":
                    break
                time.sleep(2)
            if r["state"] != "done":
                raise Fail(tr_err(r["text"]) or tr("搜索中断了"))
            if r["data"] == "0":
                raise Fail(tr("搜到了，但移动数据没有恢复"))
            n = len(set(re.findall(r'"(\d{5,6})"', r["text"])))
            return tr("{0} 秒，找到 {1} 家运营商", r["secs"], n) if n else (BAD, tr("没有找到运营商"))
        R.test(tr("断网测试"), tr("搜索运营商"), scan)
    if a.sms_to:
        def sms():
            R.need("sms_send", "sms_status")
            t = time.localtime()
            z = round((time.mktime(t) - time.mktime(time.gmtime(time.mktime(t)))) / 3600)
            R.call("sms_send", number=a.sms_to, sms_time=time.strftime("%y;%m;%d;%H;%M;%S;", t) + f"{z:+d}", message_body="G5TS test".encode("utf-16-be").hex().upper(), encode_type="GSM7_default")
            st = lambda: str(R.call("sms_status", sms_cmd=4)["data"].get("sms_cmd_status_result"))
            if not R.until(lambda: st() in "23", 40) or st() != "3":
                raise Fail(tr("路由器报告发送失败或没有结果"))
            return tr("路由器报告已发送，请看手机有没有收到")
        R.test(tr("写入"), tr("发短信"), sms)

    # ---------------------------------------------------------------- 收尾
    if before:
        def final():
            now = {**net(), "roam_enable": roaming()}
            diff = [k for k in before if (now.get(k) or "") != (before[k] or "") and not (k.startswith("lock_") and not cells(now.get(k)) and not cells(before[k]))]
            if diff:
                what = tr("；").join(tr("{0} 原来 {1}，现在 {2}", k, repr(before[k]), repr(now.get(k))) for k in diff)
                raise Fail(tr("和测试前不一样：{0}", what))
            return tr("制式、频段、小区锁和数据漫游开关都和测试前一样")
        R.test(tr("收尾"), tr("设置已恢复"), final)
    p.api("logout")

    stamp = time.strftime("%Y%m%d-%H%M%S")
    a.out.mkdir(parents=True, exist_ok=True)
    count = {k: sum(r["result"] == k for r in R.rows) for k in (OK, SAME, NO, BAD, SKIP)}
    summary = tr("，").join(f"{k} {v}" for k, v in count.items() if v)
    md = [tr("# G5TS 真机验证 {0}", stamp), "", tr("后台版本 {0}，固件 ubus 对象 {1} 个。{2}。", caps["version"], caps["objects"], summary), "", tr("| 分组 | 项目 | 结果 | 说明 |"), "|---|---|---|---|"]
    md += [f"| {r['group']} | {r['name']} | {r['result']} | {str(r['note']).replace('|', '/')} |" for r in R.rows]
    md += ["", tr("## 接口和参数"), "", tr("| 功能 | 接口 | 固件里有 | 没有声明的参数 |"), "|---|---|---|---|"]
    md += [f"| {k} | {c['call']} | " + (tr("有") if c["have"] else tr("没有")) + f" | {', '.join(c['unknown_args'])} |" for k, c in R.caps.items()]
    f = a.out / f"verify-{stamp}"
    f.with_suffix(".md").write_text("\n".join(md) + "\n", encoding="utf-8")
    f.with_suffix(".json").write_text(json.dumps({"version": caps["version"], "results": R.rows, "shapes": R.shapes, "caps": R.caps}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n{summary}\n" + tr("报告：{0}.md 和 {0}.json", f))
    sys.exit(1 if count[BAD] else 0)


if __name__ == "__main__":
    main()

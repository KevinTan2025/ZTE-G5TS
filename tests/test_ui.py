#!/usr/bin/env python3
"""界面测试：BUSYBOX=/路径/busybox python3 tests/test_ui.py （需要 node 和 playwright）
加一个目录参数时改为只截图，存到那个目录。"""
import os, pathlib, subprocess, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from env import ROOT, Panel

shots = sys.argv[1] if len(sys.argv) > 1 else ""
p = Panel(23397 if shots else 23396, ADV_GUARD_SECS="13").start()
q = Panel(23399 if shots else 23398, mode="limited", password="admin").start()    # 注册不上，而且还在用默认口令
n = Panel(23433 if shots else 23432).start()    # “网络”那组单独用一个，才能和别的同时跑
e = Panel(23435 if shots else 23434).start()    # 英文界面
z = Panel(23431 if shots else 23430, mode="roam_zero").start()    # 真机截图里的状态：驻着 4G，RSRP 报 0
try:
    env = {**os.environ, "BASE": p.base, "LIMITED": q.base, "ZERO": z.base, "NET": n.base, "EN": e.base, **({"SHOTS": shots} if shots else {})}
    sys.exit(subprocess.run(["node", ROOT / "tests/ui_browser.js"], env=env).returncode)
finally:
    p.stop()
    q.stop()
    z.stop()
    n.stop()
    e.stop()

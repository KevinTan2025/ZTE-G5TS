# 功能对照与验证状态

功能清单参考 [UFI-TOOLS](https://github.com/kanoqwq/UFI-TOOLS)。它运行在安卓设备上，用的是 `goform` 接口；G5TS 是 Linux，用的是 `ubus`，所以全部重新实现。

**状态的意思**

- **真机用过**：旧版后台在这台 G5TS 上用同一个接口成功过，新版的调用方式还要再跑一次 `tools/verify.py`。
- **有 G5TS 资料**：公开项目里有 G5TS 的调用或样本，还没有在这台设备上试过。
- **同系列资料**：只在 U60 Pro 等相近型号上见过，G5TS 可能没有。没有时按钮是灰的。
- **标准系统功能**：只用到 Linux、busybox 和 Perl，不依赖中兴的接口。

所有功能都在模拟环境里通过了自动测试。

| 功能 | UFI-TOOLS | 本项目 | 接口 | 状态 |
|---|---|---|---|---|
| 信号、载波、小区信息 | 有 | 有 | `zte_nwinfo_api.nwinfo_get_netinfo` | 真机用过 |
| 锁 4G 频段 | 有 | 有 | `nwinfo_set_gwl_bandlock` | 真机用过（同值写回） |
| 锁 5G SA 频段 | 有 | 有 | `nwinfo_set_sa_bandlock` | 真机用过（同值写回） |
| 锁 5G NSA 频段 | 有 | 有 | `nwinfo_set_sa_bandlock`，`nr5g_type=1` | 有 G5TS 资料 |
| 锁 5G 小区 | 有 | 有，连不上自动解除 | `nwinfo_lock_nr_cell` | 有 G5TS 资料 |
| 锁 4G 小区 | 有 | 有，读回核对 | `nwinfo_lock_lte_cell` | 资料说 G5TS 可能不接受 |
| 恢复默认锁定设置 | 有 | 有 | `nwinfo_reset_band_cell_setting` | 真机用过 |
| 切换网络制式 | 有 | 有 | `nwinfo_set_netselect` | 有 G5TS 资料 |
| 主动扫描邻区 | 有 | 有 | `nwinfo_scan_nbr` | 同系列资料 |
| 搜索和注册运营商 | 部分 | 有 | `nwinfo_manual_scan`、`nwinfo_manual_register` | 有 G5TS 资料 |
| 数据、漫游开关 | 有 | 有 | `zwrt_data.set_wwaniface` | 有 G5TS 资料 |
| APN 管理 | 有 | 只支持不需要密码的 | `zwrt_apn_object` | 有 G5TS 资料 |
| 短信收发 | 有 | 有 | `zwrt_wms` | 有 G5TS 资料，是否加密待确认 |
| 短信转发 | 有 | 没有做 | | |
| AT 命令 | 有 | 有 | 旧版后台的 atserver 实现 | 真机用过 |
| 固定 TTL | 插件 | 有 | `iptables`、`ip6tables` | 真机用过 |
| 流量统计、上限、清零日 | 有 | 有 | `zwrt_data.*_wwandst*` | 有 G5TS 资料 |
| 校准流量 | 有 | 有 | `set_wwandst_calibmonth` | 同系列资料 |
| 在线设备、改名 | 有 | 有 | `zwrt_router.api` | 有 G5TS 资料 |
| WiFi 开关 | 有 | 有 | `zwrt_wlan.set` | 有 G5TS 资料 |
| 指示灯 | 有 | 有 | `zwrt_led` | 有 G5TS 资料 |
| 处理器、内存、温度、曲线 | 有 | 有 | `/proc`、`/sys` | 标准系统功能 |
| Root 终端 | 有 | 有 | | 标准系统功能 |
| 定时任务、自启脚本 | 有 | 有 | | 标准系统功能 |
| 内网测速 | 有 | 有 | | 标准系统功能 |

## 没有做的

- 只适用于安卓的：ADB、性能模式、电池停充、NFC、插件商店、文件共享。
- 原厂后台已经做得好的：WiFi 名称和密码、DHCP、端口转发、固件升级。
- 修改 IMEI：很多地方违法，不做。

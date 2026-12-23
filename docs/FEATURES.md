# 功能对照与验证状态

功能清单参考 [UFI-TOOLS](https://github.com/kanoqwq/UFI-TOOLS)。它运行在安卓设备上，用的是 `goform` 接口；G5TS 是 Linux，用的是 `ubus`，所以全部重新实现。

**状态的意思**

- **真机用过**：在这台 G5TS 上用同一个接口成功过。2.1.0 改过的调用方式还要再跑一次 `tools/verify.py`。
- **有 G5TS 资料**：公开项目里有 G5TS 的调用或样本，还没有在这台设备上试过。
- **同系列资料**：只在 U60 Pro 等相近型号上见过，G5TS 可能没有。没有时按钮是灰的，或者不显示。
- **标准系统功能**：只用到 Linux、busybox 和 Perl，不依赖中兴的接口。

所有功能都在模拟环境里通过了自动测试。

| 功能 | UFI-TOOLS | 本项目 | 接口 | 状态 |
|---|---|---|---|---|
| 信号、载波、小区信息 | 有 | 有 | `zte_nwinfo_api.nwinfo_get_netinfo` | 真机用过 |
| QCI、运营商限速 | — | 有，连上数据后显示 | `AT+CGEQOSRDP`、`AT+C5GQOSRDP` | 真机没有验证；要打开移动数据才有值 |
| 锁 4G 频段 | 有 | 有 | `nwinfo_set_gwl_bandlock` | 真机用过（同值写回） |
| 锁 5G SA 频段 | 有 | 有 | `nwinfo_set_sa_bandlock` | 真机用过（同值写回） |
| 锁 5G NSA 频段 | 有 | 有 | `nwinfo_set_nrbandlock`，`nr5g_type=1` | 接口和参数名来自这台 G5TS 的 `ubus -v list`，`nr5g_type` 的取值还没有试过 |
| 锁 5G 小区 | 有 | 有，2 分钟连不上由路由器自动解除 | `nwinfo_lock_nr_cell` | 写入、读回、解除在真机用过；还没有确认真的连上过锁定的 5G 小区 |
| 锁 4G 小区 | 有 | 有，读回核对，同样会自动解除 | `nwinfo_lock_lte_cell` | 真机用过：锁定正在用的小区后能重新连上，锁一个不存在的小区时 2 分钟后自动解除。频点是 0 的锁定会让路由器一直没有网络，后台会拒绝 |
| 恢复默认锁定设置 | 有 | 有 | `nwinfo_reset_band_cell_setting` | 真机用过 |
| 切换网络制式 | 有 | 有 | `nwinfo_set_netselect` | 有 G5TS 资料 |
| 邻区列表 | 有 | 有，只读取，不主动扫描 | `netinfo` 里的邻区 | 真机用过。**不能用 `nwinfo_scan_nbr`**：它在这款芯片上什么都不做，还会让固件的运营商搜索坏到重启为止 |
| 搜索运营商 | 部分 | 有，在路由器上单独运行 | `AT+COPS=?`，直接连 atserver | 真机用过：约一分半钟，找到 7 家。固件自己的 `nwinfo_manual_scan` 会被“扫描邻区”弄坏，所以不用它 |
| 注册到指定运营商 | 部分 | 有 | `nwinfo_manual_register` | 有 G5TS 资料，真机还没有试过 |
| 数据开关 | 有 | 有，国际漫游时要再确认一次 | `zwrt_data.set_wwaniface`，只发 `enable` | 关闭在真机用过。`connect_mode=0` 和 `enable=0` 一起发会被拒绝 |
| 数据漫游开关 | 有 | 有 | `set_wwaniface`，`connect_mode` 和 `roam_enable` 一起发 | 写法来自原厂网页。**真机上这个开关关着，打开数据照样用了漫游流量** |
| APN 管理 | 有 | 只支持不需要密码的 | `zwrt_apn_object` | 有 G5TS 资料 |
| 短信收发 | 有 | 有 | `zwrt_wms` | 发送在真机用过，发出去的能读出明文；接收还没有测到 |
| 短信转发 | 有 | 没有做 | | |
| AT 命令 | 有 | 有 | 直接连固件的 atserver（`/tmp/AT_SERVER_MSG`） | 真机用过 |
| 固定 TTL | 插件 | 有 | `iptables`、`ip6tables` | 真机用过 |
| 流量统计、上限、清零日 | 有 | 有 | `zwrt_data.*_wwandst*` | 有 G5TS 资料 |
| 校准流量 | 有 | 有 | `set_wwandst_calibmonth` | 同系列资料 |
| 在线设备、改名 | 有 | 有 | `zwrt_router.api` | 有 G5TS 资料 |
| WiFi 开关 | 有 | 有 | `zwrt_wlan.set`，单个频段的状态读 `uci` 的 `wireless.main_2g.disabled` | 读取在真机用过；开和关的写法来自原厂网页，还没有在真机试过 |
| 夜间熄灯 | 有 | 有 | `zwrt_led.*_nightmode_state` | 读取在真机用过，设置还没有试过；没有直接开关灯的接口 |
| 处理器、内存、曲线 | 有 | 有，能看内存用在哪和占用最多的进程；内存或存储快满时首页提醒 | `/proc`、`df` | 真机用过 |
| 温度 | 有 | 有 | 内核日志里的 `t_cpu temperature is N` | 真机用过。这个固件没有温度节点和温度接口，日志每 10 秒写一行 |
| Root 终端 | 有 | 有，默认口令也能用 | | 真机用过 |
| 定时任务、自启脚本 | 有 | 有 | | 标准系统功能 |
| 内网测速 | 有 | 有，上传分 4 条连接 | | 真机用过。单条上传约 380 Mbps，被一个处理器核心卡住；4 条约 590 到 760 Mbps |
| 界面语言 | — | 中文和英文，后端提示也有英文 | | 真机用过，每一页都没有漏翻 |
| 自定义 IMEI | — | 有，15 位 + Luhn 校验，开机自动重放 | `AT+CGSN=`、`/etc/zimei/apply.sh` | 真机用过 |

## 没有做的

- 只适用于安卓的：ADB、性能模式、电池停充、NFC、插件商店、文件共享。
- 原厂后台已经做得好的：WiFi 名称和密码、DHCP、端口转发、固件升级。
- 状态页直接显示当前 IMEI（`zwrt_zte_mdm.api get_imei`，跟其他设备信息一起刷新）。自定义 IMEI 的入口是单独的“IMEI 自定义”页；修改 IMEI 在很多地方违法，也有断网风险。

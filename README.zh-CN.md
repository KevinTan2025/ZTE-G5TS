<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/banner-dark.webp">
  <img src="docs/images/banner-light.webp" alt="ZTE G5TS 高级后台" width="100%">
</picture>

![设备](https://img.shields.io/badge/设备-ZTE_G5TS-1f2028?style=flat-square)
![后端](https://img.shields.io/badge/后端-Perl_+_busybox-127369?style=flat-square)
![前端](https://img.shields.io/badge/前端-单个_HTML-bd2c5d?style=flat-square)
![依赖](https://img.shields.io/badge/外部依赖-无-176a8f?style=flat-square)
[![许可](https://img.shields.io/badge/许可-MIT-6b5b95?style=flat-square)](LICENSE)
[![CI](https://github.com/KevinTan2025/ZTE-G5TS/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/KevinTan2025/ZTE-G5TS/actions/workflows/ci.yml)

**给已经拿到 root 的中兴 G5TS 用的网页后台**

[English](README.md) · 简体中文

[安装](#-安装) · [真机验证](#-真机验证) · [功能对照表](docs/FEATURES.md) · [更新记录](CHANGELOG.md) · [参与开发](CONTRIBUTING.md) · [安全](#-安全)

</div>

你好，我是 **Kevin Tan**。这是我给自己的中兴 G5TS 写的后台：看清信号和载波，锁频锁站，收发短信，再加上终端、AT 和定时任务这些高级功能。功能清单参考了 [UFI-TOOLS](https://github.com/kanoqwq/UFI-TOOLS)，接口按 G5TS 的 `ubus` 重新实现。

> [!IMPORTANT]
> **只在一台 G5TS（固件 `CDGI_MY_G5TSV1.0.0B05`）上用过，还有功能没有在真机上验证。** 每一项的状态见[功能对照表](docs/FEATURES.md)，你的设备以 [`tools/verify.py`](tools/verify.py) 的报告为准。

## 🖼 预览

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/home-dark.webp">
  <img src="docs/images/home-light.webp" alt="状态页">
</picture>

首页的画会跟着真实状态变：信号越好，电波亮得越多；没有注册上网络时，指示灯只亮一颗；深色模式是夜景。

<details>
<summary><b>锁频锁站</b></summary>

![锁频锁站](docs/images/lock.webp)

</details>

<details>
<summary><b>手机上的样子</b></summary>

![手机界面](docs/images/mobile.webp)

</details>

<sub>截图里是测试环境的示例数据。</sub>

## ⚙️ 功能

### 📶 网络与信号

| 功能 | 说明 |
|---|---|
| 实时状态 | 4G 和 5G 载波、频段、PCI、频点、带宽、RSRP、RSRQ、SINR，带曲线 |
| QCI 和限速 | 移动数据连上后显示运营商分配的 QCI（5G 为 5QI）和上下行限速 |
| 锁小区 | 从当前小区和邻区里点选，或手动填写；2 分钟连不上由路由器自动解除，关掉网页也有效 |
| 锁频段 | 4G、5G SA、5G NSA 分开勾选 |
| 网络制式 | 自动、4G + 5G、NSA、仅 SA、仅 4G |
| 运营商和 APN | 搜索并注册运营商，搜索在路由器上进行，关掉网页也会做完；新增、切换、删除不需要密码的 APN |
| 移动数据 | 开关、重新拨号、拨号方式、数据漫游。国际漫游时打开数据要再确认一次 |

### 🔓 高级功能

这些功能直接使用 root 权限或 modem 命令，请清楚后果再用。

| 功能 | 说明 |
|---|---|
| Root 终端 | 每条命令单独执行，会记住当前目录，超时自动终止 |
| AT 命令 | 常用查询有按钮，也可以自己输入 |
| 固定 TTL | IPv4 和 IPv6 一起设置，路由器重启后仍然有效 |
| 定时任务 | 按星期和时间重启、重拨、切换制式、开关 WiFi 或执行命令 |
| 自启脚本 | 开机后以 root 执行一次 |
| 自定义 IMEI | 输入 15 位 IMEI（Luhn 校验），写入 modem，开机自动重放。**修改 IMEI 在很多地方违法，请只用于你拥有或获准操作的设备** |

### 💬 短信

收、发、标为已读、删除，中文和长短信都可以。

### 🧰 系统

| 功能 | 说明 |
|---|---|
| 流量 | 本月用量、上限提醒、清零日、校准 |
| 设备与 WiFi | 在线和离线设备、改名、分频段开关 WiFi |
| 内存和进程 | 内存用在哪、占用最多的进程、处理器温度；内存低于 24 MB 或可写分区超过 85% 时在首页提醒 |
| 语言 | 中文和英文。默认跟随浏览器，右上角可以切换 |
| 其他 | 内网测速、夜间熄灯、日志、改口令、接口支持情况 |

**所有写操作都会再读一遍设置。** 路由器说“成功”但设置没有变，页面会直接告诉你没有生效。固件里没有的接口，对应的按钮是灰的，或者不显示。

和 UFI-TOOLS 的逐项对照、每一项的依据和验证状态，见 [docs/FEATURES.md](docs/FEATURES.md)。

## 📦 安装

需要一台连着路由器的电脑（有 Python 3），以及能取得临时 root 的 `rootctl.py`。`rootctl.py` 不在这个仓库里。

先下载并解压[最新发布版](https://github.com/KevinTan2025/ZTE-G5TS/releases/latest)，在那个文件夹里运行下面的命令。`main` 分支可能有还没发布的改动。每个版本的说明开头都会写要不要更新。

**1. 安装。** 更新版本也用同一条命令，口令、TTL、定时任务和自启脚本都会保留。

```bash
G5TS_PW='原厂后台密码' python3 tools/deploy.py install --poc '/放 rootctl.py 的目录'
```

**2. 打开 `http://192.168.0.1:2333/`。** 第一次安装的口令是 `admin`，登录后可以在“系统”页改掉。

**3. 跑一遍[真机验证](#-真机验证)**，看你的固件支持哪些功能。

安装前会先把 `/etc/adv`、`/etc/rc.local` 和原厂设置 `/etc/config` 备份到电脑的 `~/G5TS-backups`，并逐个校验；备份不完整就不安装。新后台打不开时，会自动换回安装前的文件。整个过程不刷机，不改固件分区。

| 命令 | 作用 |
|---|---|
| `install` | 先备份，再安装或更新，开机自启 |
| `backup` | 只备份到电脑，不改路由器上的文件 |
| `restore --from 备份文件` | 用电脑上的备份还原整个 `/etc/adv` |

> [!WARNING]
> 备份里有后台口令，也可能有 WiFi 密码，请不要上传或发给别人。`/etc/rc.local` 和 `/etc/config` 只备份，不会自动还原。

工具的语言跟随电脑系统，也可以用 `G5TS_LANG=zh` 或 `G5TS_LANG=en` 指定。

每次结束，工具都会执行 `rootctl.py restore`，并确认临时 root 入口已经关闭。

## 🔬 真机验证

```bash
python3 tools/verify.py
```

| 参数 | 会做什么 | 会断网吗 |
|---|---|---|
| 不加参数 | 只读检查，不改设置 | 不会 |
| `--sim` | 插卡后测信号、收短信、锁基站。**数据漫游开着就拒绝运行**，全程不碰数据和漫游开关 | 锁基站时会短暂断开 |
| `--write` | 每项改一次、读回、恢复 | 一般不会 |
| `--write --disrupt` | 再加上换频段、换制式、锁小区、开关数据 | 会，几分钟 |
| `--scan` | 搜索一次运营商 | 会，一到两分钟 |
| `--sms-to 号码` | 真的发一条短信，运营商可能收费 | 不会 |

报告写到 `reports/`，不含 IMEI、ICCID、IMSI、电话号码、短信内容、MAC 和 IP。

## 🔐 安全

- 只监听局域网地址，并且只接受同一网段的来源。只判断“是不是私有地址”不够，因为运营商内网也用 `10.x` 和 `100.64.x`。
- 只能用 IP 访问，拒绝跨站请求。会话绑定来源 IP，12 小时过期；10 分钟内输错 8 次会暂停登录。
- 默认口令 `admin` 也能用全部功能，包括 Root 终端，所以能连上局域网的人都能以 root 执行命令。只有自己用可以不改；要给别人连，先到“系统”页改掉。
- 每条后台连接约占 4 MB，这个固件内存用光会重启，所以同时最多接受 8 条连接，多的排队；日志超过 200 KB 会清空重写。
- 后端只调用白名单里的接口，参数逐个检查，不经过 shell。
- 不改原厂的 80 和 443 端口。安装时在 `/etc/rc.local` 末尾加两段开机命令：启动后台、重放自定义 IMEI（已经有了就跳过），不动其他启动项。

**不要把 2333 端口开放到公网。** 这个后台有 root 权限，而且是 HTTP。

## 🗂 目录

```text
panel/advd.pl          后端，由 busybox tcpsvd 逐连接启动，不依赖任何 Perl 模块
panel/www/index.html   整个界面，不加载任何外部资源
panel/zimei/           自定义 IMEI 的 atserver 客户端和开机重放脚本
panel/start.sh         启动、守护、每分钟触发定时任务
panel/ttl.sh           TTL 规则
tools/deploy.py        安装、备份、还原
tools/verify.py        真机验证
tests/                 模拟环境和自动测试
docs/                  功能对照表、截图、字体许可
```

## 🧪 开发

测试用模拟的 `ubus`、`uci`、`iptables` 跑真正的后端代码。装好 Docker 后运行：

```bash
tests/run.sh
```

做完的改动先攒在 `main`，再一起发布；除非有严重问题，最多每月一版。每个版本都有 `v主版本.次版本.修订号` 的标签。分支、提交和发布的约定见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## ⚠️ 已知限制

- **锁 4G 小区不一定在每个固件上都生效。** 我这台上锁定正在用的小区成功过，但有公开资料说 G5TS 不接受这个设置。没有生效时页面会如实提示，可以改用锁频段。
- **别靠“数据漫游”开关省钱。** 真机上这个开关关着，打开移动数据照样用了漫游流量。在国外请直接关掉移动数据。
- **收到的短信可能读不出来。** 从这个后台发出去的短信能读出明文，收到的还没有测到。
- **修改 IMEI 有风险。** 在很多地方违法，也可能让 modem 重启、短暂断网或回不去原来的网络；页面只检查 15 位和 Luhn，不保证运营商接受。想恢复旧值，再写回原来的 IMEI。
- **QCI 还没在真机上验证。** 要打开移动数据才有值；现在移动数据关着，真机没有测。
- 需要账号密码的 APN 请在原厂后台设置。

## 📜 免责声明

这是个人项目，和中兴没有关系，也没有得到中兴的认可。取得 root、锁频锁站和修改 modem 设置可能让设备断网、失去保修，或违反当地法律和运营商条款。请只用在自己的设备上，并自行承担后果。

## 💖 致谢

- [UFI-TOOLS](https://github.com/kanoqwq/UFI-TOOLS)（MIT）：功能清单的参考。它面向安卓和展锐平台，接口不同，这里没有使用它的代码。
- [ebenhoeh80/zte-g5ts](https://github.com/ebenhoeh80/zte-g5ts)、[zte-cpe-rs](https://github.com/1zun4/zte-cpe-rs)、[zte-advanced-router-panel-ng](https://github.com/papatsonis/zte-advanced-router-panel-ng)：G5TS 接口资料，只参考了接口事实。
- 界面风格参考 [kevin.moe](https://kevin.moe) 和 [moedove.com](https://moedove.com)，插画是为这个项目单独画的。
- 标题字体 M PLUS Rounded 1c，使用 [SIL OFL 1.1](docs/licenses/OFL-MPLUSRounded1c.txt)。

## 📄 许可

代码使用 [MIT 许可证](LICENSE)，© 2026 Kevin Tan。标题字体按它自己的 OFL 1.1 许可。

## ⭐ Star 曲线

<a href="https://www.star-history.com/?repos=kevintan2025%2Fzte-g5ts&type=date&legend=top-left">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/chart?repos=kevintan2025/zte-g5ts&type=date&theme=dark&legend=top-left">
    <img src="https://api.star-history.com/chart?repos=kevintan2025/zte-g5ts&type=date&legend=top-left" alt="Star 数量随时间变化的曲线" width="100%">
  </picture>
</a>

# 更新记录

格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循[语义化版本](https://semver.org/lang/zh-CN/)。1.0.0 之前的开发过程见提交记录。

## [1.0.0] - 2026-12-23

> **要更新吗？** 这是第一个正式版，第一次安装请用它。
>
> **Should I update?** This is the first release. Use it for a new install.

### 能做什么
- **看状态**：4G 和 5G 载波、信号、网速、流量、内存和温度，带曲线。
- **管网络**：锁频段、锁小区（2 分钟连不上自动解除）、切换制式、搜索和注册运营商、APN、移动数据和漫游。
- **短信**：收、发、删除，支持中文和长短信。
- **高级功能**：Root 终端、AT 命令、固定 TTL、定时任务、自启脚本、自定义 IMEI。
- 界面和命令行工具都有中文和英文。

### 安装前要知道
- 路由器要能取得临时 root，所需的 `rootctl.py` 不在这个仓库里。
- 只在一台 G5TS（固件 `CDGI_MY_G5TSV1.0.0B05`）上用过。有些功能还没有在真机上验证，例如注册到选定的运营商和 QCI，每一项的状态见[功能对照表](https://github.com/KevinTan2025/ZTE-G5TS/blob/main/docs/FEATURES.md)。
- 安装步骤见 [README](https://github.com/KevinTan2025/ZTE-G5TS/blob/main/README.zh-CN.md#-安装)。安装前会自动备份，新后台打不开时自动换回原来的文件。

### What it does
- **Status**: 4G and 5G carriers, signal, speed, data usage, memory and temperature, with charts.
- **Network**: band lock, cell lock (removed automatically if the router can't connect within 2 minutes), network mode, operator search and registration, APNs, mobile data and roaming.
- **SMS**: send, receive and delete, including Chinese text and long messages.
- **Advanced**: root terminal, AT commands, fixed TTL, scheduled tasks, startup script and custom IMEI.
- The panel and the command-line tools are in English and Chinese.

### Before you install
- You need temporary root access to the router. The `rootctl.py` it takes is not in this repository.
- It has only been used on one G5TS (firmware `CDGI_MY_G5TSV1.0.0B05`). Some features have not been verified on real hardware, such as registering on a chosen operator and QCI. See the [feature status](https://github.com/KevinTan2025/ZTE-G5TS/blob/main/docs/FEATURES.md) (in Chinese).
- Follow the steps in the [README](https://github.com/KevinTan2025/ZTE-G5TS#-install). The installer backs up first and puts the previous files back if the new panel does not open.

[1.0.0]: https://github.com/KevinTan2025/ZTE-G5TS/releases/tag/v1.0.0

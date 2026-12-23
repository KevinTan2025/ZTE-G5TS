# 参与开发

欢迎提 Issue 和 PR。动手之前请先看完这一页。

## 分支

| 分支 | 用途 |
|---|---|
| `main` | 稳定分支，随时可以安装。只通过 PR 合并 |
| `feat/简短说明` | 新功能 |
| `fix/简短说明` | 修问题 |
| `docs/简短说明` | 只改文档 |

从最新的 `main` 开分支，合并后删掉。

## 提交

- 第一行写清改了什么，前面加类型：`feat:`、`fix:`、`docs:`、`test:`、`ci:`、`refactor:`、`chore:`。
- 空一行，再写原因。
- 不要提交口令、备份、`reports/`、IMEI、ICCID、IMSI、电话号码或短信内容。

## 测试

需要 Docker。第一次会构建测试镜像，要几分钟；之后四套测试一共约两分钟。

```bash
tests/run.sh
```

只跑其中一套：

```bash
tests/run.sh panel
```

可选 `panel`、`deploy`、`verify`、`ui`。测试用模拟的 `ubus`、`uci`、`iptables` 跑真正的后端代码。它只能证明后台自己的逻辑正确，**不能证明真机会照做**。

不用 Docker 也可以跑，需要 Linux、Python 3、Perl、Node、Playwright 和带 `tcpsvd` 的 busybox（用 `BUSYBOX=/路径/busybox` 指定）。

## 修真机问题的步骤

1. 先拿到真机的原始回应，不要猜接口。
2. 在 `tests/fakebin/` 里重现这个回应。
3. 写一个会失败的测试，再改代码让它通过。
4. 在真机上跑 `tools/verify.py`。
5. 更新 [功能对照表](docs/FEATURES.md)。**真机跑过才能写“真机用过”。**

## 代码规则

**后端 `panel/advd.pl`**
- 不 `use` 任何模块，也不用 `glob()`，路由器上的 Perl 可能是裁剪版。
- 外部命令只用 `run([...])` 列表形式，不经过 shell。终端和定时任务的 `sh` 动作是仅有的例外。
- 新接口要写进 `%U` 白名单，每个参数都要有校验。
- 不能削弱这些检查：只监听局域网、来源必须同网段、只能用 IP 访问、拒绝跨站。

**启动脚本 `panel/start.sh`**
- 关闭继承 fd 的循环不能删，否则防火墙重载会一直卡住。
- 路由器的 `sh` 是 busybox ash，不要写 bash 语法。

**界面 `panel/www/index.html`**
- 单个文件，不加载任何外部资源。
- 写操作都走 `change()`：发送，读回，核对，再提示。值没变就如实告诉用户没有生效。
- 每句给人看的中文都写成 `tr("句子")` 或 `` tr`带 ${变量} 的句子` ``，并在同一个文件里 `id="en"` 的对照表加上英文。写死在 HTML 里的文字和后端返回的提示只要加英文。漏了 `tests/ui_logic.js` 会失败。
- 一句话写成一整句模板，不要用 `+` 拼，英文语序不一样。
- 计算类逻辑放在 `@pure-begin` 和 `@pure-end` 之间，由 `tests/ui_logic.js` 单独测试。

**工具 `tools/*.py`**
- 只用标准库，要能在 Python 3.9 上运行。
- 改任何设置都走 `R.change()`，出错时也会恢复原值。

不要从 GPL、AGPL 或禁止商用的项目里复制代码，只参考接口事实。

## 版本和发布

版本号是 `主版本.次版本.修订号`：不兼容的改动加主版本，新功能加次版本，只修问题加修订号。

1. 改 `panel/advd.pl` 里的 `$VERSION`，在 `CHANGELOG.md` 最上面写同一个版本。CI 会检查两边一致。
2. 合并到 `main`，并在真机上验证。
3. 打标签并推送，GitHub Actions 会先跑测试，再生成 Release、安装包和 SHA-256：

```bash
git tag -a v2.2.0 -m "v2.2.0" && git push origin v2.2.0
```

发布过的标签不要移动。有问题就发新的修订号。

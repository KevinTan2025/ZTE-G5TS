// 用浏览器走一遍界面，由 tests/test_ui.py 启动。SHOTS=目录 时只截图
const { chromium } = require("playwright"), assert = require("assert");
const base = process.env.BASE, shots = process.env.SHOTS, tabs = ["home", "imei", "lock", "net", "sms", "dev", "data", "tool", "sys"];
const step = async (name, fn) => { const t = Date.now(); try { await fn(); console.log(`通过  ${name}  ${Date.now() - t}ms`); } catch (e) { console.log(`失败  ${name}\n${e.message.slice(0, 900)}`); process.exitCode = 1; } };
(async () => {
  const browser = await chromium.launch(), errors = [];
  const open = async (opt) => { const c = await browser.newContext({ viewport: { width: 1200, height: 900 }, locale: "zh-CN", ...opt }), p = await c.newPage(); p.setDefaultTimeout(20000); p.on("pageerror", e => errors.push(e.message)); p.on("console", m => { if (m.type() === "error" && !/40[13]/.test(m.text())) errors.push(m.text()); }); p.on("dialog", d => { errors.push("弹窗 " + d.message()); d.dismiss(); }); return p; };
  const login = async (p, url = base, pw = "test-Pass-123") => { await p.goto(url); await p.fill("#pw", pw); await p.click("#loginForm button"); await p.waitForSelector("#tiles .tile"); };
  // 只缩短“每 3 秒查一次”的轮询间隔，其他计时不变
  const fast = p => p.evaluate(() => { const st = window.setTimeout; window.setTimeout = (f, ms) => st(f, ms === 3000 ? 40 : ms); });
  const go = (p, k) => p.click("#tab-" + k);
  const yes = p => p.click("#askY");
  const said = (p, t) => p.locator("#toast div", { hasText: t }).first().waitFor();

  // 一种宽度下逐页检查：不横向滚动，锁定按钮不被裁掉，顶栏的按钮在同一行，没有没处理好的值。each 是每页另外要查的
  const fits = async (p, w, each) => {
    await p.setViewportSize({ width: w, height: 850 });
    for (const k of tabs) {
      await go(p, k); await p.waitForTimeout(120);
      const o = await p.evaluate(() => { const bad = [...document.querySelectorAll("main *")].filter(e => e.offsetParent && !e.closest(".scroll,svg,.tip") && e.getBoundingClientRect().right > innerWidth + 1); return [document.documentElement.scrollWidth, innerWidth, bad.slice(0, 3).map(e => e.tagName + "#" + e.id + "." + e.className)]; });
      assert(!/\[object|undefined|NaN|null/.test(await p.innerText("#app")), `${w}px ${k} 有没处理好的值`); assert(o[0] <= o[1] && !o[2].length, `${w}px ${k} ${JSON.stringify(o)}`);
      if (k === "lock") assert(await p.evaluate(() => { const b = document.querySelector("#cells"), r = b.getBoundingClientRect(); return b.scrollWidth <= b.clientWidth + 1 && [...b.querySelectorAll("button")].every(e => e.getBoundingClientRect().right <= r.right + 1); }), `${w}px 锁定按钮被裁掉了`);
      if (each) await each(k);
    }
    assert(await p.evaluate(() => { const y = s => { const r = document.querySelector(s).getBoundingClientRect(); return (r.top + r.bottom) / 2; }; return Math.abs(y(".brand") - y("#logout")) < 4; }), `${w}px 顶栏换行了`);
  };

  const flows = {
    async lock(p) {
      const sw = async (p, box, name, on) => p.locator(`${box} [data-sw="${name}"][aria-checked=${on}]:not([aria-busy])`).waitFor();
      await go(p, "lock");
      await step("锁 5G 小区后读回，再解除", async () => {
        await p.uncheck("#guard"); await p.locator("#cells tr", { hasText: "112" }).locator("button").click(); await yes(p); await said(p, "已记录小区锁定");
        await p.locator("#cellNow", { hasText: "PCI 112" }).waitFor(); await p.locator("#cells tr", { hasText: "112" }).getByText("已锁").waitFor(); await p.click("#cellOff"); await said(p, "没有小区锁了"); await p.locator("#cellOff:disabled").waitFor(); });
      await step("锁定后连不上，由路由器自动解除", async () => { /* 替身一直报告 PCI 630，锁 112 就等于连不上 */
        await p.check("#guard"); await p.locator("#cells tr", { hasText: "112" }).locator("button").click(); await yes(p); await p.locator("#bar", { hasText: "5G PCI 112" }).waitFor(); await p.reload(); await p.locator("#bar", { hasText: "5G PCI 112" }).waitFor();
        await p.locator("#toast .bad", { hasText: "已自动解除小区锁" }).waitFor({ timeout: 26000 }); await go(p, "lock"); await p.locator("#cellNow", { hasText: "没有锁定小区" }).waitFor(); assert(await p.isHidden("#bar")); });
      await step("路由器不接受 4G 锁小区时如实提示", async () => { await p.uncheck("#guard"); await p.locator("#cells tr", { hasText: "301" }).locator("button").click(); await yes(p); await p.locator("#toast .bad", { hasText: "路由器可能没有接受" }).waitFor({ timeout: 25000 }); /* 界面自己要核对 8 次才下结论 */ });
      await step("改频段并读回", async () => { await p.uncheck("#bLte input[value='38']"); await p.click("[data-band=lte]"); await yes(p); await said(p, "已生效"); await p.waitForFunction(() => S.net.lte_band_lock === "0x80080800d5" && !S.dirty.lte); assert.equal(await p.isChecked("#bLte input[value='38']"), false); assert.equal(await p.isChecked("#bLte input[value='40']"), true); assert.match(await p.innerText("#nLte"), /只允许 B1、/); });
      await step("取消正在用的频段会提醒，也能撤销", async () => { await p.uncheck("#bSa input[value='78']"); await p.click("[data-band=sa]"); await p.locator("#askB", { hasText: "你正在用的 n78 没有勾选" }).waitFor(); await p.click("#askN"); assert.equal(await p.isChecked("#bSa input[value='78']"), false, "取消后，刚才的勾选不能丢"); await p.click("[data-undo=sa]"); await p.waitForFunction(() => document.querySelector("#bSa input[value='78']").checked); await p.click("[data-all=lte]"); await p.locator("#nLte", { hasText: "还没有应用" }).waitFor(); await p.click("[data-undo=lte]"); });
      await step("恢复默认", async () => { await p.click("#resetLocks"); await yes(p); await said(p, "已恢复默认"); await p.waitForFunction(() => document.querySelector("#bLte input[value='38']").checked); });
      await step("切换网络制式", async () => { await p.selectOption("#mode", "Only_5G"); await p.click("#modeSet"); await yes(p); await p.waitForFunction(() => S.net.net_select === "Only_5G"); });
      await step("刷新邻区只读取，不扫描", async () => { await p.click("#nbrRefresh"); await said(p, "路由器报告了 3 个邻区"); await p.locator("#cells tr", { hasText: "301" }).waitFor(); });
    },
    async net(p) {
      const sw = async (box, name, on) => p.locator(`${box} [data-sw="${name}"][aria-checked=${on}]:not([aria-busy])`).waitFor(), tap = (box, name) => p.click(`${box} [data-sw="${name}"]`);
      await go(p, "net");
      await step("移动数据开关，关着时不重拨", async () => { await sw("#swNet", "移动数据", true); await tap("#swNet", "移动数据"); await yes(p); await said(p, "移动数据已关闭"); await sw("#swNet", "移动数据", false); assert(!/null|\b0\b/.test(await p.innerText("#kvWan"))); await p.click("#dataRe"); await said(p, "不需要重拨"); await go(p, "home"); await p.locator("#heroT", { hasText: "移动数据是关的" }).waitFor(); await tap("#swHome", "移动数据"); await said(p, "移动数据已连接"); await sw("#swHome", "移动数据", true); await go(p, "net"); await p.click("#dataRe"); await yes(p); await said(p, "已重新连接"); });
      await step("漫游开关和拨号方式", async () => { await tap("#swNet", "数据漫游"); await yes(p); await said(p, "数据漫游已打开"); await sw("#swNet", "数据漫游", true); await tap("#swNet", "数据漫游"); await said(p, "数据漫游已关闭"); await p.selectOption("#dial", "0"); await p.click("#askN"); await p.waitForFunction(() => document.querySelector("#dial").value === "1"); await p.selectOption("#dial", "0"); await yes(p); await said(p, "已改成手动拨号"); await p.selectOption("#dial", "1"); await said(p, "已改成自动拨号"); });
      await step("新增、使用、删除 APN", async () => { await p.fill("#apnName", "my"); await p.fill("#apnApn", "my.apn"); await p.click("#apnAdd"); await said(p, "已保存"); const r = p.locator("#apnList tr", { hasText: "my.apn" }); await r.getByText("使用", { exact: true }).click(); await yes(p); await r.locator(".st.good").waitFor(); await p.click("#apnAuto"); await yes(p); await p.locator("#apnState", { hasText: "自动" }).waitFor(); await r.getByText("删除").click(); await yes(p); await r.waitFor({ state: "detached" }); });
      await step("连不上路由器时有横幅，恢复后自动消失", async () => { await go(p, "home"); await p.route("**/api", r => r.abort()); await p.locator("#bar.bad", { hasText: "连不上路由器" }).waitFor(); await p.unroute("**/api"); await p.click("#bar button"); await p.locator("#bar").waitFor({ state: "hidden" }); errors.splice(0, errors.length, ...errors.filter(e => !/ERR_FAILED/.test(e))); await go(p, "net"); });
      await step("搜索并注册运营商，再改回自动", async () => { await fast(p); await p.click("#opScan"); await yes(p); const r = p.locator("#opList tr", { hasText: "Other" }); await r.waitFor(); await r.locator("button").click(); await yes(p); await said(p, "已注册到 Other"); await p.click("#opAuto"); await said(p, "已改回自动选择"); });
      await step("没有的接口按钮是灰的，没有的功能不显示", async () => { await go(p, "data"); assert(await p.isDisabled("#calSet")); await go(p, "sys"); await p.locator('#swLed [data-sw="夜间熄灯"]').waitFor(); assert.equal(await p.locator('#swLed [data-sw="指示灯"]').count(), 0); });
      await step("重启后显示进度，恢复后自动刷新", async () => { await p.click("#reboot"); await yes(p); await p.locator("#bar", { hasText: "正在重启" }).waitFor(); await p.route("**/*", r => r.abort()); await p.waitForTimeout(400); await p.unroute("**/*"); await p.waitForSelector("#tiles .tile"); await p.waitForFunction(() => !S.boot); errors.splice(0, errors.length, ...errors.filter(e => !/ERR_FAILED/.test(e))); });
    },
    async sms(p) {
      await go(p, "sms");
      await step("短信解码、标出加密", async () => { await p.locator("#smsList .sms").nth(2).waitFor(); const t = await p.locator("#smsList .sms").allInnerTexts(); assert(t[0].includes("你好，测试") && t[1].includes("Hello") && t[1].includes("2211") && t[2].includes("已加密"), JSON.stringify(t)); });
      await step("发短信、删短信", async () => { await p.fill("#smsNum", "+60123456789"); await p.fill("#smsText", "测试 OK"); await p.click("#smsSend"); await yes(p); await said(p, "已发送"); const m = p.locator("#smsList .sms", { hasText: "测试 OK" }); await m.waitFor(); await m.locator("input").check(); await p.click("#smsDel"); await yes(p); await said(p, "已删除"); await m.waitFor({ state: "detached" }); });
      await go(p, "dev");
      await step("设备名里的 HTML 不会执行", async () => { await p.locator("#devList td", { hasText: "<img src=x" }).waitFor(); assert.equal(await p.locator("#devList img").count(), 0); });
      await step("给设备改名", async () => { await p.locator("#devList tr", { hasText: "<img src=x" }).locator("button").click(); await p.fill("#askI", "我的电脑"); await yes(p); await said(p, "已改名"); await p.locator("#devList td", { hasText: "我的电脑" }).waitFor(); });
      await step("开关 2.4G WiFi", async () => { const b = on => p.locator(`#swWifi [data-sw="2.4 GHz WiFi"][aria-checked=${on}]:not([aria-busy])`); await b(true).click(); await yes(p); await said(p, "2.4 GHz WiFi 已关闭"); await b(false).click(); await b(true).waitFor(); });
      await go(p, "data");
      await step("流量上限和清零日", async () => { await p.check("#limOn"); await p.fill("#limGb", "100"); await p.fill("#limPct", "90"); await p.click("#limSet"); await said(p, "已生效"); await p.locator("#dataTiles", { hasText: "上限 100 GB" }).waitFor(); await p.fill("#clrDay", "15"); await p.click("#clrSet"); await p.waitForFunction(async () => (await batch(["clearday"])).clearday.clearday === 15); });
    },
    async tool(p) {
      await go(p, "tool");
      await step("TTL 开和关", async () => { await p.click("#ttlSet"); await p.locator("#ttlNow", { hasText: "IPv4 64，IPv6 64" }).waitFor(); await p.click("#ttlOff"); await p.locator("#ttlNow", { hasText: "没有启用" }).waitFor(); });
      await step("AT 命令", async () => { await p.click("#atPre button >> nth=3"); await p.locator("#atOut", { hasText: "OK" }).waitFor(); assert(!/"raw"|41540d0a/.test(await p.innerText("#atOut"))); });
      await step("终端保留目录", async () => { await p.fill("#termCmd", "cd /usr"); await p.press("#termCmd", "Enter"); await p.locator("#termCwd", { hasText: "/usr" }).waitFor(); await p.fill("#termCmd", "pwd; false"); await p.click("#termGo"); await p.locator("#termOut", { hasText: "（返回 1）" }).waitFor(); });
      await step("终端点哪里都能输入，空命令有提示，示例和清空可用", async () => { await p.click("#termClr"); assert.equal(await p.innerText("#termOut"), ""); await p.locator("#logout").focus(); await p.locator("#term").click({ position: { x: 8, y: 6 } }); assert.equal(await p.evaluate(() => document.activeElement.id), "termCmd"); await p.click("#termGo"); await said(p, "输入一条命令"); await p.locator("#termEg button", { hasText: "uptime" }).click(); await p.locator("#termOut", { hasText: "load average" }).waitFor(); await p.fill("#termCmd", "true"); await p.press("#termCmd", "Enter"); await p.locator("#termOut", { hasText: "没有输出" }).waitFor(); });
      await step("顶部是手机式信号格", async () => { assert.equal(await p.locator("#sum .sb i").count(), 4); assert.equal(await p.locator("#sum .on").count(), 3); assert((await p.innerText("#sum")).includes("5G SA")); });
      await step("内网测速", async () => { await p.selectOption("#spMb", "32"); await p.click("#spGo"); await p.locator("#spOut", { hasText: "上传" }).filter({ hasText: "Mbps" }).waitFor(); });
      await go(p, "sys");
      await step("新增、执行、删除定时任务", async () => { await p.selectOption("#tkAct", "sh"); await p.fill("#tkArg", "echo 你好"); await p.click("#tkAdd"); const r = p.locator("#taskList tr", { hasText: "echo 你好" }); await r.getByText("立即执行").click(); await yes(p); await said(p, "已执行"); await r.getByText("删除").click(); await yes(p); await p.getByText("还没有任务").waitFor(); await p.selectOption("#tkAct", "mode"); await p.selectOption("#tkMode", "Only_LTE"); await p.click("#tkAdd"); const m = p.locator("#taskList tr", { hasText: "仅 4G" }); await m.waitFor(); await m.getByText("删除").click(); await yes(p); await p.getByText("还没有任务").waitFor(); });
      await step("自启脚本、日志、指示灯", async () => { await p.fill("#bootText", "#!/bin/sh\necho 1\n"); await p.click("#bootSave"); await said(p, "下次开机执行"); await p.click("[data-log=system]"); await p.locator("#logOut", { hasText: "系统日志" }).waitFor(); await p.click('#swLed [data-sw="夜间熄灯"]'); await said(p, "夜间熄灯已打开"); await p.locator("#swLed", { hasText: "每天 22:00 到 07:00" }).waitFor(); });
      await step("内存去向和占用最多的进程", async () => { await p.locator("#memTop tbody tr").nth(3).waitFor(); const t = await p.innerText("#memNote"); assert(/还能用 \d/.test(t), t); assert.equal(await p.locator("#memBar i").count(), 6); });
    },
    async layout(p) {
      await step("数据连上后显示 QCI 和运营商限速", async () => { await go(p, "home"); await p.locator("#kvNet", { hasText: "8（上网，优先级一般）；另有 5（通话信令）" }).waitFor(); await p.locator("#kvNet", { hasText: "下行 500 Mbps，上行 50.0 Mbps" }).waitFor(); });
      await step("内存或存储快满时会提醒", async () => { const t = await p.evaluate(() => { const y = S.sys; S.sys = { ...y, mem: { ...y.mem, MemAvailable: 20000 }, disk: [["/cache", 1000, 900], ["/overlay", 1000, 10]] }; render(); const a = $("alerts").innerText, k = $("kvSys").innerText; S.sys = y; render(); return [a, k]; }); assert(t[0].includes("内存只剩") && t[0].includes("“原厂日志”存储快满了") && !t[0].includes("系统设置"), t[0]); assert(t[1].includes("系统设置 用了 1%"), t[1]); });
      await step("IMEI 直接显示在状态页", async () => { await go(p, "home"); await p.locator("#kvSys", { hasText: "004999010640000" }).waitFor(); assert.equal(await p.locator("#imeiBtn").count(), 0); });
      await step("自定义 IMEI 检查 Luhn，写入并读回", async () => { await go(p, "imei"); await p.locator("#kvImei", { hasText: "004999010640000" }).waitFor(); await p.fill("#imeiNew", "123456789012345"); await p.click("#imeiSave"); await said(p, "Luhn 校验失败"); await p.fill("#imeiNew", "490154203237518"); await p.click("#imeiSave"); await p.locator("#askB", { hasText: "490154203237518" }).waitFor(); await yes(p); await said(p, "IMEI 已写入：490154203237518"); await p.locator("#kvImei", { hasText: "490154203237518" }).waitFor(); assert.equal(await p.inputValue("#imeiNew"), ""); });
      await step("状态页的网络和设备信息", async () => { await go(p, "home"); const t = await p.locator("#t-home").innerText(); for (const x of ["已注册", "502-19", "10.0.0.2", "G5TSV1.0.0B05", "3511.2", "56 °C", "490154203237518"]) assert(t.includes(x), "没有显示 " + x); });
      await step("各宽度下页面不横向滚动", async () => { for (const w of [360, 400, 700, 1200]) await fits(p, w); });
    },
  };
  if (!shots) {
    await step("错误口令不能登录", async () => { const p = await open(); await p.goto(base); await p.fill("#pw", "nope"); await p.click("#loginForm button"); await p.locator("#loginErr", { hasText: /./ }).waitFor(); assert(await p.isHidden("#app")); });
    const limited = async () => { const p = await open(); await login(p, process.env.LIMITED, "admin");
    await step("注册不上时说明原因", async () => { await p.locator("#heroT", { hasText: "没有注册上" }).waitFor(); const t = await p.innerText("#alerts"); assert(t.includes("运营商没有让它注册") && !t.includes("口令"), t); assert((await p.innerText("#sum")).includes("无服务")); assert.equal(await p.locator("#sum .on").count(), 0); assert.equal(await p.getAttribute("#scene", "data-sig"), "0"); assert(!/NaN|undefined|null/.test(await p.innerText("#t-home"))); });
    await step("默认口令时终端也能用，只在系统页提醒", async () => { await go(p, "tool"); await p.fill("#termCmd", "echo a-$((1+1))"); await p.click("#termGo"); await p.locator("#termOut", { hasText: "a-2" }).waitFor(); await go(p, "sys"); await p.locator("#pwNote", { hasText: "默认" }).waitFor(); });
    await step("没有驻网也能从邻区锁小区", async () => { await go(p, "lock"); await p.uncheck("#guard"); await p.locator("#cells tr", { hasText: "634080" }).locator("button").click(); await yes(p); await said(p, "已记录小区锁定"); await p.locator("#cellNow", { hasText: "PCI" }).waitFor(); await p.click("#cellOff"); await said(p, "没有小区锁了"); }); };
  const zero = async () => { const p = await open(); await login(p, process.env.ZERO);
    await step("驻着 4G 但 RSRP 报 0 时，仍显示载波并用 AT 补上信号", async () => { await p.locator("#heroP", { hasText: "-96 dBm" }).waitFor(); const t = await p.innerText("#t-home"); assert(t.includes("B7") && t.includes("PCI 186") && t.includes("移动数据是关的") && t.includes("国际漫游"), t); assert(!/NaN|undefined|null/.test(t)); await go(p, "lock"); assert((await p.innerText("#cells")).includes("2850")); });
    await step("国际漫游时，打开数据前要再确认一次", async () => { await go(p, "home"); const b = on => p.locator(`#swHome [data-sw="移动数据"][aria-checked=${on}]:not([aria-busy])`); await b(false).click(); await p.locator("#askT", { hasText: "国际漫游" }).waitFor(); await p.click("#askN"); await b(false).waitFor(); assert.equal(await p.evaluate(() => +S.wan.enable), 0); await b(false).click(); await yes(p); await b(true).waitFor(); await p.locator("#alerts", { hasText: "正在用国际漫游流量" }).waitFor(); await go(p, "net"); assert(await p.isVisible("#roamNote")); }); };
  const run = async (f, url) => { const p = await open(); await login(p, url); await f(p); };
  // 英文界面。CJK 只允许出现在用户自己的内容里：短信、运营商名、语言按钮
  const english = async () => {
    const p = await open({ locale: "en-US" }), CJK = /[\u3000-\u303f\u4e00-\u9fff\uff00-\uffef]/, data = ["你好，测试", "示例运营商"];
    const left = () => p.evaluate(() => { const out = [], w = document.createTreeWalker(document.body, 4, n => n.parentElement.closest("script,[data-lang]") ? 2 : 1); while (w.nextNode()) out.push(w.currentNode.data); document.querySelectorAll("body *:not([data-lang])").forEach(e => { for (const a of ["title", "aria-label", "placeholder", "data-new"]) if (e.hasAttribute(a)) out.push(e.getAttribute(a)); }); return out; }).then(l => l.map(t => data.reduce((x, d) => x.split(d).join(""), t)).filter(t => CJK.test(t)));
    const clean = async where => assert.deepEqual(await left(), [], where);
    await step("英文：按浏览器语言显示，登录提示也是英文", async () => { await p.goto(process.env.EN); await p.locator("#login h2", { hasText: "G5TS Advanced Panel" }).waitFor(); assert.deepEqual([await p.title(), await p.getAttribute("html", "lang")], ["G5TS Advanced Panel", "en"]); await p.fill("#pw", "nope"); await p.click("#loginForm button"); await p.locator("#loginErr", { hasText: "Wrong password" }).waitFor(); await clean("登录页"); });
    await login(p, process.env.EN);
    await step("英文：每一页都没有漏翻，也不横向滚动", async () => { await p.waitForTimeout(1500); for (const w of [1200, 360, 400]) await fits(p, w, async k => { await p.waitForTimeout(250); await clean(`${w}px ${k}`); }); await p.setViewportSize({ width: 1200, height: 900 }); });
    await step("英文：对话框、提示和后端返回的错误", async () => {
      await go(p, "tool"); await p.click("#ttlSet"); await p.locator("#ttlNow", { hasText: "On: IPv4 64, IPv6 64" }).waitFor(); await p.fill("#ttlVal", "999"); await p.click("#ttlSet"); await said(p, "That didn't work: The TTL must be from 1 to 255"); await p.fill("#termCmd", "false"); await p.press("#termCmd", "Enter"); await p.locator("#termOut", { hasText: "(exit code 1)" }).waitFor(); await clean("工具");
      await go(p, "lock"); await p.uncheck("#guard"); await p.locator("#cells tr", { hasText: "112" }).locator("button").click(); await p.locator("#askB", { hasText: "5G n78, PCI 112, channel 634080. The router goes offline while it locks." }).waitFor(); await yes(p); await said(p, "The router has saved the cell lock"); await clean("锁小区"); await p.click("#cellOff"); await said(p, "No cell is locked now");
      await go(p, "sys"); await p.uncheck("#tkDow input[value='0']"); await p.selectOption("#tkAct", "mode"); await p.click("#tkAdd"); const r = p.locator("#taskList tr", { hasText: "Mon, Tue, Wed, Thu, Fri, Sat" }); await r.waitFor(); await clean("任务"); await r.getByText("Delete").click(); await clean("删除任务"); await yes(p); await p.getByText("No tasks yet").waitFor();
    });
    await step("切换语言：留在原来的页、不用重新登录、记得住，没保存的内容会先问", async () => {
      await go(p, "sms"); await p.fill("#smsText", "x"); await p.click(".bar [data-lang=zh]"); await p.locator("#askT", { hasText: "Switch language?" }).waitFor(); await p.click("#askN"); assert.equal(await p.inputValue("#smsText"), "x"); await p.fill("#smsText", "");
      await p.click(".bar [data-lang=zh]"); await p.locator("#t-sms.on h2", { hasText: "发短信" }).waitFor(); assert.equal(await p.getAttribute("html", "lang"), "zh-CN"); assert(await p.isHidden(".bar [data-lang=zh]"));
      await p.reload(); await p.locator("#tab-home", { hasText: "状态" }).waitFor(); await p.waitForSelector("#tiles .tile"); await p.click(".bar [data-lang=en]"); await p.locator("#tab-home", { hasText: "Status" }).waitFor(); });
  };
    await Promise.all([english(), run(flows.sms), run(flows.tool), run(flows.lock), run(flows.net, process.env.NET), run(flows.layout), limited(), zero()]);
  } else for (const [locale, tag] of [["zh-CN", ""], ["en-US", "-en"]]) {
    const timezoneId = "Etc/GMT" + (x => x < 0 ? x : "+" + x)(Math.min(12, new Date().getUTCHours() - 10));    // 截图里总是上午
    const demo = p => tag && p.route("**/api", async r => { const x = await r.fetch(); await r.fulfill({ response: x, body: (await x.text()).replace(/\\u793a\\u4f8b\\u8fd0\\u8425\\u5546/gi, "Demo Mobile").replace(/4F60597DFF0C6D4B8BD5/gi, [..."Hi, test"].map(c => "00" + c.charCodeAt(0).toString(16)).join("")) }); });
    await Promise.all([["light", 1200], ["dark", 1200], ["light", 400], ["dark", 400]].map(async ([colorScheme, width]) => { const p = await open({ locale, timezoneId, colorScheme, viewport: { width, height: 850 }, deviceScaleFactor: 2 }); await demo(p); await login(p); await p.selectOption("#rate", "2"); await p.waitForTimeout(13000); for (const k of tabs) { await go(p, k); await p.waitForTimeout(500); await p.screenshot({ path: `${shots}/${k}-${colorScheme}-${width}${tag}.png`, fullPage: true }); } }));
    const p = await open({ locale, timezoneId, deviceScaleFactor: 2, viewport: { width: 1200, height: 760 } }); await demo(p); await p.goto(process.env.LIMITED); await p.screenshot({ path: `${shots}/login${tag}.png` }); await login(p, process.env.LIMITED, "admin"); await p.waitForTimeout(3000); await p.screenshot({ path: `${shots}/limited${tag}.png` });
  }
  await step("没有脚本错误", async () => assert.deepEqual(errors, []));
  await browser.close();
})();

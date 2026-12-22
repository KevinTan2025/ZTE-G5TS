// 用浏览器走一遍界面，由 tests/test_ui.py 启动。SHOTS=目录 时只截图
const { chromium } = require("playwright"), assert = require("assert");
const base = process.env.BASE, shots = process.env.SHOTS, tabs = ["home", "lock", "net", "sms", "dev", "data", "tool", "sys"];
const step = async (name, fn) => { const t = Date.now(); try { await fn(); console.log(`通过  ${name}  ${Date.now() - t}ms`); } catch (e) { console.log(`失败  ${name}\n${e.message.slice(0, 900)}`); process.exitCode = 1; } };
(async () => {
  const browser = await chromium.launch(), errors = [];
  const open = async (opt) => { const c = await browser.newContext({ viewport: { width: 1200, height: 900 }, ...opt }), p = await c.newPage(); p.setDefaultTimeout(9000); p.on("pageerror", e => errors.push(e.message)); p.on("console", m => { if (m.type() === "error" && !/40[13]/.test(m.text())) errors.push(m.text()); }); p.on("dialog", d => { errors.push("弹窗 " + d.message()); d.dismiss(); }); return p; };
  const login = async (p, url = base, pw = "test-Pass-123") => { await p.goto(url); await p.fill("#pw", pw); await p.click("#loginForm button"); await p.waitForSelector("#tiles .tile"); };
  // 只缩短“每 3 秒查一次”的轮询间隔，其他计时不变
  const fast = p => p.evaluate(() => { const st = window.setTimeout; window.setTimeout = (f, ms) => st(f, ms === 3000 ? 40 : ms); });
  const go = (p, k) => p.click("#tab-" + k);
  const yes = p => p.click("#askY");
  const said = (p, t) => p.locator("#toast div", { hasText: t }).first().waitFor();

  const flows = {
    async lock(p) {
      await go(p, "lock");
      await step("锁 5G 小区后读回，再解除", async () => {
        await p.uncheck("#guard"); await p.locator("#cells tr", { hasText: "112" }).locator("button").click(); await yes(p); await said(p, "已记录小区锁定");
        await p.locator("#cellNow", { hasText: "PCI 112" }).waitFor(); await p.click("#cellOff"); await said(p, "没有小区锁了"); });
      await step("锁定后连不上会自动解除", async () => { /* 替身一直报告 PCI 630，锁 112 就等于连不上 */
        await fast(p);
        await p.check("#guard"); await p.locator("#cells tr", { hasText: "112" }).locator("button").click(); await yes(p); await said(p, "已自动解除小区锁"); await p.locator("#cellNow", { hasText: "没有锁定小区" }).waitFor(); });
      await step("路由器不接受 4G 锁小区时如实提示", async () => { await p.locator("#cells tr", { hasText: "301" }).locator("button").click(); await yes(p); await said(p, "路由器可能没有接受"); });
      await step("改频段并读回", async () => { await p.uncheck("#bLte input[value='38']"); await p.click("[data-band=lte]"); await yes(p); await said(p, "已生效"); await p.waitForFunction(() => S.net.lte_band_lock === "0x80080800d5" && !S.dirty.lte); assert.equal(await p.isChecked("#bLte input[value='38']"), false); assert.equal(await p.isChecked("#bLte input[value='40']"), true); });
      await step("恢复默认", async () => { await p.click("#resetLocks"); await yes(p); await said(p, "已恢复默认"); await p.waitForFunction(() => document.querySelector("#bLte input[value='38']").checked); });
      await step("切换网络制式", async () => { await p.selectOption("#mode", "Only_5G"); await p.click("#modeSet"); await yes(p); await p.waitForFunction(() => S.net.net_select === "Only_5G"); });
    },
    async net(p) {
      await go(p, "net");
      await step("关闭再打开数据", async () => { await p.click("#dataOff"); await yes(p); await said(p, "数据已断开"); await p.click("#dataOn"); await said(p, "数据已连接"); });
      await step("新增、使用、删除 APN", async () => { await p.fill("#apnName", "my"); await p.fill("#apnApn", "my.apn"); await p.click("#apnAdd"); await said(p, "已保存"); const r = p.locator("#apnList tr", { hasText: "my.apn" }); await r.getByText("使用", { exact: true }).click(); await yes(p); await r.locator(".st.good").waitFor(); await p.click("#apnAuto"); await yes(p); await p.locator("#apnState", { hasText: "自动" }).waitFor(); await r.getByText("删除").click(); await yes(p); await r.waitFor({ state: "detached" }); });
      await step("搜索运营商", async () => { await fast(p); await p.click("#opScan"); await yes(p); await p.locator("#opList tr", { hasText: "Other" }).waitFor(); });
      await step("没有的接口按钮是灰的", async () => { await go(p, "lock"); assert(await p.isDisabled("#nbrScan")); });
    },
    async sms(p) {
      await go(p, "sms");
      await step("短信解码、标出加密", async () => { await p.locator("#smsList .sms").nth(2).waitFor(); const t = await p.locator("#smsList .sms").allInnerTexts(); assert(t[0].includes("你好，测试") && t[1].includes("Hello") && t[1].includes("2211") && t[2].includes("已加密"), JSON.stringify(t)); });
      await step("发短信、删短信", async () => { await p.fill("#smsNum", "+60123456789"); await p.fill("#smsText", "测试 OK"); await p.click("#smsSend"); await yes(p); await said(p, "已发送"); const m = p.locator("#smsList .sms", { hasText: "测试 OK" }); await m.waitFor(); await m.locator("input").check(); await p.click("#smsDel"); await yes(p); await said(p, "已删除"); await m.waitFor({ state: "detached" }); });
      await go(p, "dev");
      await step("设备名里的 HTML 不会执行", async () => { await p.locator("#devList td", { hasText: "<img src=x" }).waitFor(); assert.equal(await p.locator("#devList img").count(), 0); });
      await step("开关 2.4G WiFi", async () => { const b = t => p.locator("#wifiBtns button", { hasText: t }); await b("关闭 2.4 GHz").click(); await yes(p); await b("打开 2.4 GHz").click(); await b("关闭 2.4 GHz").waitFor(); });
      await go(p, "data");
      await step("流量上限和清零日", async () => { await p.check("#limOn"); await p.fill("#limGb", "100"); await p.fill("#limPct", "90"); await p.click("#limSet"); await said(p, "已生效"); await p.locator("#dataTiles", { hasText: "上限 100 GB" }).waitFor(); await p.fill("#clrDay", "15"); await p.click("#clrSet"); await p.waitForFunction(async () => (await batch(["clearday"])).clearday.clearday === 15); });
    },
    async tool(p) {
      await go(p, "tool");
      await step("TTL 开和关", async () => { await p.click("#ttlSet"); await p.locator("#ttlNow", { hasText: "IPv4 64，IPv6 64" }).waitFor(); await p.click("#ttlOff"); await p.locator("#ttlNow", { hasText: "没有启用" }).waitFor(); });
      await step("AT 命令", async () => { await p.click("#atPre button >> nth=3"); await p.locator("#atOut", { hasText: "OK" }).waitFor(); });
      await step("终端保留目录", async () => { await p.fill("#termCmd", "cd /usr"); await p.press("#termCmd", "Enter"); await p.locator("#termCwd", { hasText: "/usr" }).waitFor(); await p.fill("#termCmd", "pwd; false"); await p.click("#termGo"); await p.locator("#termOut", { hasText: "（返回 1）" }).waitFor(); });
      await step("内网测速", async () => { await p.selectOption("#spMb", "32"); await p.click("#spGo"); await p.locator("#spOut", { hasText: "上传" }).filter({ hasText: "Mbps" }).waitFor(); });
      await go(p, "sys");
      await step("新增、执行、删除定时任务", async () => { await p.selectOption("#tkAct", "sh"); await p.fill("#tkArg", "echo 你好"); await p.click("#tkAdd"); const r = p.locator("#taskList tr", { hasText: "echo 你好" }); await r.getByText("立即执行").click(); await yes(p); await said(p, "已执行"); await r.getByText("删除").click(); await p.getByText("还没有任务").waitFor(); });
      await step("自启脚本、日志、指示灯", async () => { await p.fill("#bootText", "#!/bin/sh\necho 1\n"); await p.click("#bootSave"); await said(p, "下次开机执行"); await p.click("[data-log=system]"); await p.locator("#logOut", { hasText: "系统日志" }).waitFor(); await p.getByText("关闭指示灯").click(); await p.getByText("打开指示灯").waitFor(); });
    },
    async layout(p) {
      await step("状态页的网络和设备信息", async () => { const t = await p.locator("#t-home").innerText(); for (const x of ["已注册", "502-19", "10.0.0.2", "G5TSV1.0.0B05", "3511.2", "56 °C"]) assert(t.includes(x), "没有显示 " + x); });
      await step("各宽度下页面不横向滚动", async () => { for (const w of [360, 400, 700, 1200]) { await p.setViewportSize({ width: w, height: 850 }); for (const k of tabs) { await go(p, k); await p.waitForTimeout(120); const o = await p.evaluate(() => { const bad = [...document.querySelectorAll("main *")].filter(e => e.offsetParent && !e.closest(".scroll,svg,.tip") && e.getBoundingClientRect().right > innerWidth + 1); return [document.documentElement.scrollWidth, innerWidth, bad.slice(0, 3).map(e => e.tagName + "#" + e.id + "." + e.className)]; }); assert(!/\[object|undefined|NaN|null/.test(await p.innerText("#app")), `${w}px ${k} 有没处理好的值`); assert(o[0] <= o[1] && !o[2].length, `${w}px ${k} ${JSON.stringify(o)}`); } } });
    },
  };
  if (!shots) {
    await step("错误口令不能登录", async () => { const p = await open(); await p.goto(base); await p.fill("#pw", "nope"); await p.click("#loginForm button"); await p.locator("#loginErr", { hasText: /./ }).waitFor(); assert(await p.isHidden("#app")); });
    const limited = async () => { const p = await open(); await login(p, process.env.LIMITED, "admin");
    await step("注册不上时说明原因，并提醒默认口令", async () => { await p.locator("#heroT", { hasText: "没有注册上" }).waitFor(); const t = await p.innerText("#alerts"); assert(t.includes("运营商没有让它注册") && t.includes("默认口令"), t); assert.equal(await p.getAttribute("#scene", "data-sig"), "0"); assert(!/NaN|undefined|null/.test(await p.innerText("#t-home"))); });
    await step("默认口令时终端拒绝执行", async () => { await go(p, "tool"); await p.fill("#termCmd", "id"); await p.click("#termGo"); await p.locator("#termOut", { hasText: "口令" }).waitFor(); });
    await step("没有驻网也能从邻区锁小区", async () => { await go(p, "lock"); await p.locator("#cells tr", { hasText: "634080" }).locator("button").click(); await yes(p); await said(p, "只能确认设置写进去了"); await p.click("#cellOff"); await said(p, "没有小区锁了"); }); };
  const zero = async () => { const p = await open(); await login(p, process.env.ZERO);
    await step("驻着 4G 但 RSRP 报 0 时，仍显示载波并用 AT 补上信号", async () => { await p.locator("#heroP", { hasText: "-96 dBm" }).waitFor(); const t = await p.innerText("#t-home"); assert(t.includes("B7") && t.includes("PCI 186") && t.includes("数据没有连上"), t); assert(!/NaN|undefined|null/.test(t)); await go(p, "lock"); assert((await p.innerText("#cells")).includes("2850")); }); };
  const run = async f => { const p = await open(); await login(p); await f(p); };
    await Promise.all([run(flows.sms), run(flows.tool), run(flows.lock).then(() => run(flows.net)), run(flows.layout), limited(), zero()]);
  } else await Promise.all([["light", 1200], ["dark", 1200], ["light", 400], ["dark", 400]].map(async ([colorScheme, width]) => { const p = await open({ colorScheme, viewport: { width, height: 850 }, deviceScaleFactor: 2 }); await login(p); await p.selectOption("#rate", "2"); await p.waitForTimeout(13000); for (const k of tabs) { await go(p, k); await p.waitForTimeout(500); await p.screenshot({ path: `${shots}/${k}-${colorScheme}-${width}.png`, fullPage: true }); } }));
  if (shots) { const p = await open({ deviceScaleFactor: 2, viewport: { width: 1200, height: 760 } }); await p.goto(process.env.LIMITED); await p.screenshot({ path: `${shots}/login.png` }); await login(p, process.env.LIMITED, "admin"); await p.waitForTimeout(3000); await p.screenshot({ path: `${shots}/limited.png` }); }
  await step("没有脚本错误", async () => assert.deepEqual(errors, []));
  await browser.close();
})();

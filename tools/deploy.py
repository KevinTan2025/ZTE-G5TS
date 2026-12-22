#!/usr/bin/env python3
"""把 v2 后台装到 G5TS。在能连到路由器的电脑上运行，只用标准库。

  backup    只备份：把 /etc/adv、/etc/rc.local 和原厂设置 /etc/config 存到这台电脑
  trial     装到 /etc/adv2，端口 2334，与 v1 并存；路由器重启后不会自己启动
  promote   用 v2 替换 /etc/adv 里的 v1（先备份到 /etc/adv.v1bak），端口 2333，开机自启
  rollback  换回 v1
  remove    停掉并删除试用版
  restore   用电脑上的备份（--from 文件）整个还原 /etc/adv

trial 和 promote 会先自动备份到电脑，备份校验不对就不安装。备份里有后台口令和 WiFi 密码，
默认放在 ~/G5TS-backups，不在代码仓库里，请不要发给别人。

例：G5TS_PW=原厂后台密码 python3 tools/deploy.py trial --poc '/路径/zte-g5ts-poc'

--poc 是放 rootctl.py 的目录。每次结束都会执行 rootctl.py restore，并确认临时 root 入口已关闭。
"""
import argparse, gzip, hashlib, io, os, pathlib, re, subprocess, sys, tarfile, time

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from panel import HOST, Panel, ask_password

SRC = pathlib.Path(__file__).resolve().parent.parent / "panel"
FILES = {"advd.pl": 0o700, "start.sh": 0o700, "ttl.sh": 0o700, "www/index.html": 0o600,
         "zimei/atprobe.pl": 0o755, "zimei/apply.sh": 0o755}

# 脚本在 firewall reload 的上下文里执行，所以只做短操作，不等待、不联网
HEAD = r"""
R=%(root)s
say() { echo "ADV2 $*"; }
die() { say "ERROR $*"; exit 0; }
# 停掉某个端口的守护循环和监听（v1 没有 pid 文件，按命令行找）
stop_port() {
	for f in "$R/tmp/adv2/pid.$1" "$R/tmp/adv2/pid.$1.d"; do
		[ -s "$f" ] && kill "$(cat "$f")" 2>/dev/null
		rm -f "$f"
	done
	for c in /proc/[0-9]*/cmdline; do
		tr '\0' ' ' <"$c" 2>/dev/null | grep -q "tcpsvd .* $1 $R/etc/adv2*/advd.pl" || continue
		p=${c#/proc/}
		kill "${p%%/cmdline}" 2>/dev/null
	done
}
# 自定义 IMEI 的辅助脚本由 2333、2334 共用。旧版 2333 装过的设备上已经有了，不覆盖。
# 只在缺少时补上，并在 rc.local 里加一段开机重放（和 2333 自定义 IMEI 用的同一段名字）。
install_imei() {
	[ -d "$N/zimei" ] || return 0
	mkdir -p $R/etc/zimei || die "建不了 /etc/zimei"
	for f in atprobe.pl apply.sh; do
		[ -e $R/etc/zimei/$f ] && continue
		cp "$N/zimei/$f" $R/etc/zimei/$f && chmod 755 $R/etc/zimei/$f || die "安装 IMEI 脚本失败"
	done
	if [ -f $R/etc/rc.local ] && ! grep -q 'ZIMEI_REAPPLY_START' $R/etc/rc.local; then
		printf '\n# ZIMEI_REAPPLY_START\n[ -x /etc/zimei/apply.sh ] && /etc/zimei/apply.sh\n# ZIMEI_REAPPLY_END\n' >> $R/etc/rc.local
	fi
}
"""

UNPACK = r"""
N=$R/etc/.adv2.new
rm -rf "$N"
mkdir -p "$N/www" || die "建不了目录 $N"
"""

# 备份：只读。用 perl 打包，因为它一定存在。会话 token 不备份
DUMP = r"""
umask 077
T=$R/tmp/.adv2b.$$
dump() {
	n=$1; shift
	perl -e '
		my $r = shift; my $sum = 0; binmode STDOUT;
		sub put { my ($t, $s, $p, $d) = @_; printf "%s %o %d %d %d\n", $t, $s->[2] & 07777, $s->[9], length $p, length $d; print $p, $d }
		sub walk {
			my ($p) = @_; my $f = "$r$p"; return if $p =~ m{/token$};
			my @s = lstat $f or return;
			if (-l _) { put("l", \@s, $p, readlink $f) }
			elsif (-d _) {
				put("d", \@s, $p, "");
				opendir(my $h, $f) or die "$p\n"; my @n = sort grep { !/^\.\.?$/ } readdir $h; closedir $h;
				walk("$p/$_") for @n;
			}
			elsif (-f _) {
				die "too big\n" if ($sum += $s[7]) > 4000000;
				open(my $h, "<", $f) or die "$p\n"; binmode $h; local $/; my $d = <$h>; put("f", \@s, $p, defined $d ? $d : "");
			}
		}
		walk($_) for @ARGV;' "$R" "$@" >$T || { say "BACKUPERR $n"; rm -f $T; return; }
	gzip -c $T >$T.z 2>/dev/null && [ -s $T.z ] && mv $T.z $T
	echo "ADV2B $n $(md5sum <$T | cut -c1-32)"
	perl -e 'binmode STDIN; while (read(STDIN, my $b, 500)) { print unpack("H*", $b), "\n" }' <$T
	echo "ADV2B end"
	rm -f $T $T.z
}
dump panel /etc/adv /etc/adv.v1bak /etc/rc.local
dump config /etc/config
say DONE
"""

SWAP = {
    "trial": r"""
[ -s $R/etc/adv/password ] || die "没有找到 v1 的口令文件 /etc/adv/password"
stop_port 2334
[ -d $R/etc/adv2 ] && { [ -e $R/etc/adv2/trial ] || die "/etc/adv2 不是本工具建的，没有动它"; rm -rf $R/etc/adv2; }
[ -x $R/etc/adv/ttl.sh ] || cp "$N/ttl.sh" $R/etc/adv/ttl.sh
install_imei
touch "$N/trial"
mv "$N" $R/etc/adv2 || die "移动失败"
sh $R/etc/adv2/start.sh
say DONE
""",
    "promote": r"""
A=$R/etc/adv
B=$R/etc/adv.v1bak
[ -s $A/password ] || die "没有找到 $A/password"
if ! head -n 3 $A/advd.pl | grep -q "后台 v2"; then
	[ -e $B ] && die "$B 已经存在，但 $A 里还是 v1，请先看清楚再处理"
	cp -a $A $B.part && mv $B.part $B || die "备份失败，没有改动 v1"
	mkdir -p $A/v1 && cp -p $A/advd.pl $A/v1/advd.pl || die "保存 v1 的 AT 实现失败"
fi
[ -x $A/ttl.sh ] || cp "$N/ttl.sh" $A/ttl.sh
mkdir -p $A/www
mv "$N/advd.pl" $A/advd.pl && mv "$N/start.sh" $A/start.sh && mv "$N/www/index.html" $A/www/index.html || die "替换失败，请运行 rollback"
install_imei
rm -rf "$N"
stop_port 2333
[ -e $R/etc/adv2/trial ] && { stop_port 2334; rm -rf $R/etc/adv2; }
sh $A/start.sh
say DONE
""",
    "rollback": r"""
A=$R/etc/adv
B=$R/etc/adv.v1bak
[ -s $B/advd.pl ] && [ -s $B/start.sh ] || die "没有 v1 备份，没有改动"
stop_port 2333
for f in advd.pl start.sh ttl.sh www/index.html; do
	[ -e $B/$f ] && { cp -p $B/$f $A/$f.old && mv $A/$f.old $A/$f || die "恢复 $f 失败"; }
done
rm -rf $B $A/v1
sh $A/start.sh </dev/null >/dev/null 2>&1 &
say DONE
""",
    "restore": r"""
A=$R/etc/adv
O=$R/etc/adv.before-restore
stop_port 2333
rm -rf $O
[ -d $A ] && { mv $A $O || die "移不开现在的 $A，没有改动"; }
mv "$N" $A || { mv $O $A; die "还原失败，已放回原来的文件"; }
[ -d $R/etc/adv.v1bak ] && [ -d $O ] && mv $R/etc/adv.v1bak $O/
sh $A/start.sh </dev/null >/dev/null 2>&1 &
say DONE
""",
    "remove": r"""
stop_port 2334
[ -d $R/etc/adv2 ] && { [ -e $R/etc/adv2/trial ] || die "/etc/adv2 不是本工具建的，没有动它"; rm -rf $R/etc/adv2; }
say DONE
""",
}


def build(mode, root="", files=None):
    """生成在路由器上执行的脚本。files 是 {相对路径: (权限, 内容)}，默认用仓库里的 panel/。"""
    out = [HEAD % {"root": root}]
    if mode == "backup":
        return "".join(out + [DUMP]).lstrip()
    if mode in ("trial", "promote", "restore"):
        out.append(UNPACK)
        for name, (perm, data) in (files or {n: (m, (SRC / n).read_bytes()) for n, m in FILES.items()}).items():
            if "/" in name:
                out.append(f"mkdir -p \"$N/{name.rsplit('/', 1)[0]}\"\n")
            packed = gzip.compress(data, 9, mtime=0).hex()
            lines = "\n".join(packed[i:i + 4000] for i in range(0, len(packed), 4000))
            # 用 perl 解码，因为它一定存在；busybox 不一定带 base64
            out.append(f"perl -ne 's/\\s//g; print pack(\"H*\", $_)' <<'EOF_ADV2' | gunzip -c >\"$N/{name}\"\n{lines}\nEOF_ADV2\n"
                       f"[ \"$(md5sum <\"$N/{name}\" | cut -c1-32)\" = {hashlib.md5(data).hexdigest()} ] || die \"{name} 传输后校验不符，没有改动\"\n"
                       f"chmod {perm:o} \"$N/{name}\"\n")
    out.append(SWAP[mode])
    return "".join(out).lstrip()


def rootctl(poc, cmd, script=None):
    env = {"G5TS_HOST": HOST, **os.environ}
    try:
        r = subprocess.run([sys.executable, "rootctl.py", cmd], cwd=poc, env=env, input=script, capture_output=True, text=True, timeout=150)
        return r.returncode, r.stdout + r.stderr
    except subprocess.TimeoutExpired:
        return 1, "rootctl.py 超过 150 秒没有结束"


def read_dump(out, name):
    """从输出里取出一份备份，返回 [(类型, 权限, 时间, 路径, 内容)]；不完整就抛 ValueError。"""
    m = re.search(rf"ADV2B {name} ([0-9a-f]{{32}})\s(.*?)ADV2B end", out, re.S)
    if not m:
        raise ValueError("路由器没有传回完整的内容")
    raw = bytes.fromhex("".join(m[2].split()))
    if hashlib.md5(raw).hexdigest() != m[1]:
        raise ValueError("传输后校验不符")
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    items, i = [], 0
    while i < len(raw):
        j = raw.index(b"\n", i)
        t, perm, mtime, plen, size = raw[i:j].decode().split()
        a = j + 1 + int(plen); b = a + int(size)
        if b > len(raw):
            raise ValueError("内容被截断")
        items.append((t, int(perm, 8), int(mtime), raw[j + 1:a].decode("utf-8", "surrogateescape"), raw[a:b])); i = b
    return items


def save_backup(out, folder):
    """校验并写成 tar.gz，再读回来逐个比对。返回文件路径，失败返回 None。"""
    try:
        items = read_dump(out, "panel")
        got = {p for t, _, _, p, d in items if t == "f" and d}
        lost = {"/etc/adv/" + n for n in ("advd.pl", "start.sh", "password", "www/index.html")} - got
        if lost:
            raise ValueError("缺少 " + "，".join(sorted(lost)))
    except ValueError as e:
        print(f"备份没有成功：{e}")
        return None
    try:
        items += read_dump(out, "config")
    except ValueError as e:
        print(f"提醒：后台文件已取回，但原厂设置 /etc/config 没有备份成功：{e}")
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    stamp, n = time.strftime("g5ts-%Y%m%d-%H%M%S"), 1
    path = folder / f"{stamp}.tar.gz"
    while path.exists():
        n += 1; path = folder / f"{stamp}-{n}.tar.gz"
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f, tarfile.open(fileobj=f, mode="w:gz") as tar:
        for t, perm, mtime, p, data in items:
            ti = tarfile.TarInfo(p.lstrip("/")); ti.mode, ti.mtime = perm, mtime
            if t == "f":
                ti.size = len(data); tar.addfile(ti, io.BytesIO(data))
            else:
                ti.type = tarfile.DIRTYPE if t == "d" else tarfile.SYMTYPE
                ti.linkname = data.decode("utf-8", "surrogateescape"); tar.addfile(ti)
    with tarfile.open(path) as tar:
        back = {"/" + m.name: tar.extractfile(m).read() for m in tar if m.isfile()}
    want = {p: d for t, _, _, p, d in items if t == "f"}
    if back != want:
        print("备份没有成功：写到电脑上的文件和路由器上的不一致")
        return None
    print(f"已备份 {len(want)} 个文件到 {path}，逐个校验一致")
    return path


def load_backup(path):
    """从备份里取出 /etc/adv 的文件，给 restore 用。"""
    with tarfile.open(path) as tar:
        files = {m.name[len("etc/adv/"):]: (m.mode & 0o777, tar.extractfile(m).read()) for m in tar if m.isfile() and m.name.startswith("etc/adv/")}
    bad = [n for n in files if not re.fullmatch(r"[\w.+-]+(/[\w.+-]+)*", n) or ".." in n.split("/")]
    if bad or not {"advd.pl", "start.sh", "password"} <= set(files):
        sys.exit("这个备份不能用来还原：" + ("有不正常的文件名 " + "，".join(bad) if bad else "缺少必要的文件"))
    return files


def wait_v2(port, want=True, tries=25):
    p = Panel(port)
    for _ in range(tries):
        if p.is_v2() == want and (want or p.raw()[0]):
            return p
        time.sleep(1)
    return None


def clean_up(poc):
    print("正在关闭临时 root 入口")
    rootctl(poc, "restore")
    _, st = rootctl(poc, "status")
    clean = "armed: False" in st
    print("临时 root 入口已关闭" if clean else f"警告：不能确认临时 root 入口已关闭，请手动运行 rootctl.py restore 和 status。\n{st[-800:]}")
    return clean


def run(poc, mode, backup_dir=None, files=None):
    """执行一次并保证恢复临时 root 入口，返回 (安装脚本是否成功, 入口是否关好)。给了 backup_dir 就先备份，备份失败就不动路由器。"""
    done, root = False, os.environ.get("ADV2_TEST_ROOT", "")
    try:
        if backup_dir:
            print("正在把路由器上现有的文件备份到这台电脑")
            if not save_backup(rootctl(poc, "root", build("backup", root))[1], backup_dir):
                print("没有安装，路由器上的文件没有改动")
                return False, clean_up(poc)
            if mode == "backup":
                return True, clean_up(poc)
        rc, out = rootctl(poc, "root", build(mode, root, files))
        done = "ADV2 DONE" in out
        if not done:
            err = [l for l in out.splitlines() if "ADV2 ERROR" in l]
            print("路由器上的脚本没有成功：" + (err[0].split("ERROR ", 1)[1] if err else f"返回 {rc}\n{out[-1500:]}"))
    except BaseException:
        clean_up(poc)
        raise
    return done, clean_up(poc)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["backup", *SWAP])
    ap.add_argument("--poc", required=True, type=pathlib.Path, help="放 rootctl.py 的目录")
    ap.add_argument("--print-script", action="store_true", help="只打印要在路由器上执行的脚本，不连接路由器")
    ap.add_argument("--backup-dir", type=pathlib.Path, default=pathlib.Path.home() / "G5TS-backups", help="备份放在电脑的哪个目录，默认 ~/G5TS-backups")
    ap.add_argument("--from", dest="src", type=pathlib.Path, help="restore 用哪个备份文件")
    a = ap.parse_args()
    if (a.mode == "restore") != bool(a.src):
        ap.error("restore 要用 --from 指定备份文件，其他操作不用")
    files = load_backup(a.src) if a.src else None
    if a.print_script:
        return print(build(a.mode, "", files))
    if not (a.poc / "rootctl.py").is_file():
        sys.exit(f"{a.poc} 里没有 rootctl.py")
    if not os.environ.get("G5TS_PW"):
        sys.exit("请先设置 G5TS_PW（原厂后台的登录密码），rootctl.py 要用")
    pw = ask_password() if a.mode in ("trial", "promote") else ""
    done, clean = run(a.poc, a.mode, a.backup_dir if a.mode in ("backup", "trial", "promote") else None, files)
    if not done:
        sys.exit(1)
    if a.mode in ("trial", "promote"):
        port = 2334 if a.mode == "trial" else 2333
        p = wait_v2(port)
        login = p.login(pw) if p else {}
        if not p and a.mode == "promote":
            print("v2 没有启动，正在换回 v1")
            back, clean = run(a.poc, "rollback")
            sys.exit("已换回 v1" if back and wait_v2(2333, False) else "换回 v1 也没有成功，请重启路由器或手动检查")
        if not p:
            sys.exit(f"文件装好了，但 {port} 端口打不开。v1 没有受影响，可以运行 remove 删除试用版。")
        print(f"已启动：http://{HOST}:{port}/")
        if not login.get("ok"):
            sys.exit("页面能打开，但登录失败：" + login.get("error", ""))
        caps = p.api("caps")
        if caps.get("entry") == 0:
            clean = False
            print("警告：路由器上的 firewall.include 或 wan_ping_enable 没有回到原始值，请再运行一次 rootctl.py restore")
        have = [c["have"] for c in caps.get("calls", {}).values()]
        print(f"登录正常，固件支持 {sum(have)} / {len(have)} 个接口。接着运行 tools/verify.py 做完整检查。")
        p.api("logout")
    elif a.mode == "backup":
        print("只做了备份，路由器上的文件没有改动")
    elif a.mode == "restore":
        p = Panel(2333)
        up = any(p.raw()[0] or time.sleep(1) for _ in range(25))
        print("已还原，2333 页面能打开。还原前的文件留在路由器的 /etc/adv.before-restore" if up else "文件已还原，但 2333 页面还没有打开，请过一会儿再看")
    elif a.mode == "rollback":
        print("v1 已恢复" if wait_v2(2333, False) else "v1 页面还没有打开，请过一会儿再看")
    else:
        print("试用版已删除")
    sys.exit(0 if clean else 2)


if __name__ == "__main__":
    main()

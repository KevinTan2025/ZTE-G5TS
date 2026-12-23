#!/usr/bin/env python3
"""把高级后台装到 G5TS。在能连到路由器的电脑上运行，只用标准库。

  install   安装或更新：装到 /etc/adv，端口 2333，开机自启；口令、TTL、任务和自启脚本保留
  backup    只备份：把 /etc/adv、/etc/rc.local 和原厂设置 /etc/config 存到这台电脑
  restore   用电脑上的备份（--from 文件）整个还原 /etc/adv

install 会先自动备份到电脑，备份校验不对就不安装；新后台打不开时自动换回原来的。
备份里有后台口令和 WiFi 密码，默认放在 ~/G5TS-backups，不在代码仓库里，请不要发给别人。

例：G5TS_PW=原厂后台密码 python3 tools/deploy.py install --poc '/路径/zte-g5ts-poc'

--poc 是放 rootctl.py 的目录。每次结束都会执行 rootctl.py restore，并确认临时 root 入口已关闭。
"""
import argparse, gzip, hashlib, io, os, pathlib, re, subprocess, sys, tarfile, time

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from panel import HOST, LANG, Panel, ask_password, tr, tr_err

DOC = """Install the panel on a G5TS. Run it on a computer that can reach the router. Standard library only.

  install   install or update: goes to /etc/adv, port 2333, starts at boot; keeps the password, TTL, tasks and startup script
  backup    only back up: saves /etc/adv, /etc/rc.local and the factory settings in /etc/config to this computer
  restore   restore all of /etc/adv from a backup on this computer (--from FILE)

install backs up to this computer first and stops if the backup does not verify. If the new panel does not open, the previous files are put back.
Backups contain the panel password and WiFi passwords. They go to ~/G5TS-backups, outside the repository. Do not share them.

Example: G5TS_PW='factory admin password' python3 tools/deploy.py install --poc '/path/to/zte-g5ts-poc'

--poc is the folder that contains rootctl.py. Every run ends with rootctl.py restore and a check that the temporary root access is closed.
"""

SRC = pathlib.Path(__file__).resolve().parent.parent / "panel"
FILES = {"advd.pl": 0o700, "start.sh": 0o700, "ttl.sh": 0o700, "www/index.html": 0o600,
         "zimei/atprobe.pl": 0o755, "zimei/apply.sh": 0o755}

MAX_WAIT = int(os.environ.get("DEPLOY_MAX_WAIT", 25))    # 等页面打开的秒数，自动测试用它缩短等待

# 脚本在 firewall reload 的上下文里执行，所以只做短操作，不长时间等待、不联网
HEAD = r"""
R=%(root)s
A=$R/etc/adv
O=$R/etc/adv.old
say() { echo "ADV2 $*"; }
die() { say "ERROR $*"; [ -z "$N" ] || rm -rf "$N"; exit 0; }
# 停掉守护循环和监听。没有 pid 文件的按命令行找
stop_panel() {
	for f in $R/tmp/adv/pid.2333 $R/tmp/adv/pid.2333.d; do
		[ -s $f ] && kill "$(cat $f)" 2>/dev/null
		rm -f $f
	done
	for c in /proc/[0-9]*/cmdline; do
		tr '\0' ' ' <"$c" 2>/dev/null | grep -q "tcpsvd .* 2333 $A/advd.pl" || continue
		p=${c#/proc/}
		kill "${p%%/cmdline}" 2>/dev/null
	done
	sleep 1
}
start_panel() { sh $A/start.sh </dev/null >/dev/null 2>&1 & }
# 放回安装前的文件。原来没有后台时，结果就是没有后台
put_back() {
	rm -rf $A
	[ ! -d $O ] || mv $O $A
}
# 在 rc.local 末尾加一段开机命令，已经有了就跳过
at_boot() {
	[ -f $R/etc/rc.local ] && ! grep -q "$1_START" $R/etc/rc.local || return 0
	printf '\n# %%s_START\n[ -x %%s ] && %%s\n# %%s_END\n' "$1" "$2" "$2" "$1" >>$R/etc/rc.local
}
"""

UNPACK = r"""
N=$R/etc/.adv.new
rm -rf "$N"
mkdir -p "$N/www" || die "建不了目录 $N"
"""

# 备份：只读。用 perl 打包，因为它一定存在。会话 token 不备份
DUMP = r"""
umask 077
T=$R/tmp/.advb.$$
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
dump panel /etc/adv /etc/adv.old /etc/rc.local
dump config /etc/config
say DONE
"""

STEPS = {
    "install": r"""
rm -rf $O
[ ! -d $A ] || cp -a $A $O || { rm -rf $O; die "留不下原来的文件，没有改动"; }
stop_panel
mkdir -p $A/www $R/etc/zimei
for f in advd.pl start.sh ttl.sh www/index.html; do
	mv "$N/$f" $A/$f || { put_back; start_panel; die "写不进 $f，已放回原来的文件"; }
done
# IMEI 的辅助脚本装在 /etc/zimei，已经有的不覆盖
for f in atprobe.pl apply.sh; do
	[ -e $R/etc/zimei/$f ] || mv "$N/zimei/$f" $R/etc/zimei/$f
done
[ -s $A/password ] || (umask 077; echo admin >$A/password)
rm -rf "$N" $A/token
at_boot ZIMEI_REAPPLY /etc/zimei/apply.sh
at_boot ADV_PANEL /etc/adv/start.sh
start_panel
say DONE
""",
    "restore": r"""
stop_panel
rm -rf $O
[ ! -d $A ] || mv $A $O || die "移不开现在的 $A，没有改动"
mv "$N" $A || { put_back; start_panel; die "还原失败，已放回原来的文件"; }
start_panel
say DONE
""",
    # 下面两步由本工具自己接着执行：新的打得开就删掉旧文件，打不开就换回去
    "finish": "rm -rf $O\nsay DONE\n",
    "undo": "stop_panel\nput_back\n[ ! -d $A ] || start_panel\nsay DONE\n",
}


def build(mode, root="", files=None):
    """生成在路由器上执行的脚本。files 是 {相对路径: (权限, 内容)}，默认用仓库里的 panel/。"""
    out = [HEAD % {"root": root}]
    if mode == "backup":
        return "".join(out + [DUMP]).lstrip()
    if mode in ("install", "restore"):
        out.append(UNPACK)
        for name, (perm, data) in (files or {n: (m, (SRC / n).read_bytes()) for n, m in FILES.items()}).items():
            if "/" in name:
                out.append(f"mkdir -p \"$N/{name.rsplit('/', 1)[0]}\"\n")
            packed = gzip.compress(data, 9, mtime=0).hex()
            lines = "\n".join(packed[i:i + 4000] for i in range(0, len(packed), 4000))
            # 用 perl 解码，因为它一定存在；busybox 不一定带 base64
            out.append(f"perl -ne 's/\\s//g; print pack(\"H*\", $_)' <<'EOF_ADV2' | gunzip -c >\"$N/{name}\"\n{lines}\nEOF_ADV2\n"
                       f"[ \"$(md5sum <\"$N/{name}\" | cut -c1-32)\" = {hashlib.md5(data).hexdigest()} ] || die \"传输后校验不符，没有改动：{name}\"\n"
                       f"chmod {perm:o} \"$N/{name}\"\n")
    out.append(STEPS[mode])
    return "".join(out).lstrip()


def rootctl(poc, cmd, script=None):
    env = {"G5TS_HOST": HOST, **os.environ}
    try:
        r = subprocess.run([sys.executable, "rootctl.py", cmd], cwd=poc, env=env, input=script, capture_output=True, text=True, timeout=150)
        return r.returncode, r.stdout + r.stderr
    except subprocess.TimeoutExpired:
        return 1, tr("rootctl.py 超过 150 秒没有结束")


def read_dump(out, name):
    """从输出里取出一份备份，返回 [(类型, 权限, 时间, 路径, 内容)]；不完整就抛 ValueError。"""
    m = re.search(rf"ADV2B {name} ([0-9a-f]{{32}})\s(.*?)ADV2B end", out, re.S)
    if not m:
        raise ValueError(tr("路由器没有传回完整的内容"))
    raw = bytes.fromhex("".join(m[2].split()))
    if hashlib.md5(raw).hexdigest() != m[1]:
        raise ValueError(tr("传输后校验不符"))
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    items, i = [], 0
    while i < len(raw):
        j = raw.index(b"\n", i)
        t, perm, mtime, plen, size = raw[i:j].decode().split()
        a = j + 1 + int(plen); b = a + int(size)
        if b > len(raw):
            raise ValueError(tr("内容被截断"))
        items.append((t, int(perm, 8), int(mtime), raw[j + 1:a].decode("utf-8", "surrogateescape"), raw[a:b])); i = b
    return items


def save_backup(out, folder):
    """校验并写成 tar.gz，再读回来逐个比对。返回文件路径，失败返回 None。"""
    try:
        items = read_dump(out, "panel")
        got = {p for t, _, _, p, d in items if t == "f" and d}
        need = {"/etc/rc.local"}
        if any(p == "/etc/adv" for _, _, _, p, _ in items):    # 第一次安装时还没有这个目录
            need |= {"/etc/adv/" + n for n in ("advd.pl", "start.sh", "password", "www/index.html")}
        lost = need - got
        if lost:
            raise ValueError(tr("缺少 {0}", tr("、").join(sorted(lost))))
    except ValueError as e:
        print(tr("备份没有成功：{0}", e))
        return None
    try:
        items += read_dump(out, "config")
    except ValueError as e:
        print(tr("提醒：后台文件已取回，但原厂设置 /etc/config 没有备份成功：{0}", e))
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
        print(tr("备份没有成功：写到电脑上的文件和路由器上的不一致"))
        return None
    print(tr("已备份 {0} 个文件到 {1}，逐个校验一致", len(want), path))
    return path


def load_backup(path):
    """从备份里取出 /etc/adv 的文件，给 restore 用。"""
    with tarfile.open(path) as tar:
        files = {m.name[len("etc/adv/"):]: (m.mode & 0o777, tar.extractfile(m).read()) for m in tar if m.isfile() and m.name.startswith("etc/adv/")}
    bad = [n for n in files if not re.fullmatch(r"[\w.+-]+(/[\w.+-]+)*", n) or ".." in n.split("/")]
    if bad or not {"advd.pl", "start.sh", "password"} <= set(files):
        sys.exit(tr("这个备份不能用来还原，有不正常的文件名：{0}", tr("、").join(bad)) if bad else tr("这个备份不能用来还原，缺少必要的文件"))
    return files


def wait_panel(ours=True):
    """等页面打开。ours=False 时，能打开就行，不管是哪个后台。"""
    p = Panel()
    for _ in range(MAX_WAIT):
        if p.is_ours() if ours else p.raw()[0]:
            return p
        time.sleep(1)
    return None


def clean_up(poc):
    print(tr("正在关闭临时 root 入口"))
    rootctl(poc, "restore")
    _, st = rootctl(poc, "status")
    clean = "armed: False" in st
    print(tr("临时 root 入口已关闭") if clean else tr("警告：不能确认临时 root 入口已关闭，请手动运行 rootctl.py restore 和 status。") + "\n" + st[-800:])
    return clean


def run(poc, mode, backup_dir=None, files=None):
    """执行一次并保证恢复临时 root 入口，返回 (安装脚本是否成功, 入口是否关好)。给了 backup_dir 就先备份，备份失败就不动路由器。"""
    done, root = False, os.environ.get("ADV2_TEST_ROOT", "")
    try:
        if backup_dir:
            print(tr("正在把路由器上现有的文件备份到这台电脑"))
            if not save_backup(rootctl(poc, "root", build("backup", root))[1], backup_dir):
                print(tr("没有安装，路由器上的文件没有改动"))
                return False, clean_up(poc)
            if mode == "backup":
                return True, clean_up(poc)
        rc, out = rootctl(poc, "root", build(mode, root, files))
        done = "ADV2 DONE" in out
        if not done:
            err = [l for l in out.splitlines() if "ADV2 ERROR" in l]
            why = tr_err(err[0].split("ERROR ", 1)[1].strip()) if err else tr("返回 {0}", rc) + "\n" + out[-1500:]
            print(tr("路由器上的脚本没有成功：{0}", why))
    except BaseException:
        clean_up(poc)
        raise
    return done, clean_up(poc)


def main():
    ap = argparse.ArgumentParser(description=__doc__ if LANG.startswith("zh") else DOC, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["install", "backup", "restore"])
    ap.add_argument("--poc", required=True, type=pathlib.Path, help=tr("放 rootctl.py 的目录"))
    ap.add_argument("--print-script", action="store_true", help=tr("只打印要在路由器上执行的脚本，不连接路由器"))
    ap.add_argument("--backup-dir", type=pathlib.Path, default=pathlib.Path.home() / "G5TS-backups", help=tr("备份放在电脑的哪个目录，默认 ~/G5TS-backups"))
    ap.add_argument("--from", dest="src", type=pathlib.Path, help=tr("restore 用哪个备份文件"))
    a = ap.parse_args()
    if (a.mode == "restore") != bool(a.src):
        ap.error(tr("restore 要用 --from 指定备份文件，其他操作不用"))
    files = load_backup(a.src) if a.src else None
    if a.print_script:
        return print(build(a.mode, "", files))
    if not (a.poc / "rootctl.py").is_file():
        sys.exit(tr("{0} 里没有 rootctl.py", a.poc))
    if not os.environ.get("G5TS_PW"):
        sys.exit(tr("请先设置 G5TS_PW（原厂后台的登录密码），rootctl.py 要用"))
    pw = ask_password() if a.mode == "install" else ""
    done, clean = run(a.poc, a.mode, None if a.mode == "restore" else a.backup_dir, files)
    if not done:
        sys.exit(1)
    if a.mode == "backup":
        print(tr("只做了备份，路由器上的文件没有改动"))
        sys.exit(0 if clean else 2)

    p = wait_panel(ours=a.mode == "install")
    if not p and a.mode == "restore":
        sys.exit(tr("文件已还原，但页面还没有打开，请过一会儿再看。还原前的文件留在路由器的 /etc/adv.old"))
    if not p:
        print(tr("新后台没有启动，正在换回安装前的文件"))
        back, _ = run(a.poc, "undo")
        sys.exit(tr("没有换回去，请用 restore 还原刚才的备份") if not back else
                 tr("已换回安装前的文件，页面能打开") if wait_panel(ours=False) else tr("已换回安装前的文件，2333 上没有页面"))
    done, ok = run(a.poc, "finish")
    clean = clean and ok
    print((tr("已启动：{0}/", p.base) if a.mode == "install" else tr("已还原：{0}/", p.base)) + ("" if done else tr("。旧文件没有删掉，留在路由器的 /etc/adv.old")))
    if a.mode == "install":
        login = p.login(pw)
        if not login.get("ok"):
            sys.exit(tr("页面能打开，但登录失败：{0}", login.get("error", "")))
        caps = p.api("caps")
        if caps.get("entry") == 0:
            clean = False
            print(tr("警告：路由器上的 firewall.include 或 wan_ping_enable 没有回到原始值，请再运行一次 rootctl.py restore"))
        have = [c["have"] for c in caps.get("calls", {}).values()]
        print(tr("版本 {0}，登录正常，固件支持 {1} / {2} 个接口。接着运行 tools/verify.py 做完整检查。", caps.get("version"), sum(have), len(have)))
        p.api("logout")
    sys.exit(0 if clean else 2)


if __name__ == "__main__":
    main()

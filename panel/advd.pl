#!/usr/bin/perl
# G5TS 高级后台 v2：由 busybox tcpsvd 逐连接启动，HTTP 走 stdin/stdout。
# 故意不 use 任何模块（连 strict 都不用），因为设备上的 Perl 可能是裁剪版；
# 开发时用 `perl -Mstrict -Mwarnings -c` 检查。
#
# 命令行用法：
#   advd.pl --tick              每分钟由 start.sh 调用一次，执行到点的定时任务
#   advd.pl --task 动作 [参数]  立即执行一个任务动作

$| = 1;
umask 077;
$ENV{PATH} = ($ENV{ADV_PATH_PREFIX} ? "$ENV{ADV_PATH_PREFIX}:" : '') . '/usr/sbin:/usr/bin:/sbin:/bin';

my ($DIR) = $0 =~ m{^(.*)/[^/]+$};
$DIR = '.' unless defined $DIR && length $DIR;
my $ETC   = $ENV{ADV_ETC} || '/etc/adv';      # 口令、TTL 配置、任务：两个版本共用
my $TMP   = $ENV{ADV_TMP} || '/tmp/adv2';     # 会话、日志：重启即清空
my $PROC  = $ENV{ADV_PROC} || '/proc';
my $SYSFS = $ENV{ADV_SYS} || '/sys';
my $ZIMEI = $ENV{ADV_ZIMEI} || '/etc/zimei';  # 自定义 IMEI 的辅助脚本和目标值（2333、2334 共用）
my $ZLOG  = $ENV{ADV_ZIMEI_LOG} || '/tmp/zimei.log';
my $VERSION = '2.1.5';
my $SESSION_TTL = 12 * 3600;
my $MAX_BODY = 65536;
mkdir $TMP, 0700 unless -d $TMP;

# ---------------------------------------------------------------- ubus 白名单
# 名称 => [读写, 对象, 方法, 参数...]
# 参数 => [名称, 类型, 校验正则]，类型：s 字符串，i 整数，S/I 常量；带 ? 表示可省略
my $NW  = 'zte_nwinfo_api';
my $DA  = 'zwrt_data';
my $RT  = 'zwrt_router.api';
my $AP  = 'zwrt_apn_object';
my $SM  = 'zwrt_wms';
my $MC  = 'zwrt_mc.device.manager';
my @WEB = (['source_module', 'S', 'web'], ['cid', 'I', 1]);
my $BANDS = '^\d{1,3}(,\d{1,3}){0,31}$';
my $IDS   = '^(\d{1,9};){1,200}$';
my $MAC   = '^[0-9A-Fa-f]{2}(:[0-9A-Fa-f]{2}){5}$';
my @APN_FORM = (
    ['profilename', 's', '^[^\x00-\x1f"\\\\]{1,60}$'],
    ['pdpType', 'i', '^[123]$'],
    ['wanapn', 's', '^[A-Za-z0-9._-]{1,100}$'],
    ['pppAuthMode', 'I', 0],
    ['username', 'S', ''],
    ['password', 'S', ''],
);

my %U = (
    # 读
    netinfo      => ['r', $NW, 'nwinfo_get_netinfo'],
    nbr_lte      => ['r', $NW, 'nwinfo_get_lte_nbr_contents'],
    nbr_nr       => ['r', $NW, 'nwinfo_get_nr5g_nbr_contents'],
    reg_result   => ['r', $NW, 'nwinfo_m_netselect_result'],
    wwan         => ['r', $DA, 'get_wwaniface', @WEB],
    st_month     => ['r', $DA, 'get_wwandst', @WEB, ['type', 'I', 2]],
    st_live      => ['r', $DA, 'get_wwandst', @WEB, ['type', 'I', 4]],
    limit        => ['r', $DA, 'get_wwandst_monthlimit', @WEB],
    clearday     => ['r', $DA, 'get_wwandst_clearday', @WEB],
    sim          => ['r', 'zwrt_zte_mdm.api', 'get_sim_info'],
    imei         => ['r', 'zwrt_zte_mdm.api', 'get_imei'],    # 读当前 IMEI；写入见下面的 imei_set
    router       => ['r', $RT, 'router_get_status'],
    users        => ['r', $RT, 'router_get_user_list_num'],
    lan_list     => ['r', $RT, 'router_lan_access_list'],
    wifi_list    => ['r', $RT, 'router_wireless_access_list', ['start_id', 'I', 1], ['end_id', 'I', 64]],
    offline_list => ['r', $RT, 'router_offline_list', ['start_id', 'I', 1], ['end_id', 'I', 64]],
    wlan         => ['r', 'zwrt_wlan', 'report'],
    # report 里没有单个频段的开关；原厂网页读的是 uci 的 disabled。只取这一项，不会带出 WiFi 密码
    wifi_2g      => ['r', 'uci', 'get', ['config', 'S', 'wireless'], ['section', 'S', 'main_2g'], ['option', 'S', 'disabled']],
    wifi_5g      => ['r', 'uci', 'get', ['config', 'S', 'wireless'], ['section', 'S', 'main_5g'], ['option', 'S', 'disabled']],
    wifi_lbd     => ['r', 'uci', 'get', ['config', 'S', 'wireless'], ['section', 'S', 'zte_mbb'], ['option', 'S', 'lbd']],
    thermal      => ['r', 'zwrt_bsp.thermal', 'get_cpu_temp'],
    thermal_pol  => ['r', 'zwrt_bsp.thermal', 'get_policy'],
    led          => ['r', 'zwrt_led', 'get_ODU_switch_state'],
    led_night    => ['r', 'zwrt_led', 'get_nightmode_state'],
    apn_mode     => ['r', $AP, 'get_apn_mode'],
    apn_manu     => ['r', $AP, 'getManuApnList'],
    apn_auto     => ['r', $AP, 'getAutoApnList'],
    apn_cid      => ['r', $AP, 'getApnAtCid', ['cid', 'I', 1]],
    sms_list     => ['r', $SM, 'zte_libwms_get_sms_data', ['page', 'I', 0], ['data_per_page', 'I', 200],
                     ['mem_store', 'i', '^[01]$'], ['tags', 'I', 10], ['order_by', 'S', 'order by id desc']],
    sms_cap      => ['r', $SM, 'zwrt_wms_get_wms_capacity'],
    sms_status   => ['r', $SM, 'zwrt_wms_get_cmd_status', ['sms_cmd', 'i', '^[1-6]$']],
    version      => ['r', 'uci', 'get', ['config', 'S', 'zwrt_common_info'], ['section', 'S', 'common_config']],
    band_default => ['r', 'uci', 'get', ['config', 'S', 'zwrt_zte_nwinfo'], ['section', 'S', 'default_band_lock']],

    # 写：蜂窝
    set_mode     => ['w', $NW, 'nwinfo_set_netselect',
                     ['net_select', 's', '^(NETWORK_auto|WL_AND_5G|4G_AND_5G|LTE_AND_5G|Only_5G|Only_LTE)$']],
    band_lte     => ['w', $NW, 'nwinfo_set_gwl_bandlock', ['is_gw_band', 'S', '0'], ['gw_band_mask', 'S', '0'],
                     ['is_lte_band', 'S', '1'], ['lte_band_mask', 's', '^[1-9]\d{0,19}$']],
    band_lte_ext => ['w', $NW, 'nwinfo_set_lte_ext_band', ['lte_band', 's', $BANDS]],
    band_sa      => ['w', $NW, 'nwinfo_set_sa_bandlock', ['nr5g_sa_band_lock', 's', $BANDS]],
    band_nsa     => ['w', $NW, 'nwinfo_set_nrbandlock', ['nr5g_type', 'S', '1'], ['nr5g_band', 's', $BANDS]],
    cell_lte     => ['w', $NW, 'nwinfo_lock_lte_cell', ['lock_lte_pci', 's', '^\d{1,3}$'],
                     ['lock_lte_earfcn', 's', '^\d{1,6}$']],
    cell_nr      => ['w', $NW, 'nwinfo_lock_nr_cell', ['lock_nr_pci', 's', '^\d{1,4}$'],
                     ['lock_nr_earfcn', 's', '^\d{1,7}$'], ['lock_nr_cell_band', 's', '^\d{1,3}$']],
    reset_locks  => ['w', $NW, 'nwinfo_reset_band_cell_setting'],
    # 不要加 nwinfo_scan_nbr（扫描邻区）：它在这款芯片上什么都不做，还会在固件进程里留下一个标志，
    # 之后 nwinfo_manual_scan 每次都直接返回，状态一直是 manual_selecting，重启路由器才恢复。
    # 所以搜索运营商也不用 nwinfo_manual_scan，见下面的 ops_start
    register     => ['w', $NW, 'nwinfo_manual_register', ['m_mcc_mnc', 's', '^\d{5,6}$'], ['m_rat', 's', '^\d{1,2}$']],
    # 改回自动选网 = 把当前制式原样再设一次。原厂没有别的入口，net_select_mode 这个参数固件也不认
    register_auto => ['w', $NW, 'nwinfo_set_netselect',
                     ['net_select', 's', '^(NETWORK_auto|WL_AND_5G|4G_AND_5G|LTE_AND_5G|Only_5G|Only_LTE)$']],
    # 原厂把“连接或断开”和“拨号设置”分两次发。合在一起发 connect_mode=0,enable=0 会被拒绝（返回 2）
    data_set     => ['w', $DA, 'set_wwaniface', @WEB, ['enable', 'i', '^[01]$']],
    data_conf    => ['w', $DA, 'set_wwaniface', @WEB, ['connect_mode', 'i', '^[01]$'], ['roam_enable', 'i', '^[01]$']],
    limit_set    => ['w', $DA, 'set_wwandst_monthlimit', @WEB, ['enable', 'i', '^[01]$'], ['type', 'i?', '^2$'],
                     ['value', 's?', '^\d{1,18}$'], ['ratio', 'i?', '^([1-9]\d?|100)$']],
    clearday_set => ['w', $DA, 'set_wwandst_clearday', @WEB, ['enable', 'i', '^[01]$'],
                     ['clearday', 'i', '^([1-9]|[12]\d|3[01])$']],
    calib_set    => ['w', $DA, 'set_wwandst_calibmonth', @WEB, ['type', 'I', 2], ['value', 's', '^\d{1,18}$']],
    apn_mode_set => ['w', $AP, 'set_apn_mode', ['apn_mode', 'i', '^[01]$']],
    apn_add      => ['w', $AP, 'addManuApn', @APN_FORM],
    apn_edit     => ['w', $AP, 'modifyManuApn', @APN_FORM, ['profileId', 's', '^[A-Za-z0-9_]{1,40}$']],
    apn_del      => ['w', $AP, 'delete_manu_apn', ['profileId', 's', '^[A-Za-z0-9_]{1,40}$']],
    apn_use      => ['w', $AP, 'enable_manu_apn_id', ['profileId', 's', '^[A-Za-z0-9_]{1,40}$']],

    # 写：短信、设备
    sms_send     => ['w', $SM, 'zte_libwms_send_sms', ['number', 's', '^\+?\d{3,20}$'],
                     ['sms_time', 's', '^\d\d(;\d\d){5};[+-]?\d{1,2}$'],
                     ['message_body', 's', '^([0-9A-F]{4}){1,1000}$'], ['id', 'S', '-1'],
                     ['encode_type', 's', '^(GSM7_default|UNICODE)$']],
    sms_del      => ['w', $SM, 'zwrt_wms_delete_sms', ['id', 's', $IDS]],
    sms_read     => ['w', $SM, 'zwrt_wms_modify_tag', ['id', 's', $IDS], ['tag', 'I', 0]],
    host_name    => ['w', $RT, 'router_modify_lan_hostname', ['mac', 's', $MAC], ['hostname', 's', '^[^\x00-\x1f"\\\\]{1,60}$']],
    led_set      => ['w', 'zwrt_led', 'set_ODU_switch_state', ['switch', 's', '^[01]$'], ['offtime', 's', '^\d{1,4}$']],
    led_night_set => ['w', 'zwrt_led', 'set_nightmode_state', ['switch', 's', '^[01]$'],
                     ['starttime', 's?', '^\d{1,2}:\d\d$'], ['endtime', 's?', '^\d{1,2}:\d\d$']],
    thermal_pol_set => ['w', 'zwrt_bsp.thermal', 'set_policy', ['name', 'I', 19], ['action', 'i', '^[01]$']],
    reboot       => ['w', $MC, 'device_reboot', ['moduleName', 'S', 'web']],
);

# 嵌套参数，单独拼。原厂打开总开关时会带上双频合一的当前值
my %WLAN = (
    all  => sub { my $lbd = $_[0] ? field(ubus('wifi_lbd'), 'value') : ''; '{"zte_mbb":{"wifi_onoff":"' . $_[0] . '"' . ($lbd =~ /^[01]$/ ? ',"lbd":"' . $lbd . '"' : '') . '},"source_module":"web"}' },
    '2g' => sub { '{"main_2g":{"isTest":false,"disabled":"' . (1 - $_[0]) . '"},"source_module":"web"}' },
    '5g' => sub { '{"main_5g":{"isTest":false,"disabled":"' . (1 - $_[0]) . '"},"source_module":"web"}' },
);

# ---------------------------------------------------------------- 基础函数
sub slurp {
    my ($path, $max) = @_;
    open(my $fh, '<', $path) or return undef;
    binmode $fh;
    my $buf = '';
    $max ||= 1048576;
    while (length($buf) < $max) {
        my $n = sysread($fh, $buf, $max - length($buf), length $buf);
        last unless $n;
    }
    close $fh;
    return $buf;
}

sub spew {
    my ($path, $data, $mode) = @_;
    my $new = "$path.new.$$";
    open(my $fh, '>', $new) or return 0;
    binmode $fh;
    print $fh $data;
    close $fh or return 0;
    chmod($mode || 0600, $new);
    return rename($new, $path);
}

# 不用 glob()：它要加载 File::Glob 模块，裁剪版 Perl 可能没有
sub ls_dir {
    my ($d, $re) = @_;
    opendir(my $h, $d) or return ();
    my @f = sort grep { /$re/ } readdir $h;
    closedir $h;
    return map { "$d/$_" } @f;
}

sub clean_utf8 {
    my ($s) = @_;
    $s =~ s/([\x00-\x7f]+|[\xc2-\xdf][\x80-\xbf]|\xe0[\xa0-\xbf][\x80-\xbf]|[\xe1-\xef][\x80-\xbf]{2}|\xf0[\x90-\xbf][\x80-\xbf]{2}|[\xf1-\xf3][\x80-\xbf]{3}|\xf4[\x80-\x8f][\x80-\xbf]{2})|(.)/defined $1 ? $1 : "\xef\xbf\xbd"/gse;
    return $s;
}

sub jstr {
    my ($s) = @_;
    return 'null' unless defined $s;
    $s = clean_utf8($s);
    $s =~ s/([\\"])/\\$1/g;
    $s =~ s/\n/\\n/g;
    $s =~ s/\r/\\r/g;
    $s =~ s/\t/\\t/g;
    $s =~ s/([\x00-\x1f\x7f])/sprintf('\\u%04x', ord $1)/ge;
    return "\"$s\"";
}

sub audit {
    my ($what) = @_;
    my @t = localtime;
    my $log = "$TMP/audit.log";
    rename $log, "$log.1" if (-s $log || 0) > 200_000;
    open(my $fh, '>>', $log) or return;
    printf $fh "%04d-%02d-%02d %02d:%02d:%02d %s %s\n", $t[5] + 1900, $t[4] + 1, @t[3, 2, 1, 0], ($main::PEER || 'local'), clean_utf8($what);
    close $fh;
}

# 执行外部命令，不经过 shell。返回 (输出, 退出码, 是否超时)
sub run {
    my ($cmd, $timeout, $max, $stdin) = @_;
    $max ||= 1048576;
    my $pid = open(my $fh, '-|');
    return ('', 127, 0) unless defined $pid;
    if (!$pid) {
        setpgrp(0, 0);
        umask 022;
        $SIG{ALRM} = 'DEFAULT';
        $SIG{PIPE} = 'DEFAULT';
        open(STDIN, '<', defined $stdin ? $stdin : '/dev/null');
        open(STDERR, '>&', \*STDOUT);
        { exec { $cmd->[0] } @$cmd; }
        print "无法执行 $cmd->[0]\n";
        exit 127;
    }
    binmode $fh;
    my ($out, $late) = ('', 0);
    my $ok = eval {
        local $SIG{ALRM} = sub { die "timeout\n" };
        alarm($timeout || 10);
        while (1) {
            my $n = sysread($fh, my $buf, 65536);
            last unless $n;
            $out .= $buf if length($out) < $max;
        }
        1;
    };
    alarm 0;
    if (!$ok) { $late = 1; kill 'KILL', -$pid; }
    close $fh;
    my $rc = $late ? 124 : $? >> 8;
    $out = substr($out, 0, $max) if length($out) > $max;
    return ($out, $rc, $late);
}

my %UBUS_ERR = (
    1 => '命令无效', 2 => '参数不被接受', 3 => '这个固件没有该方法', 4 => '这个固件没有该对象或条目',
    5 => '没有数据', 6 => '没有权限', 7 => '超时', 8 => '不支持', 9 => '未知错误', 10 => '连接失败',
    124 => '超时', 127 => '找不到 ubus 命令',
);

# 按白名单拼参数；参数非法时返回 (undef, 原因)
sub build_args {
    my ($name, $p) = @_;
    my @spec = @{ $U{$name} };
    my @out;
    for my $a (@spec[3 .. $#spec]) {
        my ($k, $type, $rule) = @$a;
        if ($type eq 'S') { push @out, jstr($k) . ':' . jstr($rule); next }
        if ($type eq 'I') { push @out, jstr($k) . ':' . int($rule); next }
        my $v = $p->{$k};
        if (!defined $v || $v eq '') {
            next if $type =~ /\?/;
            return (undef, "缺少参数 $k");
        }
        return (undef, "参数 $k 不合法") unless $v =~ /$rule/ && $v !~ /\n/;
        push @out, jstr($k) . ':' . ($type =~ /^i/ ? int($v) : jstr($v));
    }
    return ('{' . join(',', @out) . '}', undef);
}

sub ubus_raw {
    my ($obj, $method, $args) = @_;
    my ($out, $rc) = run(['ubus', '-t', '15', 'call', $obj, $method, $args], 20);
    if ($rc == 0) {
        $out =~ s/^\s+|\s+$//g;
        $out = 'null' unless $out =~ /^[\{\[]/;
        return qq({"ok":1,"data":) . clean_utf8($out) . '}';
    }
    my $why = $UBUS_ERR{$rc} || "ubus 返回 $rc";
    return qq({"ok":0,"rc":$rc,"error":) . jstr($why) . '}';
}

sub ubus {
    my ($name, $p) = @_;
    my ($args, $err) = build_args($name, $p || {});
    return '{"ok":0,"error":' . jstr($err) . '}' if $err;
    return ubus_raw($U{$name}[1], $U{$name}[2], $args);
}

# 从 ubus 的返回里取一个标量字段；没有就是空字符串
sub field { my ($j, $k) = @_; return $j =~ /"\Q$k\E"\s*:\s*(?:"([^"]*)"|(-?[\d.]+))/ ? (defined $1 ? $1 : $2) : '' }

# ---------------------------------------------------------------- 移动数据
sub wan_state {
    my $j = ubus('wwan');
    return undef unless $j =~ /^\{"ok":1/;
    my %w = map { $_ => field($j, $_) } qw(connect_mode enable roam_enable connect_status);
    $w{up} = $w{connect_status} =~ /(?:^|_)connected/ ? 1 : 0;
    return \%w;
}

sub wait_wan {
    my ($up, $secs) = @_;
    $secs = $ENV{ADV_WAN_WAIT} if $ENV{ADV_WAN_WAIT};    # 自动测试用它缩短等待
    for (1 .. $secs) { sleep 1; my $w = wan_state(); return 1 if $w && $w->{up} == $up }
    return 0;
}

# 是不是在国际漫游：1 是，0 不是，undef 现在看不出来（没有注册上）
sub roaming {
    my $n = ubus('netinfo');
    return undef if field($n, 'network_type') =~ /LIMIT|NO.?SERV|SEARCH|UNKNOWN|^$/i;    # 没注册上时，漫游状态可能是上一次的
    my $r = field($n, 'simcard_roam');
    return 1 if $r =~ /^(International|Roaming)/i;
    return 0 if $r =~ /^(Home|Internal)/i;
    my ($net, $sim) = (field($n, 'rmcc'), field(ubus('sim'), 'mdm_mcc'));
    return $net =~ /^[1-9]\d\d$/ && $sim =~ /^\d{3}$/ ? ($net != $sim ? 1 : 0) : undef;
}

sub fail { return '{"ok":0,"error":' . jstr($_[0]) . '}' }

# 真机实测：漫游开关关着，enable=1 照样连上了漫游网络。所以不能指望那个开关，由这里把关
sub data_on {
    my ($roam_ok) = @_;
    my $r = roaming();
    return '{"ok":0,"roaming":1,"error":"现在是国际漫游，打开数据会产生漫游流量，所以没有打开"}' if $r && !$roam_ok;
    return '{"ok":0,"unknown":1,"error":"现在没有网络，看不出是不是漫游，所以没有打开数据"}' if !defined $r && !$roam_ok;
    my $w = wan_state() or return fail('读不到移动数据的状态');
    if (-e "$ETC/data_auto") {    # 之前关数据时把自动拨号改成了手动，这里改回去
        my $c = ubus('data_conf', { connect_mode => 1, roam_enable => $w->{roam_enable} || 0 });
        return $c unless $c =~ /^\{"ok":1/;
        unlink "$ETC/data_auto";
    }
    my $s = ubus('data_set', { enable => 1 });
    return $s unless $s =~ /^\{"ok":1/;
    return wait_wan(1, 40) ? '{"ok":1}' : fail('命令已接受，但 40 秒内没有连上。请检查信号、套餐和 APN');
}

sub data_off {
    my $s = ubus('data_set', { enable => 0 });
    return $s unless $s =~ /^\{"ok":1/;
    return '{"ok":1}' if wait_wan(0, 12);
    # 还连着，说明是自动拨号在维持，再把拨号方式改成手动
    my $w = wan_state() or return fail('读不到移动数据的状态，不能确认已经断开');
    return fail('命令已接受，但数据没有断开') unless $w->{connect_mode};
    $s = ubus('data_conf', { connect_mode => 0, roam_enable => $w->{roam_enable} || 0 });
    return $s unless $s =~ /^\{"ok":1/;
    spew("$ETC/data_auto", "1\n");
    return wait_wan(0, 12) ? '{"ok":1,"manual":1}' : fail('命令已接受，但数据没有断开');
}

# 重拨只用来恢复已经打开的数据，绝不把关着的数据打开。断不开就停下
sub data_redial {
    my $w = wan_state() or return fail('读不到移动数据的状态');
    return fail('移动数据是关的，没有重拨') unless $w->{up} || $w->{enable};
    my @k = $w->{enable} ? ('data_set', 'enable') : ('data_conf', 'connect_mode');
    my %keep = $w->{enable} ? () : (roam_enable => $w->{roam_enable} || 0);
    my $s = ubus($k[0], { %keep, $k[1] => 0 });
    return $s unless $s =~ /^\{"ok":1/;
    my $down = wait_wan(0, 15);
    $s = ubus($k[0], { %keep, $k[1] => 1 });
    return $s unless $s =~ /^\{"ok":1/;
    return fail('数据没有断开，重拨没有发生') unless $down;
    return wait_wan(1, 40) ? '{"ok":1}' : fail('已经断开并重新拨号，但 40 秒内没有连上');
}

# ---------------------------------------------------------------- 锁小区后的自动解除
# 在路由器上单独跑一个进程看着，所以关掉网页也有效。状态写在 $TMP/guard：状态|制式|PCI|频点|截止时间
my $GUARD_SECS = $ENV{ADV_GUARD_SECS} || 120;

sub guard_state {
    my ($st, $rat, $pci, $ch, $end) = split /\|/, (slurp("$TMP/guard", 200) || '');
    return '{"ok":1,"state":""}' unless defined $end;
    my $left = $end - time;
    $st = 'lost' if $st eq 'run' && $left < -40;    # 看守进程没了（例如路由器重启过）
    return '{"ok":1,"state":' . jstr($st) . ',"rat":' . jstr($rat) . qq(,"pci":$pci,"arfcn":$ch,"left":) . ($left > 0 ? $left : 0) . '}';
}

sub guard_start {
    my ($rat, $pci, $ch) = @_;
    my $end = time + $GUARD_SECS;
    my $note = sub { spew("$TMP/guard", "$_[0]|$rat|$pci|$ch|$end") };
    $note->('run');
    my $pid = fork;
    return 0 unless defined $pid;
    return 1 if $pid;
    setpgrp(0, 0);
    alarm 0;
    $SIG{HUP} = 'IGNORE';
    open(STDIN, '<', '/dev/null'); open(STDOUT, '>', '/dev/null'); open(STDERR, '>', '/dev/null');
    my @k = $rat eq 'nr' ? qw(lock_nr_cell nr5g_pci nr5g_action_channel) : qw(lock_lte_cell lte_pci wan_active_channel);
    my $hit = 0;
    while (time < $end) {
        sleep 3;
        exit 0 if (slurp("$TMP/guard", 200) || '') ne "run|$rat|$pci|$ch|$end";    # 又锁了别的小区，由新的看守接手
        my $n = ubus('netinfo');
        next unless $n =~ /^\{"ok":1/;
        if (field($n, $k[0]) !~ /^$pci,$ch(?:,|$)/) { $note->('gone'); exit 0 }    # 已经手动解除
        my $on = field($n, 'network_type') !~ /LIMIT|NO.?SERV|SEARCH|UNKNOWN|^$/i;
        $hit = $on && field($n, $k[1]) eq $pci && field($n, $k[2]) eq $ch ? $hit + 1 : 0;
        if ($hit >= 3) { $note->('ok'); exit 0 }
    }
    audit("guard release $rat $pci,$ch");
    for (1 .. 3) {
        $rat eq 'nr' ? ubus('cell_nr', { lock_nr_pci => 0, lock_nr_earfcn => 0, lock_nr_cell_band => 0 }) : ubus('cell_lte', { lock_lte_pci => 0, lock_lte_earfcn => 0 });
        sleep 2;
        my $n = ubus('netinfo');
        if ($n =~ /^\{"ok":1/ && field($n, $k[0]) !~ /^\d+,[1-9]/) { $note->('freed'); exit 0 }
    }
    $note->('stuck');
    exit 0;
}

# ---------------------------------------------------------------- 固件能力探测
sub caps {
    my ($out, $rc) = run(['ubus', '-v', 'list'], 15, 4 * 1048576);
    return '{"ok":0,"error":' . jstr("ubus list 失败（$rc）") . '}' if $rc;
    my (%have, $obj);
    for (split /\n/, $out) {
        if (/^'([^']+)'/) { $obj = $1; next }
        next unless defined $obj && /^\s+"([^"]+)":(.*)$/;
        my ($m, $sig) = ($1, $2);
        $have{$obj}{$m} = [ $sig =~ /"([^"]+)":"\w+"/g ];
    }
    my @rows;
    for my $name (sort keys %U) {
        my (undef, $o, $m, @spec) = @{ $U{$name} };
        my $sig = $have{$o} ? $have{$o}{$m} : undef;
        my @missing;
        if ($sig && @$sig) {
            my %known = map { $_ => 1 } @$sig;
            @missing = grep { !$known{$_} } map { $_->[0] } @spec;
        }
        push @rows, jstr($name) . ':{"call":' . jstr("$o.$m") . ',"have":' . ($sig ? 1 : 0)
            . ',"unknown_args":[' . join(',', map { jstr($_) } @missing) . ']}';
    }
    my $wl = $have{'zwrt_wlan'} && $have{'zwrt_wlan'}{'set'} ? 1 : 0;
    push @rows, qq("wifi_set":{"call":"zwrt_wlan.set","have":$wl,"unknown_args":[]});
    my $at  = v1_handler() ? 1 : 0;
    my $ttl = -x "$ETC/ttl.sh" ? 1 : 0;
    my $zimei = -x "$ZIMEI/atprobe.pl" && -x "$ZIMEI/apply.sh" ? 1 : 0;
    my $trial = -e "$DIR/trial" ? 1 : 0;
    return '{"ok":1,"version":' . jstr($VERSION) . ',"objects":' . scalar(keys %have) . ',"entry":' . entry()
        . qq(,"trial":$trial,"at":$at,"ttl":$ttl,"imei":$zimei,"calls":{) . join(',', @rows) . '}}';
}

# 临时 root 入口（rootctl）有没有恢复干净：0 没有恢复，1 已恢复，null 无法判断
sub entry {
    my ($sum) = run(['md5sum', $ENV{ADV_INCLUDE} || '/usr/share/miniupnpd/firewall.include'], 5, 4096);
    my ($ping) = run(['uci', '-q', 'get', 'zwrt_router.firewall.wan_ping_enable'], 5, 256);
    return 'null' unless $sum =~ /^([0-9a-f]{32})\b/;
    return $1 eq '1263f61c7bf55d7fafd5fb7a9af5f924' && $ping !~ /^1/ ? 1 : 0;
}

# ---------------------------------------------------------------- 系统状态
sub sys_status {
    my @o;
    my $stat = slurp("$PROC/stat", 65536) || '';
    my @cpu;
    while ($stat =~ /^(cpu\d*)\s+([\d ]+)$/mg) {
        my ($n, @v) = ($1, split ' ', $2);
        my $total = 0;
        $total += $_ for @v[0 .. ($#v > 7 ? 7 : $#v)];
        push @cpu, "[" . jstr($n) . ",$total," . ($v[3] + ($v[4] || 0)) . "]";
    }
    push @o, '"cpu":[' . join(',', @cpu) . ']';

    my %mem = (slurp("$PROC/meminfo", 65536) || '') =~ /^(\w+):\s+(\d+)/mg;
    push @o, '"mem":{' . join(',', map { jstr($_) . ':' . ($mem{$_} || 0) } qw(MemTotal MemFree MemAvailable Buffers Cached)) . '}';

    my ($up) = (slurp("$PROC/uptime", 256) || '0') =~ /^([\d.]+)/;
    my @load = split ' ', (slurp("$PROC/loadavg", 256) || '0 0 0');
    push @o, '"uptime":' . int($up || 0), '"load":[' . join(',', map { $_ + 0 } @load[0 .. 2]) . ']';

    my @temp;
    for my $z (ls_dir("$SYSFS/class/thermal", '^thermal_zone')) {
        my $t = slurp("$z/temp", 64);
        next unless defined $t && $t =~ /^(-?\d+)/;
        my $v = $1;
        my $type = slurp("$z/type", 128) || 'zone';
        $type =~ s/\s+$//;
        $v /= 1000 if abs($v) > 1000;
        push @temp, '[' . jstr($type) . ',' . ($v + 0) . ']';
    }
    push @temp, log_temp($up || 0) unless @temp;
    push @o, '"temp":[' . join(',', @temp) . ']';

    my @freq;
    for my $c (map { "$_/cpufreq/scaling_cur_freq" } ls_dir("$SYSFS/devices/system/cpu", '^cpu[0-9]')) {
        my $f = slurp($c, 64);
        push @freq, int($1 / 1000) if defined $f && $f =~ /^(\d+)/;
    }
    push @o, '"freq":[' . join(',', @freq) . ']';

    push @o, '"net":[' . join(',', net_rows()) . ']';

    my ($df) = run(['df', '-k'], 5, 65536);
    my (@disk, %seen);
    for (split /\n/, $df) {
        next unless /^(\S+)\s+(\d+)\s+(\d+)\s+(\d+)\s+\S+\s+(\/\S*)$/;
        my ($dev, $size, $used, $mnt) = ($1, $2, $3, $5);
        # 100% 占用的是只读的系统分区；大小和用量都一样的是同一块存储挂了两次
        next if !$size || $used >= $size || $mnt =~ m{^/(dev|sys|proc|rom)} || $seen{"$size,$used"}++;
        push @disk, '[' . jstr($mnt) . ",$size,$used]";
        last if @disk >= 12;
    }
    push @o, '"disk":[' . join(',', @disk) . ']';

    for my $k (['ct', 'nf_conntrack_count'], ['ct_max', 'nf_conntrack_max']) {
        my $v = slurp("$PROC/sys/net/netfilter/$k->[1]", 64);
        push @o, "\"$k->[0]\":" . (defined $v && $v =~ /^(\d+)/ ? $1 : 'null');
    }
    my $kernel = slurp("$PROC/version", 512) || '';
    push @o, '"kernel":' . jstr($kernel =~ /^Linux version (\S+)/ ? $1 : '');
    my @t = localtime;
    push @o, '"time":' . jstr(sprintf('%04d-%02d-%02d %02d:%02d:%02d', $t[5] + 1900, $t[4] + 1, @t[3, 2, 1, 0])), '"epoch":' . time;
    push @o, '"weak":' . ((password() || '') =~ /^(admin|password|12345678|)$/ ? 1 : 0);
    return '{"ok":1,' . join(',', @o) . '}';
}

# 这台 G5TS 没有 /sys 温度节点，也没有温度接口，但内核每 10 秒在日志里写一行
# “[ 3649.161689] t_cpu     temperature is 60.”。读最后一行，结果留 8 秒，免得每次刷新都跑 dmesg
sub log_temp {
    my ($up) = @_;
    my $f = "$TMP/temp";
    my $old = slurp($f, 64);
    if (!defined $old || time - ((stat $f)[9] || 0) > 8) {
        my ($log) = run(['dmesg'], 5, 1048576);
        $old = $log =~ /.*\[\s*(\d+)\.\d+\]\s*t_cpu\s+temperature is (-?\d+)/s ? "$1 $2" : '';
        spew($f, $old);
    }
    return $old =~ /^(\d+) (-?\d+)$/ && $up - $1 < 180 ? ('["t_cpu",' . $2 . ']') : ();    # 太旧的不算
}

# 占内存最多的进程，以及卡在内核里等待的进程（它们会把“负载”撑高，但不占处理器）
sub procs {
    my (@p, @wait, $n);
    for my $d (ls_dir($PROC, '^[0-9]+$')) {
        my $t = slurp("$d/status", 8192);
        next unless defined $t && $t =~ /^Name:\s*(.+)$/m;
        my $name = $1;
        $n++;
        push @wait, $name if $t =~ /^State:\s*D/m;
        next unless $t =~ /^VmRSS:\s*(\d+)/m;
        my $rss = $1;
        my ($anon) = $t =~ /^RssAnon:\s*(\d+)/m;
        push @p, [$name, $rss, defined $anon ? $anon : $rss, $d =~ /(\d+)$/];
    }
    @p = sort { $b->[2] <=> $a->[2] || $b->[1] <=> $a->[1] } @p;
    my %mem = (slurp("$PROC/meminfo", 65536) || '') =~ /^(\w+):\s+(\d+)/mg;
    my $own = 0;
    $own += $_->[2] for @p;
    my @top = map { '[' . jstr($_->[0]) . ",$_->[1],$_->[2],$_->[3]]" } @p[0 .. ($#p > 14 ? 14 : $#p)];
    return '{"ok":1,"count":' . ($n || 0) . ',"anon":' . $own . ',"top":[' . join(',', @top) . '],"wait":[' . join(',', map { jstr($_) } sort @wait) . '],'
        . join(',', map { jstr($_) . ':' . ($mem{$_} || 0) } qw(MemTotal MemFree MemAvailable Buffers Cached Shmem Slab SReclaimable SUnreclaim KernelStack PageTables)) . '}';
}

sub net_rows {
    my @rows;
    for (split /\n/, slurp("$PROC/net/dev", 262144) || '') {
        next unless /^\s*([^\s:]+):\s*(\d+)(?:\s+\d+){7}\s+(\d+)/;
        my ($if, $rx, $tx) = ($1, $2, $3);
        next if $if eq 'lo' || !($rx + $tx);
        push @rows, '[' . jstr($if) . ",$rx,$tx]";
        last if @rows >= 60;
    }
    return @rows;
}

# ---------------------------------------------------------------- TTL
sub ttl_status {
    my $conf = slurp("$ETC/ttl.conf", 64);
    my ($v) = defined $conf ? $conf =~ /(\d+)/ : ();
    my ($r4) = run(['iptables', '-t', 'mangle', '-S', 'ADV_TTL'], 5, 8192);
    my ($r6) = run(['ip6tables', '-t', 'mangle', '-S', 'ADV_TTL'], 5, 8192);
    my ($v4) = $r4 =~ /--ttl-set (\d+)/;
    my ($v6) = $r6 =~ /--hl-set (\d+)/;
    return '{"ok":1,"conf":' . ($v || 'null') . ',"v4":' . ($v4 || 'null') . ',"v6":' . ($v6 || 'null') . '}';
}

sub ttl_change {
    my (@args) = @_;
    return '{"ok":0,"error":"缺少 ttl.sh"}' unless -x "$ETC/ttl.sh";
    my ($out, $rc) = run(["$ETC/ttl.sh", @args], 15, 8192);
    return '{"ok":0,"error":' . jstr("ttl.sh 返回 $rc：$out") . '}' if $rc;
    return ttl_status();
}

# ---------------------------------------------------------------- AT：交给 v1 的实现
# atserver 的通信细节只存在于 v1 的 advd.pl，这里原样调用它，不重新猜协议。
sub v1_handler {
    for my $f ("$ETC/v1/advd.pl", "$ETC/advd.pl") {
        next unless -x $f;
        my $head = slurp($f, 400) || '';
        return $f unless $head =~ /G5TS 高级后台 v2/;
    }
    return undef;
}

sub enc { my ($s) = @_; $s =~ s/([^A-Za-z0-9_.-])/sprintf('%%%02X', ord $1)/ge; return $s }

sub v1_call {
    my ($h, $body) = @_;
    my $f = "$TMP/v1.$$";
    spew($f, "POST /api HTTP/1.1\r\nHost: 127.0.0.1:2333\r\nContent-Type: application/x-www-form-urlencoded\r\n"
        . 'Content-Length: ' . length($body) . "\r\nConnection: close\r\n\r\n$body") or return '';
    # v1 只放行私有网段，用路由器自己的 LAN 地址当来源最稳妥
    my $self = $ENV{ADV_LAN_IP} || '192.168.0.1';
    local $ENV{TCPREMOTEIP} = $self;
    local $ENV{TCPREMOTEADDR} = "$self:1";
    my ($out) = run([$h], 40, 262144, $f);
    unlink $f;
    $out =~ s/^.*?\r?\n\r?\n//s;
    $out =~ s/^\s+|\s+$//g;
    return $out;
}

sub at {
    my ($cmd) = @_;
    return '{"ok":0,"error":"AT 命令必须以 AT 开头，单行，少于 200 字符"}'
        unless defined $cmd && $cmd =~ /^AT[\x20-\x7e]{0,197}$/i;
    my $h = v1_handler() or return '{"ok":0,"error":"找不到 v1 的 AT 实现"}';
    my $res = '';
    my $tok = slurp("$ETC/token", 256);
    if (defined $tok && $tok =~ /^(\S+)/) { $res = v1_call($h, 'action=at&token=' . enc($1) . '&cmd=' . enc($cmd)) }
    if ($res !~ /"ok"\s*:\s*1/) {
        my $login = v1_call($h, 'action=login&pw=' . enc(password() || ''));
        $res = v1_call($h, 'action=at&token=' . enc($1) . '&cmd=' . enc($cmd)) if $login =~ /"token"\s*:\s*"([^"]+)"/;
    }
    return '{"ok":0,"error":"v1 的 AT 实现没有返回结果"}' unless $res =~ /^\{/;
    return '{"ok":1,"data":' . clean_utf8($res) . '}';
}

# ---------------------------------------------------------------- 搜索运营商
# 做法和固件自己的搜索一样：断开数据，等模块空闲，再给 atserver 发 AT+COPS=?，最长 300 秒。
# v1 的 AT 实现只等三十几秒，不够用，所以这里自己连 atserver。
# 单独跑一个进程，关掉网页也会做完。状态写在 $TMP/ops：状态|开始时间|数据恢复了没有|结果
my $OPS_MAX = 420;

# atserver 的消息：0 起 2 字节长度，8 起 8 字节超时毫秒数，16 起是正文，一共 616 字节；回复的头也是 16 字节
sub at_long {
    my ($cmd, $secs) = @_;
    $cmd .= "\r\n";
    socket(my $s, 1, 1, 0) or return undef;    # AF_UNIX，SOCK_STREAM
    connect($s, pack('S', 1) . ($ENV{ADV_AT_SOCK} || '/tmp/AT_SERVER_MSG') . "\0") or return undef;
    my $msg = "\0" x 616;
    substr($msg, 0, 2) = pack('v', length $cmd);
    substr($msg, 8, 8) = pack('Q<', $secs * 1000);
    substr($msg, 16, length $cmd) = $cmd;
    syswrite($s, $msg) == 616 or return undef;
    my ($got, $end) = ('', time + $secs + 5);
    while (time < $end && (length $got < 16 || length $got < 16 + unpack('v', $got))) {
        my $r = '';
        vec($r, fileno $s, 1) = 1;
        next unless select($r, undef, undef, 1) > 0;
        sysread($s, $got, 4096, length $got) or last;
    }
    return length $got > 16 ? substr($got, 16, unpack 'v', $got) : undef;
}

sub ops_read {
    my ($st, $t, $data, $text) = split /\|/, (slurp("$TMP/ops", 16384) || ''), 4;
    return ('', 0, '', '') unless defined $text;
    my $secs = time - $t;
    $st = 'lost' if $st eq 'run' && ($secs > $OPS_MAX || $secs < 0);    # 进程没了
    return ($st, $secs, $data, $text);
}

sub ops_busy { return (ops_read())[0] eq 'run' }

sub ops_state {
    my ($st, $secs, $data, $text) = ops_read();
    return '{"ok":1,"state":' . jstr($st) . qq(,"secs":$secs,"data":) . jstr($data) . ',"text":' . jstr($text) . '}';
}

sub ops_start {
    return fail('已经在搜索了，请等它结束') if ops_busy();
    my $t = time;
    my $note = sub { spew("$TMP/ops", "$_[0]|$t|$_[1]|$_[2]") };
    $note->('run', '', '') or return fail('写不了状态文件');
    my $pid = fork;
    if (!defined $pid) { $note->('fail', '', '路由器没有启动搜索进程'); return fail('路由器没有启动搜索进程') }
    return '{"ok":1}' if $pid;
    setpgrp(0, 0);
    alarm 0;
    $SIG{HUP} = $SIG{PIPE} = 'IGNORE';
    open(STDIN, '<', '/dev/null'); open(STDOUT, '>', '/dev/null'); open(STDERR, '>', '/dev/null');
    my $w = wan_state();
    my ($st, $text) = ('fail', '');
    if ($w && $w->{up} && data_off() !~ /^\{"ok":1/) { $text = '移动数据没有断开，所以没有搜索' }
    else {
        sleep(defined $ENV{ADV_OPS_IDLE} ? $ENV{ADV_OPS_IDLE} : 10) if $w && $w->{up};    # 固件也是断开后再等 10 秒
        my $r = at_long('AT+COPS=?', 300);
        if (defined $r && $r =~ /^\+COPS:\s*(.*?)\s*$/m) { ($st, $text) = ('done', $1) }
        elsif (defined $r) { $r =~ s/\s+/ /g; $text = '模块没有返回运营商列表：' . substr($r, 0, 200) }
        else { $text = '模块没有回应' }
    }
    # 原来开着的数据才恢复；用户本来就开着，所以漫游时也照原样打开
    my $back = !$w || !$w->{up} ? '' : data_on(1) =~ /^\{"ok":1/ ? 1 : 0;
    $note->($st, $back, clean_utf8($text));
    exit 0;
}

# ---------------------------------------------------------------- 自定义 IMEI
# 2333 的自定义 IMEI 页和开机脚本用的是 /etc/zimei：
#   atprobe.pl  经 atserver 发 AT+CGSN=<IMEI>（写 modem）
#   apply.sh    开机时按 imei 文件里的目标值再写一次；值会随 modem 重启丢失
#   imei        最后一次成功写入的目标值
# 这里只调用同一套辅助脚本，值也读写同一个文件，所以 2333 和 2334 可以互相对照。
sub luhn_ok {
    my ($s) = @_;
    my ($sum, $alt) = (0, 0);
    for (my $i = length($s) - 1; $i >= 0; $i--) {
        my $d = substr($s, $i, 1) + 0;
        if ($alt) { $d *= 2; $d -= 9 if $d > 9 }
        $sum += $d;
        $alt = !$alt;
    }
    return ($sum % 10) == 0;
}

sub imei_info {
    my $cur = '';
    my $g = ubus('imei');
    $cur = field($g, 'imei') if $g =~ /^\{"ok":1/;
    my $target = slurp("$ZIMEI/imei", 64);
    $target = '' unless defined $target;
    $target =~ s/\s+//g;
    my $log = slurp($ZLOG, 20000);
    $log = '' unless defined $log;
    $log =~ s/^\s+|\s+$//g;
    return '{"ok":1,"current":' . jstr($cur) . ',"target":' . jstr($target)
        . ',"script":' . (-x "$ZIMEI/apply.sh" ? 1 : 0)
        . ',"probe":' . (-x "$ZIMEI/atprobe.pl" ? 1 : 0)
        . ',"log":' . jstr($log) . '}';
}

sub imei_set {
    my ($imei) = @_;
    $imei = defined $imei ? $imei : '';
    $imei =~ s/^\s+|\s+$//g;
    return fail('IMEI 必须是 15 位数字') unless $imei =~ /^\d{15}$/;
    return fail('Luhn 校验失败：请检查 IMEI 的最后一位校验位') unless luhn_ok($imei);
    return fail('没有安装 IMEI 写入脚本（/etc/zimei/atprobe.pl）') unless -x "$ZIMEI/atprobe.pl";
    my ($out, $rc, $late) = run([$^X, "$ZIMEI/atprobe.pl", $ENV{ADV_AT_SOCK} || '/tmp/AT_SERVER_MSG',
        "AT+CGSN=$imei"], 45, 65536);
    my $reply = $out;
    $reply = $1 if $out =~ /TEXT=(.*)$/s;
    $reply =~ s/<NUL>//g;
    $reply =~ s/\r//g;
    if ($rc || $late || $reply !~ /\bOK\b/) {
        $reply =~ s/^\s+|\s+$//g;
        return fail('modem 写入未确认' . ($late ? '（超时）' : $rc ? "（返回 $rc）" : '') . ': ' . substr($reply, 0, 300));
    }
    spew("$ZIMEI/imei", "$imei\n", 0644) or return fail("无法保存 $ZIMEI/imei");
    run(['uci', 'set', "zwrt_zte_mdm.device_info.imei=$imei"], 10, 4096);
    run(['uci', 'commit', 'zwrt_zte_mdm'], 10, 4096);
    run(['nv', 'set', "imei=$imei"], 10, 4096);
    run(['nv', 'save'], 10, 4096);
    if (open(my $lf, '>>', $ZLOG)) { print $lf "set via web: $imei\n"; close $lf }
    return imei_info();
}

# ---------------------------------------------------------------- 定时任务
my %TASK = (
    reboot      => sub { ubus('reboot') },
    data_on     => sub { for (1 .. 12) { last if defined roaming(); sleep 5 } data_on(0) },    # 没有网络时最多等 1 分钟；漫游时不会打开
    data_off    => sub { data_off() },
    reconnect   => sub { my $r = roaming(); $r ? fail('现在是国际漫游，没有重新拨号') : data_redial() },
    mode        => sub { ubus('set_mode', { net_select => $_[0] }) },
    reset_locks => sub { ubus('reset_locks') },
    wifi_on     => sub { ubus_raw('zwrt_wlan', 'set', $WLAN{all}->(1)) },
    wifi_off    => sub { ubus_raw('zwrt_wlan', 'set', $WLAN{all}->(0)) },
    sh          => sub {
        my $c = pack('H*', $_[0]);
        my ($out, $rc) = run(['/bin/sh', '-c', $c], 300, 4000);
        '{"ok":' . ($rc ? 0 : 1) . ',"rc":' . $rc . ',"data":' . jstr($out) . '}';
    },
);

# 每行：id|启用|HH:MM|星期(0-6 组合)|动作|参数
sub task_ok {
    my ($id, $en, $hm, $dow, $act, $arg) = @_;
    return 0 unless defined $act && $id =~ /^\w{1,16}$/ && $en =~ /^[01]$/;
    return 0 unless $hm =~ /^([01]\d|2[0-3]):[0-5]\d$/ && $dow =~ /^[0-6]{1,7}$/ && $TASK{$act};
    $arg = '' unless defined $arg;
    return $arg =~ /^([0-9a-f]{2}){1,2000}$/ ? 1 : 0 if $act eq 'sh';
    return $arg =~ /^\w{1,20}$/ ? 1 : 0 if $act eq 'mode';
    return $arg eq '' ? 1 : 0;
}

sub task_lines { return grep { length } split /\r?\n/, (slurp("$ETC/tasks", 262144) || '') }

sub task_list {
    my @rows;
    for (task_lines()) {
        my @f = split /\|/, $_, 6;
        next unless task_ok(@f);
        push @rows, '[' . join(',', map { jstr(defined $_ ? $_ : '') } @f[0 .. 5]) . ']';
    }
    return '{"ok":1,"tasks":[' . join(',', @rows) . '],"log":' . jstr(slurp("$TMP/task.log", 20000) || '') . '}';
}

sub task_save {
    my ($text) = @_;
    my @lines = grep { length } split /\r?\n/, $text;
    return '{"ok":0,"error":"最多 50 个任务"}' if @lines > 50;
    for (@lines) {
        my @f = split /\|/, $_, 6;
        return '{"ok":0,"error":' . jstr("任务格式不对：$_") . '}' unless task_ok(@f);
    }
    spew("$ETC/tasks", join('', map { "$_\n" } @lines)) or return '{"ok":0,"error":"写入失败"}';
    return task_list();
}

sub task_run {
    my ($act, $arg) = @_;
    my $res = $TASK{$act} ? $TASK{$act}->($arg) : '{"ok":0,"error":"没有这个动作"}';
    my @t = localtime;
    my $log = "$TMP/task.log";
    rename $log, "$log.1" if (-s $log || 0) > 100_000;
    if (open(my $fh, '>>', $log)) {
        printf $fh "%02d-%02d %02d:%02d %s %s\n", $t[4] + 1, @t[3, 2, 1], $act, substr($res, 0, 500);
        close $fh;
    }
    return $res;
}

sub tick {
    my @t = localtime;
    return if $t[5] < 125;    # 开机还没对时
    my $hm = sprintf('%02d:%02d', $t[2], $t[1]);
    my $stamp = sprintf('%04d%02d%02d%s', $t[5] + 1900, $t[4] + 1, $t[3], $hm);
    for (task_lines()) {
        my ($id, $en, $at, $dow, $act, $arg) = my @f = split /\|/, $_, 6;
        next unless task_ok(@f) && $en && $at eq $hm && index($dow, $t[6]) >= 0;
        next if (slurp("$TMP/ran_$id", 64) || '') eq $stamp;
        spew("$TMP/ran_$id", $stamp);
        task_run($act, $arg);
    }
}

# ---------------------------------------------------------------- 终端
sub term {
    my ($cmd, $cwd, $timeout) = @_;
    return '{"ok":0,"error":"命令为空或过长"}' unless defined $cmd && length $cmd && length($cmd) <= 8000;
    $cwd = '/' unless defined $cwd && $cwd =~ m{^/} && -d $cwd;
    $timeout = 15 unless defined $timeout && $timeout =~ /^\d+$/ && $timeout >= 1 && $timeout <= 120;
    my $mark = 'ADV_END_' . token();
    audit("term $cmd");
    my ($out, $rc, $late) = run(['/bin/sh', '-c', "cd \"\$1\" || exit 1\neval \"\$2\"\nr=\$?\necho; echo $mark \$r \$PWD", 'sh', $cwd, $cmd], $timeout, 262144);
    if ($out =~ s/\n\Q$mark\E (\d+) ([^\n]*)\n?\z//) { ($rc, $cwd) = ($1, $2) }
    return '{"ok":1,"rc":' . $rc . ',"timeout":' . ($late ? 1 : 0) . ',"cwd":' . jstr($cwd) . ',"out":' . jstr($out) . '}';
}

# ---------------------------------------------------------------- 会话与口令
sub password {
    my $p = slurp("$ETC/password", 512);
    return undef unless defined $p;
    $p =~ s/[\r\n]+$//;
    return $p;
}

sub token {
    my $r = '';
    if (open(my $fh, '<', '/dev/urandom')) { binmode $fh; sysread($fh, $r, 16); close $fh }
    die "没有随机源\n" unless length($r) == 16;
    return unpack('H*', $r);
}

sub login {
    my ($pw) = @_;
    my $key = $main::PEER;
    $key =~ s/[^0-9a-fA-F]/_/g;
    my $f = "$TMP/fail_$key";
    my ($n, $since) = split ' ', (slurp($f, 64) || '0 0');
    ($n, $since) = (0, time) if !$since || time - $since > 600;
    return (429, '{"ok":0,"error":"失败次数过多，10 分钟后再试"}') if $n >= 8;
    my $want = password();
    if (!defined $want || $want eq '' || !defined $pw || $pw ne $want) {
        spew($f, ($n + 1) . " $since");
        audit('login failed');
        sleep 1;
        return (403, '{"ok":0,"error":"口令不对"}');
    }
    unlink $f;
    for my $s (ls_dir($TMP, '^s_')) { unlink $s if time - ((stat $s)[9] || 0) > $SESSION_TTL }
    my $t = token();
    spew("$TMP/s_$t", $main::PEER) or return (500, '{"ok":0,"error":"无法写入会话"}');
    audit('login');
    return (200, '{"ok":1,"token":"' . $t . '"}');
}

sub session_ok {
    my ($t) = @_;
    return 0 unless defined $t && $t =~ /^[0-9a-f]{32}$/;
    my $f = "$TMP/s_$t";
    my $m = (stat $f)[9] or return 0;
    if (time - $m > $SESSION_TTL) { unlink $f; return 0 }
    return (slurp($f, 64) || '') eq $main::PEER ? 1 : 0;
}

sub passwd {
    my ($old, $new) = @_;
    return '{"ok":0,"error":"原口令不对"}' unless defined $old && $old eq (defined password() ? password() : '');
    return '{"ok":0,"error":"新口令要 8 到 64 个可见字符"}' unless defined $new && $new =~ /^[\x21-\x7e]{8,64}$/;
    return '{"ok":0,"error":"这个口令太常见"}' if $new =~ /^(password|12345678|admin123|adminadmin)$/i;
    # 保持原文件有没有换行的写法，v1 也读同一个文件
    my $nl = (slurp("$ETC/password", 512) || '') =~ /\n\z/ ? "\n" : '';
    spew("$ETC/password", "$new$nl") or return '{"ok":0,"error":"写入失败"}';
    unlink ls_dir($TMP, '^s_');
    audit('password changed');
    return '{"ok":1}';
}

# ---------------------------------------------------------------- 动作分发
sub act {
    my ($a, $p) = @_;
    if ($a eq 'batch') {
        my @names = grep { $U{$_} && $U{$_}[0] eq 'r' } split /,/, (defined $p->{names} ? $p->{names} : '');
        @names = @names[0 .. 19] if @names > 20;
        return '{"ok":1,"data":{' . join(',', map { jstr($_) . ':' . ubus($_, $p) } @names) . '}}';
    }
    # 搜索时模块只认这一条命令；这时改网络设置，会和它、和随后的数据恢复打架
    return fail('正在搜索运营商，请等它结束再试') if $a =~ /^(?:at|cesq|qci|imei_set|register|register_auto|set_mode|reset_locks|apn_use|apn_mode_set|(?:cell|band|data)_\w+)$/ && ops_busy();
    if ($a eq 'data_on')     { audit('data_on' . ($p->{roam_ok} ? ' roam_ok' : '')); return data_on(($p->{roam_ok} || '') eq '1') }
    if ($a eq 'data_off')    { audit($a); return data_off() }
    if ($a eq 'data_redial') { audit($a); return data_redial() }
    return guard_state() if $a eq 'guard';
    return fail('请用 data_on 或 data_off') if $a eq 'data_set';    # 不让人绕过漫游检查
    if ($a eq 'data_conf' && ($p->{connect_mode} || '') eq '1') {    # 手动改成自动，可能会自己连上
        my $w = wan_state();
        return fail('现在可能是漫游，改成自动拨号会自己连上网。要用数据的话，请先打开移动数据再改') if $w && !$w->{up} && !$w->{connect_mode} && (!defined roaming() || roaming());
    }
    my ($rat, $pci, $ch) = $a =~ /^cell_(nr|lte)$/ ? ($1, map { int($_ || 0) } @$p{"lock_$1_pci", "lock_$1_earfcn"}) : ('', 0, 0);
    return fail('频点不能是 0，这样会锁在一个不存在的小区上') if $pci && !$ch;
    if ($U{$a}) {
        audit("$a " . join(' ', map { "$_=" . substr($p->{$_}, 0, 60) } grep { !/^(action|token|message_body|number)$/ } sort keys %$p))
            if $U{$a}[0] eq 'w';
        my $res = ubus($a, $p);
        if ($res =~ /^\{"ok":1/ && $ch && ($p->{guard} || '') eq '1') {
            guard_start($rat, $pci, $ch) or return fail('小区已锁定，但自动解除没有启动。连不上时请手动解除');
        }
        return $res;
    }
    if ($a eq 'wifi_set') {
        return '{"ok":0,"error":"参数不合法"}' unless $WLAN{ $p->{target} || '' } && defined $p->{on} && $p->{on} =~ /^[01]$/;
        audit("wifi_set $p->{target}=$p->{on}");
        return ubus_raw('zwrt_wlan', 'set', $WLAN{ $p->{target} }->($p->{on}));
    }
    return caps()       if $a eq 'caps';
    return sys_status() if $a eq 'sys';
    return procs()      if $a eq 'procs';
    return ttl_status() if $a eq 'ttl';
    if ($a eq 'ttl_set') {
        return '{"ok":0,"error":"TTL 必须是 1 到 255"}' unless defined $p->{ttl} && $p->{ttl} =~ /^\d{1,3}$/ && $p->{ttl} >= 1 && $p->{ttl} <= 255;
        audit("ttl_set $p->{ttl}");
        return ttl_change('set', int $p->{ttl});
    }
    if ($a eq 'ttl_off') { audit('ttl_off'); return ttl_change('off') }
    return imei_info() if $a eq 'imei_info';
    if ($a eq 'imei_set') { audit('imei_set'); return imei_set($p->{imei}) }
    return ops_state() if $a eq 'op_list';
    if ($a eq 'op_scan') { audit('op_scan'); return ops_start() }
    return at('AT+CESQ') if $a eq 'cesq';    # 界面自动读信号用，不写操作记录
    return at(($p->{rat} || '') eq 'nr' ? 'AT+C5GQOSRDP' : 'AT+CGEQOSRDP') if $a eq 'qci';    # 只读。数据没连上时模块会报错
    if ($a eq 'at')      { audit('at ' . (defined $p->{cmd} ? $p->{cmd} : '')); return at($p->{cmd}) }
    return term($p->{cmd}, $p->{cwd}, $p->{timeout}) if $a eq 'term';
    return task_list() if $a eq 'tasks';
    if ($a eq 'tasks_save') { audit('tasks_save'); return task_save(defined $p->{tasks} ? $p->{tasks} : '') }
    if ($a eq 'task_run') {
        return '{"ok":0,"error":"没有这个动作"}' unless task_ok('x', 1, '00:00', '0', $p->{act} || '', $p->{arg});
        audit("task_run $p->{act}");
        return task_run($p->{act}, $p->{arg});
    }
    return '{"ok":1,"text":' . jstr(slurp("$ETC/boot.sh", 65536) || '') . '}' if $a eq 'boot';
    if ($a eq 'boot_save') {
        my $s = defined $p->{text} ? $p->{text} : '';
        $s =~ s/\r\n/\n/g;
        return '{"ok":0,"error":"脚本过长"}' if length $s > 16384;
        audit('boot_save');
        if ($s =~ /\S/) { spew("$ETC/boot.sh", $s, 0700) or return '{"ok":0,"error":"写入失败"}' }
        else            { unlink "$ETC/boot.sh" }
        return '{"ok":1}';
    }
    if ($a eq 'log') {
        my %cmd = (system => ['logread', '-l', '300'], kernel => ['dmesg']);
        return '{"ok":1,"text":' . jstr(slurp("$TMP/audit.log", 200000) || '') . '}' if ($p->{which} || '') eq 'audit';
        my $c = $cmd{ $p->{which} || '' } or return '{"ok":0,"error":"没有这种日志"}';
        my ($out) = run($c, 10, 262144);
        return '{"ok":1,"text":' . jstr(substr($out, -120000)) . '}' if length $out > 120000;
        return '{"ok":1,"text":' . jstr($out) . '}';
    }
    return passwd($p->{old}, $p->{new}) if $a eq 'passwd';
    if ($a eq 'logout') { unlink "$TMP/s_$p->{token}"; return '{"ok":1}' }
    return '{"ok":0,"error":"没有这个动作"}';
}

# ---------------------------------------------------------------- HTTP
my %REASON = (200 => 'OK', 400 => 'Bad Request', 401 => 'Unauthorized', 403 => 'Forbidden', 404 => 'Not Found',
    405 => 'Method Not Allowed', 413 => 'Payload Too Large', 429 => 'Too Many Requests', 500 => 'Internal Server Error');

sub head {
    my ($code, $type, $len) = @_;
    print "HTTP/1.1 $code $REASON{$code}\r\nContent-Type: $type\r\nContent-Length: $len\r\nConnection: close\r\n"
        . "Cache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\nX-Frame-Options: DENY\r\nReferrer-Policy: no-referrer\r\n"
        . "Content-Security-Policy: default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; img-src data:; font-src data:; form-action 'none'; base-uri 'none'\r\n\r\n";
}

sub reply { my ($code, $body, $type) = @_; head($code, $type || 'application/json; charset=utf-8', length $body); print $body; exit 0 }

sub ip4 { my ($s) = @_; return undef unless defined $s && $s =~ /^(\d+)\.(\d+)\.(\d+)\.(\d+)$/; return ($1 << 24) + ($2 << 16) + ($3 << 8) + $4 }

# 只接受本机，或与监听地址同一网段的来源。
# 不能只判断“是不是私有地址”：蜂窝侧拿到 10.x / 100.64.x 时，同运营商的其他用户也是私有地址。
sub peer_ok {
    my ($peer, $local) = @_;
    return 1 if $peer =~ /^127\./;
    my ($p, $l) = (ip4($peer), ip4($local));
    return 0 unless defined $p && defined $l;
    my $mask = ip4($ENV{ADV_NETMASK} || '255.255.255.0');
    return defined $mask && ($p & $mask) == ($l & $mask) ? 1 : 0;
}

sub serve {
    my $addr = sub { my $v = $ENV{$_[0]}; $v = '' unless defined $v; $v =~ s/^\[?(?:::ffff:)?//i; $v =~ s/\]?(:\d+)?$//; $v };
    $main::PEER = $ENV{TCPREMOTEIP} ? $addr->('TCPREMOTEIP') : $addr->('TCPREMOTEADDR');
    my $local = $ENV{ADV_LAN_IP} || $addr->('TCPLOCALADDR');
    binmode STDIN; binmode STDOUT;
    $SIG{ALRM} = sub { exit 0 };
    alarm 30;
    reply(403, '{"ok":0,"error":"只允许局域网访问"}') unless peer_ok($main::PEER, $local);

    my $buf = '';
    until ($buf =~ /\r?\n\r?\n/) {
        exit 0 if length $buf > 16384;
        sysread(STDIN, $buf, 4096, length $buf) or exit 0;
    }
    my ($h, $body) = $buf =~ /^(.*?)\r?\n\r?\n(.*)$/s;
    my ($method, $path) = $h =~ m{^([A-Z]+) (\S+) HTTP/1\.[01]} or reply(400, '{"ok":0,"error":"请求无效"}');
    my %hd;
    $hd{lc $1} = $2 while $h =~ /^([A-Za-z0-9-]+):[ \t]*([^\r\n]*)/mg;

    # 防 DNS 重绑定：只接受用 IP 访问
    reply(403, '{"ok":0,"error":"请用 IP 地址访问"}') unless ($hd{host} || '') =~ /^\d+\.\d+\.\d+\.\d+(:\d+)?$/;
    if (defined $hd{origin} && $hd{origin} ne "http://$hd{host}") { reply(403, '{"ok":0,"error":"跨站请求被拒绝"}') }

    my ($file, $query) = split /\?/, $path, 2;
    my $len = ($hd{'content-length'} || 0) =~ /^(\d+)$/ ? $1 : 0;

    if ($method eq 'GET' && ($file eq '/' || $file eq '/index.html')) {
        my $page = slurp("$DIR/www/index.html", 2 * 1048576);
        reply(500, '{"ok":0,"error":"缺少页面文件"}') unless defined $page;
        reply(200, $page, 'text/html; charset=utf-8');
    }
    reply(404, '{"ok":0,"error":"没有这个页面"}') unless $file =~ m{^/(api|down|up)$};
    reply(405, '{"ok":0,"error":"只接受 POST"}') unless $method eq 'POST';

    if ($file eq '/up' || $file eq '/down') {    # 内网测速
        reply(401, '{"ok":0,"error":"请先登录"}') unless session_ok($hd{'x-token'});
        if ($file eq '/down') {
            my $mb = ($query || '') =~ /^mb=(\d{1,3})$/ && $1 >= 1 && $1 <= 512 ? $1 : 32;
            head(200, 'application/octet-stream', $mb * 1048576);
            my $block = "\0" x 1048576;
            alarm 60;
            for (1 .. $mb) {
                my $off = 0;
                while ($off < 1048576) { my $n = syswrite(STDOUT, $block, 1048576 - $off, $off) or exit 0; $off += $n }
            }
            exit 0;
        }
        reply(413, '{"ok":0,"error":"过大"}') if $len > 512 * 1048576;
        my $got = length $body;
        alarm 60;
        while ($got < $len) { my $n = sysread(STDIN, my $x, 262144) or exit 0; $got += $n }
        reply(200, '{"ok":1,"bytes":' . $got . '}');
    }

    reply(413, '{"ok":0,"error":"请求过大"}') if $len > $MAX_BODY;
    while (length $body < $len) { sysread(STDIN, $body, $len - length $body, length $body) or exit 0 }
    alarm 0;
    my %p;
    for (split /&/, $body) {
        my ($k, $v) = split /=/, $_, 2;
        for ($k, $v) { $_ = '' unless defined $_; tr/+/ /; s/%([0-9A-Fa-f]{2})/chr hex $1/ge }
        $p{$k} = $v;
    }
    my $a = $p{action} || '';
    reply(login($p{pw})) if $a eq 'login';
    reply(401, '{"ok":0,"error":"请先登录"}') unless session_ok($p{token});
    reply(200, act($a, \%p));
}

if    (@ARGV && $ARGV[0] eq '--tick') { tick() }
elsif (@ARGV && $ARGV[0] eq '--task') { print task_run($ARGV[1] || '', $ARGV[2]), "\n" }
else                                  { serve() }

#!/usr/bin/perl
# 测试用的 atprobe 替身：不真的连 atserver，把命令记在 $FAKE_STATE.atprobe。
# AT+CGSN=<15 位> 会记下新的当前 IMEI；$FAKE_STATE.imei_fail 存在时模拟 modem 拒绝。
use strict; use warnings;
my ($path, $cmd) = @ARGV;
$cmd = '' unless defined $cmd;
my $state = $ENV{FAKE_STATE};
if (open(my $lf, '>>', "$state.atprobe")) { print $lf "$cmd\n"; close $lf }
if (-e "$state.imei_fail") {
  print "TEXT=\r\n+CME ERROR: invalid command\r\n";
  exit 0;
}
if ($cmd =~ /^AT\+CGSN=(\d{15})$/) {
  if (open(my $f, '>', "$state.imei")) { print $f "$1\n"; close $f }
  print "TEXT=\r\nOK\r\n";
  exit 0;
}
print "TEXT=\r\n+CME ERROR: invalid command\r\n";

#!/usr/bin/perl
# 测试用的 v1 替身：只实现文档里写的 login 和 at 两个动作
$| = 1; my $b = '';
until ($b =~ /\r\n\r\n/) { sysread(STDIN, $b, 4096, length $b) or exit }
if ($b =~ /^GET/) { print "HTTP/1.1 200 OK\r\nContent-Length: 7\r\n\r\nv1 page"; exit }
my ($h, $d) = $b =~ /^(.*?)\r\n\r\n(.*)$/s; my ($n) = $h =~ /Content-Length: (\d+)/i;
while (length $d < $n) { sysread(STDIN, $d, 4096, length $d) or last }
my %p = map { my ($k, $v) = split /=/, $_, 2; $v =~ s/%(..)/chr hex $1/ge; ($k, $v) } split /&/, $d;
open(F, '<', "$ENV{ADV_ETC}/password"); my $pw = <F>; chomp $pw; my $j;
if ($p{action} eq 'login' && $p{pw} eq $pw) { open(T, '>', "$ENV{ADV_ETC}/token"); print T "v1tok"; close T; $j = '{"ok":1,"token":"v1tok"}' }
elsif ($p{action} eq 'at' && $p{token} eq 'v1tok') { my $r = $p{cmd} eq 'AT+CESQ' && ($ENV{FAKE_MODE} || '') eq 'roam_zero' ? '+CESQ: 99,99,255,255,20,45\r\n'
    : $p{cmd} eq 'AT+C5GQOSRDP' ? '+C5GQOSRDP: 1,8,0,0,0,0,500000,50000\r\n+C5GQOSRDP: 2,5\r\n' : $p{cmd} eq 'AT+CGEQOSRDP' ? '+CGEQOSRDP: 1,9,0,0,0,0,150000,50000\r\n' : ''; $j = qq({"ok":1,"text":"$p{cmd}\\r\\n${r}OK","raw":"41540d0a"}) }
else { $j = '{"ok":0,"error":"bad token"}' }
print "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: " . length($j) . "\r\n\r\n$j";

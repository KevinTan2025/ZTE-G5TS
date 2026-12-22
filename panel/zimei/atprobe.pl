use strict; use warnings;
my $path = shift @ARGV or die "no path\n";
my $cmd = shift @ARGV or die "no cmd\n";
$cmd .= "\r\n";
my $sock;
socket($sock, 1, 1, 0) or die "socket: $!\n";
my $addr = pack("S", 1) . $path . "\0";
connect($sock, $addr) or die "connect: $!\n";
my $buf = "\0" x 616;
substr($buf,0,2) = pack("v", length($cmd));
substr($buf,0x08,8) = pack("Q<", 1000);
substr($buf,0x10,length($cmd)) = $cmd;
my $sent = syswrite($sock, $buf, 616);
print "SENT=" . (defined $sent ? $sent : -1) . "\n";
my $rin = ''; vec($rin, fileno($sock), 1) = 1;
my $deadline = time() + 35;
my $all = "";
while (time() < $deadline) {
  my $rout = $rin;
  my $n = select($rout, undef, undef, 1);
  next unless $n > 0;
  my $tmp; my $got = sysread($sock, $tmp, 4096);
  last unless $got;
  $all .= $tmp;
  last if length($all) >= 0x10 && length($all) >= 0x10 + unpack("v",$all);
}
printf "RECV_LEN=%d\n", length($all);
print "HEX=" . unpack("H*", substr($all,0,300)) . "\n";
my $rlen = length($all) >= 2 ? unpack("v",$all) : 0;
print "RLEN_FIELD=$rlen\n";
if (length($all) > 0x10) {
  my $txt = substr($all,0x10,$rlen);
  $txt =~ s/\0/<NUL>/g;
  print "TEXT=$txt\n";
}

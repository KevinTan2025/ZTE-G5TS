#!/bin/sh
# Re-apply IMEI after boot because AT+CGSN= value is volatile.
# Target is read from /etc/zimei/imei (written by the G5TS advanced console).
PATH=/usr/sbin:/usr/bin:/sbin:/bin
LOG=/tmp/zimei.log
IMEI=$(tr -cd '0-9' < /etc/zimei/imei 2>/dev/null)
if [ ${#IMEI} -ne 15 ]; then
  echo "invalid /etc/zimei/imei: $IMEI" >> $LOG
  exit 1
fi
i=0
DONE=0
while [ $i -lt 40 ]; do
  i=$((i+1))
  if [ -S /tmp/AT_SERVER_MSG ]; then
    OUT=$(perl /etc/zimei/atprobe.pl /tmp/AT_SERVER_MSG "AT+CGSN=$IMEI" 2>&1)
    if echo "$OUT" | grep -q "OK"; then
      uci set zwrt_zte_mdm.device_info.imei="$IMEI"
      uci commit zwrt_zte_mdm
      nv set imei="$IMEI" >/dev/null 2>&1
      nv save >/dev/null 2>&1
      echo "applied $IMEI at try $i" >> $LOG
      DONE=1
      break
    fi
  fi
  sleep 2
done
[ $DONE -eq 1 ] || echo "failed to apply $IMEI after $i tries" >> $LOG

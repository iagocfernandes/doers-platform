#!/bin/sh
exec socat UNIX-LISTEN:/run/sala/porta.sock,fork,unlink-early,mode=660,max-children=32 \
  EXEC:'/usr/sbin/sshd -i -e -f /etc/ssh/sala.conf'

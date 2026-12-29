#!/bin/sh
# O painel precisa ler e apagar o que a sala entrega; por isso o grupo também pode escrever.
umask 0002
exec socat UNIX-LISTEN:/run/sala/porta.sock,fork,unlink-early,mode=660,max-children=32 \
  EXEC:'/usr/sbin/sshd -i -e -f /etc/ssh/sala.conf'

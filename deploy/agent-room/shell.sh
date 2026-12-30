#!/bin/sh
# O painel precisa ler e apagar o que a sala entrega, então o grupo também escreve. O sshd impõe umask 022.
umask 0002
exec /bin/bash "$@"

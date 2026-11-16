#!/bin/sh
set -eu
iptables -N DOERS-GUSTAVO 2>/dev/null || true
iptables -F DOERS-GUSTAVO
for dest in 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 169.254.0.0/16 127.0.0.0/8 100.64.0.0/10 179.199.142.221/32; do
 iptables -A DOERS-GUSTAVO -d "$dest" -j REJECT
done
iptables -A DOERS-GUSTAVO -j RETURN
iptables -C DOCKER-USER -s 172.31.240.0/24 -j DOERS-GUSTAVO 2>/dev/null || iptables -I DOCKER-USER 1 -s 172.31.240.0/24 -j DOERS-GUSTAVO
iptables -C INPUT -s 172.31.240.0/24 -j REJECT 2>/dev/null || iptables -I INPUT 1 -s 172.31.240.0/24 -j REJECT
for item in /run/doers-gustavo /run/doers-gustavo/control /run/doers-gustavo/office /run/doers-gustavo/provider /run/doers-gustavo/integration; do
 install -d -m 0750 -o 22001 -g 987 "$item"
done

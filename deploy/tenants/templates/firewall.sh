#!/bin/sh
set -eu
iptables -N {chain} 2>/dev/null || true
iptables -F {chain}
for dest in 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 169.254.0.0/16 127.0.0.0/8 100.64.0.0/10 179.199.142.221/32; do
 iptables -A {chain} -d "$dest" -j REJECT
done
iptables -A {chain} -j RETURN
iptables -C DOCKER-USER -s {subnet} -j {chain} 2>/dev/null || iptables -I DOCKER-USER 1 -s {subnet} -j {chain}
iptables -C INPUT -s {subnet} -j REJECT 2>/dev/null || iptables -I INPUT 1 -s {subnet} -j REJECT
for item in {run_dir} {run_dir}/control {run_dir}/office {run_dir}/provider {run_dir}/integration; do
 install -d -m 0750 -o {uid} -g {gid} "$item"
done

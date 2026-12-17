# Janela do marco 4: backup local e cópia externa

Procedimento revisado para o titular aprovar e executar (ou autorizar a
execução). Escrito em 17/12/2026. Nada aqui foi executado no servidor.

**O que muda no servidor:** instala `age` e `rclone`, código em
`/usr/local/lib/doers-backup`, configuração em `/etc/doers-backup`, dados em
`/var/lib/doers-backup` (com os manifestos recentes copiados para `/var/lib/doers-backup-status`, que o monitor lê) e quatro units (`doers-backup.{service,timer}`,
`doers-backup-offsite.{service,timer}`). Nenhum serviço existente é parado,
reiniciado ou reconfigurado.

**Cobertura:** Doers (Steve e serviços do painel), Gustavo, Fazenda do João
e `assistant-pilot` (este vai ser desligado depois, com os dados guardados).
Econtabi fica fora, como decidido. O Supabase é hospedado e não entra aqui
(ver "Fora desta janela").

## Antes da janela (titular, fora do servidor)

1. **Chave de cifra.** No seu computador:
   ```bash
   age-keygen -o doers-backup.key
   ```
   Guarde `doers-backup.key` fora do servidor, em dois lugares (cofre de
   senhas e uma cópia offline). A linha `# public key: age1…` é o
   destinatário. Sem essa chave, nenhum backup externo pode ser lido.
2. **Bucket.** Recomendo Backblaze B2, porque permite uma chave de aplicação
   **sem permissão de apagar**:
   - bucket privado `doers-backups`;
   - regra de ciclo de vida que remove versões com mais de 35 dias;
   - chave restrita ao bucket com `listBuckets, listFiles, readFiles, writeFiles` (sem `deleteFiles`).

   No R2 da Cloudflare, o token de escrita também apaga, o que é pior.
3. **Configuração do rclone** (não passa pelo chat nem pelo Git). Prepare um
   `rclone.conf` com um remoto chamado `doers-offsite`:
   ```ini
   [doers-offsite]
   type = b2
   account = <keyID>
   key = <applicationKey>
   hard_delete = false
   ```

## Na janela

Use um commit da `main` que contenha este procedimento. Troque `COMMIT` pelo
hash. Todos os comandos rodam no `doers-vps`.

### 1. Foto do antes (só leitura)

```bash
for s in steve-gateway doers-control doers-office doers-provider-office doers-gustavo doers-fazenda-routines doers-whatsapp-native-pairing; do systemctl show "$s" -p MainPID -p NRestarts -p ActiveState; done > ~/antes-backup.txt
sudo find /srv/doers /var/lib/doers-whatsapp-native-pairing /var/lib/doers-fazenda-routines \( -name '*-shm' -o -name '*-wal' \) -user root > ~/sidecars-root-antes.txt
df -h / /var/lib
```

### 2. Pacotes e código

```bash
sudo apt-get install -y age rclone
git -C ~/doers-platform fetch origin && git -C ~/doers-platform checkout --detach COMMIT   # ou copie a pasta deploy/backup por scp
sudo install -d -o root -g root -m 0755 /usr/local/lib/doers-backup
sudo install -o root -g root -m 0644 ~/doers-platform/deploy/backup/{backup.py,offsite.py,README.md} /usr/local/lib/doers-backup/
sudo install -d -o root -g root -m 0700 /etc/doers-backup /var/lib/doers-backup
sudo install -d -o root -g root -m 0755 /var/lib/doers-backup-status   # só manifestos, lidos pelo monitor
sudo install -o root -g root -m 0600 ~/doers-platform/deploy/backup/manifests/teste-controlado.json /etc/doers-backup/manifest.json
```

### 3. Plano, sem gravar

```bash
sudo python3 -I /usr/local/lib/doers-backup/backup.py --plan --manifest /etc/doers-backup/manifest.json > ~/plano-backup.json; echo $?
```

Pare aqui se:
- a saída não for `0` (arquivo especial sem exclusão). Acrescente a exclusão
  no manifesto, num PR, e recomece;
- o total de `bytes` for maior que um terço do espaço livre. São 14 cópias
  comprimidas, e pastas grandes demais (mídias, navegadores) precisam de
  exclusão.

Confira também se cada item listou os bancos esperados em `sqlite`.

### 4. Primeiro backup local

```bash
sudo install -o root -g root -m 0644 ~/doers-platform/deploy/backup/doers-backup.{service,timer} /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl start doers-backup.service; systemctl status doers-backup.service --no-pager | head -5
sudo journalctl -u doers-backup.service -n 40 --no-pager
```

Sucesso quando o serviço termina com `status=0/SUCCESS` e o journal mostra
`verificando <STAMP>` e uma linha `sqlite ok` para cada banco.

### 5. Conferir que nada mudou nos serviços

```bash
for s in steve-gateway doers-control doers-office doers-provider-office doers-gustavo doers-fazenda-routines doers-whatsapp-native-pairing; do systemctl show "$s" -p MainPID -p NRestarts -p ActiveState; done | diff ~/antes-backup.txt - && echo servicos-iguais
sudo find /srv/doers /var/lib/doers-whatsapp-native-pairing /var/lib/doers-fazenda-routines \( -name '*-shm' -o -name '*-wal' \) -user root | diff ~/sidecars-root-antes.txt - && echo sem-sidecar-de-root
```

### 6. Cópia externa

```bash
echo 'age1…' | sudo tee /etc/doers-backup/age-recipients.txt >/dev/null   # só a chave pública
sudo install -o root -g root -m 0600 /caminho/do/rclone.conf /etc/doers-backup/rclone.conf
sudo install -o root -g root -m 0644 ~/doers-platform/deploy/backup/doers-backup-offsite.{service,timer} /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl start doers-backup-offsite.service
sudo journalctl -u doers-backup-offsite.service -n 20 --no-pager
sudo ls /var/lib/doers-backup/offsite/
```

### 7. Restauração de verdade, fora do servidor

No seu computador, com a chave privada e uma chave B2 de leitura:

```bash
python3 deploy/backup/offsite.py --rclone-config rclone-leitura.conf fetch \
  --object doers-offsite:doers-backups/vps/<STAMP>.tar.age \
  --identity doers-backup.key --into ~/restauracao-doers
```

Sucesso quando termina com `restauração verificada <STAMP>`. Este é o
critério de pronto do marco 4. Depois, apague `~/restauracao-doers`: há
credenciais nos homes Hermes.

### 8. Ligar os horários

```bash
sudo systemctl enable --now doers-backup.timer doers-backup-offsite.timer
systemctl list-timers 'doers-backup*' --no-pager
```

## Como desfazer

```bash
sudo systemctl disable --now doers-backup.timer doers-backup-offsite.timer
sudo rm /etc/systemd/system/doers-backup{,-offsite}.{service,timer}
sudo systemctl daemon-reload
```

Os dados ficam em `/var/lib/doers-backup` até alguém apagar de propósito.
Nenhum outro serviço foi alterado.

## Fora desta janela

- **Supabase.** É hospedado. Confirme no painel do Supabase qual backup o
  plano atual oferece. Um `pg_dump` próprio fica para depois do teste
  controlado.
- **Alertas de falha.** Ficam com o monitor do marco 5.
- **Desligar o `assistant-pilot`.** Faz parte do marco 8, depois de existir
  uma restauração verificada que inclua os dados dele.

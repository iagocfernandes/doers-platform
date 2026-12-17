# Monitor operacional do Doers

O timer verifica o painel, as units systemd, os containers dos tenants, a
idade do último backup, o deployer, o disco e o TLS a cada cinco minutos.
A configuração padrão registra alertas e resoluções no journal.

## Instalação

1. Crie a conta de sistema `doers-monitor` com grupo próprio e sem
   shell interativo. Instale o código com Python 3.12 em
   `/usr/local/lib/doers-monitor` e copie as duas units para
   `/etc/systemd/system/`. Mantenha o código, as units e seus diretórios de
   instalação sob controle do administrador.
2. Crie `/etc/doers/monitor.json` como `root:root`, modo `0600`. Use o exemplo
   abaixo e mantenha `/etc/doers` sob controle do administrador. Use
   `--config` na unit se o arquivo estiver em outro caminho.
3. Conceda à conta do monitor travessia dos diretórios e leitura do
   `status.json` do deployer. Preserve essas permissões a cada publicação
   atômica do status. Conceda leitura dos manifestos conforme a seção de
   backups. Mantenha a conta fora do grupo Docker. Para tenants configurados,
   a unit precisa do cliente em `/usr/bin/docker` e do daemon local em
   `/run/docker.sock` na etapa inicial.
4. Depois de revisar os caminhos e permissões da instalação, habilite o timer
   e confira a próxima execução.

   ```sh
   systemctl daemon-reload
   systemctl enable --now doers-monitor.timer
   systemctl list-timers doers-monitor.timer
   journalctl -u doers-monitor.service -o cat
   ```

A unit usa `DynamicUser=no` e `ProtectSystem=strict`. O prefixo `!` permite
ler a configuração e a URL privada e consultar a saúde dos containers via
`docker inspect` antes de reduzir privilégios. A cada execução, apenas o
resultado dessa consulta segue em memória. O `--run-as doers-monitor`
troca o usuário antes das demais verificações e do envio. O systemd cria o diretório de
estado gravável com `StateDirectory=doers-monitor` e modo `0700`. O
monitor atualiza `/var/lib/doers-monitor/state.json` por substituição atômica.
[Documentação do systemd sobre execução de serviços](https://www.freedesktop.org/software/systemd/man/latest/systemd.service.html)

## Configuração

Exemplo de `/etc/doers/monitor.json` com valores fictícios.

```json
{
  "health_url": "http://127.0.0.1:8080/api/health",
  "health_host_header": "panel.example.invalid",
  "platform_services": [
    "doers-control-example.service",
    "doers-office-example.service"
  ],
  "tenants": ["acme-example"],
  "backup_destination": "/var/lib/doers-example/backups",
  "backup_max_age_hours": 26,
  "deployer_status": "/srv/doers-example/deployer/status.json",
  "disk_paths": ["/srv/doers-example", "/var/lib/doers-example"],
  "disk_min_free_percent": 10,
  "tls_host": "panel.example.invalid",
  "tls_min_days": 14,
  "notify": {"kind": "journal"}
}
```

O slug `acme-example` identifica a unit `doers-acme-example.service` e o
container `doers-acme-example-runtime`. O cabeçalho `health_host_header`
aceita `null`. Quando omitidas, as listas ficam vazias. Os limites padrão são
26 horas para backups, 10% para disco e 14 dias para TLS. Chaves desconhecidas
invalidam o arquivo. `tls_host` é consultado na porta 443 com validação da cadeia
e do nome do certificado.

### Leitura dos backups

O produtor exige modo `0700` no destino. Uma ACL que conceda acesso efetivo
a outro usuário altera os bits de grupo do modo e impede a próxima criação
de backup. [Documentação sobre ACLs e bits de permissão](https://man7.org/linux/man-pages/man5/acl.5.html)

- **Instalação nova com conta compartilhada.** Configure as duas units com
  a mesma conta dedicada e use essa conta como proprietária do destino
  `0700`. A conta terá acesso aos artefatos. A árvore fica somente leitura
  dentro da unit do monitor por causa de `ProtectSystem=strict`.
- **Instalação com contas separadas.** Faça a conta responsável pelo backup
  publicar uma árvore legível pelo monitor contendo apenas
  `YYYYMMDDTHHMMSS.ffffffZ/manifest.json` de backups publicados. Configure
  `backup_destination` com o caminho dessa árvore. A rotina de exportação
  é uma etapa de instalação separada. Mantenha o destino original privado.

A verificação usa o carimbo da pasta e os metadados do manifesto
`doers-local-backup-v1`. A verificação dos artefatos, hashes e restauração é
feita com `backup.py --verify` no destino privado.

## Webhook opcional

O padrão `{"kind": "journal"}` imprime uma linha JSON por evento no stdout.
Para habilitar o envio, grave a URL num arquivo privado fora do Git, com
modo `0600`. Use `root:root` na instalação de exemplo e HTTPS para um endpoint
remoto. Atualize o campo `notify` na configuração do host.

```json
"notify": {
  "kind": "webhook",
  "url_file": "/etc/doers/monitor-webhook.url"
}
```

O POST usa JSON genérico. Para Slack ou Telegram, aponte a URL para um
adaptador autorizado que converta o evento ao formato do canal.

```json
{"host":"example-monitor","check":"panel_health","state":"alert","code":"panel_http_status","since":"2026-12-09T02:15:00Z"}
```

Cada envio tem até três tentativas com timeout de 10 segundos. Se falhar,
o journal recebe o evento `notify_failed` com os dados do alerta e sem a URL.
O monitor avisa na abertura e na resolução. Um alerta que segue aberto pode
gerar lembrete após seis horas. `rolled_back` gera um aviso por ocorrência
identificada por `commit` e `updated_at`, sem lembrete, e segue em alerta até
o deployer voltar a um estado saudável.

## Resposta aos alertas

| ID | Condição saudável | Ação no alerta |
| --- | --- | --- |
| `panel_health` | HTTP 200 com `control_protocol.compatible` igual a `true` ou `null`. | Confira a rota, o painel e a compatibilidade com o broker se houver um configurado. |
| `unit_active:<unit>` | Unit da plataforma ou do tenant ativa. | Inspecione o status e o journal da unit indicada e confira suas dependências. |
| `tenant_container_health:<slug>` | O container do tenant retorna `healthy`. | Confira a disponibilidade do Docker e o healthcheck do container do slug indicado. |
| `backup_fresh` | Há manifesto válido com idade inferior ao limite. | Confira a execução do timer de backup, o destino, o espaço e a leitura dos manifestos. |
| `deployer` | Estado `idle`, `running` ou `published`. | Confira se o status é legível. Em `rejected`, `rolled_back` ou `failed_needs_operator`, revise o código de motivo no arquivo e siga o procedimento do deployer. |
| `disk_free:<hash>` | O espaço disponível ao usuário cobre o percentual mínimo. | Confira os volumes em `disk_paths` e recupere espaço conforme a retenção aprovada ou expanda o volume. |
| `tls_expiry` | Certificado válido com pelo menos o número mínimo de dias restantes. | Confira conectividade, cadeia, nome e validade. Renove o certificado se estiver perto de vencer. |

O ID de disco usa os primeiros 16 caracteres do SHA-256 do caminho
configurado após normalização por `pathlib.Path`. O caminho fica fora do
evento.

## Saída e testes

O código `0` indica saúde e `1` indica pelo menos um alerta aberto. A unit
aceita ambos com `SuccessExitStatus=1`. O código `2` indica erro de
configuração, identidade ou estado local.

Os testes usam dublês de comandos, HTTP, TLS, relógio e envio.

```sh
python3 -m unittest discover -s deploy/monitor -p 'test_*.py' -v
```

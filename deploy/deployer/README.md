# Deployer da plataforma Doers

Este diretório contém o worker root e as units de exemplo para publicar uma
release verificada. O fluxo é deliberadamente separado do CI: o workflow gera
o manifesto e a identidade restrita do servidor apenas deposita o pedido; o
administrador instala e habilita o worker no host.

O worker deve ser instalado como:

```
/usr/local/libexec/doers-deployer.py
```

e executado pela unit com `/usr/bin/python3 -I` e
`--config /etc/doers/deployer.json`. Não execute os comandos deste documento
neste checkout: são o procedimento do administrador do servidor.

## Instalação root

Antes de habilitar o novo fluxo, o administrador deve desativar a unit `.path`
do publicador legado (e somente essa unit), verificar que ela está inativa e
preservar seu código e seus backups. Não apague o publicador legado. Depois:

1. Criar o grupo e a árvore protegida:

   ```sh
   groupadd --system doers-deploy                 # se ainda não existir
   install -d -o root -g root -m 0755 /srv/doers/platform
   install -d -o root -g root -m 0755 /srv/doers/platform/releases
   install -d -o root -g root -m 0755 /srv/doers/platform/deployer
   install -d -o root -g doers-deploy -m 3770 /srv/doers/platform/deployer/requests
   install -d -o root -g root -m 0755 /srv/doers/platform/deployer/mirror.git
   install -d -o root -g root -m 0700 /srv/doers/platform/deployer/private
   ```

   `platform`, `releases` e `deployer` são root-owned e não graváveis pela
   identidade `doers-deploy`. `requests/` é `root:doers-deploy` em modo 3770:
   setgid conserva o grupo, sticky impede que um remetente remova o pedido de
   outro e não há acesso para os demais usuários. O worker cria e mantém
   `deployer/private/` em modo 0700. O `status.json` é escrito atomicamente,
   fica `root:root` em modo 0644 e nunca deve conter conteúdo de cliente,
   tokens ou segredos.

2. Instalar o worker root-owned e as units em `/etc/systemd/system/`:

   ```sh
   install -o root -g root -m 0755 deployer.py /usr/local/libexec/doers-deployer.py
   install -o root -g root -m 0644 doers-deployer.path /etc/systemd/system/
   install -o root -g root -m 0644 doers-deployer.service /etc/systemd/system/
   install -o root -g root -m 0644 doers-deployer.timer /etc/systemd/system/
   ```

   A unit é `Type=oneshot`, sempre root e processa no máximo um pedido por
   ativação. O `.path` observa apenas mudanças em `requests/`; não há
   `DirectoryNotEmpty=`. O timer periódico de aproximadamente 30 segundos
   cobre pedidos persistidos após reboot, ACKs e pendências privadas. O
   serviço precisa acessar os sockets do Docker e do systemd, o SQLite
   privado em modo somente leitura e a rede para SSH, GHCR e healthcheck.
   Se mudar os caminhos do exemplo, ajuste também as units e os caminhos
   permitidos pela sandbox do systemd.

3. Criar `/etc/doers/deployer.json` com propriedade `root:root` e modo 0600.
   O worker recusa qualquer outra propriedade, modo ou chave desconhecida. Use
   os caminhos reais do host, seguindo o formato do contrato:

   ```json
   {
     "platform_root": "/srv/doers/platform",
     "git_mirror": "/srv/doers/platform/deployer/mirror.git",
     "branch": "main",
     "image_repository": "ghcr.io/owner/repository",
     "compose_file": "/srv/doers/platform/compose.yml",
     "compose_service": "panel",
     "services": ["doers-control.service", "doers-office.service"],
     "protected_services": ["steve-gateway.service"],
     "health_url": "https://doers.example.invalid/api/health",
     "health_host_header": null,
     "office_db": "/srv/doers/platform/office/office.sqlite",
     "keep_releases": 5
   }
   ```

   O arquivo real pode conter mais serviços da instalação, mas deve manter
   exatamente as chaves aceitas pelo contrato. A configuração não substitui
   a validação: o commit, os hashes, o protocolo, o digest e o label da
   imagem são conferidos contra o mirror e o Docker local.
   Use os nomes canônicos das units. Confira também as dependências do
   systemd para que o restart de `services` preserve `protected_services`.

4. Preparar o mirror bare como root. O mirror deve ter `origin` e o próprio
   `core.sshCommand`, sem depender do ambiente da identidade restrita. A chave
   privada deve ficar em arquivo root-only, somente leitura para o processo,
   e o `known_hosts` deve ser fixado; não use `StrictHostKeyChecking=no`.
   Exemplo de configuração (substitua os caminhos e o host):

   ```sh
   git init --bare /srv/doers/platform/deployer/mirror.git
   git -C /srv/doers/platform/deployer/mirror.git remote add origin git@github.com:owner/repository.git
   git -C /srv/doers/platform/deployer/mirror.git config core.sshCommand \
     'ssh -i /srv/doers/platform/deployer/private/git-deploy-key -o BatchMode=yes -o IdentitiesOnly=yes -o UserKnownHostsFile=/srv/doers/platform/deployer/private/known_hosts -o StrictHostKeyChecking=yes'
   ```

   A chave do mirror permite somente leitura (por exemplo, modo 0400). Ela e `known_hosts` ficam fora
   do Git e não são enviados ao chat, a logs ou a pedidos.

5. Configurar o Docker do root para o GHCR. O arquivo de configuração privado
   do Docker deve ser root-owned e 0600 (a unit usa `DOCKER_CONFIG=/root/.docker`)
   e o token deve ter somente leitura de pacotes. Faça o login interativamente
   como root no servidor, sem colocar o token em shell history, Git, manifesto
   ou saída do worker:

   ```sh
   docker login ghcr.io
   ```

   O worker executa pull pelo digest e confirma
   `org.opencontainers.image.revision` antes de trocar qualquer versão.

6. Após a migração do `app`, recarregar e habilitar os dois disparos:

   ```sh
   systemctl daemon-reload
   systemctl enable --now doers-deployer.path doers-deployer.timer
   ```

   O CI não prova instalação ou publicação. Após instalar, confirme a saúde
   manualmente, leia o `status.json` e só então aceite pedidos.

## Migração única do `app`

O deployer recusa a primeira execução quando
`/srv/doers/platform/app` é um diretório comum (`app_not_symlink`). Isso evita
que uma publicação substitua uma instalação que o administrador ainda não
identificou.

Na janela de manutenção, drene o Office. Identifique o SHA da versão ativa
no mirror e confira que os arquivos implantados correspondem a essa versão.
Mova o diretório `app` para `releases/<SHA>`, com destino ainda inexistente
e no mesmo filesystem. Prepare um link temporário no diretório da plataforma
e mova-o para o nome `app`. A migração tem um intervalo entre os dois
movimentos, pois o diretório original precisa sair do caminho. As trocas
seguintes, entre links, são atômicas. O compose persistente fica em:

```
/srv/doers/platform/compose.yml
```

Esse arquivo deve ser um YAML simples em bloco, como
`deploy/compose.platform.yml`: o serviço do painel deve ter uma única linha
`image:`, que o worker regrava por arquivo temporário + `rename`. Não coloque o
compose dentro de `app` nem use YAML gerado ou múltiplas ocorrências de
`image:` para o serviço publicado.

Depois da migração, confirme que `app` é link para `releases/<SHA>`, que a
release anterior está preservada e que configuração, bancos, sockets e mídia
continuam fora dela. Só então habilite as units novas.

## Envio de um pedido

A identidade restrita precisa apenas pertencer ao grupo `doers-deploy` e
gravar em `requests/`; ela não tem root, sudo, Docker, acesso de escrita ao
mirror, releases, compose ou código do worker. O pedido é o `release.json`
gerado para o commit, com nome exato `<commit>.json` (40 hex minúsculos).

Escreva primeiro um arquivo completo e depois faça um rename no mesmo
diretório. O arquivo final deve ser regular, não symlink, ter no máximo 8 MiB
e modo 0644 ou 0640 com grupo `doers-deploy` para que root possa lê-lo:

Com `commit` definido para o SHA do artefato, execute:

```sh
requests=/srv/doers/platform/deployer/requests
request_tmp=$(mktemp "$requests/.request.XXXXXXXX")
cat release.json > "$request_tmp" &&
  chmod 0640 "$request_tmp" &&
  mv -T -- "$request_tmp" "$requests/$commit.json"
```

Não edite um pedido já observado pelo worker. O formato, as chaves, o commit,
os arquivos, o protocolo e a imagem são validados novamente; depositar um
JSON não autoriza comandos no servidor.

O worker move o pedido por `rename` para uma área privada antes de processá-lo.
A validação usa uma leitura limitada desse arquivo e confere os dados
contra o mirror e a imagem. Há lock no estado e uma ativação processa
somente um pedido.

## Drenagem e a janela de admissão

Antes da troca, o worker consulta o SQLite de Office em modo somente leitura e
recusa avançar enquanto houver `office_runs` ou
`office_work_executions` não terminais. O resultado é `state: idle` com
`reason: busy_retry`; o pedido continua pendente na área privada e o timer o
revê a cada aproximadamente 30 segundos. Nunca interrompa um trabalho para
publicar.

O worker repete a consulta antes dos restarts, inclusive no rollback quando
serviços já foram acionados. Ainda existe uma janela entre a leitura e o
restart. O procedimento operacional deve bloquear novas entradas de Office
até a conclusão da publicação. Se surgir trabalho antes de um rollback que
precisaria reiniciar serviços, o worker pede intervenção do operador.

O worker também registra o `MainPID` dos `protected_services` antes e depois.
Eles devem continuar `active` com o mesmo PID; o worker nunca reinicia essas
units. Apenas as `services` configuradas são reiniciadas, na ordem indicada,
e o painel é atualizado depois com `docker compose up -d --no-deps`.

## Estados e intervenção

O arquivo `/srv/doers/platform/deployer/status.json` é atômico, legível pelo
monitor e não contém segredos:

| Estado | Significado e ação |
| --- | --- |
| `idle` | Sem troca ativa. `busy_retry` significa que o pedido ficou pendente; preserve a drenagem e aguarde o timer. |
| `running` | A release está sendo trocada. Não reinicie manualmente serviços ou o deployer. |
| `published` | Link, compose, serviços e healthcheck confirmam a release. Leia o SHA e o protocolo antes de anunciar a publicação. |
| `rejected` | A verificação falhou antes da troca; corrija o manifesto, mirror ou imagem e envie um pedido válido. Nada deveria ter mudado. |
| `rolled_back` | Uma falha depois da troca foi revertida e o healthcheck antigo passou; investigue o `reason` antes de reenviar. |
| `failed_needs_operator` | Rollback ou healthcheck falhou. Pare novos pedidos, repare e confirme a saúde manualmente. |

Em `failed_needs_operator`, a falha pode deixar app, compose e serviços em
versões divergentes. O worker bloqueia novos pedidos. Uma interrupção com
`running` também vai para esse estado na próxima ativação. O arquivo privado
`deployer/private/rollback.json` registra o destino anterior do link,
a linha original de imagem e o protocolo esperado para conferência.
Depois de reparar e confirmar manualmente a saúde, o administrador cria
um arquivo regular `root:root` em modo 0600:

```
/srv/doers/platform/deployer/ack-<commit>
```

O worker consome esse ACK. O ACK não repete automaticamente o pedido fatal:
depois da confirmação, reenvie o mesmo `release.json` para tentar novamente.
Não crie ACK para contornar uma falha sem confirmar o estado de todas as
units, do compose, do link `app` e do endpoint de health.

Reenviar um commit já publicado é idempotente: o worker apenas confirma a
saúde e não reinicia serviços. O descarte de releases antigas respeita
`keep_releases` e nunca remove a atual nem a anterior.

## Verificação local

Os testes do worker devem usar runner falso e filesystem temporário. Este
checkout não é prova de publicação, e nenhuma verificação deve executar
`docker`, `systemctl`, Git de rede ou HTTP real fora de um runner injetado.

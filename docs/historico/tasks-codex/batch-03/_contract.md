# Lote 3 — contrato comum do pipeline de deploy e dos alertas

Este arquivo não é uma tarefa. As tarefas do lote 3 rodam em paralelo e usam
os formatos abaixo. Nenhuma tarefa pode mudá-los; se um formato não servir,
descreva o problema no relatório.

## Fluxo

1. **CI** (`.github/workflows/ci.yml`, já existe) valida o commit.
2. **Release** (`.github/workflows/release.yml`, tarefa `release-workflow`):
   - roda só no `main` e só depois de o CI daquele commit passar;
   - constrói a imagem do painel e publica no GHCR, identificada pelo digest;
   - gera o `release.json` com `deploy/release/build_release.py` (tarefa
     `release-manifest`) e o anexa como artefato do workflow.
   - O GitHub **não** recebe nenhuma credencial do servidor.
3. **Pedido de deploy:** uma identidade restrita no servidor (grupo
   `doers-deploy`, sem root, sem sudo e sem Docker) grava o `release.json` em
   `/srv/doers/platform/deployer/requests/<commit>.json`.
4. **Deployer** (`deploy/deployer/`, tarefa `platform-deployer`): instalado
   pelo administrador como root e disparado por uma unit systemd path. Ele:
   - não confia no pedido: confere o commit no espelho Git local e o manifesto
     de arquivos;
   - baixa a imagem por digest e confere o label de revisão;
   - verifica que não há trabalho em andamento;
   - troca a versão;
   - faz o healthcheck;
   - faz rollback automático se algo falhar.
5. **Monitor** (`deploy/monitor/`, tarefa `platform-monitor`): um timer
   systemd verifica a saúde da plataforma, dos tenants, dos backups e do
   deployer, e só alerta em mudança de estado.

## `release.json` (formato `doers-release-v1`)

```json
{
  "format": "doers-release-v1",
  "commit": "<40 hex minúsculos>",
  "created_at": "<UTC, YYYY-MM-DDTHH:MM:SSZ>",
  "control_protocol": 1,
  "panel_image": "ghcr.io/<owner>/<repo>@sha256:<64 hex>",
  "files": {"backend/app.py": "<sha256 hex>", "...": "..."}
}
```

- `files` cobre todos os arquivos rastreados pelo Git no commit dentro de
  `backend/`, `dist/` e `deploy/`, com caminhos POSIX relativos e ordenados. A
  lista é a mesma de `git archive <commit> backend dist deploy`. Ficam de fora
  links simbólicos e submódulos; se houver algum, a geração falha.
- `control_protocol` é o valor de `CONTROL_PROTOCOL` lido de
  `backend/service_protocol.py` **no commit**. O texto do arquivo é analisado
  com `ast`; o arquivo nunca é importado nem executado.
- `panel_image` é obrigatório e precisa ter digest. Uma tag sem digest é
  recusada.
- Chaves desconhecidas são recusadas. O JSON é gravado com `sort_keys=True`,
  `indent=2` e `\n` no final.
- O release **descreve** a versão: ele nunca decide quais comandos, serviços
  ou caminhos o host usa. Isso fica na configuração do host.

## Configuração do host do deployer: `/etc/doers/deployer.json`

Arquivo privado, de propriedade do root, modo 0600 e fora do Git. O deployer
recusa o arquivo se ele não for root:root 0600.

```json
{
  "platform_root": "/srv/doers/platform",
  "git_mirror": "/srv/doers/platform/deployer/mirror.git",
  "branch": "main",
  "image_repository": "ghcr.io/<owner>/<repo>",
  "compose_file": "/srv/doers/platform/compose.yml",
  "compose_service": "panel",
  "services": ["doers-control.service", "doers-office.service", "doers-provider-joao.service", "doers-provider-office.service"],
  "protected_services": ["steve-gateway.service"],
  "health_url": "https://doers.example.invalid/api/health",
  "health_host_header": null,
  "office_db": "/srv/doers/platform/office/office.sqlite",
  "keep_releases": 5
}
```

Os valores reais ficam no servidor. Os testes usam caminhos temporários.

## Estado do deployer: `/srv/doers/platform/deployer/status.json`

Gravado de forma atômica (arquivo temporário + `rename`) e legível pelo
monitor:

```json
{
  "format": "doers-deployer-status-v1",
  "state": "idle | running | published | rolled_back | failed_needs_operator | rejected",
  "commit": "<40 hex | null>",
  "previous_commit": "<40 hex | null>",
  "panel_image": "<ref@sha256 | null>",
  "reason": "<código curto, sem dados de cliente | null>",
  "updated_at": "<UTC Z>"
}
```

## Estado do monitor: `/var/lib/doers-monitor/state.json`

O formato pertence à tarefa `platform-monitor`. Só o monitor lê e grava esse
arquivo.

## Regras do lote

- Nenhum código do lote roda `docker`, `systemctl`, `git` de rede ou HTTP de
  verdade nos testes. Toda execução passa por um *runner* injetável, e os
  testes usam dublês.
- Nada de segredos no Git. O token de leitura do GHCR, a chave de deploy do
  espelho Git e a URL do webhook de alerta ficam em arquivos privados no
  servidor, referenciados pela configuração do host.
- Saídas e logs não podem conter conteúdo de cliente nem segredos.
- Python 3.12, somente a biblioteca padrão (há PyYAML disponível só nos testes).

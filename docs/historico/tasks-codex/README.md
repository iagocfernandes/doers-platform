# Delegação de desenvolvimento para o Codex

Fluxo para planejar com o Claude e executar com vários agentes do Codex em paralelo.

1. **Planejar (Claude):** cada tarefa vira um arquivo em `tasks/<lote>/<id>.md`, com
   escopo de arquivos, verificações e critérios de aceite. Tarefas do mesmo lote não
   podem tocar os mesmos arquivos; o orquestrador recusa o lote se os escopos se
   sobrepõem.
2. **Executar (Codex, no Mac):** o orquestrador cria um worktree e um branch
   `codex/<id>` por tarefa a partir da mesma base e roda `codex exec` em paralelo,
   com sandbox `workspace-write` (sem rede). O Codex não faz commit: o
   orquestrador commita depois, com o relatório do Codex na mensagem.
3. **Revisar (Claude):** os branches enviados são lidos, testados com a suíte
   completa e viram PRs em rascunho. Nada vai para `main` nem para produção sem
   revisão e sem pedido explícito.

## Rodar um lote

No checkout do repositório no Mac, com a base atualizada:

```sh
export CODEX_BIN=/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex
node scripts/codex-fanout.mjs --dry-run tasks/batch-01/[!_]*.md
mkdir -p .codex-runs && nohup node scripts/codex-fanout.mjs -j 3 --push \
  --codex-arg -m --codex-arg gpt-6.2-sol \
  --codex-arg -c --codex-arg model_reasoning_effort=high \
  tasks/batch-01/[!_]*.md > .codex-runs/batch-01.out 2>&1 &
```

- Arquivos que começam com `_` (por exemplo `_contract.md`) são contexto
  comum do lote, não tarefas: o padrão `[!_]*.md` os deixa de fora.
- `CODEX_BIN`: use o Codex que vem com o app do ChatGPT. O CLI instalado à parte
  pode estar defasado e recusar o modelo da conta (`model_not_found`).
- Os agentes rodam com `--ignore-user-config`: não herdam servidores MCP nem
  ajustes pessoais do `~/.codex/config.toml`. Por isso o modelo e o esforço de
  raciocínio vão explícitos.
- `nohup … &` mantém o lote rodando mesmo que o terminal ou a sessão que o
  disparou feche. Acompanhe por `.codex-runs/<data>/<id>.log`.

- `--dry-run` valida o lote e mostra os prompts sem rodar nada.
- `-j N` define quantos agentes rodam ao mesmo tempo (padrão 3, máximo 12).
- `--base REF` muda o ponto de partida (padrão: o commit atual).
- `--push` envia só os branches com status `ok`.
- `--codex-arg ARG` repassa uma opção ao `codex exec` (por exemplo `-m`).

Logs, relatórios e `summary.json` ficam em `.codex-runs/<data>/` (fora do Git).
Os worktrees ficam em `../<repo>-codex-worktrees/<id>`.

| Status | Significado |
| --- | --- |
| `ok` | Mudou só arquivos do escopo; commit feito (e enviado, com `--push`) |
| `outside_scope` | Mudou arquivo fora do escopo; commit local, sem push |
| `no_changes` | O Codex terminou sem alterar nada |
| `codex_failed` | O Codex saiu com erro; o que ele deixou foi commitado localmente para análise |
| `push_failed` | O commit existe, o push falhou |

Para repetir uma tarefa, remova antes o worktree e o branch dela
(`git worktree remove …` e `git branch -D codex/<id>`).

## Formato de uma tarefa

Veja `docs/historico/tasks-codex/_template.md`. O cabeçalho aceita só `id`, `title`, `branch`
(opcional), `scope` e `checks`. Um item de `scope` terminado em `/` cobre a pasta
inteira; os demais são caminhos exatos.

## Regras

- O prompt de toda tarefa manda ler `AGENTS.md` e `ARQUITETURA.md`.
- O Codex não recebe segredos, não faz deploy, não reinicia serviços e não envia
  mensagens externas.
- Uma tarefa só é considerada pronta depois da revisão do Claude com a suíte
  completa (`npm run check`, `check:office3d`, `check-agent-context`, DOM e
  Python), não pelo relatório do próprio Codex.

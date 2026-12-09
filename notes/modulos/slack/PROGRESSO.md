# Progresso de Comunicação

## Rodada 01 · Navegação

Branch `codex/modulos-slack`, base `1a5152934164dd83a800127b091e7a81c05f2926`. O checkout tem a especificação e os três relatórios da base. `notes/modulos/base/ESTADO.md` ainda está ausente. A rodada segue a onda 01 de [ROTEIRO.md](ROTEIRO.md), com **S-001–S-009 comprovados na fixture** e **S-376 parcial**.

### Implementado

1. **Entrada e destinos.** O shell expõe Comunicação no piloto e monta links profundos sem trocar a sessão ou o perfil selecionado. Início reúne canais, diretas e atalhos. A navegação traz Diretas, Atividade e Mais. Criar abre uma mensagem para um destinatário sintético elegível.
2. **Conversa.** Cabeçalho, membros, menu, abas, histórico, menção e divisor de novas mensagens. Os eventos do histórico preservam o primeiro item visível e seu deslocamento. Localizador por Ctrl/⌘+K e por toque, com foco restaurado ao fechar. Conversa e thread têm editores e rolagem próprios.
3. **Fixture ponta a ponta.** O servidor loopback usa o mesmo gate do painel e dados descartáveis. Publicação textual, reply e reações passam por comandos versionados. A entrada de agente da fixture usa o mesmo executor sintético. Identidade, autorização, revisão, idempotência e auditoria são verificadas sob o lock do estado em memória.
4. **Limite do painel.** A rota autenticada valida empresa e piloto. Responde 404 fora do piloto e 503 enquanto falta o transporte privado. O frontend cancela projeções antigas, limpa o contexto revogado e preserva o rascunho da sessão no 503. A navegação sintética vive em memória por empresa e ator até sair da sessão. É uma escolha desta onda, compatível com as ondas de persistência posteriores.

A interface usa tipografia do sistema e ícones próprios já presentes em `dist/ui.js`. O layout separa destinos e busca na barra de 48 px. A conversa, a lateral de 264 px e a thread de 380 px formam painéis independentes em desktop largo. No celular, a barra de destinos fica no rodapé e uma ação de 44 px abre o menu de mensagem. As medidas foram conferidas frente a [UX.md](UX.md#medidas-e-tokens). A revisão das imagens levou à redução dos controles repetidos nas mensagens e ao ajuste da abertura no divisor de não lidas.

### Comprovado

| Verificação | Resultado |
| --- | --- |
| `npm run check`, `npm run check:office3d` e `node scripts/check-agent-context.mjs` | Passaram |
| `node --test tests/*.test.mjs` | 87 passaram com jsdom 31.0.1 do lockfile, incluindo [três casos do módulo](../../../tests/communication.dom.test.mjs). Cobrem foco, IME, rascunho, troca de organização, 503, retry e descarte após 404. |
| `.venv/bin/python -m unittest discover -s backend -t . -p 'test_*.py'` | 831 executados, 828 passaram e 3 skips preexistentes. A [API do painel](../../../backend/test_platform.py) verifica sessão, membership, allowlist e fallback fechado. |
| `.venv/bin/python -m unittest scripts.test_communication_fixture scripts.test_workspace_structure_fixture` e `.venv/bin/python -m unittest discover -s deploy/tenants -p 'test_*.py'` | 10 e 92 passaram. Os [testes da fixture](../../../scripts/test_communication_fixture.py) cobrem a mesma projeção por pessoa e agente, perfis homônimos, isolamento, revisão, replay, concorrência e revogação do gate. |
| `node tests/communication.browser.mjs` com fixture local | [Playwright](../../../tests/communication.browser.mjs) passou a 1440 e 390 px, incluindo shell real com autenticação sintética, foco, toque, reply, reações, vínculos do histórico e gate. Também verificou reflow a 320 px com altura de 480 e foco em tema escuro. |

Baseline antes das mudanças com a mesma descoberta de testes. JavaScript com 84 aprovados. Python com 829 executados e os mesmos três skips. Execução final com Node 22.22.3 e Python 3.12.13. O Chromium headless rodou em processo único para evitar a dependência do serviço Mach bloqueado no sandbox.

### Capturas

| Tela | 1440 px | 390 px |
| --- | --- | --- |
| Início | [PNG](capturas/rodada-01/inicio-1440.png) | [PNG](capturas/rodada-01/inicio-390.png) |
| Canal e divisor | [PNG](capturas/rodada-01/canal-1440.png) · [tema escuro](capturas/rodada-01/canal-1440-escuro.png) | [PNG](capturas/rodada-01/canal-390.png) |
| Thread | [PNG](capturas/rodada-01/thread-1440.png) | [PNG](capturas/rodada-01/thread-390.png) |
| Direta | [PNG](capturas/rodada-01/direta-1440.png) | [PNG](capturas/rodada-01/direta-390.png) |
| Localizador | [PNG](capturas/rodada-01/localizador-1440.png) | [PNG](capturas/rodada-01/localizador-390.png) |
| Atividade | [PNG](capturas/rodada-01/atividade-1440.png) | [PNG](capturas/rodada-01/atividade-390.png) |

Para reproduzir em duas sessões de terminal:

```sh
.venv/bin/python scripts/serve-communication-fixture.py --port 8765
```

```sh
DOERS_FIXTURE_BASE_URL=http://127.0.0.1:8765 \
DOERS_SCREENSHOT_DIR=notes/modulos/slack/capturas/rodada-01 \
node tests/communication.browser.mjs
```

O teste aceita `DOERS_BROWSER_MODULE` para indicar o módulo local do Playwright, `DOERS_BROWSER_EXECUTABLE` para indicar o Chromium já instalado e `DOERS_BROWSER_SINGLE_PROCESS=1` para o modo headless usado nesta rodada.

### Pendências

- A onda 02A cobre partição SQLite, listener AF_UNIX, geração, long poll e revogação com lease ativo. O aceite do gate S-376 depende dessa prova.
- A operação de agente desta rodada roda em processo na fixture. Ativação do registry, provedores reais e execução Hermes seguem as ondas do roteiro. Abas Fixadas e Links exibem indisponibilidade explícita até habilitação.
- Os commits locais estão pendentes. O sandbox bloqueou `git add` na criação de `.git/worktrees/modulos-slack/index.lock` e o pedido de escalonamento retornou `approval request failed`. Os arquivos estão no worktree sobre o SHA indicado acima.

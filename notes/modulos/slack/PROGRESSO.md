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
- A implementação inicial foi registrada no commit `e9b0764` e a revisão independente no commit `4a4ef67`.

## Rodada 01 · Correção

### Implementado

1. Links explícitos têm precedência sobre a restauração. O snapshot fresco valida destino, thread e âncora. A aba conserva a última empresa, a seleção de Início e os rascunhos por empresa e ator.
2. O retorno da thread recupera foco visível. Voltar no mobile reaproveita a pilha do navegador. Mais oferece as duas ações do histórico, tem alvo de toque de 44 px e o localizador mantém Início ao abrir uma direta.
3. Nova mensagem encontra destinatários elegíveis, reutiliza DMs existentes e abre o editor de prévia para um novo destinatário. O editor volta a aceitar tentativas após recusa. A UI distingue recurso ausente de piloto desligado e atualiza a entrada no shell.
4. O CI executa os testes da fixture. As duas provas legadas passaram a servir modelos com o perfil solicitado. A resolução dos nove apontamentos está na [revisão](revisoes/rodada-01.md#resolução).

### Comprovado

| Verificação | Resultado |
| --- | --- |
| Três builds e os dois blocos JavaScript/DOM do CI | Passaram com Node 22.22.3 e jsdom 31.0.1 do lockfile. Incluem `npm run check`, `npm run check:office3d` e `node scripts/check-agent-context.mjs`. |
| `node --test tests/*.test.mjs` | 93 passaram, incluindo nove de Comunicação. |
| Descoberta Python do backend, fixtures e tenants | Backend com 828 aprovados e três skips preexistentes. Fixtures de Comunicação e estrutura com 11 aprovados, tenants com 92. Python 3.12.13. |
| Playwright de Comunicação | Passou a 1440 e 390 px com recarga, retorno, foco, âncora, composição, alvo de toque e troca de duas empresas no shell. |
| Playwright de regressão | Chat desktop, revisão de entregas, envio no chat e agendamento no cartão passaram nas larguras de cada roteiro. |

### Pendências

- A criação e o envio para nova DM dependem da onda de DMs. O aceite completo do gate depende da onda 02A.
- O ambiente local estava sem Docker. A etapa de imagem do CI ficou pendente. A validação mobile foi emulada no Chromium. Dispositivo móvel físico e leitor de tela ficam sem verificação.
- O sandbox bloqueou a gravação do índice do worktree. A solicitação de escalonamento retornou `approval request failed`. A série de commits foi preparada em uma cópia local temporária da mesma branch.

## Rodada 02 · Partição, revogação e leituras autorizadas

Base local `cc86ac5`, na branch `codex/modulos-slack`. O lote segue 02A e inclui as leituras de 02B. O `ESTADO.md` da base integrada e os adapters legados #61/#66 continuam ausentes no checkout.

### Implementado

1. **Transporte.** Manifesto versionado por organização, listener AF_UNIX com validação de UID em ambas as pontas, handshake de partição e banco SQLite com escritor exclusivo. A lista do manifesto governa o gate quando configurada. Sem manifesto, a lista da variável de ambiente preserva a entrada do piloto.
2. **Revogação.** O painel revalida sessão e membership após a espera. O listener aplica a mudança do manifesto na barreira SQLite e rejeita cursores e leases de gerações anteriores. Poll normal usa 8 s no Office, 12 s no socket e 15 s como limite HTTP. O cursor avança inclusive sobre eventos inacessíveis.
3. **Leitura.** Contexto, canais, histórico e membros passam pelo mesmo socket e pela mesma ACL. O broker verifica o vínculo e o diretório do perfil Hermes antes de consultar. O adaptador preserva a revisão de leitura e recusa a seleção de provedor externo quando a porta correspondente está ausente.
4. **Interface.** Canal, diretório e resultados distinguem público, privado e arquivado. O estado de leitura substitui o composer, e o roster identifica os perfis Hermes. A UI descarta conteúdo ao confirmar revogação e permite nova tentativa após 503.

### Comprovado

| Verificação | Resultado |
| --- | --- |
| `backend.test_communication_transport` | Painel e listener Unix reais com SQLite temporário. Dois vínculos leem a mesma conversa, owner sem associação recebe 404, cursor cruzado falha, poll vazio avança após 8 s, gate revogado bloqueia o lease e o mesmo banco é reaberto. A entrada real do broker usa autenticação e seleção de provedor sintéticas. |
| `backend.test_office_chat` e `backend.test_native_chat` | Controle persistente, identidade completa, paginação, escopo do cursor e erros tipados. |
| Suíte local | Três builds e blocos JS/DOM do CI verdes com Node 22.22.3 e jsdom 31.0.1 do lockfile. `node --test tests/*.test.mjs` teve 97 aprovados. Backend Python 3.12.13 teve 846 aprovados e três skips. Fixtures tiveram 11 aprovados e tenants tiveram 92. |
| Playwright | Fluxo da rodada com painel real em loopback, além do fluxo e shell da rodada 01. Navegador confirmou 1440/390, foco após fechar Membros, sumiço da projeção no 404 e retomada da thread no mesmo banco após 503. Os quatro roteiros de regressão de chat desktop, entrega, envio e agendamento também passaram. |

### Capturas da rodada 02

| Tela | Desktop | Mobile |
| --- | --- | --- |
| Canal em leitura | [1440](capturas/rodada-02/canal-leitura-1440.png) | [390](capturas/rodada-02/canal-leitura-390.png) |
| Thread em leitura | [1440](capturas/rodada-02/thread-leitura-1440.png) | [390](capturas/rodada-02/thread-leitura-390.png) |
| Membros | [1440](capturas/rodada-02/membros-1440.png) | [390](capturas/rodada-02/membros-390.png) |
| Diretório | [1440](capturas/rodada-02/diretorio-1440.png) | [390](capturas/rodada-02/diretorio-390.png) |
| Resultados | [1440](capturas/rodada-02/busca-1440.png) | [390](capturas/rodada-02/busca-390.png) |
| Piloto revogado | [1440](capturas/rodada-02/piloto-revogado-1440.png) | [390](capturas/rodada-02/piloto-revogado-390.png) |
| Serviço indisponível | [1440](capturas/rodada-02/servico-indisponivel-1440.png) | [390](capturas/rodada-02/servico-indisponivel-390.png) |

A comparação com [UX.md](UX.md) confirmou barra de 48, busca de 32, lateral de 264, cabeçalho de 48, abas de 36 e thread de 380 no desktop. No mobile, canal e thread ocupam um painel, sem rolagem horizontal. A revisão visual removeu ações sem capacidade de escrita, ajustou a densidade das linhas do Diretório e elevou a área de toque de recuperação para 44 px.

Para reproduzir, abra um diretório temporário e rode `.venv/bin/python -m scripts.communication_partition_fixture --state-dir <diretório>`. Em outro terminal, defina `DOERS_PARTITION_MANIFEST=<diretório>/routes.json` e `DOERS_BROWSER_MODULE`, então execute `node tests/communication-partition.browser.mjs`. `DOERS_SCREENSHOT_DIR` recebe as capturas.

### Pendências e decisões

- A UI lê o snapshot autorizado. Paginação do histórico e diretório pela interface, revogações granulares de ACL, busca de conteúdo e preview continuam pendentes. Nesta rodada, os pulls de eventos usam atualização do snapshot. A política de reconexão e backoff da 08A segue pendente.
- A aplicação do manifesto ocorre no listener ao reler a configuração e só ganha efeito no banco após a barreira. O lease testado bloqueia uma finalização local. Admissão, execução e entrega Hermes, recibos de comandos e integração do registry com o runtime estão nas ondas seguintes.
- O Chromium mobile emulou tamanho e toque. A etapa Docker do CI ficou sem execução porque o binário não estava disponível.
- O sandbox bloqueou a escrita de `index.lock` no worktree. A solicitação de escalonamento retornou `approval request failed`. Os arquivos foram mantidos neste checkout e a série de commits foi preparada na cópia local do mesmo branch.

## Rodada 02 · Correção

### Implementado

- O catálogo inicial permite abrir Diretório e recuperar a conexão sem transferir o histórico. Conversas e threads carregam páginas próprias, com cursor opaco ligado ao ator e à autorização.
- A revisão de acesso invalida polls em curso quando a associação muda. O roster usa uma revisão persistente compartilhada e o envelope do agente inclui precondições por destino.
- O localizador expõe a visibilidade antes da escolha e mantém foco e consulta durante o poll. O Diretório oferece filtros e o canal arquivado preserva o aviso no rodapé.
- O seletor de toolsets do Hermes usa o socket Office para atestar o run e consultar o registry com preferência autoritativa. A ativação usa o overlay do gateway e a RPC com token restrito ao vínculo. O roteiro de proposta voltou a provar abertura e gravação explícita nos dois modos. [Resolução dos nove apontamentos](revisoes/rodada-02.md#resolução)

### Comprovado

| Verificação | Resultado |
| --- | --- |
| Node 24.23.0 e jsdom 31.0.1 | Três builds, blocos JS/DOM do CI e 100 testes `node --test` passaram. |
| Python 3.12.13 | 858 aprovados e três skips no backend. Fixtures com 11 aprovados. Tenants com 92 aprovados. |
| Playwright | Comunicação nativa pelo socket e fixture da onda 01 em 1440/390. Passaram também proposta gerenciada nos dois modos, chat desktop, envio no Escritório, revisão de entregas e tarefa pelo chat com agendamento. |
| Hermes | O registro e o contexto da sessão Hermes foram simulados. O dispatcher, os dois sockets, a sessão Office e o SQLite foram reais. O teste do perfil exclusivo do segundo vínculo passou, assim como a recusa de Slack sem conexão verificada. |

### Pendências

- A execução pelo AIAgent da versão homologada exige o runtime do gateway e a RPC da trilha onboarding. Docker e leitor de tela ficaram fora da prova local.
- A lateral ainda usa o catálogo inicial de canais. Busca de conteúdo, anexos e ativação de adaptadores externos seguem nas ondas previstas.

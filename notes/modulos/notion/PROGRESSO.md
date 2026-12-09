# Progresso do Espaço de trabalho

## Rodada 01 · Navegação, página filha e registro

Base local `831b440` na branch `codex/modulos-notion`, sobre `e0127a6`. A entrada usada foi a implementação de páginas, bases, SQLite do Office e Tiptap disponível nesse checkout. O inventário `base/ESTADO.md` e o diretório `revisoes/` estavam ausentes. Foi consultada a revisão [REVISAO-03.md](REVISAO-03.md).

### Implementado

- A entrada **Espaço de trabalho** restaura a última página ou base autorizada e preserva os endereços legados em `#work/pages`. A árvore permanece montada ao navegar entre documento e base. A expansão e o último destino são locais ao navegador e isolados por organização, vínculo, perfil e ator. Uma página indisponível na restauração devolve o usuário à raiz.
- O **+** da árvore cria uma filha no pai escolhido, abre e foca o título. A interface manda a revisão da coleção, mantém a chave ao repetir a mesma intenção e pede nova confirmação quando a revisão mudou. O corpo reaproveita barra de comandos, gutter e autosave. Em tela estreita, os controles de bloco são apresentados acima do corpo para toque.
- **Enter** no título de uma linha e o toque abrem o registro no painel de leitura. Em 1440 px, a prévia tem 480 px e a base continua disponível. Em 390 px, ocupa a tela. **Fechar** ou **Escape** devolve o foco e a posição da tabela. **Abrir página inteira** leva à edição existente.
- Os comandos de página usam uma transação SQLite para validar revisão, gravar a alteração, emitir recibo idempotente e registrar autoria. O Hermes recebe as ferramentas de página pelo socket interno do Office para chats individuais elegíveis, com confirmação do vínculo, perfil, sessão e papel vigente do solicitante. Autoria humana e de perfil ficam distintas na auditoria.

### Operações e provas

| Ação | Interface e API | Hermes e prova |
| --- | --- | --- |
| Listar e abrir páginas | `GET /work/workspace-pages` e `GET /work/workspace-pages/{id}`. Catálogo por organização e vínculo | `doers_workspace_list_pages` e `doers_workspace_get_page`. A matriz Python consulta uma página de outro vínculo e exige 404 |
| Criar filha | `POST /work/workspace-pages` com `parent_id`, `expected_revision` da coleção e chave UUID | `doers_workspace_create_page` chama o mesmo serviço. Playwright descarta a resposta após commit e prova repetição sem nova filha. DOM prova revisão nova e chave nova depois do conflito |
| Editar título e documento | `PATCH /work/workspace-pages/{id}` usa revisão da página, chave e confirmação do Office | `doers_workspace_patch_page` pelo mesmo domínio. A matriz Python confronta revisão velha e verifica autores de dois perfis no SQLite. Playwright reabre o conteúdo criado e editado |
| Alterar blocos | O editor envia o documento pelo PATCH de página. `PATCH /work/workspace-pages/{id}/blocks` aceita lote estruturado | `doers_workspace_patch_blocks` usa o mesmo lote estruturado. A matriz Python prova rollback de lote inválido, ID de bloco estável e autoria. O recorte cobre páginas livres |
| Consultar registro da tabela | GET do registro autorizado é compartilhado com a base. A prévia não grava | Testes DOM e de navegador exercitam abertura, retorno de foco/scroll e resposta atrasada depois de fechar. Ferramentas de base seguem N-349–351 |

A matriz Python é `WorkspacePagesApiTests.test_verified_workspace_tools_share_human_commands_and_persist_profile_author` em [test_office_workspace_pages.py](../../../backend/test_office_workspace_pages.py). Ela usa FastAPI, SQLite, a entrada de ferramentas do Office e autenticação fake. Cobre sessão encerrada, perfil ausente ou vizinho, sessão de painel/tarefa, revogação antes de replay e auditoria sem documento ou token. `test_workspace_registry_uses_the_runtime_profile_only` verifica o despacho vindo do runtime. [test_office_connected_tools.py](../../../backend/test_office_connected_tools.py)

### Validação

- Node 24.23.0 com jsdom 31.0.1 do lockfile. Passaram os bundles, `npm run check`, `npm run check:office3d`, `node scripts/check-agent-context.mjs`, as verificações de UI do workflow e `node --test tests/*.test.mjs` com 88 testes.
- Python 3.12.13. Passaram 828 de 831 testes coletados, com 3 pulados pela suíte. Passaram também os 6 testes do importador sintético e os 92 de bootstrap de tenant.
- Chromium headless 141 via Playwright em macOS, usando modo de processo único por compatibilidade com o sandbox. O fluxo integrado passou em 1440×900 e 390×844 com fixture HTTP/SQLite descartável. Também passaram as regressões de páginas, registros vinculados, base em página completa e editor.
- Onze capturas em escala CSS 1× com movimento reduzido, de 26 a 172 KiB. A comparação corrigiu o tamanho do título, a quebra do estado de salvamento e a compactação do breadcrumb no celular. Testes medem barra de 48 px, lateral de 248 px, título em 38/30 px, coluna do documento, tabela de 32/34 px e largura do painel. Os ícones reaproveitam `dist/ui.js` e a identidade Doers.

| Tela | Desktop | Mobile |
| --- | --- | --- |
| Documento | [1440](capturas/rodada-01/documento-1440.png) | [390](capturas/rodada-01/documento-390.png) |
| Nova subpágina | [1440](capturas/rodada-01/nova-pagina-1440.png) | [390](capturas/rodada-01/nova-pagina-390.png) |
| Menu de blocos | [1440](capturas/rodada-01/menu-blocos-1440.png) | [390](capturas/rodada-01/menu-blocos-390.png) |
| Tabela | [1440](capturas/rodada-01/tabela-1440.png) | [390](capturas/rodada-01/tabela-390.png) |
| Prévia de registro | [1440](capturas/rodada-01/registro-1440.png) | [390](capturas/rodada-01/registro-390.png) |

A [árvore aberta em 390 px](capturas/rodada-01/arvore-390.png) mostra o painel sobreposto. A fixture ampliada usa responsáveis de texto, duas views e 12 registros fictícios. Para regenerar os PNGs, execute `tests/workspace-round-one.browser.mjs` com `DOERS_CAPTURE_WORKSPACE=1`, `DOERS_TEST_PYTHON=.venv/bin/python` e `DOERS_BROWSER_MODULE` apontado para Playwright. O teste inicia `scripts/serve-ui-fixture.py --work-preview --workspace-round-one` em loopback.

### Decisões e pendências

- **Ativação do Hermes.** O recorte é opt-in em `workspace_tool_profiles` no binding privado e usa `workspace_auth` para validar o usuário no Supabase. Uma conversa individual nova tem identificador nativo aleatório. Conversas antigas mantêm histórico, mas seu identificador legado não habilita as novas ferramentas. A revalidação usa a autorização temporária do solicitante em memória. A prova de runtime real permanece pendente.
- **Próximas ondas.** N-006–008, N-016, N-028, N-302–303 e N-307 cobrem redimensionamento, atalhos, deep links e retorno no celular. A árvore atual filtra por vínculo. ACL granular, revogação com conteúdo já aberto, Inbox, templates, agente para mover páginas e edição na prévia ficam nas ondas correspondentes. O adaptador `native_tasks.py` e a disputa de revisão/retry quando o provedor troca seguem o contrato da onda 17b.
- **Commits locais pendentes.** `git add` no branch falhou ao criar `index.lock` no diretório Git do worktree. O sandbox retornou `Operation not permitted` e a tentativa de aprovação para executar fora do sandbox retornou `approval request failed`. Alterações e capturas estão no worktree.

## Correção da rodada 01

O registro da revisão inclui a resolução dos dez itens e conserva o veredito da implementação original. [Resolução](revisoes/rodada-01.md#resolução)

### Implementado

- A rota revogada volta à raiz autorizada e atualiza o histórico e a preferência. A árvore inclui registros com filhas autorizadas. O `+` cria com foco no título e permite repetir a mesma intenção após perda de resposta.
- A barra reconhece aliases dos blocos disponíveis. Os controles de bloco acompanham o ponto de edição no celular. O registro tem um botão próprio de abertura e a tabela tem rolagem local durante a prévia lateral.
- A autenticação interna preserva o limite do chat. Ferramentas de página editam título, corpo e blocos de registros com revisão compartilhada, idempotência e autoria. O endereço do recibo abre no vínculo e perfil do comando.
- As fixtures de chat cobrem as consultas atuais. A revisão de uma tarefa gerenciada conserva o rascunho local até a confirmação explícita.

### Comprovado

- Instalação limpa do lockfile, três builds e comparação byte a byte dos bundles. Os 53 comandos JavaScript do CI e os 89 testes Node passaram com Node 24.23.0 e jsdom 31.0.1.
- Python 3.12.13 executou 833 testes do backend, com 830 aprovados e 3 skips previstos, além de 6 testes do importador e 92 de tenants. Duas regressões novas percorrem FastAPI e socket Unix com SQLite e autorização simulada.
- Playwright em Chromium 141 cobre navegação, recuperação, árvore de registros, aliases, controles de toque, prévia e 180/112 px em 1440×900 e 390×844. As três regressões de chat chegaram às asserções de envio, contexto e confirmação.
- A regressão SQLite da página de tarefa também tinha seletores anteriores ao gestor atual. A execução inicial parava em `+ Nova tarefa`. Atualizar os controles exercitados permitiu verificar checklist, tabela, subtarefa, rascunho, recarga e leitura. A fixture da base em página inteira encerra os contextos junto com o navegador, evitando o bloqueio no fechamento de página no Chromium de processo único. [Página de tarefa](../../../tests/task-pages-flow.browser.mjs) · [Base em página inteira](../../../tests/workspace-full-database-shell.browser.mjs)

### Pendências e entrega

- Fluxos de esquema, propriedades e views por agente seguem N-349–351. O grid editável na prévia, o vínculo com página existente pela barra, o Hermes real e o teste da imagem Linux seguem pendentes.
- A escrita no índice do worktree recebeu `Operation not permitted`. A solicitação de escalonamento retornou `approval request failed`. Os commits de correção foram preparados na mesma branch em um clone local descartável, a partir de `03123af`. O worktree mantém os arquivos para integração.

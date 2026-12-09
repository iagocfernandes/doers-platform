# Revisão independente da rodada 01 · Comunicação

Commit revisado `e9b0764`, com base `1a5152934164dd83a800127b091e7a81c05f2926`. Conferi o patch da rodada e o diff contra `codex/modulos-base`. A execução usou dados sintéticos em loopback, Chromium headless com Playwright, Node 22.22.3, jsdom 31.0.1 do lockfile e Python 3.12.13. A comparação com Slack usou documentação e ilustrações públicas. O viewport de 390 px emulou toque e dimensões de celular.

## Apontamentos

<a id="achado-1"></a>
1. **Importante · S-001/S-002 · Restauração substitui link explícito e aceita thread ausente.** `dist/live.js:715–726` e `dist/communication.js:118–129,172–176`.

   **Reprodução.** Habilite as duas organizações da fixture. No shell autenticado com sessão sintética, abra `#geral` no Doers Studio. Troque para Estúdio Horizonte, saia para Organização, selecione novamente Doers Studio e abra `#communication/channel/canal-produto` na mesma aba. O hash e a tela voltam a `#geral`. Em jsdom, salve uma thread como último destino e retorne com um snapshot onde o canal existe e a raiz da thread foi removida. A tela mostra “Conversa indisponível”.

   **Esperado.** Um link explícito abre o destino solicitado. Na volta pelo seletor, restaure o alvo completo somente se ele estiver autorizado no novo snapshot. Se a raiz estiver ausente, o canal ainda autorizado ou Início deve ficar acessível. [Captura do link sobrescrito](rodada-01/link-sobrescrito-1440.png)

<a id="achado-2"></a>
2. **Importante · S-004/S-006 · Recarregar perde seleção e rascunho.** `dist/communication.js:26–36,189–198` e `tests/communication.fixture.html:37–48`.

   **Reprodução.** A 1440 e 390 px, abra `#geral`, volte para Início e recarregue. A seleção passa de `#geral` para `#produto`. Digite um rascunho de duas linhas em `#geral`, abra uma thread, publique uma resposta, recarregue e volte pelo navegador. A resposta enviada continua na fixture e o editor de `#geral` volta vazio. Na fixture de duas empresas habilitadas, recarregar no Estúdio Horizonte também retorna o seletor ao Doers Studio, mesmo mantendo na URL o ID de canal compartilhado pelas duas seeds.

   **Esperado.** Reabrir Início restaura a seleção ainda legível. Voltar à conversa após recarga recupera o rascunho do mesmo ator e empresa. O recorte precisa persistir o suficiente para recuperar esses estados e revalidar o acesso no novo snapshot. A persistência no servidor e a sincronização entre sessões pertencem às ondas posteriores. [Seleção após recarga a 390 px](rodada-01/inicio-apos-recarregar-390.png) · [Editor após recarga a 1440 px](rodada-01/rascunho-perdido-1440.png) · [Rascunhos no Slack](https://slack.com/help/articles/201457107-Send-and-read-messages-in-Slack)

<a id="achado-3"></a>
3. **Importante · S-006 · Voltar perde foco e duplica a pilha no mobile.** `dist/communication.js:203–208,222–229,411–422,495–526`, `dist/communication-view.js:143–145` e `dist/communication.css:370–382`.

   **Reprodução.** A 1440 px, foque a mensagem de Nina às 09:33, use Enter no link “Responder na thread” e feche com Escape. O foco cai no `body` porque o acionador reconstruído está oculto. A 390 px, siga Início → `#geral` → seta “Voltar às conversas”. O toque acrescenta uma entrada de histórico e Voltar do navegador reabre `#geral`. Em ambas as larguras, `⌘[` e `⌘]` enviados ao Chromium deixam o hash intacto. Os botões de histórico do navegador funcionam no caminho básico.

   **Esperado.** Fechar a thread mantém foco visível no acionador ou na mensagem. A seta mobile retorna pelo estado anterior quando ele representa a lista. A UX prevê Voltar/Avançar com os atalhos de histórico e uma alternativa acionável quando o host intercede. [Captura após Escape](rodada-01/escape-sem-foco-1440.png) · [Atalhos do Slack](https://slack.com/help/articles/201374536-Slack-keyboard-shortcuts) · [Navegação por teclado](https://slack.com/help/articles/115003340723-Navigate-Slack-with-your-keyboard)

<a id="achado-4"></a>
4. **Importante · S-007 · “Nova mensagem” só abre uma direta preexistente.** `dist/communication.js:263–281,308–314` e `scripts/communication_fixture.py:59–61,95–98`.

   **Reprodução.** A 1440 e 390 px, use Criar → Nova mensagem e digite `Caio`. Caio consta entre os membros de `#geral`, mas o seletor mostra “Nenhum destino encontrado”. Digitar `Marina` abre a única DM já semeada.

   **Esperado.** A ação global precisa iniciar um fluxo de composição com um destinatário elegível. O seletor deve buscar o catálogo permitido, com criação efetiva e idempotente conforme a onda de DMs. O atalho pode demonstrar o fluxo sintético até o editor enquanto essa operação estiver pendente. S-032/S-033 continuam cobrindo criação de canal. [Captura a 390 px](rodada-01/nova-mensagem-sem-destinatario-390.png) · [Mensagens diretas no Slack](https://slack.com/help/articles/212281468-Understand-direct-messages)

<a id="achado-5"></a>
5. **Importante · O editor fica travado após enviar, navegar e receber uma recusa.** `dist/communication.js:324–338,375–388` e `dist/communication-view.js:117–125`.

   **Reprodução.** Com Playwright, retenha a resposta do envio de uma mensagem de teste. Abra Atividade, volte ao canal enquanto o POST está pendente e devolva 403 sintético. O rascunho permanece e a mensagem de erro aparece. A textarea atual continua `readOnly` e “Enviar” fica desabilitado. O bloco de finalização só considera o botão da montagem anterior.

   **Esperado.** Uma falha recuperável libera o editor atual, mantém o texto e deixa editar ou tentar novamente. O feedback deve acompanhar a tentativa que falhou. [Captura do editor travado](rodada-01/envio-travado-1440.png)

<a id="achado-6"></a>
6. **Importante · S-376 parcial · A UI trata qualquer 404 como revogação total e conserva a entrada do piloto.** `dist/communication.js:67–74,85–101,375–376`, `dist/live.js:78`, `scripts/communication_fixture.py:151–152` e `backend/communication_gate.py:20–22`.

   **Reprodução.** Em jsdom, mantenha rascunhos em duas conversas e simule `not_found` no POST de uma delas. A UI fecha o módulo e elimina os dois rascunhos. No Playwright com o shell, abra Comunicação com gate vigente, saia para Organização e faça o próximo GET de contexto responder `404 module_disabled`. A tela mostra “Comunicação indisponível” e zera o histórico renderizado, mas o link Comunicação permanece visível.

   **Esperado.** Distinguir recurso ausente da desativação do módulo, revalidar a projeção e invalidar só o escopo revogado. Um `module_disabled` confirmado deve retirar a entrada da organização no shell. A prova do caso de resposta atrasada após revogação, incluindo geração, poll e lease, segue na onda 02A.

<a id="achado-7"></a>
7. **Menor · Densidade e contexto na barra de navegação.** `dist/communication-view.js:5,47–63` e `dist/communication.css:589–606`.

   **Reprodução.** A 1440 px, abra Marina pelo localizador a partir de `#geral`. A navegação muda de Início para Diretas e retira os canais da lateral. O Slack permite abrir uma DM mantendo Início. A 390 px, “Mais” mede cerca de 40,4 × 48 px. Busca, Criar e o menu da mensagem medem 44 × 44 px.

   **Esperado.** Manter o contexto de Início quando a DM for aberta por essa origem, conforme a variante escolhida para o módulo. “Mais” deve oferecer pelo menos 44 px nas duas dimensões para igualar os demais controles de toque. O acesso e o estado ativo de S-003 funcionaram por toque, clique e teclado. [Diretas a 1440 px](rodada-01/direta-1440.png) · [Contextos de navegação no Slack](https://slack.com/help/articles/360000411963-Use-Slack-with-a-screen-reader)

<a id="achado-8"></a>
8. **Menor · A cobertura da fixture ficou fora da validação automática da rodada.** `.github/workflows/ci.yml:50–107` e `package.json:9`.

   **Reprodução.** Confira a lista nominal de verificações do CI. Ela inclui sintaxe de Comunicação por `npm run check` e o teste do painel via descoberta Python. Os testes `tests/communication.dom.test.mjs` e `scripts.test_communication_fixture` ficam fora da lista. O teste original de Playwright também termina sem recarregar a página.

   **Esperado.** Incluir DOM e Python da fixture no CI e exercitar na prova de navegador os casos de recarga, retorno de foco e restauração de destino atualmente omitidos.

<a id="achado-9"></a>
9. **Bloqueante · Duas provas legadas de navegador falham também na base.** `tests/office-chat-send.browser.mjs:31`, `tests/chat-work-inline.browser.mjs:35` e `dist/live.js:461`.

   **Reprodução.** Sirva os arquivos estáticos localmente e execute os dois testes com Playwright. Os dois abortam em `Unhandled fixture request` para `/api/agents/{id}/provider/models`. Repeti os mesmos testes com os arquivos estáticos e os scripts extraídos do commit `1a515293`, em servidor loopback separado, e obtive o mesmo erro.

   **Esperado.** As fixtures precisam responder à consulta de modelos e completar as verificações de envio no chat e agendamento no cartão de tarefa. A suíte deve passar para liberar a rodada. A comparação com a base confirma que essas falhas antecedem o patch de Comunicação.

## Verificações executadas

| Verificação | Resultado independente |
| --- | --- |
| Bundles, sintaxe e verificações JavaScript do CI | `npm run build`, `build:office`, `build:task-editor` e todos os comandos dos dois blocos JS/DOM do workflow passaram. Incluem `npm run check`, `npm run check:office3d` e `node scripts/check-agent-context.mjs`. |
| Testes Node e Python | `node --test tests/*.test.mjs` teve 87 aprovados. Descoberta do backend teve 831 casos, 828 aprovados e 3 skips. As fixtures de Comunicação e estrutura do workspace tiveram 10 aprovados no total. Os testes dos tenants tiveram 92 aprovados. |
| Playwright de Comunicação | O roteiro existente passou a 1440 e 390 px, incluindo shell, reação, thread, troca para organização fora do piloto, rascunho durante a navegação e retorno à âncora. O shell preservou o perfil Ari editorial no caminho normal. A checagem independente também testou recarga, clique, toque, teclado, erros simulados e duas organizações habilitadas com o mesmo ID de canal. Em troca de empresa sem recarga, cada organização recuperou somente seu próprio rascunho. |
| Layout, busca e leitura | A 1440 px, barra 48, busca 32, lateral 264, cabeçalho do canal 48, abas 36 e thread 380 com cabeçalho 44, em px CSS. A rolagem por roda de cada uma das três regiões preservou as demais. A 390 px, a thread ocupou toda a largura e ocultou a conversa. O campo do localizador mediu 44 px de altura nas duas larguras. Busca ficou acessível em canal, diretório, atividade e resultados. Seleção tinha barra de 2 px, contorno do ícone e `aria-current`. Não lida tinha peso 700, ponto de 7 px, indicação acessível e badge de menção no canal de teste. S-003/S-005/S-008/S-009 mantêm o aceite. |
| Playwright de regressão | `chat-desktop.browser.mjs` passou. `task-deliveries-review.browser.mjs` passou para owner e viewer a 1470 e 390 px com um processo Chromium por página, para acomodar a limitação do headless em processo único. `office-chat-send.browser.mjs` e `chat-work-inline.browser.mjs` falharam nas duas revisões, conforme achado 9. |
| Limites do ambiente | A etapa Docker do CI ficou sem execução por falta do binário. A execução adicional dos SQL de RLS ficou pendente: o sandbox bloqueou memória compartilhada no `initdb` do PostgreSQL descartável e a solicitação automática de escalonamento falhou. A prova mobile usou emulação, sem teclado virtual físico e sem leitor de tela. |

As capturas foram feitas nesta revisão. [Início 1440](rodada-01/inicio-1440.png) · [Início 390](rodada-01/inicio-390.png) · [Canal 1440](rodada-01/canal-1440.png) · [Canal 390](rodada-01/canal-390.png) · [Thread 1440](rodada-01/thread-1440.png) · [Thread 390](rodada-01/thread-390.png) · [Canal em tema escuro](rodada-01/canal-1440-escuro.png)

## Agentes, isolamento e regressões

- **Agentes.** Os testes sintéticos cobrem leitura do contexto, post, reply e reação com o mesmo executor da fixture. `scripts/communication_fixture.py:194–214,295–322` exige sessão de agente conhecida, recorta pela organização e pelo roster, compara revisões sob lock, deduplica a intenção por ator e grava organização, vínculo e perfil na auditoria. Os testes distinguem perfis homônimos e rejeitam chave repetida com intenção diferente e revisão incompatível. A fixture responde com projeção atual no replay. O contrato final exige readback autorizado pelo recibo, papéis e capacidades na porta nativa, registry e revisão adicional na remoção de reação. Ainda faltam adaptador persistente, autorização owner/operator/viewer da mutação, execução Hermes e equivalentes para criação/ações de interface, previstos nas ondas seguintes. O painel autenticado só expõe a rota de contexto e devolve 503 no piloto após validar sessão e membership.
- **Validação e isolamento.** A fixture recorta organizações e membros antes de consultar mensagens e valida comando, alvo, revisões e payload. O teste de fronteira aceitou 4.000 caracteres e retornou 422 para 4.001, texto em branco e campo extra. O código apresenta nomes e corpos como texto escapado em `dist/communication-view.js:36–43,80–90`. A fixture usa `kind` fixo na montagem do destino e não oferece HTML rico. Ao ligar o transporte real, enum de tipo de conversa, conteúdo rico e tamanho do corpo HTTP exigem validação na borda. O diff não contém alteração em migrations, grants ou RLS.
- **Regressões e manutenção.** Os testes locais do workflow cobrem tarefas, concorrência, execução, entregas/aprovação, comentários, chat do Escritório e revisões no fluxo existente do gestor. Os ganchos novos no shell montam e desmontam uma superfície separada e restauram o `aria-live` ao sair. As sementes legadas #61/#66 citadas no roteiro estão ausentes na base e no commit revisado. A prova específica da delegação compartilhada e da revisão privada de marketing depende da integração dessas sementes. O patch não introduz assets, fontes ou código do Slack. A inspeção encontrou estilos escopados ao módulo, ícones do catálogo existente e capturas geradas em fixture. As notas e imagens são os únicos arquivos alterados nesta revisão.

VEREDITO: REPROVADO

## Resolução

1. **Corrigido.** A troca pelo seletor sinaliza a restauração com a URL de entrada do módulo. Um link explícito aberto depois tem precedência, inclusive durante a consulta. O destino salvo passa pelo snapshot fresco. Uma raiz ausente abre o canal autorizado, uma âncora ausente abre a conversa ou thread autorizada e uma conversa revogada leva a Início. jsdom e Playwright cobrem os dois caminhos.
2. **Corrigido.** A aba guarda empresa, seleção e texto por ator, com destinos e rascunhos separados por empresa. A montagem espera a autorização do snapshot. Playwright comprova a seleção de Início e o rascunho multilinha após recarregar uma thread, e a troca de duas empresas com o mesmo ID de canal no shell. jsdom comprova isolamento por ator e limpeza na saída da sessão.
3. **Corrigido.** Ao fechar a thread, o foco volta ao acionador utilizável ou à própria mensagem. No mobile, Voltar usa a entrada anterior quando ela já é a lista. Playwright cobre Escape com o acionador original oculto, Avançar após o retorno mobile, `⌘[` e `⌘]` e os botões de histórico em Mais. A aplicação também aceita `Alt+←` e `Alt+→` quando o evento chega à página.
4. **Corrigido no recorte da onda 01.** Nova mensagem consulta o catálogo sintético de membros de conversas autorizadas. Caio abre o editor de prévia e Marina reutiliza a conversa existente. O rascunho da prévia pode ser reaberto e o estado de envio indisponível fica explícito. Python verifica o catálogo e o escopo. jsdom e Playwright verificam a composição. A criação efetiva e idempotente da DM fica na onda correspondente.
5. **Corrigido.** Ao receber uma recusa, a tentativa libera o editor montado para aquele rascunho e preserva o texto. O teste jsdom retém o POST, sai e volta ao canal, devolve 403 e confirma que o novo editor aceita nova tentativa com a mesma chave.
6. **Corrigido no recorte da onda 01.** O 404 de um comando consulta novo contexto e retira apenas os dados que deixaram de estar autorizados. O 404 `module_disabled` limpa a projeção daquela empresa e retira sua entrada do shell. jsdom verifica os dois tipos e o 503. Playwright testa a retirada da entrada que ainda constava no catálogo e a volta a outra empresa com seu rascunho intacto. Geração, poll, lease e reabertura do banco seguem na onda 02A.
7. **Corrigido.** Abrir uma direta no localizador a partir de Início preserva os canais e o estado ativo. A largura útil de Mais chega a pelo menos 44 px no mobile. jsdom e Playwright verificam o contexto e Playwright mede o alvo a 390 px.
8. **Corrigido.** O CI passa a executar o DOM de Comunicação e a suíte Python da fixture. A prova de navegador cobre recarga, foco, âncora e restauração de destino no shell. Os blocos JavaScript/DOM e os comandos Python foram executados localmente.
9. **Corrigido.** As fixtures legadas servem o catálogo de modelos pela empresa, vínculo e perfil solicitados. Ambas reproduziram localmente o erro original antes do ajuste. Em Playwright, o chat envia pelo perfil selecionado e o cartão de tarefa grava a revisão e o agendamento a 1470 e 390 px.

Os testes locais e as cinco provas Playwright da rodada passaram. Veja os totais e os limites do ambiente em [Progresso](../PROGRESSO.md#rodada-01--correção).

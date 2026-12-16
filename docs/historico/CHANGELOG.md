# Histórico de publicações da plataforma Doers

Este arquivo era o README até 14/12/2026. Ele registra o que foi publicado e validado entre 11 e 17/11/2026. Números de testes, imagens e PIDs aqui são daquele momento e não descrevem o estado atual. O estado atual está no [README](../../README.md). Alguns links abaixo apontam para notas de publicação que nunca foram versionadas.


## Navegação e modelos · revisão local de 17/11/2026

A lateral separa as áreas gerais **Escritório**, **Agentes** e **Trabalho** das ferramentas do agente atual. **Agentes** abre o cadastro da equipe e a criação de perfis; o breadcrumb usa a organização, sem apresentar o cadastro como uma área do Steve. A configuração de inteligência é acessada em **Agentes → selecionar agente → IA e modelo**, com retorno para o cadastro. O endereço `#intelligence` continua compatível, sem item próprio na lateral ou no menu da conta.

O formulário de IA consulta `GET /api/agents/{agent_id}/provider/models` com organização e perfil e salva o padrão por `POST .../provider/model` (`model`, `idempotency_key`). Só o modelo padrão da configuração nativa é alterado. Credenciais e configurações de ferramentas são preservadas. O catálogo vem do helper nativo usando a conexão própria do perfil; indisponibilidade não libera modelos inventados.

O chat do Escritório oferece **Modelo desta conversa**, incluindo a opção **Padrão do agente**. `model` explícito em criação/mensagem define o override; `null` remove e ausência preserva. A ponte persiste a seleção por conversa e por execução e envia `model` e `provider` ao runtime, mantendo a sessão. Reuniões e o painel Assistente Steve mantêm seus fluxos atuais. O padrão do agente não é alterado por uma escolha no chat.

Validação local: suíte completa de backend em Python 3.12 (497 testes, 1 ignorado), checks JavaScript/3D/contexto, testes DOM de navegação/provedor/chat e Chrome em desktop/celular com dados fictícios. As capturas estão em `test-results/navigation-models/` (fora do Git). Esta seção descreve código em revisão, sem publicação nem inferência real comprovada. Painel, serviço de provedor e ponte Office precisam receber código coerente no deploy; não publicar apenas arquivos estáticos.


## Estado implementado · revisão de 14/11/2026

**Sede 3D publicada em 14/11:** escritório ampliado com sala do Steve/CEO, reunião, cafeteria, lounge, biblioteca e equipe no centro; terreno com estacionamento, gramado, árvores, bancos, iluminação e placa com a logo oficial. Arraste desloca, scroll aproxima/afasta, botão direito gira; Escritório foca no interior e Ajustar mostra a sede. Vista superior preservada como alternativa/fallback. Three.js local, sem CDN, com os mesmos dados e movimentos reais; backend e serviços dos agentes preservados. [Direção e pesquisa](pesquisas/office-3d-direction-20261114.md) · [Publicação, testes e limites](../operacao/office-3d-rollout.md).

**Melhorias da call publicadas em 14/11:** área Trabalho com compromissos privados persistentes, responsáveis, prazo, situação, resultado e visão Hoje; registro explícito a partir de conversa/reunião; conversa contextual em rotinas, processos e memória; processos com exemplos de uso e rotinas configuradas relacionadas; alertas úteis na visão geral. Provedores ficam em Configurações de IA, separados dos canais. O escritório agora usa café, lounge e biblioteca para perfis livres, mesas para trabalho observado e sala para reuniões. Circulação respeita corredores, movimento reduzido e janela oculta; estados vêm das leituras reais, sem duração de trabalho inventada. 152 testes Python locais e Linux, checks JS/DOM e 676 pares de rotas passaram. [Publicação e limites](../operacao/call-improvements-rollout.md) · [Requisitos da proposta Gustavo](product-review-gustavo-20261114.md) · [Movimento](pesquisas/office-presence-20261114.md).

**Aplicativo para Mac · 14/11:** primeira versão Tauri `0.1.0`, para Apple Silicon, conectada à mesma plataforma do Steve. Instalador `Doers-0.1.0-arm64.dmg` gerado em `desktop/releases/` e copiado para Downloads. Cinco testes de política, build release e verificações de assinatura local/imagem passaram. Login, gravação e downloads dentro do WebKit nativo ainda precisam do teste manual do titular. Assinatura ad hoc, sem notarização Apple e sem atualizador automático. [Fonte e instruções](../../desktop/README.md) · [Registro da entrega](mac-app-0.1.0.md).

**Conexão de provedores publicada em 13/11:** assinatura ChatGPT pelo fluxo nativo Hermes em destaque e chave OpenAI/OpenRouter como alternativa explícita. Tentativas privadas, cancelamento/expiração, validação de credencial, JWT no serviço privado e nenhuma troca automática para API paga. Fazenda do João cadastrada e pausada, em UID/home próprios; falta login/consentimento real do cliente, ativação do runtime e WhatsApp. 142 testes Linux passaram e a interface foi conferida em fixture. [Publicação, limites e rollback](../operacao/provider-connections-rollout.md).

**Arquivos e áudio publicados nas conversas:** anexos, gravação com concluir/cancelar, prévia de imagem, player e download autenticado. Steve recebeu um documento e uma mensagem de voz pelo painel real, leu/transcreveu os valores corretos e devolveu resumo.txt e resposta.mp3. Limite de cinco anexos, 20 MiB por mensagem; áudio gravado até cinco minutos. Reuniões ainda não aceitam anexos. 110 testes Python passaram localmente e na imagem Linux; checks JS/DOM/gravação simulada passaram. Imagem `doers-platform:20261112-media-final`, digest `sha256:54ea3d83e0b149b5d8e44c91271dbf08734d5212d97b2fbba89fe663d3744f78`. [Validação e rollback](office-media-rollout.md).

**Nova UI de conversa publicada:** navegação compacta recolhível, conversa central e documento lateral com recolhimento e modo de foco. Abrir ou focar o resultado não marca revisão; somente o botão explícito registra a revisão. Rascunhos, anexos e players preservados nas alternâncias. Conferida em reunião real, mantendo os dois resultados pendentes sem revisão automática. [Validação e rollback](harness-ui-rollout.md) · [Revisão e prioridades](ui-review-codex-20261112.md) · [Skills consultadas](ui-skills-20261112.md).

**Expansão com espaço útil publicada:** o painel ocupa todo o viewport, remove o limite de 76ch/1100px e usa coluna fluida para resultado/mensagens. Leitura com rolagem única, composer compacto fixo no rodapé, rascunho e posição de leitura preservados. Layout móvel mantém envio acessível. Apenas três arquivos estáticos; conversas, reuniões e permissões não mudam. [Validação e rollback](office-expand-rollout.md).

**Login dedicado publicado:** marca centralizada, formulário compacto, sem lateral/cabeçalho do painel, opção de mostrar senha e layout responsivo. Recuperação e convite compartilham a mesma apresentação. Autenticação e permissões preservadas. Release `doers-platform:20261111-login`, imagem `sha256:953f19ad1728034c85aaf1fa0bc94139c5815fefa1f8001786f6d7a11e5b1ae2`. [Validação e rollback](login-page-rollout.md).

**Reuniões com entrega e movimento publicadas:** participantes e Steve caminham pelos corredores para a sala, acompanham contribuições/consolidação, aguardam revisão sem executar IA e retornam às mesas ao encerrar. Resultado da rodada em cartão próprio, aviso persistente não lido, revisão explícita, cópia/download, continuação e encaminhamento como rascunho de conversa. A interface tem somente Conversas e Reuniões; registros antigos de tarefas aparecem em Conversas sem remoção de dados. Histórico paginado por categoria e mensagens, com abertura direta por ID. Revisão/encerramento são persistentes e conferem rodada/resultado para evitar ações obsoletas. 83 testes Python locais e na imagem Linux passaram, mais verificações JS/DOM/rotas de movimento e navegador em fixture com bridge real sobre protocolo nativo fictício. [Validação, limites e rollback](meeting-lifecycle-rollout.md). Imagem atual `sha256:dfac85f19b272cbbc7dab1589b6982397b87fb832bffea4a9bf7ec1945d5eebc`.

**Enquadramento atual do Escritório:** inicia em Ajustar, com a planta inteira visível e espaço reservado acima/abaixo para os controles. O cenário não fica atrás da barra superior ou do dock. Preencher, zoom e tela cheia permanecem disponíveis. Publicado em `doers-platform:20261111-office-air`, imagem `sha256:7ce58a14ffef104431c87c87975063663dd35f4a22d3489843eae4bfb1d83a31`. [Validação e rollback](office-air-rollout.md).

**Lateral atual publicada:** empresa em seletor compacto, agente atual em seletor com busca, navegação das cinco áreas e conta no rodapé. A troca de agente mantém a área aberta e limpa os dados do contexto anterior; a lista usa apenas o catálogo autorizado da empresa. Há recolhimento para ícones no desktop e menu móvel. Links de demonstração/revisão, indicadores técnicos do shell e e-mail no cabeçalho foram retirados da interface principal. Imagem atual: `sha256:f5c90c5a96c5484d42494157c89620ee86723ebc8f659c8dc02fd63fd24f20cf`. [Publicação e validação](sidebar-rollout.md).

**Revisão visual atual publicada:** escritório com tela cheia nativa, câmera Preencher/Ajustar e painel que alterna entre lateral e foco, preservando rascunhos e histórico. Interface neutra em branco/cinza/carvão, mobiliário com madeira clara e escolha de perfil com busca, nome e função. Testado em desktop e viewport móvel; histórico real conferido sem criar novas execuções. Imagem atual: `sha256:8e456fd353c60d58bee2471b08bf0844d698c10225de22db1134a2d3b353ae04`. Plano · [Validação e publicação](office-clean-focus-rollout.md). Os testes de backend descritos abaixo são históricos; esta revisão altera somente sete arquivos estáticos, com os 18 arquivos do backend idênticos à versão anterior.

**Escritório imersivo publicado:** `#office` ocupa a janela e inicia com a navegação e as gavetas recolhidas. O cenário pixel original inclui lounge com mesinha, café, biblioteca, recepção e sala de reunião; zoom, deslocamento e ajuste mostram o ambiente inteiro. Equipe, conversas, tarefas e reuniões ficam no dock; clicar em uma pessoa abre seu perfil. Rascunhos e conversa selecionada permanecem ao recolher e alternar painéis. Plano e aceite · [Registro da publicação](office-immersive-rollout.md).

**Office publicado em [doers.srv1954243.hstgr.cloud](https://doers.srv1954243.hstgr.cloud/).** Os 71 testes passaram também na imagem Linux com rede desativada e capacidades removidas. A conversa real com Steve passou pela ponte nativa, e seu histórico foi conferido na interface. Reunião real Steve + Comercial, incluindo consolidação, passou na interface publicada. Tarefa, negação de aprovação nativa e interrupção também passaram na interface publicada. Evidências e limites em [docs/operacao/office-rollout.md](../operacao/office-rollout.md).

- **Office real:** equipe interna Steve/Doers com dez perfis autorizados; estado de trabalho observado, conversas privadas com continuidade, tarefas e reuniões de dois a quatro participantes com consolidação do Steve. Histórico persistente por usuário/empresa/agente, interrupção e aprovações nativas. Movimento do mapa é ambientação, não prova de trabalho. Marina/Eduardo e outros clientes não entram nesse escritório.
- **Rotinas reais:** owner e operator podem ativar/pausar e editar nome/agendamento. O formulário oferece horário diário, dias úteis e cron de cinco campos. Revisão, chave de idempotência e nova consulta confirmam o resultado; conflito ou falha não aparecem como sucesso. Pausar impede novos disparos, sem cancelar uma execução iniciada. Reativar uma rotina atrasada pode dispará-la na próxima verificação do Hermes.
- **Memória real:** consulta de itens existentes do perfil e edição autorizada por owner/operator, com revisão por impressão digital e confirmação por nova leitura. Alterações valem para novas sessões; sessões em andamento mantêm sua memória anterior. Não há inclusão/remoção. Itens com informações de acesso são omitidos.
- **Processos para leitura humana:** skills instaladas no perfil vinculado, com busca, categorias, instruções, listas e tabelas; conteúdo recebido é escapado, sem executar HTML ou scripts. Não há edição, execução ou ativação de processos pela plataforma. O endpoint e o navegador público confirmaram 59 processos reais no perfil do VPS. Fontes externas ao perfil não estão incluídas.
- **Estado e permissões:** Conexões usa os sinais disponíveis do Hermes; estado ausente ou antigo fica sem confirmação. Provedor sem evidência fica “Não verificado”. Heartbeat do agendador não comprova a saúde completa do agente. Viewer continua somente leitura; o backend verifica autorização e capacidades por empresa/agente a cada operação.
Login, convite, recuperação de senha, seleção de empresa/agente e modo local somente leitura continuam preservados. A demo permanece separada; o Office autenticado usa o Hermes real.

O `deploy/compose.platform.yml` conecta o painel aos serviços privados por sockets **AF_UNIX**. O container monta apenas bindings e diretórios dos sockets, sem cron, home Hermes, chaves nativas ou banco de conversas. O broker de controles mantém as operações delimitadas de cron/memória e a consulta de estado. A ponte Office separada mantém fila e histórico em SQLite e chama a API Hermes somente em `127.0.0.1:8642`, com dez chaves distintas por perfil. A API pública valida sessão, empresa, agente e papel; conversas pertencem também ao usuário autenticado. Novas sessões são criadas no servidor, sem selecionar sessões antigas de canais.

**Estado observado na validação operacional anterior:** 12 rotinas, seis habilitadas e seis pausadas; contagem observada naquela validação, sem alterações pelos controles. O motivo da diferença frente ao registro histórico 7/5 não foi investigado. Gateway PID `1661845`, após reinício supervisionado com ausência de trabalho/entregas pendentes confirmada; WhatsApp, Slack e API nativa conectados, serviços saudáveis. Imagem daquela revisão: `sha256:078ae823ffb20c6aaa9bc9fa00b6c5239549bc6108fbadc735af2293ebd314b0`; registro de aceite e republicação em `docs/operacao/office-rollout.md`.

**Validação atual:** 71 testes locais e Linux passaram, incluindo escopo por empresa/usuário, idempotência, recuperação de resposta perdida, cancelamento, aprovações e consolidação real no protocolo. No ambiente publicado, o chat retornou `OFFICE_OK`; a reunião produziu duas contribuições reais e a consolidação do Steve. A tarefa Ops Operator concluiu com `TAREFA_OK` e o resultado 42 após negação de uma aprovação nativa na UI. A interrupção também passou: execução inicialmente em andamento ficou “Interrompida”, preservando a saída parcial. Nenhuma mensagem externa foi enviada nesses testes. A validação histórica de controles e seus limites móveis estão preservados abaixo.

## Histórico da revisão de controles · 11/11/2026

**Validação daquela revisão:** 52 testes locais e os mesmos 52 na imagem Linux passaram, assim como `npm run check`. O reteste Linux usou `--network none` e `--cap-drop ALL`. A fixture descartável validou no navegador pausa/reativação, nome/horário, edição de memória, processos legíveis sem execução de script e viewer de uma segunda empresa sem controles ou conteúdo da primeira. O teste nativo de cron no VPS passou em diretório temporário: ativação/pausa, nome, horário/fuso, nova leitura, revisão em conflito e preservação dos demais campos. A auditoria bloqueou rede, subprocessos e gravações fora de `/tmp`; o teste nativo de memória temporária também passou. Nenhum desses testes alterou rotinas reais de clientes.

Na conferência daquela revisão, o broker privado estava ativo como UID 999, com aproximadamente 18 MB e `NRestarts=0`; os retornos reais indicaram **12 rotinas, 59 processos e 18 itens de memória**, sem exibir seu conteúdo sensível na validação. O Steve permaneceu com PID 1602433, canais conectados e zero reinícios. A checagem final confirmou zero registros de mutação no broker de produção. A imagem publicada é `sha256:08ebe3e43a4561dd32732275ae3d49a9af5207e7e01ff5609871ddc4a020d99a`.

## Histórico da implantação Hostinger anterior · 11/11/2026

A versão anterior do painel foi publicada em **https://doers.srv1954243.hstgr.cloud/**, com HTTPS/Traefik e autenticação Supabase. Container `doers-platform` em `/srv/doers/platform`, processo sem privilégios, raiz somente leitura, sem porta pública própria e reinício automático. Configuração e bindings ficam em diretório privado no VPS. A API pública sem sessão retorna 401. Os 21 testes passaram na imagem Linux com `python -m unittest discover -s backend -t .`; `-t .` evita conflito do módulo `backend/platform.py` com `platform` da biblioteca padrão.

**Cutover do Steve concluído:** Hermes v0.23.1 no VPS, com serviço habilitado para iniciar automaticamente, WhatsApp e Slack conectados. O conjunto Doers inclui principal + nove perfis auxiliares; o Hermes Hostinger v0.21.0 anterior foi preservado. O Steve no Mac está cercado contra reativação dos canais, com suas sete rotinas antes ativas pausadas; os demais perfis locais foram preservados.

Na implantação anterior, o binding privado `cronro` ficou operacional: o painel consultava o cadastro vivo do VPS por montagem somente leitura dos arquivos cron necessários, sem montar credenciais ou sessões WhatsApp. Estado preservado: **12 rotinas, 7 ativas e 5 pausadas**. Cinco rotinas já registravam último resultado `blocked_config` na origem; esse resultado independe do estado habilitada/pausada e não foi corrigido nessa migração. A rotina Fazenda passou numa execução natural após a correção dos paths Linux do worker. O backend OpenAI Codex aceitou a credencial no VPS: catálogo autenticado HTTP 200, com dez modelos, sem geração ou ferramentas.

A conta titular e a membership **Doers/owner estão confirmadas**. Composio principal concluiu a autenticação e passou em validação independente de initialize/list tools, com 12 ferramentas. OAuth de perfis auxiliares continua pendente. O reinício final foi concluído após confirmar ausência de trabalho e entregas pendentes; `TZ=America/Sao_Paulo` está aplicado ao serviço, com drain desativado, reinício automático habilitado e WhatsApp/Slack reconectados. A resposta de ponta a ponta ao “oi” do usuário ainda não foi confirmada.

Site URL do Supabase aponta para o endereço HTTPS; retorno local `http://127.0.0.1:4188` mantido explicitamente na allowlist. Nenhum e-mail adicional foi disparado nesta implantação.

Arquivos: `deploy/Dockerfile`, `deploy/compose.platform.yml`, `notes/hostinger-rollout.md`, `notes/steve-migration-inventory.md`, `notes/hermes-linux-stage.md` e `notes/steve-primary-fence-plan.md`.


## Acesso por empresa · 11/11/2026

A base de acesso está implementada e publicada: login/convite com Supabase Auth, seleção de empresa e agente, catálogo protegido e leitura do Hermes com vínculo privado por empresa + agente. A revisão publicada acrescenta as operações controladas descritas no início deste documento. O piloto local pode ser executado separadamente em http://127.0.0.1:4187/. O modo SaaS permanece fechado se sua configuração estiver ausente; nunca usa o Steve local como fallback.

**Estado da implantação:** `doers-agents` criado na AMR, região São Paulo, no plano gratuito autorizado. O usuário autorizou pausar `go-primal`, confirmado INACTIVE. Banco/Auth Supabase online em `ldujtpsplegxekixnvsn`; painel HTTPS publicado na Hostinger e binding operacional com o Steve no VPS. `npm run dev:platform` / porta 4188 e `npm run dev` / porta 4187 permanecem opções locais de desenvolvimento e piloto.

As migrations de acesso foram aplicadas no projeto novo e o teste RLS transacional passou no PostgreSQL hospedado. Advisor de segurança sem avisos; o aviso de performance de Auth foi corrigido em `membership_auth_initplan`. Resta apenas o aviso informativo de índice ainda sem uso em um banco novo ([explicação](https://supabase.com/docs/guides/database/database-linter?lint=0005_unused_index)). Cadastro Doers + Steve criado, binding Hermes privado configurado e endpoints sem autenticação retornam 401. O convite inicial e o provisionamento administrativo foram concluídos; titular e membership Doers/owner confirmados. Não havia conta antiga no projeto para remover.

Configuração local em `.local/platform.json` e `.local/agent-bindings.json`, fora do Git e dos arquivos públicos; a produção usa configuração privada no VPS. Site URL do Auth ajustado para o endereço HTTPS publicado, mantendo o retorno local autorizado. Nenhuma credencial de serviço é usada pelo painel.

- [Banco e provisionamento](../../supabase/README.md): migration, permissões, criação explícita de memberships e vínculo Hermes.
- `.env.example`: variáveis sem segredos. Exportar no processo; o runner não carrega esse arquivo automaticamente.
- `npm ci && npm run build`: gera o cliente Supabase empacotado localmente, sem CDN. Dependências e lockfile fixados.

O frontend usa sessão do SDK na sessão da aba, verifica os dados pelo backend e limpa resultados ao trocar de empresa/sair. Usuários novos não ganham acesso automaticamente. A liberação inicial de empresas/agentes é administrativa e manual; na nova revisão, owner/operator recebem os controles de rotinas e edição de memórias existentes quando o broker os permite; viewer mantém apenas consulta. Processos são leitura das skills do perfil, e Conexões informa estados observados. Edição de processos e gestão de conexões continuam indisponíveis. O Office real descrito no início está publicado; os fluxos demonstrativos permanecem separados.

### Recuperação de senha

O login lembra até cinco e-mails autenticados neste dispositivo e projeto Auth. As contas recentes podem ser selecionadas ou esquecidas; escolher outra conta limpa a senha do formulário. A lista guarda somente e-mails no `localStorage`, sem senhas ou tokens. Sessões continuam separadas por aba em `sessionStorage`; sair encerra a sessão e preserva apenas as sugestões de e-mail. A lista começa a ser preenchida com os próximos logins por senha concluídos. O preenchimento de senha continua a cargo do navegador ou gerenciador de senhas.

O login inclui “Esqueci minha senha”, pedido de link com resposta genérica, reenvio com intervalo e tela de nova senha/ confirmação. O SDK trata o retorno oficial do Auth, remove os parâmetros sensíveis da URL e a API valida a sessão/UUID antes da alteração. Recuperação fica separada do painel, permanece ao recarregar e cancelar encerra a sessão local. Depois da troca, o usuário volta ao login.

QA histórico em fixture local descartável: pedido/cooldown, link válido, reload, confirmação divergente, alteração de senha fictícia, novo login, link expirado com sessão anterior e cancelamento seguido de reload. Nenhuma senha real foi definida, e nenhum e-mail real foi disparado na validação. Tela final conectada ao Auth real em `test-results/platform-login-recovery.jpg`. A conta titular e seu provisionamento administrativo já estão confirmados no estado atual.

### Evidências históricas da primeira etapa de acesso

Na primeira etapa, 21 testes Python passaram (10 de leitura local e 11 de autenticação/autorização/API), mais verificação JavaScript e bundle. A migration e `supabase/tests/rls_access.sql` passaram em PostgreSQL 17 real, num cluster temporário isolado com o subconjunto Auth de teste em `scripts/rls-local-auth.sql`. As verificações cobrem dois clientes, IDs/metadados forjados, conta sem acesso, revogação e bloqueio de escrita. Esse shim nunca deve ser instalado no Supabase hospedado.

No navegador, validamos login, seleção de empresas, sessão após recarregar, logout sem dados residuais, conta sem membership e layout/menu móvel. `scripts/serve-ui-fixture.py` fornece o ambiente de teste explícito em loopback 4198, com Auth/REST simulados e arquivos Hermes descartáveis; não toca os dados reais. A captura `test-results/platform-login-qa.jpg` é dessa validação. O RLS também passou no projeto Supabase hospedado. A conta titular e a membership owner foram confirmadas posteriormente à validação com fixture.


## Histórico — piloto de consulta local · 11/11/2026

Esta seção registra o piloto anterior ao corte para Hostinger. A entrada local do piloto mostra o Steve e suas rotinas em **http://127.0.0.1:4187/#routines**. O protótipo completo continua separado em `?demo=1` / `demo.html`. A publicação anterior no Sites é demonstrativa; a integração real atual foi publicada na Hostinger conforme o estado no início deste documento.

- Fonte: cadastro `cron/jobs.json` do perfil principal Hermes (`~/.hermes` por padrão), cuja identidade Steve foi confirmada no `SOUL.md` local. Leitura nova em cada clique em Atualizar; nenhum dado real é persistido no navegador ou incorporado aos arquivos estáticos.
- Implementação: API FastAPI em `backend/` e interface em `dist/live.js`. O dashboard/API de gestão Hermes não estava ativo localmente; o adaptador lê uma projeção limitada do cadastro, sem executar o CLI ou importar os helpers Hermes que podem reparar/gravar o arquivo.
- Consulta: nomes, ativação/pausa, horários, último resultado registrado, skills e tipo de destino. Prompts, saídas de tarefas, números, credenciais e mensagens de erro completas não são expostos.
- Identidade e escopo do piloto: só o perfil principal estava cadastrado nessa primeira conexão. Ele contém também rotinas com nomes de clientes; não inferimos propriedade empresarial pelo nome nem agregamos outros perfis nessa projeção. O acesso por empresa foi implementado posteriormente no modo SaaS descrito acima.
- Estado: o sinal recente é o heartbeat do agendador, não comprovação de que o agente, provedor ou WhatsApp estão saudáveis. Os horários são exibidos em `America/Sao_Paulo`; próximas ocorrências de rotinas pausadas não são mostradas como futuras. Nenhuma rotina foi criada, alterada ou executada por esta integração.

### Iniciar a integração

Python 3.9+ e Node disponíveis. Dependências diretas estão fixadas em `backend/requirements.txt`. Para instalar em ambiente isolado:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
npm run dev
```

Na máquina desta entrega as dependências já estavam disponíveis em `python3`; `npm run dev` é suficiente. `DOERS_HERMES_HOME` permite apontar o adaptador para o diretório do Steve em outro ambiente; `DOERS_PANEL_PORT` altera a porta local e `DOERS_DISPLAY_TIMEZONE` o fuso de exibição. O mapeamento deste piloto continua sendo um único agente `steve`; não use essas opções como roteamento por usuário.

### Limite histórico do piloto local

O processo escuta apenas em `127.0.0.1`, valida Host/Origin, rejeita consultas de navegador de outra origem, exige cabeçalho próprio e só oferece GETs de dados. Isso é uma proteção do piloto local, **não autenticação de clientes**. Não exponha esse serviço por túnel público nem troque o bind sem implementar autenticação, autorização e isolamento. Dados de acesso local são acessíveis ao operador da máquina. A produção atual usa Supabase Auth, autorização por empresa e VPS; este trecho descreve somente o piloto local.

### Verificar

`npm test` valida leitura sem gravação, atualização, campos privados omitidos, ausência/corrupção do cadastro, estado vazio, rotinas pausadas, flags inconsistentes, heartbeat, bloqueio de escrita/origens externas e isolamento das rotas. `npm run check` valida sintaxe dos módulos.

Validação em 11/11/2026: 10 testes automatizados passaram; módulos JavaScript passaram na verificação de sintaxe. No navegador, conferidos resumo real (12 rotinas, 7 habilitadas, 5 pausadas), busca, filtros, detalhes, ausência de resultados, perda de conexão sem reaproveitar dados antigos e recuperação ao tentar novamente. Evidência local em `test-results/steve-hermes-real.jpg`. Alertas de horário vencido usam a hora da consulta com tolerância de dois minutos, evitando tratar o intervalo normal do agendador como falha.

## Demonstração preservada

Protótipo da central de agentes da Doers, com estrutura inspirada no painel StationZero fornecido como referência. Identidade visual baseada na direção Avanço / Contraste: tons neutros, assinatura tipográfica atual sem personagem e Manrope na interface. Logo aplicada a partir de `07_outputs-review/logo-whatsapp-v01/doers-branco-fundo-preto.png`, preservando seu desenho.

## Explorar

- **Escritório (`#office`):** página completa inspirada no Pixel Agents, com cenário e personagens originais em SVG; mesas clicáveis, movimento ambiente, conversa demonstrativa, execução de tarefa, visita a um colega, reunião com seleção de participantes, conversa coletiva e resumo salvo no navegador. Seletor entre Showroom, Doers e eContabi; conversas e históricos separados por ambiente.
- **Visão geral:** estado do agente, métricas demonstrativas, atividade, próximas rotinas, configurações e conversa simulada.
- **Rotinas:** consultar, filtrar, criar, editar e pausar rotinas.
- **Processos:** consultar etapas, editar e executar demonstrações com registro na atividade.
- **Memória:** grafo ilustrativo, lista, busca, filtros, inclusão e edição de informações com origem e contexto.
- **Conexões:** adicionar um número de demonstração em quatro etapas (identificação, pareamento, grupos, revisão); gerenciar grupos, simular desconexão, reconectar e desvincular.

## Limites desta versão

Em `demo.html`, todos os dados e execuções são demonstrativos. Alterações ficam no armazenamento local do navegador. O QR é ilustrativo e não deve ser escaneado. Nenhuma mensagem é enviada; a demonstração não se conecta com WhatsApp, IA, Google, VPS ou agentes reais. Marina, Eduardo e criação de novos agentes aparecem como contexto de expansão.

O menu de perfil permite **Restaurar cenário inicial**. Dados de clientes, áudios e credenciais não foram incorporados ao protótipo.

Na aba Escritório, os cargos, tarefas e falas de Marina e Eduardo são exemplos para demonstrar a experiência. O Showroom reúne os três personagens somente para avaliação visual; não representa compartilhamento de dados entre clientes. Os resumos de reuniões são sugestões pré-definidas, não atas produzidas por IA. O histórico do Escritório usa uma chave própria (`doers-office-demo-v1`) e não é apagado pelo botão de restaurar o cenário do Steve.

### Validação da aba Escritório

Verificado em navegador: visita do Steve à Marina e retorno com resposta; envio de mensagem individual; mensagem do Showroom não aparece no escritório Doers; seleção dos dois agentes da eContabi; reunião, mensagem coletiva, encerramento e resumo; histórico preservado após recarregar; tarefa de demonstração; menu móvel e ausência de transbordamento horizontal da página. O mapa pode ser deslocado horizontalmente em telas pequenas. Sem erros de console nos percursos testados. Movimento ambiente pode ser pausado e respeita a preferência de movimento reduzido.

Referência visual: https://github.com/pixel-agents-hq/pixel-agents. Nenhum código, sprite ou asset desse repositório foi incorporado. `office-art.js` contém as ilustrações originais da demo.

## Executar localmente

Execute `npm run dev` conforme as instruções da integração acima. Abra http://127.0.0.1:4187/?demo=1 para explorar os dados fictícios. Use `npm run check` para verificar a sintaxe dos módulos.

## Validação realizada

Em 10/11/2026: navegação entre as cinco áreas; criação e ativação de rotina; persistência após recarregar; edição de memória; execução simulada de processo; fluxo completo de conexão com erro de pareamento, nova tentativa, seleção de grupo e revisão; menu móvel e modal de conexão em viewport de 390 px. Nenhum erro de console observado durante esses percursos. Cenário inicial restaurado ao concluir.

## Arquivos

`dist/` contém o site estático. `.openai/hosting.json` mantém o identificador do site privado. `test-results/` guarda evidências locais de revisão e não integra a publicação.

### Cadastro por convite

Login agora usa acesso por convite. O e-mail de convite oficial foi disparado pelo dashboard Supabase autorizado pelo usuário. Ao abrir o link, `type=invite` é validado pelo SDK e pela API e exibe “Defina sua senha” / “Concluir cadastro”. O marcador de convite preserva o fluxo ao recarregar; expiração pede um novo convite. A permissão da empresa é cadastrada pelo operador, nunca concedida pelo navegador. Conta titular e membership Doers/owner estão confirmadas; o convite inicial não é mais uma pendência.

QA com fixture: convite válido, reload preserva tipo, definição de senha fictícia, retorno ao login e convite expirado. Evidência: `test-results/invite-password-qa.jpg` (conta fictícia); evidência do envio real em `test-results/invitation-sent.jpg`. Nenhuma senha real foi definida pelo assistente.

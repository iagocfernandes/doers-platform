# Arquitetura da plataforma Doers

Guia técnico para quem desenvolve a plataforma: pessoas do time, Claude e Codex. O fluxo de trabalho (issues, branches, PRs e publicação) está em [CONTRIBUTING.md](CONTRIBUTING.md). As decisões duráveis estão em [docs/decisoes/decisoes-plataforma.md](docs/decisoes/decisoes-plataforma.md).

A Doers não desenvolve o agente: hospeda o Hermes e se conecta a ele pela API, por plugin ou por configuração, nesta ordem. Ver a [decisão 23](docs/decisoes/23-aproveitar-o-hermes.md).

## Glossário

- **Office:** o nome veio do escritório visual, mas hoje designa duas coisas diferentes. No **backend** (`backend/office_*.py`, `doers-office.service`, rotas `/api/agents/{id}/office…`) é o host do chat, do Trabalho e das mídias de cada agente, e está **ativo**. No **frontend**, `office-3d*`, `office-lighting`, `office-day-night` e `office-time-*` são o Escritório 3D, que está **congelado**. Renomear exige mexer em units, deploy e tenants, e fica para um PR próprio.
- **Trabalho:** projetos, tarefas e páginas de tarefa no painel (`dist/work-*`, `workspace-*`, `task-page*`, `backend/office_work*.py`). É a parte que antes chamávamos de "estilo Notion"; está ativa.
- **Agente principal:** o agente de cada organização que também vive no painel como assistente (na Doers, o Steve). Ver o item 15 e a [decisão 20](docs/decisoes/20-nucleo-modular.md). O [plano atual](docs/PLANO.md) distingue requisitos do núcleo, implementação e publicação.
- **Tenant:** uma organização cliente, com o próprio runtime Hermes em container (`deploy/tenants/`).

## Ambiente de desenvolvimento

1. Use um checkout local do repositório privado `iagocfernandes/doers-platform`, separado de `/srv/doers/platform/app`, que atende produção. Confira `git remote -v`, `git status --short` e o commit atual.
2. Leia o [README](README.md) e este guia. As notas em `docs/` registram momentos diferentes: números de testes, imagens e PIDs antigos não comprovam o estado atual.
3. Execute os comandos abaixo. Faça alterações pequenas em uma branch e abra revisão com o resultado dos testes e as limitações que permanecerem.

```sh
npm ci
npm run build
npm run build:office
npm run check
npm run check:office3d
node scripts/check-agent-appearance.mjs
python3 -m pip install -r backend/requirements.txt
python3 -m unittest discover -s backend -t . -p 'test_*.py' -v
```

Use Node 24 e Python 3.12 para reproduzir o CI. Instale as dependências Python em um ambiente virtual do workspace. O Python usado pelos brokers Hermes é o ambiente gerenciado do próprio Hermes; não substitua esse ambiente por um `pip install` genérico.

## Arquitetura que precisa permanecer funcionando

| Parte | Código principal | Execução atual prevista pelo deploy |
| --- | --- | --- |
| Interface, Office 3D e editor | `dist/live.js`, `dist/office-live.js`, `dist/office-3d*.js`, `dist/agent-editor.js`, `dist/agent-appearance.js` | Arquivos locais servidos pelo painel; bundles em `dist/vendor/` |
| API autenticada | `backend/app.py`, `backend/platform.py` | Container FastAPI; Supabase Auth, memberships, organização e agente |
| Controle e perfis | `backend/broker.py`, `backend/agent_profiles.py` | Serviço privado no host, socket `/run/doers-control/broker.sock` |
| Conversas, reuniões e mídia | `backend/office_actions.py`, `backend/office_live.py` (passos e texto ao vivo), `backend/office_work.py`, `backend/office_media.py` | Serviço Office, SQLite privado e API Hermes em loopback |
| Arquivar e excluir conversas | `backend/office_archive.py`, `dist/conversation-options.js` | O mesmo serviço Office. Excluir usa a rota nativa do Hermes (`DELETE /api/sessions/{id}`) e guarda em `office_session_removals` o que ele ainda não confirmou |
| Canais e tópicos da empresa | `backend/office_channels.py`, `backend/office_channel_routes.py`, `dist/channels-page.js` | O mesmo serviço Office. O agente responde por uma sessão nativa de quem o chamou, fora das conversas privadas |
| Rotinas que publicam em um canal | `backend/office_routines.py`, `backend/routine_runs.py`, `dist/channel-routines.js` | O Office guarda o vínculo com o canal; o serviço de controle cria a rotina nativa e lê o que o Hermes guardou de cada execução. Esses pedidos têm uma fila própria no Office (`side_operations`), para um agente lento não segurar a leitura das conversas; enviar espera no máximo 3 s |
| Arquivos de um canal | `backend/office_media.py`, `backend/office_channels.py`, `dist/channels-page.js`, `dist/chat-file-preview.js` | Ficam no banco do Office com o escopo `channel`: só a rota do canal os entrega, para quem lê aquele canal. As rotas de anexo privado não os alcançam. Cada rotina tem a sua pasta de saída na mídia do Office |
| Organização do Work | `backend/office_workspace_library.py`, `dist/workspace-sidebar.js`, `dist/workspace-trash.js`, `dist/workspace-search.js`, `dist/workspace-share.js` | O mesmo serviço Office, com tabelas próprias. A lixeira só esconde; a busca confere o acesso antes de procurar ([contrato](docs/specs/organizacao-do-work.md)) |
| Cartões do Espaço de trabalho nas conversas | `backend/office_work_cards.py`, `dist/work-cards.js`, `dist/work-beside.js`, `dist/work-picker.js` | A mensagem guarda só o link. `GET …/work/cards` lê até 40 itens de uma vez e confere o acesso da pessoa a cada um. Ao lado da conversa abrem o editor real das páginas e a tela real das bases (`beside`), com o mesmo salvamento. Cada rascunho tem um dono (`dist/work-autosave.js`): abrir a página em outro painel leva o rascunho, e o painel anterior para de escrever |
| O agente lê os cartões | `backend/office_work_reading.py` | O conteúdo dos itens ligados na mensagem entra no pedido, uma vez, no primeiro envio, como dado. Na conversa direta vale o acesso de quem pediu; no canal, só o que a empresa toda pode ver, porque todos leem a resposta. Soma até 32 mil caracteres, abaixo do corte silencioso de 65.536 do Hermes. As tarefas enviadas na conversa também podem ser editadas pelo agente (`trusted_tasks`) |
| O agente usa o Espaço de trabalho | `backend/office_work_tools.py`, `backend/work_markdown.py`, `deploy/hermes_plugin/doers-painel` | A ferramenta `doers_espaco_de_trabalho`, do plugin, só leva o pedido. O Office confere a cada chamada que o pedido está em andamento e que a pessoa ainda tem acesso, e guarda as ações, os limites e as mensagens; uma ação nova não exige trocar o plugin. No canal, só acha e cria o que a empresa toda vê. A mesma chamada repetida no mesmo pedido não cria duas vezes. Os links de resposta trazem só `#work/...` |
| Inteligência e credenciais | `backend/provider_service.py`, `backend/provider_native.py`, `backend/provider_native_worker.py` | Serviço separado por binding; credenciais no home privado, nunca no navegador |

Os arquivos em `deploy/` definem a imagem do painel, o Compose e as units systemd. O painel monta bindings e sockets **AF_UNIX**; não recebe o home Hermes ou as chaves nativas. O runtime do Steve usa `/srv/doers/steve`; a fonte Hermes fica em `/srv/doers/steve-runtime/source`. Configuração privada da plataforma fica fora do Git, em `/srv/doers/platform/config`; dados dos serviços ficam em `/srv/doers/platform/control` e `/srv/doers/platform/office`.

Esta aplicação depende desses serviços residentes no mesmo host. Uma publicação direta na Vercel não reproduz os sockets Unix, o runtime Hermes e os bancos locais. O destino deste projeto é **Hostinger**; qualquer mudança de hospedagem precisa redesenhar essas fronteiras explicitamente.

## Estado da personalização no código

O editor usa os endpoints `GET/POST /api/agents/{agent_id}/profiles`, `PATCH /api/agents/{agent_id}/profiles/{profile_id}` e `POST /api/agents/{agent_id}/profiles/visibility`. O agente no catálogo Supabase é o vínculo operacional; cada perfil Hermes é um agente completo no seletor. A identidade é (organização, UUID pai, perfil). O ID interno do frontend usa pai~perfil; o HTTP envia o UUID pai e ?profile_id=perfil. Escritório, histórico e cadastro permanecem no espaço; rotinas, processos, memória, runtime e provedor respeitam o perfil escolhido.

1. **Identidade e aparência:** nome, função, departamento, SOUL e aparência pertencem a cada perfil. Os valores e enums aceitos estão em `backend/agent_profiles.py` e `dist/agent-appearance.js`; mantenha esses contratos alinhados. Escrita exige revisão, chave de idempotência e papel owner/operator.
2. **Equipe inicial:** “Só Steve” altera a composição visível, preservando perfis, históricos e runtime. Restaurar usa a composição anterior. Existem no máximo dez perfis visíveis e 32 registrados; novos agentes recebem um perfil Hermes novo, sem clonar canais ou histórico.
3. **Integrações:** a seleção usa somente handles existentes no catálogo autorizado (`source_profile_id` e `server_name`). O cliente não escolhe paths, URLs, comandos nativos ou segredos. Um perfil novo começa sem integrações; importações copiáveis usam variáveis privadas com prefixo `DOERS_MCP_`.
4. **Próxima verificação de produto:** testar criação, edição, importação/remoção e retorno ao Office com a conta autorizada, incluindo tela estreita e teclado móvel. Conferir que nomes só aparecem por seleção/foco, sem nuvem de títulos no enquadramento geral e o formulário sem perda de rascunho. O CI não substitui essa validação visual.

Os testes `backend/test_agent_profiles.py` e `scripts/native-agent-profiles-smoke.py` cobrem o contrato e a compatibilidade nativa. O smoke nativo foi exercitado com o Hermes instalado em fixture temporária, sem inferência e com sockets externos bloqueados. Execute-o somente com o interpretador/site-packages correto, mantendo a barreira de `/tmp`; ele não é um comando para provisionar agentes reais.

## Limites que a interface deve informar com precisão

- Perfis do Office compartilham o usuário do sistema. Restrição de ferramentas não equivale a isolamento de filesystem, subprocessos ou clientes adversariais. Perfis nomeados também podem herdar autenticação de provedor do root Hermes; o serviço de provedor isolado recusa esses homes como fronteira independente.
- A política de integrações usa `platform_toolsets.api_server`, preservando outras plataformas. `mcp_servers: {}` ou uma lista vazia de toolsets, isoladamente, não garantem a ausência de ferramentas; o resolver nativo é a autoridade. Todo agente criado pelo painel recebe `BASIC_TOOLSETS` (memória, Skills, tarefas, web e visão) mais as integrações escolhidas; `no_mcp` só impede servidores não escolhidos. Terminal e arquivos só entram quando o agente tem uma [sala de trabalho](docs/decisoes/28-sala-de-trabalho-do-agente.md), um container isolado só dele; sem ela ficam fora, porque os perfis dividem o usuário do sistema. A ferramenta de código e o navegador ficam sempre fora. A web do agente não alcança a rede interna, mas pode levar texto para fora numa URL: avaliar esse risco antes de ligar uma integração com dados privados. Agentes criados antes continuam sem ferramentas até a próxima gravação das integrações; a limpeza de importações antigas, quando pendente, também aplica a política ao iniciar.
- `GET /p/{perfil}/v1/toolsets` confirma a exposição de toolsets configuráveis, mas não comprova uma conexão MCP autenticada. Mantenha “não verificada” enquanto não existir evidência específica. OAuth pode exigir nova autorização; importar configuração não transfere consentimento.
- Alterações de SOUL e ferramentas valem para novas sessões; uma sessão em andamento pode manter a configuração anterior. Ocultar um perfil não pausa seus canais, cron ou trabalho atual.
- Não versione `.env`, `.local`, `auth.json`, bindings privados, chaves SSH, tokens, SQLite de produção, mídias ou transcrições reais. O workspace do Steve precisa de acesso próprio ao repositório; não deve receber a chave root do VPS nem credenciais administrativas de outra sessão.

## CI e publicação

`.github/workflows/ci.yml` roda em pull request e em push na `main`, menos quando só mudam `docs/` e os `.md` da raiz (nesse caso também não há imagem nova): instala dependências fixadas, gera os bundles, verifica JavaScript e o comportamento 3D, roda o backend em Python 3.12, constrói a imagem e repete os testes na imagem com rede desativada e raiz somente leitura.

`.github/workflows/release.yml` roda depois de um CI aprovado na `main`. Ele publica a imagem do painel no GHCR, identificada por digest, e gera o `release.json` do commit. O GitHub não guarda credencial do servidor.

No servidor, o deployer (`deploy/deployer/`) confere o `release.json`, espera o Office ficar ocioso, troca painel e brokers juntos, faz o healthcheck e volta à versão anterior se algo falhar. O monitor (`deploy/monitor/`) avisa quando o estado da plataforma muda. Os dois estão no repositório mas **ainda não foram instalados no servidor**; a lista do que falta está no item 12 de [docs/decisoes/decisoes-plataforma.md](docs/decisoes/decisoes-plataforma.md).

O painel, o broker de controles e a ponte Office precisam usar versões coerentes do protocolo. Atualizar apenas a imagem web não instala código novo nos serviços systemd. Antes de reiniciar a ponte Office ou o gateway, verificar runs e entregas pendentes. Reiniciar o gateway e reiniciar apenas o painel são operações diferentes.

Ao retomar, confirme primeiro o SHA publicado e o estado do CI. A existência deste documento não prova que produção foi atualizada.

## Provedor individual do Office

`backend/office_provider_service.py` cria um broker separado de conexão de IA para os agentes Doers. Cada perfil tem tentativas, cancelamento, idempotência e auditoria próprios. O serviço do João continua separado. O painel escolhe o socket Office pelo binding privado `provider_socket`; credenciais nunca entram no catálogo nem no Git. Uma credencial herdada do espaço é exibida como não verificada; a conexão própria não prova inferência até uma execução real.

## Novas organizações e conexões

Os bindings privados passam a resolver também `office_socket` e `integration_socket` por organização e agente. O painel não usa os sockets globais do ambiente como fallback. Na publicação, registrar os sockets explícitos dos bindings existentes antes de trocar a imagem; o cliente de provedor legado separado usa `provider_mode: isolated`. O provedor Office mantém o modo padrão `office`.

`deploy/tenants/` prepara um runtime novo em container, com filesystem, rede, sockets, memória e autenticação próprios. Não copiar home, histórico ou credenciais do Steve. O bootstrap recebe IDs por configuração privada; as imagens e as dependências do Hermes precisam corresponder à versão homologada. Aplicar a instrução permanente `i-have-adhd` em todos os canais.

O owner pode renomear a organização em Configurações da organização, preservando UUID e slug. A migration `20261116210236_organization_owner_name.sql` permite UPDATE somente em `name`, com RLS por membership owner ativo. Os testes de RLS usam banco temporário; não instalar os stubs de Auth em Supabase hospedado.

As áreas Canais e Integrações usam o broker privado. WhatsApp mostra QR com expiração e confirma sessão real antes de mostrar Conectado. O pareamento requer ação humana no celular. Os serviços Composio exigem uma chave privada do projeto. O botão Conectar cria a configuração de autenticação compatível e abre a autorização hospedada; Adicionar ferramenta consulta o catálogo com busca e paginação. Sem chave, a interface informa a ativação pendente e identifica as sugestões. Autenticar uma conta não configura automaticamente ferramentas Hermes. Leia `docs/operacao/tenant-integrations.md` antes de habilitar Composio.

Criar usuários sem comunicação requer Auth Admin `create_user` com confirmação administrativa; não usar convite, signup público ou recuperação quando o titular pediu ausência de e-mail. Uma conta existente não deve ter senha alterada durante provisionamento. Não executar Supabase CLI para buscar credenciais sem avaliar o chaveiro do macOS: nesta operação o CLI gerou solicitações repetidas de acesso. Preferir conectores e sessão administrativa já autenticada, sem enfraquecer permissões do chaveiro.


## Administração dos agentes · 09/12/2026

Prioridade do titular: memória, rotinas, processos, agentes, integrações e canais precisam
estar operacionais no app antes de qualquer outra feature. Plano, contratos e checklist em
[docs/operacao/hermes-agent-admin.md](docs/operacao/hermes-agent-admin.md). Memória ganhou incluir/remover,
rotinas ganharam criar/excluir e processos ganharam ativar/desativar, sempre com revisão,
idempotência, auditoria sem conteúdo e readback. Só a regra oficial guarda texto: as versões
aprovadas e as sugestões ficam em tabelas próprias do mesmo banco ([decisão 24](docs/decisoes/24-agente-da-empresa.md)). As funções nativas usadas ainda precisam
do smoke com o Hermes homologado (fase 1); sem suporte, o painel esconde a ação.
O smoke é o módulo `backend.native_admin_smoke`, rodado no servidor por
`deploy/run-native-admin-smoke.sh` com a mesma entrada do broker; roteiro na janela
[docs/operacao/janelas/marco-7-admin-nativa.md](docs/operacao/janelas/marco-7-admin-nativa.md).
Rode-o antes de liberar as fases 2–6. Conclusões e decisões
duráveis ficam em [docs/decisoes/decisoes-plataforma.md](docs/decisoes/decisoes-plataforma.md),
espelhado no Notion "Steve · Assistente Executivo".
Trabalho de desenvolvimento pode ser delegado ao Codex em lotes paralelos: ver
[docs/historico/tasks-codex/README.md](docs/historico/tasks-codex/README.md).

## Gestor compartilhado · 15/11/2026

O titular escolheu compartilhar tarefas, projetos, propriedades e views entre membros
da organização no mesmo binding. Preserve a separação de conversas por ator e a
identidade do aprovador de cada execução. `office_work_audit` é aditiva, sem texto
privado. A publicação exige painel e ponte Office coerentes. Ver
[contratos e limites](docs/operacao/work-manager-rollout.md). Propostas do Steve usam
`work_open`/`work_update`, com Aplicar explícito e revisão confiável.

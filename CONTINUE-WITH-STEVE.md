# Continuar o desenvolvimento com Steve

Abra uma branch no checkout dedicado da plataforma, leia este arquivo e execute os testes antes de alterar produção. O objetivo continua sendo evoluir a personalização individual dos agentes e o uso no celular; transferir o desenvolvimento para Steve não encerra essas entregas.

## Começar pelo código certo

1. Use o repositório privado `iagocfernandes/doers-platform`, no workspace `/srv/doers/steve/workspace/doers-platform`. Confira `git remote -v`, `git status --short` e o commit atual. O checkout de desenvolvimento deve ficar separado de `/srv/doers/platform/app`, que atende produção.
2. Leia `README.md`, `notes/provider-connections-rollout.md` e `notes/office-rollout.md`. As notas registram momentos diferentes: números de testes, imagens e PIDs antigos não comprovam o estado atual.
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
| Conversas, reuniões e mídia | `backend/office_actions.py`, `backend/office_work.py`, `backend/office_media.py` | Serviço Office, SQLite privado e API Hermes em loopback |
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
- A política de integrações usa `platform_toolsets.api_server`, preservando outras plataformas. `mcp_servers: {}` ou uma lista vazia de toolsets, isoladamente, não garantem a ausência de ferramentas; o resolver nativo é a autoridade. `no_mcp` e a verificação da política fazem parte da implementação.
- `GET /p/{perfil}/v1/toolsets` confirma a exposição de toolsets configuráveis, mas não comprova uma conexão MCP autenticada. Mantenha “não verificada” enquanto não existir evidência específica. OAuth pode exigir nova autorização; importar configuração não transfere consentimento.
- Alterações de SOUL e ferramentas valem para novas sessões; uma sessão em andamento pode manter a configuração anterior. Ocultar um perfil não pausa seus canais, cron ou trabalho atual.
- Não versione `.env`, `.local`, `auth.json`, bindings privados, chaves SSH, tokens, SQLite de produção, mídias ou transcrições reais. O workspace do Steve precisa de acesso próprio ao repositório; não deve receber a chave root do VPS nem credenciais administrativas de outra sessão.

## CI e publicação automática na Hostinger

`.github/workflows/ci.yml` executa em push e pull request: instala dependências fixadas, gera os bundles, verifica JavaScript e comportamento 3D, roda o backend em Python 3.12, constrói a imagem e repete os testes na imagem com rede desativada e raiz somente leitura. O download de dependências e a construção precisam de rede; o teste do container usa `--network none`.

Este workflow é **CI somente**: não publica imagem, não acessa GHCR e não instala ou reinicia serviços da Hostinger. As actions usam os majors documentados oficialmente: [checkout](https://github.com/actions/checkout), [setup-node](https://github.com/actions/setup-node) e [setup-python](https://github.com/actions/setup-python). Os testes DOM do editor, reuniões, mídia, gravação e contexto também rodam no CI com jsdom fixado no lockfile.

O próximo estágio de entrega é **testes → imagem identificada pelo commit/digest → deploy com credencial restrita da Hostinger → healthcheck e rollback**. A credencial de deploy deve permitir apenas a operação necessária no projeto, sem entregar root ao agente ou ao workflow. Publique somente commits aprovados da branch definida; falha de teste deve bloquear o deploy.

O painel, o broker de controles e a ponte Office precisam usar versões coerentes do protocolo. Atualizar apenas a imagem web não instala código novo nos serviços systemd. Antes de reiniciar a ponte Office ou o gateway, verificar runs e entregas pendentes, drenar novas entradas quando necessário e deixar os trabalhos em andamento concluírem. Preserve bancos e configuração; confirme o serviço novo antes de retirar a versão anterior. Reiniciar o gateway e reiniciar apenas o painel são operações diferentes.

Ao retomar, primeiro confirme o SHA realmente publicado, a situação do CI e se o deploy automático já foi instalado por outra etapa. Registre a próxima mudança em uma branch; não trate a existência deste documento como prova de que produção foi atualizada.

## Retomada pelo chat do app

Pedido do titular para continuar: “Steve, continue o desenvolvimento da plataforma Doers. Leia `/srv/doers/steve/workspace/doers-platform/CONTINUE-WITH-STEVE.md`, confira o Git e me ajude a implementar a próxima melhoria em uma branch.”

O chat não importa automaticamente esta sessão do Codex. Este arquivo e os commits são o contexto durável. A cópia de trabalho permite editar e testar; publicação na Hostinger não é automática enquanto não houver um workflow de deploy com credencial restrita. Não tente usar Docker/sudo ou alterar serviços de produção fora do procedimento autorizado. O CI existente só valida.

## Provedor individual do Office

`backend/office_provider_service.py` cria um broker separado de conexão de IA para os agentes Doers. Cada perfil tem tentativas, cancelamento, idempotência e auditoria próprios. O serviço do João continua separado. O painel escolhe o socket Office pelo binding privado `provider_socket`; credenciais nunca entram no catálogo nem no Git. Uma credencial herdada do espaço é exibida como não verificada; a conexão própria não prova inferência até uma execução real.

## Novas organizações e conexões

Os bindings privados passam a resolver também `office_socket` e `integration_socket` por organização e agente. O painel não usa os sockets globais do ambiente como fallback. Na publicação, registrar os sockets explícitos dos bindings existentes antes de trocar a imagem; o cliente de provedor legado separado usa `provider_mode: isolated`. O provedor Office mantém o modo padrão `office`.

`deploy/tenants/` prepara um runtime novo em container, com filesystem, rede, sockets, memória e autenticação próprios. Não copiar home, histórico ou credenciais do Steve. O bootstrap recebe IDs por configuração privada; as imagens e as dependências do Hermes precisam corresponder à versão homologada. Aplicar a instrução permanente `i-have-adhd` em todos os canais.

O owner pode renomear a organização em Configurações da organização, preservando UUID e slug. A migration `20261116210236_organization_owner_name.sql` permite UPDATE somente em `name`, com RLS por membership owner ativo. Os testes de RLS usam banco temporário; não instalar os stubs de Auth em Supabase hospedado.

As áreas Canais e Integrações usam o broker privado. WhatsApp mostra QR com expiração e confirma sessão real antes de mostrar Conectado. O pareamento requer ação humana no celular. Os serviços Composio exigem uma chave privada do projeto. O botão Conectar cria a configuração de autenticação compatível e abre a autorização hospedada; Adicionar ferramenta consulta o catálogo com busca e paginação. Sem chave, a interface informa a ativação pendente e identifica as sugestões. Autenticar uma conta não configura automaticamente ferramentas Hermes. Leia `notes/tenant-integrations.md` antes de habilitar Composio.

Criar usuários sem comunicação requer Auth Admin `create_user` com confirmação administrativa; não usar convite, signup público ou recuperação quando o titular pediu ausência de e-mail. Uma conta existente não deve ter senha alterada durante provisionamento. Não executar Supabase CLI para buscar credenciais sem avaliar o chaveiro do macOS: nesta operação o CLI gerou solicitações repetidas de acesso. Preferir conectores e sessão administrativa já autenticada, sem enfraquecer permissões do chaveiro.


## Administração dos agentes · 09/12/2026

Prioridade do titular: memória, rotinas, processos, agentes, integrações e canais precisam
estar operacionais no app antes de qualquer outra feature. Plano, contratos e checklist em
[notes/hermes-agent-admin.md](notes/hermes-agent-admin.md). Memória ganhou incluir/remover,
rotinas ganharam criar/excluir e processos ganharam ativar/desativar, sempre com revisão,
idempotência, auditoria sem conteúdo e readback. As funções nativas usadas ainda precisam
do smoke com o Hermes homologado (fase 1); sem suporte, o painel esconde a ação.
O smoke está em `scripts/native-agent-admin-smoke.py`, com roteiro em
`notes/hermes-agent-admin.md` (Fase 1 · roteiro no servidor). Rode-o com o
interpretador do broker antes de liberar as fases 2–6. Conclusões e decisões
duráveis ficam em [notes/decisoes-plataforma.md](notes/decisoes-plataforma.md),
espelhado no Notion "Steve · Assistente Executivo".
Trabalho de desenvolvimento pode ser delegado ao Codex em lotes paralelos: ver
[tasks/README.md](tasks/README.md).

## Gestor compartilhado · 15/11/2026

O titular escolheu compartilhar tarefas, projetos, propriedades e views entre membros
da organização no mesmo binding. Preserve a separação de conversas por ator e a
identidade do aprovador de cada execução. `office_work_audit` é aditiva, sem texto
privado. A publicação exige painel e ponte Office coerentes. Ver
[contratos e limites](notes/work-manager-rollout.md). Propostas do Steve usam
`work_open`/`work_update`, com Aplicar explícito e revisão confiável.

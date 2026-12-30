# Autorização hospedada sem runtime nativo

`backend.guided_integration_service` atende um binding explícito
organização/agente/perfil `default`. Reutiliza ComposioConnectStore e IntegrationBroker,
com DisabledBridge. Não abre home Hermes, não inicia WhatsApp, não carrega executor
API/MCP e não registra ferramentas no agente. Inicialização não consulta o provedor.

O serviço atende status, catálogo, conectar e revogar conta Composio, as consultas de leitura e a operação
`connected_action`, que executa qualquer ação dos aplicativos conectados
([decisão 29](../decisoes/29-aplicativos-conectados.md)). O socket
Unix usa a verificação de UID existente em `backend.broker.serve`. Perfil ausente,
perfil nomeado e outra organização/agente são recusados antes de qualquer chamada.
Credencial de serviço vem exclusivamente de `DOERS_COMPOSIO_API_KEY` no ambiente;
nem o binding nem o corpo HTTP aceitam essa chave. SQLite, WAL e links hospedados
ficam no diretório privado 0700, com bancos 0600. Estados e comandos permanecem
escopados pelo binding, inclusive ao reabrir um diretório existente.

## Configuração de uma instância

A unit `deploy/doers-guided-integrations@.service` espera arquivos privados, fora do Git:

1. `/srv/doers/platform/config/guided-integrations/INSTANCIA/binding.json` contém
   `organization_id`, `agent_id` e `profile_id: "default"`. O único campo opcional é
   `composio`, com `auth_configs` e/ou `callback_url` administrativos.
2. `service.env` no mesmo diretório contém somente a chave do projeto correspondente
   à organização, obtida pelo provisionamento autorizado. O arquivo deve ser 0600.
3. `/srv/doers/platform/guided-integrations/INSTANCIA` pertence a UID 999/GID 987 e
   tem modo 0700. O serviço precisa de Python com `backend/requirements.txt` instalado.
4. O binding do serviço de configurações aponta `legacy_socket` para
   `/run/doers-guided-integrations-INSTANCIA/broker.sock`. O observador WhatsApp,
   se existente, permanece em `whatsapp_status_socket`, separado do legado.

Instâncias têm projeto/chave, processo, dados e socket próprios. A unit modelo
restringe escrita ao próprio estado/socket e oculta homes nativos e o provisionador.
O UID autorizado é o UID do cliente privado de configurações; ajuste ambos de forma
coerente quando não for 999. O painel continua usando seu socket de configurações.
Montar o socket guiado no serviço de configurações é necessário em deployments
com container. A unit não instala dependências nem modifica bindings por conta própria.

Habilitar a unit e reconfigurar somente o serviço privado de configurações não exige
reiniciar gateway/Office. A ativação operacional exige autorização, backups privados,
healthcheck com contexto exato e rollback do binding caso o novo socket não responda.
O teste inicial consulta status; o titular inicia o POST Conectar e conclui o consentimento.
Não usar conta real, enviar mensagens ou executar ferramentas para provar a instalação, salvo
leitura autorizada pelo titular, como no ensaio de 23/12/2026.

Links de consentimento são credenciais bearer: a relação entre conta pendente e
ator iniciador é persistida privadamente na mesma transação da conexão. Somente
esse ator recebe novamente o link em POST/replay/GET, inclusive após reinício.
Outro operador vê a autorização pendente, sem URL; sua tentativa reutiliza a conta
pendente sem transferir o link ou criar outra. Registros antigos sem iniciador
conhecido não expõem links. Após ACTIVE, o estado da conta é compartilhado na
organização, mas só quem conectou a usa pelo agente.

## Trocar a versão

Use só `deploy/ops/trocar-integracoes.py`, como root, a partir da árvore da release e com o `release.json` dela:

1. `ensaiar`: sobe a versão nova em cópias, confere e apaga as cópias. Os serviços no ar não mudam.
2. `trocar`: guarda uma cópia do estado, troca os dois serviços e o relay e confere. Se algo falhar, volta sozinho.
3. `voltar`: desfaz a troca daquela release. O arquivo da troca se chama `99-<data>-main-<commit>.conf`, para vencer os anteriores.

Em 30/12/2026 a primeira troca voltou sozinha. Os dois serviços ignoravam o pedido de parada: eram derrubados depois de 15 s e deixavam
o arquivo do soquete na pasta. O roteiro viu esse arquivo e conferiu antes de o serviço novo abrir. Desde então:

- o serviço para quando recebe o pedido, responde ao que estava fazendo (até 11 s) e apaga o próprio soquete;
- o roteiro espera uma conexão aceita, nunca a presença do arquivo, e confere qual imagem ficou no ar;
- a volta tenta todos os serviços, mesmo que um falhe, e pode ser repetida com `voltar`.

Não há serviço antigo para excluir: o contêiner anterior é removido ao parar. Ficam a imagem e a cópia do estado, para a volta.

## Evidência pública

Cada card Composio recebe `account`, `agent_access` e `next_step`, reconstruídos pela
API após validar escopo e frescor do status. `account.verified` exige `connected`
fresco; o broker somente produz esse estado após GET confirmar conta, usuário,
auth config, toolkit e estado ACTIVE. Link/callback não confirmam autenticação.
O horário conserva a observação original; status vencido perde a prova.

`agent_access` fica `available` para quem conectou a conta, com o que o agente faz na hora e o que espera o "sim".
Para as outras pessoas fica `not_verified`, com `reason_code: connected_by_someone_else`. `verified` continua `false`: a tela não
afirma que uma ação já foi executada. `runtime_setup.available` do executor
genérico, catálogo, nomes de serviços e campos recebidos do provedor não concedem
capacidades a uma conta Composio. Email, IDs remotos, credenciais e objetos nativos
da conta não são projetados. Campos fornecidos pelo broker para anunciar capacidades
são ignorados pela projeção pública.

`next_step` indica ativar serviço, autorizar conta, concluir autorização, verificar
acesso do agente, consultar novamente ou procurar administração para comando incerto.
Viewer continua sem link, QR ou mutação. A ausência de prova de execução aparece mesmo
quando a autorização da conta estiver confirmada.

Validação local: `backend.test_guided_integration_service` e
`backend.test_tenant_integrations`; fixtures temporárias e HTTP simulado, sem contas reais.

## Consultas de leitura no painel e no WhatsApp

Desde novembro o serviço também executa as consultas de leitura do catálogo
(`backend/connected_read_catalog.py`), sempre com a conta que a própria pessoa autorizou
naquele agente e perfil. São duas entradas para o mesmo banco e o mesmo catálogo:

- **Painel**: socket geral, operações `integration_read_tools` e `integration_read_execute`.
- **Privado do titular no WhatsApp**: socket próprio, usado só pelo relay. Exige
  `DOERS_WHATSAPP_RELAY_SOCKET`, `DOERS_WHATSAPP_RELAY_UID` e
  `--chief-owner-membership-file`. A titularidade é conferida a cada pedido. Sem essas
  variáveis o segundo socket não abre. O contrato está em
  [chief-whatsapp-integrations.md](../specs/chief-whatsapp-integrations.md).

`coverage` vale `partial` quando alguma conta autorizada ficou fora da lista, por exemplo
porque o provedor não respondeu a tempo, e `confirmed` nos outros casos.

Até 23/12/2026 a entrada do WhatsApp existia só no branch `fix/steve-office-gmail`, de onde
saiu a imagem que o servidor usava (`guided-office-gmail-5497068`, 9 consultas no catálogo, 5 disponíveis com as contas ligadas). O código passou
para a `main` com a migration `20261127183532`, que já estava aplicada no banco.

O serviço de configurações fica entre o painel e este serviço, e a versão antiga
(`settings-office-gmail-1c7a1fc`) só deixa passar a busca de texto do Gmail. Atualize os dois
juntos: com só este trocado, o WhatsApp ganha as consultas novas, o painel não, e a tela de
Integrações pode anunciar consultas que o agente ainda não consegue usar.

Para um agente com perfil próprio, como o Snoop, ter contas, o binding precisa de `profiles` ou
`profile_control_socket`, e o serviço de configurações também precisa sair da versão antiga,
que recusa qualquer perfil diferente de `default`.

### Ensaio da troca, 23/12/2026

Cópia dos dois serviços no servidor, com cópia dos bancos, a conta real do titular só para
leitura e a imagem da `main` em `0ec7aad`. Os serviços no ar não reiniciaram, e a cópia foi apagada.

| Conferência | Versão nova | Volta para a versão atual, com os mesmos dados |
| --- | --- | --- |
| Conexões | 7, iguais às do serviço no ar | 7, iguais |
| Consultas no WhatsApp | 8, com os e-mails recentes | 5 |
| Consultas no painel | 8 | 1 |
| E-mails recentes, com assunto e remetente | 10 de 10, nas duas entradas | Consulta não existe; a busca funciona |
| Outra pessoa, Snoop e usuário de sistema errado | Recusados | Recusados |

**Tempos da versão nova:** listar os e-mails recentes leva cerca de 7 s, com limite de 9 s. A lista
de consultas do painel, depois de 31 s parada, levou de 1,8 a 2,3 s, com limite de 3 s; em uma de três
medições uma conta ficou de fora. O Gmail é sempre o primeiro. As duas folgas são pequenas:
conferir as contas em paralelo e aceitar a quantidade de e-mails no pedido reduziria os tempos.
A leitura em paralelo de contas e e-mails foi publicada depois; veja "Consultas em paralelo", abaixo.

**Troca no servidor, 23/12/2026.** Autorizada pelo titular ("Trocar"). Os dois serviços usaram a imagem
da `main` em `0ec7aad` de 16:50:29 a 20:49 UTC, quando entrou a versão de "Consultas em paralelo", pelos arquivos `95-main-0ec7aad.conf` de cada unit.

- A primeira tentativa, às 16:47 UTC, foi desfeita sozinha por erro na conferência: a entrada do
  WhatsApp recusou o usuário errado, como devia, com uma mensagem que o script não previa.
- Cada troca ou volta deixa as consultas às contas e a tela de Integrações fora do ar por cerca de 40 s.
- Depois da segunda: 7 conexões iguais, 8 consultas nas duas entradas, 10 e-mails recentes em cada
  uma, recusas corretas, e Steve, relay do WhatsApp e painéis sem reinício.
- Backup: `/srv/doers/private-backups/antes-da-troca-integracoes-20261223-b`, só no servidor.
- **Voltar:** use a instrução de "Consultas em paralelo". Não apague os arquivos `95-main-0ec7aad.conf`:
  eles são o destino daquela volta. O banco não precisa voltar.

**Teste do titular no WhatsApp, 23/12/2026, 13:54 (Brasília):** passou. O Steve escolheu sozinho
`gmail_list_recent_messages`, leu os 3 e-mails mais recentes e respondeu em 48 s, sem pedir aprovação.
Em paralelo, ele ainda abriu o Gmail no navegador do servidor e consultou o cofre do navegador, passos
desnecessários para o pedido.

### Consultas em paralelo, 23/12/2026

O titular autorizou mesclar, ensaiar e trocar se tudo passasse ("Mesclar e trocar"). Os dois serviços
usam a imagem da `main` em `f4a4017` desde 20:49:43 UTC, pelos arquivos `96-main-f4a4017.conf`.

| Medido no servidor (e-mails no ensaio e no ar; lista só no ensaio), com a conta real | Antes | Depois |
| --- | --- | --- |
| Listar 10 e-mails recentes (limite de 9 s) | 5,4 a 7,1 s | 1,8 a 3,0 s |
| Lista de consultas do painel após 31 s parada (limite de 3 s) | 1,8 a 2,3 s, às vezes sem uma conta | 0,4 a 0,5 s, completa em 3 de 3 |

- Ensaio em cópia, volta com os mesmos dados e troca passaram na primeira tentativa. Conexões iguais,
  recusas corretas, e Steve, relay do WhatsApp e painéis sem reinício. A parada foi de cerca de 40 s.
- Backup: `/srv/doers/private-backups/antes-das-consultas-rapidas-20261223`, só no servidor.
- **Voltar:** apagar os dois arquivos `96-main-f4a4017.conf`, rodar `systemctl daemon-reload` e reiniciar
  primeiro o serviço de integrações, depois o de configurações. Volta para `0ec7aad`.

**Não ensaiado:** a conexão de Supabase por MCP.

### Aplicativos conectados, 30/12/2026

Os dois serviços usam a imagem da `main` em `4b90cf2` desde 16:05 UTC, pelos arquivos `97-main-4b90cf2.conf`. O relay do WhatsApp usa a
release `4f2e13edb4a3021f`, por um arquivo de mesmo nome. A parada foi de cerca de 45 s.

| Medido no servidor, com as contas reais do titular | Painel | WhatsApp |
| --- | --- | --- |
| Achar a ação certa | 0,9 a 2,4 s | 0,9 a 2,0 s |
| Ler um e-mail | 1,4 a 1,7 s | 0,8 a 1,7 s |

- Conferido: consultas antigas iguais, sete aplicativos listados, nada a confirmar sem pedido e recusa para outra pessoa. No ensaio em
  cópia, um envio ficou esperando o "sim". Nada foi enviado nem apagado.
- Ao reiniciar, o soquete antigo continua na pasta. Espere uma conexão, não o arquivo.
- Backup: `/srv/doers/private-backups/antes-dos-aplicativos-4b90cf2-b`, só no servidor.
- **Voltar:** apagar os três arquivos `97-main-4b90cf2.conf`, rodar `systemctl daemon-reload` e reiniciar o serviço de integrações, o de
  configurações e o relay, nesta ordem. Volta para `f4a4017`. As tabelas novas podem ficar.

## Fluxo no painel e ajuda do Steve

Conectar conta inicia o link diretamente no cartão. A autorização abre no provedor,
com escolha da conta e consentimento. API/token, OAuth próprio e MCP ficam recolhidos
em configuração avançada. Quando o toolkit exige chave, o painel informa que ela
será solicitada na autorização hospedada; não promete seleção de conta para API_KEY.

A ajuda abre o Steve no contexto do serviço, estado atual e próximo passo. O botão
Continuar autorização no assistente consulta a mesma origem validada do cartão e
vence junto com ele. O link não vai ao modelo, ao texto enviado ou ao histórico.
Nenhuma mensagem é enviada automaticamente ao abrir a ajuda. O painel não declara
que Steve lê ou envia dados só porque uma conta ficou ACTIVE.

Links pendentes pertencem ao ator iniciador: a tabela aditiva `composio_consent_actors`
registra organização/agente/perfil/toolkit/conta/ator junto à criação. Status e replay
de outro operador mantêm o estado pendente sem revelar o link e sem duplicar contas.
Registros antigos sem autoria conhecida não revelam o desafio. A autorização ACTIVE
é compartilhada no escopo do agente; isso não comprova identidade pessoal de quem
consentiu. Antes de habilitar execução, revisar a verificação de identidade de callback
exigida pelo projeto Composio e a política real de ferramentas.

A publicação desta etapa usa um container dedicado UID10002/GID987, sem home Hermes,
com chave própria via env-file privado (não montado), estado próprio e socket. O serviço
existente de configurações continua sem rede IP e encaminha apenas as operações
legadas explícitas. O diretório do socket é recriado no boot por tmpfiles.d; a ordem
systemd inicia o serviço de consentimento antes do encaminhador. Nenhum restart de
Office/gateway é necessário. Banco, credenciais e consentimentos não são revertidos
no rollback do painel/encaminhador.

Verificação: 784 testes backend (2 ignorados no macOS), 92 testes de deploy tenants,
checks JavaScript/3D/contexto, DOM de integrações e 27 testes DOM do assistente. Chrome
em 1470px e 390px exercitou início, link, ajuda e conta confirmada com fixtures, sem
requisições externas. Consentimento real e execução via conta externa dependem do titular.

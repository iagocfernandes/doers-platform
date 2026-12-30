# 23 · Os agentes são Hermes; a Doers é o painel da empresa

**Proposta de 22/12/2026, a partir do pedido do titular. Vale quando este PR for mesclado.**

## O que é o produto

Os agentes são agentes Hermes. A Nous Research mantém o Hermes (licença MIT) e a Doers não desenvolve um agente próprio. A Doers entrega o que falta para uma empresa usar esses agentes em equipe:

1. **Painel multiplayer:** várias pessoas da mesma organização trabalham com os mesmos agentes, cada uma com seu acesso.
2. **Hospedagem:** os agentes ficam no ar, com backup, atualização e suporte, sem o cliente instalar nada.

O próprio Hermes confirma o espaço: a documentação dele diz que é "a personal agent with one owner" e que [não há planos](https://hermesagent.com/docs/user-guide/features/webapp-auth) de conversas, memória ou permissões por pessoa. Ter aplicativo, hospedagem e grupos de agentes não nos diferencia, porque o Hermes também tem. Pessoas, empresa e permissões, sim.

| O Hermes cuida | A Doers cuida |
| --- | --- |
| Pensar, conversar e usar ferramentas | Empresas, pessoas, papéis, convite e saída |
| Memória, Skills, aprendizado e manutenção delas | Mostrar, corrigir, desfazer e registrar quem mudou |
| Rotinas, delegação e conversa entre agentes | Tarefas e canais com pessoas, aprovação e entrega |
| Conexão com modelos, MCP e canais como WhatsApp | Autorizar cada conta e agente, e guiar a conexão |
| Corrigir e evoluir o agente | Hospedar, separar empresas, fazer backup e atualizar |

## Regras

1. **Não alterar o código do Hermes.** Ajuste antigo só sai; nenhum novo entra.
2. **Conectar pela porta mais estável:** API oficial; depois plugin; depois configuração nativa. Função interna do Hermes só sem alternativa, dentro de um adaptador e com teste de compatibilidade.
3. **Não reconstruir o que é nativo.** O PR que cria mecanismo próprio diz o que o nativo não atende.
4. **Não travar por precaução.** O PR que limita o agente diz qual dano evita e o que o agente deixa de fazer, com o mesmo pedido testado antes e depois. Preferir avisar e desfazer. Bloquear antes só o que não se desfaz ou expõe alguém: envio externo, dinheiro, exclusão, credencial e dado de outra pessoa ou empresa.
5. **Atualizar é rotina.** Avaliar cada versão estável; ensaiar em cópia isolada, publicar na Doers e só depois nos clientes. Correção de segurança tem prioridade.

## Rodadas de revisão

Perguntas feitas ao plano inteiro e respondidas com o código, o servidor e a documentação e o código público do Hermes em 22/12/2026.

| Pergunta | Resposta | Consequência |
| --- | --- | --- |
| **1. Papéis.** O que construímos que o Hermes já faz? | Integrações próprias (cerca de 10 mil linhas), ajustes de WhatsApp (cerca de 8 mil, com testes dos ajustes) e, no plano, uma camada de conhecimento com mapa em teia. | Manter o que está em uso. Integração nova começa por MCP ou recurso nativo. A teia vai para P2. |
| **1. Papéis.** O que é só nosso? | Pessoas e permissões, tarefas, aprovação, evidência, hospedagem e separação entre empresas. | É onde o esforço deve ficar. |
| **2. Multiplayer.** Duas pessoas podem usar o mesmo agente em particular? | Só em parte. O painel separa as conversas, mas a memória e a busca do agente são comuns. A documentação do Hermes já descreve um filtro de busca por pessoa em grupos; ele não está na 1.0.8. | Decidido em 24/12/2026: [agente da empresa primeiro](24-agente-da-empresa.md). |
| **2. Multiplayer.** Os canais internos devem usar os grupos do Hermes? | Os grupos nativos reúnem agentes em torno de um dono. Canal com várias pessoas é nosso. | Canal e pessoas na Doers; avaliar o recurso nativo para a conversa entre agentes. |
| **2. Hospedagem.** Como separar? | Um Hermes por empresa, em container próprio, é a fronteira que o Hermes recomenda. Agentes do mesmo Hermes não ficam isolados entre si quando têm terminal ou arquivos. | Manter um Hermes por empresa. Dentro dela, terminal e arquivos rodam em uma [sala por agente](28-sala-de-trabalho-do-agente.md). |
| **3. Atualização.** O que pode quebrar? | Usamos a 0.23.1; a estável é a 1.0.8. Nosso código usa cerca de 55 funções internas em 15 arquivos. Três mudaram de lugar: criação de agentes, transcrição de áudio e miniatura do computador. O Hermes traz redirecionamento para elas; falta testar. O risco maior são os três arquivos substituídos no Steve e os dez ajustes nas imagens de clientes, que dependem do texto exato. Comparação por nome, sem executar. | Entra a etapa 1D, antes de criar mais dependências. |
| **3. Atualização.** Há porta oficial? | Sim, já na versão instalada: API de execuções, conversas, rotinas, Skills e ferramentas, além de plugins. | Migrar aos poucos, começando pelo que quebra. |

### Hermes 1.0.8 medido em cópia isolada, 22/12/2026

O painel rodou contra a 0.23.1 e a 1.0.8 públicas, com modelo e voz falsos, sem internet e sem tocar no servidor. A [checagem Hermes Compat](../../.github/workflows/hermes.yml) repete isso em PRs do painel e, antes de cada troca de versão, com o commit novo.

| Ponto | Na 1.0.8 |
| --- | --- |
| Pontos internos usados pelo nosso código | Todos presentes, parte por redirecionamento do próprio Hermes. |
| Criar agente, conversar, lembrar, continuar, parar, ler o modelo usado, conferir ferramentas | Funciona. |
| Falar e transcrever pelo painel | Pararia: um arquivo mudou de lugar e um parâmetro da voz saiu. Corrigido de forma que serve às duas versões. A fala foi testada; a transcrição, só pela presença da função. |
| Ajuste das ferramentas conectadas do Steve (dois arquivos) | Encaixa, e a conversa funciona com ele aplicado. Falta provar uma consulta real e trocar por recurso nativo. |
| Ajuste do WhatsApp do Steve (`bridge.js`) | Encaixa sem conflito. Falta provar funcionando. Faz o Steve reagir com emoji quando é mencionado em um grupo; o Hermes não tem isso no WhatsApp. |
| Telas de política, grupos e contatos do WhatsApp do Steve | Ficariam indisponíveis: exigem a impressão exata de 10 arquivos públicos do Hermes, e 8 mudaram. É preciso conferir as regras de acesso da versão nova antes da troca. A conversa pelo WhatsApp não depende dessas telas. |

O código do Steve no servidor é a 0.23.1 pública mais esses três arquivos alterados e um arquivo novo, `addressed_reactions.js`. Ao iniciar, o serviço ainda troca três arquivos do Hermes por cópias nossas, que dão ao WhatsApp as consultas do painel (`deploy/chief_whatsapp_release.py`). Na 1.0.8, os ajustes de `run_turn.py` e `run_turn_runner.py` encaixam no texto; o de `model_tools.py` não, porque a seleção de ferramentas mudou de arquivo.

**Não medido:** WhatsApp, Slack, tela do computador, conexões MCP e modelos reais na 1.0.8; imagens dos clientes.

**Atualização de 29/12/2026:** WhatsApp, Slack, contas conectadas e a troca de versão foram provados fora do servidor, com contas falsas. O [roteiro da janela](../operacao/janelas/atualizacao-hermes-1.0.8.md) separa o que está provado do que só a janela mostra. Dois pontos novos: a tela inteira do WhatsApp no painel fica indisponível até ser atualizada, e não só as de grupos e contatos; e o ajuste do Steve na ponte, agora [no repositório](../../deploy/hermes_patches/whatsapp-reacoes/README.md), também conserta uma falha de envio que continua na 1.0.8.

**Troca feita em 29/12/2026:** Steve e Snoop usam a 1.0.8, com cerca de 3 minutos de parada e as mesmas conversas e memórias. O [resultado da janela](../operacao/janelas/atualizacao-hermes-1.0.8.md#resultado-da-janela-29122026) traz as conferências e o que ainda falta. Os agentes dos clientes continuam na versão deles.

### Atualização e volta com uma cópia dos dados do Steve, 23/12/2026

Cópia no próprio servidor, em contêiner sem rede, com modelo falso e as senhas e chaves dos arquivos de configuração trocadas por valores falsos. Conversas e memórias foram copiadas como são. A cópia foi apagada no fim; o Steve real não parou nem mudou.

| Prova | Resultado |
| --- | --- |
| Atualizar pela rotina oficial (`hermes_cli.post_update --scope home`) | Sem erro, em cerca de 10 segundos para Steve e Snoop. O banco passa da versão 33 para a 35 na primeira abertura. |
| Conteúdo antes e depois | Iguais: 56.033 mensagens e 728 conversas do Steve, 35 e 9 do Snoop, memórias, identidade, rotinas, plugins e ligações com os canais. O verificador do próprio Hermes também aprovou. |
| Continuar conversa antiga | Em uma conversa de cada, Steve e Snoop responderam na 1.0.8 com as mensagens anteriores da pessoa e todas as memórias, conferidas pelo início de cada texto. |
| Ferramentas oferecidas | As mesmas nas duas versões: 19 no Steve e 10 no Snoop, sem conexões MCP. |
| Voltar para a 0.23.1 | Funciona sobre os dados já usados pela 1.0.8, sem restaurar cópia: mesmas conversas, memórias e ferramentas. Não testada depois do `optimize-storage`. |

O que muda de comportamento na 1.0.8:

- **Busca em conversas.** Com o índice antigo do Steve, a primeira busca levou de 19 a 49 segundos e as seguintes, pouco mais de 1. O comando oficial `hermes sessions optimize-storage` baixou para 1 a 2 segundos e o banco, de 2 GB para 0,8 GB, sem mudar conteúdo. Leva cerca de 5 minutos com o agente parado.
- **Skills.** O Snoop recebe uma Skill essencial do Hermes; a escolha de não ter as demais continua valendo.
- **Configuração.** A atualização desliga os servidores de linguagem (`lsp`) e retira o limite de passos dos subagentes quando era o padrão antigo.

O Steve tem configurado o reinício de conversas às 4h ou após 24 horas paradas (`session_reset`), mas a 0.23.1 já ignora essa opção. Para reiniciar por tempo é preciso um plugin da comunidade, que ele não usa.

Antes da troca real: instalar a 1.0.8 com Slack, MCP e Google, que a instalação atual tem; instalar o plugin da Doers e retirar os ajustes que ele substitui; decidir sobre a reação com emoji; revisar as telas de WhatsApp; fazer cópia de segurança com o agente parado.

### Plugin da Doers no lugar dos ajustes, 23/12/2026

O plugin [`doers-painel`](../../deploy/hermes_plugin/doers-painel/__init__.py) leva ao agente as consultas das contas conectadas no painel, sem alterar arquivo do Hermes. **Instalado no Steve e no Snoop em 23/12/2026.**

A versão 1.2.0 acrescenta `doers_aplicativos`, para usar qualquer aplicativo conectado ([decisão 29](29-aplicativos-conectados.md)). As consultas seguem iguais.

Ele oferece uma ferramenta, `doers_consultas`: sem parâmetros, lista as consultas liberadas naquela conversa; com o nome, executa. O plugin não decide quem pode. Ele repassa a identidade dada pelo Hermes aos serviços que já existem (Office, no painel; relay, no WhatsApp), que conferem pessoa, agente e conexão a cada chamada.

Provado com o gateway real da 0.23.1 e da 1.0.8, com modelo, contas e WhatsApp falsos ([teste](../../scripts/native-doers-plugin-smoke.py), que roda no Hermes Compat):

| Onde | Consulta | Recusado |
| --- | --- | --- |
| Conversa do painel | Pessoa com acesso, no agente e na conversa dela. Conectar ou desconectar uma conta vale na mesma conversa. | Outro agente, conversa de outro, pessoa removida. |
| Privado do WhatsApp | O titular. A permissão mudada no painel vale na mensagem seguinte. | Outro contato, grupo, mensagem enviada pelo próprio número (sozinha ou junta com outra), mensagem sem comprovação, agente delegado e quem interrompe sem permissão própria. |

| Ajuste atual | Com o plugin |
| --- | --- |
| Ferramentas conectadas no painel (dois arquivos) | Substituído. |
| Consultas no WhatsApp (três arquivos trocados ao iniciar) | Substituído, inclusive o que não encaixava na 1.0.8. |
| Reação com emoji e correção da fila de envio (`bridge.js`) | **Fora.** O código é da ponte em Node, que um plugin em Python não alcança. |
| Google Agenda nos contêineres de clientes (`office_calendar_tool.py`) | **Fora.** Continua como está. |

O ajuste atual do WhatsApp não funciona na 0.23.1. Aplicado a uma cópia com os mesmos três arquivos do Steve, ele não reconheceu nem a mensagem do titular, porque essa versão recria a mensagem sem a comprovação antes de o ajuste conferi-la. No Steve real, o histórico não tem nenhum uso dessas consultas. Com o plugin, elas passariam a funcionar para o titular.

O que muda ao instalar:

- O nome `doers_consultas` pode aparecer também onde a consulta é recusada, como grupos e, na 0.23.1, outros canais.
- Reiniciar o gateway apaga a comprovação das mensagens do WhatsApp já recebidas; a mensagem seguinte volta a valer.
- Votar na enquete de um pedido em andamento não tira a permissão dele, mas o voto sozinho não inicia consulta: é preciso escrever. A ponte não informa quem votou, então um voto dado no aparelho do agente também vale; ele só escolhe entre opções que o agente ofereceu. Na 0.23.1, um texto enviado logo depois do voto pode ser recusado; a mensagem seguinte funciona.
- O Hermes carrega plugins por perfil. Agente novo recebe o plugin se o principal o usa; no Snoop é preciso instalar.
- O plugin lê um ponto interno do Hermes, o evento do turno em execução (`_SESSION_TURN_EVENT`), porque o número de mensagem da sessão fica errado quando uma mensagem interrompe a outra. A checagem de contrato acusa se ele mudar.

**Não provado:** um modelo real escolhendo a ferramenta, WhatsApp real e consulta a uma conta real.

### Ensaio da instalação do plugin, 23/12/2026

Feito em uma cópia do Steve e do Snoop no próprio servidor: mesmo código do Hermes (0.23.1), ajustes, plugins e conversas. Segredos trocados por valores falsos, sem rede, com modelo, contas e WhatsApp falsos. O Steve real não foi alterado no ensaio; a [instalação](#instalação-no-steve-real-23122026) veio depois.

| Conferência | Antes, com os ajustes | Com o plugin | Depois da volta |
| --- | --- | --- | --- |
| Consulta na conversa do painel, Steve e Snoop | Funciona | Funciona | Funciona |
| Consulta do titular no privado do WhatsApp | Recusada | **Funciona** | Recusada |
| Sessão de fora, pessoa removida, outro contato, grupo, mensagem do próprio número | Não consultam | Não consultam | Não consultam |
| Memórias e conversa antiga chegam ao modelo; ferramenta nativa responde | Sim | Sim | Sim |

O script [`plugin-doers.py`](../../deploy/ops/plugin-doers.py) faz a troca e a volta. Ele copia o plugin para cada agente, acrescenta o nome à lista de ativos, devolve dois arquivos do Hermes ao original e tira do serviço a troca de outros três. A volta deixou configuração, código, plugins e serviço idênticos ao começo. Também foi ensaiada com falha no meio da instalação e com a configuração alterada depois dela. Uma queda simulada em cada operação de disco também foi desfeita por um novo `voltar`. Se o Hermes for atualizado depois da instalação, a volta recusa. O script age na pasta do agente com o usuário dele e recusa links, porque o agente pode escrever ali. Antes de gravar, confere o dono de cada arquivo que vai trocar e para se algum não for do agente.

O que o ensaio mostrou:

- **O painel vem antes.** A versão publicada até então (`27e45cf`) mostrava a política do Snoop como pendente com o plugin ativo. Pelo código, uma mudança nas integrações do Snoop por ela também tiraria a consulta dele. A release `0b6b7eb` trata os dois casos.
- **`hermes plugins enable` não funciona no Steve.** Arquivos de `installs/*/pm-runtime` e `tools` pertencem ao root desde 12/11/2026. Com o dono corrigido na cópia, o comando ainda quis baixar pacotes e refazer o ambiente. O script não depende dele, mas o dono precisa ser corrigido antes de atualizar o Hermes.
- **O `PYTHONPATH` do painel continua no serviço.** O script `doers-personal-task-briefing.py`, do Steve, usa esse código.
- **Contato de fora pode ficar sem resposta no WhatsApp.** O roteador do Steve manda esses contatos ao perfil `front-office`, que não existe mais, e o Hermes encerra com `profile_mismatch`. Já era assim antes do plugin; o registro real tem o mesmo erro em 16/11 e 24/11.

Ordem para instalar, depois do ok do titular:

1. Publicar no painel de teste a `main` com o plugin. Feito em 23/12/2026, na release `0b6b7eb`.
2. Conferir o backup do dia e que não há execução em andamento.
3. Levar ao servidor `deploy/ops/plugin-doers.py` e `deploy/hermes_plugin/`, na mesma estrutura, e rodar `conferir`.
4. `systemctl stop steve-gateway`, `plugin-doers.py instalar`, `systemctl daemon-reload`, `systemctl start steve-gateway`. O Steve fica fora do ar nesse intervalo; na cópia, o gateway subiu em 5 a 11 segundos.
5. O titular testa uma consulta no Steve, uma no Snoop e uma no privado do WhatsApp.
6. Para desfazer: os mesmos passos, com `voltar`.

O serviço `doers-chief-whatsapp-relay` continua: é ele que autoriza a consulta no WhatsApp.

**Não provado:** modelo, WhatsApp e contas reais, e o tempo real de parada.

### Instalação no Steve real, 23/12/2026

Autorizada pelo titular ("Mesclar e instalar"). **O plugin está ativo no Steve e no Snoop desde 14:23:34 UTC**, com o Hermes 0.23.1. O código do plugin e do script é o da release `0b6b7eb`.

- **Antes:** backup novo com conversas, memórias, configuração, perfis e rotinas do Steve e do Snoop, e os bancos do painel. Restaurado e conferido: 17 bancos, 728 sessões e 56.033 mensagens. O único defeito é o índice de busca do `state.db`, que já existia no original. Ficaram de fora partes que a troca não toca, como a pasta `workspace`; a cópia delas é a de 22/12. O backup está só no servidor.
- **Primeira tentativa, 14:21:03 UTC:** o Steve subiu com o plugin e os três canais, mas passou do limite de cerca de 1 minuto da conferência, e tudo foi desfeito sozinho. Voltou às 14:22:35 com a configuração anterior.
- **Causa:** o Hermes pausou 44 segundos entre conectar o Slack e confirmar os outros canais. A mesma pausa aparece sem o plugin em 09/12 (34 s), 12/12 (23 s) e 13/12 (25 s), e some quando o serviço reinicia logo em seguida. O limite passou para 220 tentativas de cerca de 1 segundo.
- **Segunda tentativa, 14:23:16 UTC:** 18 segundos fora do ar, sem reinício automático nem erro novo.

| Conferência depois da instalação | Resultado |
| --- | --- |
| Slack, WhatsApp e painel | Conectados |
| Ferramenta do plugin ligada no Steve e no Snoop | Sim, lida no próprio Hermes |
| Política de ferramentas do Snoop no painel | `verified` |
| Arquivos do Hermes | Dois no original e nenhum trocado pelo serviço |
| Painel de teste, painel antigo e demais serviços | No ar, sem reinício |

O Hermes avisa o canal principal do Slack ao parar, então cada parada pode ter gerado uma mensagem lá.

**Voltar:** com o gateway parado, rodar no servidor `python3 -IB /srv/doers/platform/plugin-doers-0b6b7eb/deploy/ops/plugin-doers.py voltar`, depois `systemctl daemon-reload` e `systemctl start steve-gateway`. Espere até 4 minutos antes de concluir que a subida falhou.

#### Teste do titular com contas reais, 23/12/2026

Pedido: os 3 últimos e-mails. Conferido no registro do servidor.

| Onde | Resultado |
| --- | --- |
| Steve no painel, 11:29 | Recusa correta: o Gmail estava sem autorização de leitura ativa. |
| Steve no painel, 11:31, após reconectar | **Funcionou.** Trouxe os e-mails mais recentes. |
| Snoop no painel, 11:45 | **Recusa correta.** As contas estão ligadas só ao Steve. |
| Steve no privado do WhatsApp, 11:45 | **Plugin respondeu, mas os e-mails não vieram.** O Steve viu a lista de consultas e não encontrou uma que listasse a caixa de entrada. |

A causa no WhatsApp não é o plugin. O serviço de integrações no servidor é uma versão antiga, só com a busca por texto. A consulta que lista os recentes está na `main`. A atualização está no [PR #140](https://github.com/iagocfernandes/doers-platform/pull/140) e foi [ensaiada e publicada no mesmo dia](../operacao/guided-integrations-service.md#ensaio-da-troca-23122026). Às 13:54, o Steve trouxe os 3 últimos e-mails no WhatsApp.

**Ainda não comprovado:** consulta do Snoop com conta própria, que depende de configurar o perfil dele no serviço.

**Visto no caminho, sem relação com o plugin:** cinco rotinas do Steve falhavam. Em 24/12/2026, com autorização do titular, uma foi corrigida e quatro foram pausadas:

- **Resumo de reuniões do Wispr:** parou em 9/12 porque os participantes do grupo interno mudaram, e o script só envia se eles forem exatamente os cadastrados. A lista foi atualizada depois que o titular confirmou a pessoa nova, e reuniões anteriores à correção ficaram de fora. As execuções voltaram a terminar sem erro; falta ver a entrega de uma reunião nova. Quando o grupo mudar, a rotina para de novo, de propósito.
- **Duas pautas pré-reunião, síntese e fechamento do dia:** pausadas, não apagadas. Apontam para uma pasta que só existe no Mac do titular e exigem uma credencial do Google que o Steve não tem no servidor. Corrigir só a pasta não basta. Voltam se forem reescritas ou se o Steve receber esse acesso.
- **Backup:** `/srv/doers/private-backups/antes-das-rotinas-20261224`, só no servidor. Para religar uma pausada: `hermes cron resume <id>`.

### Atualização do plugin para 1.1.0, 28/12/2026

Autorizada pelo titular ("Publicar e atualizar"). **Steve e Snoop têm a ferramenta `doers_espaco_de_trabalho` desde 02:02:35 UTC de 29/12/2026** (23:02 de Brasília, 28/12), com o Hermes 0.23.1. O código do plugin e do script é o da release `2e26544`.

- **Tempo fora do ar:** 91 segundos, das 02:01:04 às 02:02:35 UTC. Slack, WhatsApp e API voltaram conectados, sem reinício extra.
- **Primeira tentativa:** parou sem mudar nada, porque `active_agents`, em `gateway_state.json`, dizia haver um agente trabalhando havia horas. A resposta certa vem do próprio gateway, pelo comando de controle `active-work`, que dizia zero. Use esse comando nas próximas trocas.
- **Conferido:** arquivos iguais aos do commit nos dois agentes, as duas ferramentas registradas em cada um, e configuração, demais serviços e contêineres iguais.
- **Teste do titular:** aprovado, com o Steve real. O Snoop não foi testado em conversa.

**Voltar à 1.0.0:** com o gateway parado, rodar no servidor `python3 -IB /srv/doers/platform/plugin-doers-2e26544/deploy/ops/plugin-doers.py voltar-atualizacao`, depois `systemctl daemon-reload` e `systemctl start steve-gateway`. Espere até 4 minutos antes de concluir que a subida falhou.

## O que já existe e contraria a regra

Ferramentas calculadas pelo Hermes instalado, sem rede e em pasta temporária.

| Situação | Efeito | Correção |
| --- | --- | --- |
| Agente criado pelo painel nasce com `no_mcp` e sem Skills (`agent_profiles.py`) | Zero ferramentas no painel, contra 18 no padrão. O Snoop nunca usou uma e tem a memória vazia. | Dar Skills, tarefas, web e visão. Memória, com aviso a quem conversa ou em agente de uma só pessoa. Busca em conversas segue desligada nos agentes novos ([decisão 24](24-agente-da-empresa.md)). **Publicado no painel de teste da Doers em 22/12/2026, com o aviso em conversas e reuniões novas; no Snoop, memória e pesquisa funcionaram em conversa real.** |
| Agente de cliente recebe no painel só terminal, arquivos, web e Skills (`bootstrap.py`) | Menos recursos que no WhatsApp: faltam memória, busca em conversas, delegação e MCP. | Igualar painel e canal, respeitando o limite de privacidade abaixo. |
| A conversa proíbe "cron Hermes, lembretes ou outro agendador" (`office_work_proposals.py`) | O agente não oferece a rotina nativa. | Tarefa única no gestor da Doers; recorrente na rotina do Hermes. Antes de liberar: autoria registrada, entrega local por padrão, destino externo confirmado e pausa quando o autor perde o acesso. A [reconferência atual](../operacao/reconferencia-de-acesso.md) não cobre rotinas do Hermes. |
| CON-04, CON-06 e CON-09 exigiam aprovação para aprender | Pararia o aprendizado: o Steve alterou Skills 86 vezes em 30 dias. | Ajustados no [PRD](../PRD.md#con-04) por este PR. |
| Instruções fixas de cerca de 5.500 caracteres por conversa, mais 9.300 na identidade de agentes novos | Efeito não medido. | Medir com e sem, e cortar o que não ajuda. |

**Regra oficial da empresa.** Não exige memória própria: é uma Skill travada nos agentes que a usam. A Doers guarda versão, autor, aprovação e alcance, e confere se cada agente está com a versão vigente.

Reconferência de acesso, separação por empresa, chave contra repetição, modelo por agente e envio externo só com pedido continuam: agem em volta do Hermes.

## Privacidade no agente compartilhado

Decidida em 24/12/2026: agente da empresa primeiro; agente pessoal fica para depois. Ver a [decisão 24](24-agente-da-empresa.md). A proposta anterior, de agente pessoal em perfil próprio no mesmo Hermes, foi descartada porque um perfil alcança as conversas do outro.

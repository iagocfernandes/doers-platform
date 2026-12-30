# Janela: Hermes da Doers, da 0.23.1 para a 1.0.8

**Executada em 29/12/2026, com o ok do titular: Steve e Snoop estão na 1.0.8.** Veja o [resultado](#resultado-da-janela-29122026). Faltam os testes do titular. O roteiro abaixo fica como foi escrito antes da troca. Ligar a [sala do Snoop](../../decisoes/28-sala-de-trabalho-do-agente.md) é outra janela, com outro ok.

Steve e Snoop usam a mesma instalação, então os dois mudam juntos. Os agentes dos clientes não entram: têm instalação própria e ninguém toca neles.

- **Tempo parado previsto:** de 5 a 15 minutos. É estimativa: a troca e a rotina de atualização levam segundos, e o Hermes pode demorar até 4 minutos para subir.
- **Quando:** com ninguém conversando com Steve ou Snoop e sem outra publicação em curso.
- **O que o titular percebe durante a janela:** Steve e Snoop não respondem no painel, no WhatsApp nem no Slack. Ao parar, o Hermes pode avisar no canal principal do Slack.

## Resultado da janela, 29/12/2026

Horários em UTC, de 30/12. A parada foi de 01:12:33 a 01:15:29, cerca de 3 minutos.

| Ponto | Resultado |
| --- | --- |
| Versão | 1.0.8 nos dois agentes. |
| Canais | WhatsApp, Slack e API conectaram em 32 segundos, sem código novo e sem reinício. |
| Dados | Mesmas conversas e mensagens: 751 e 56.488 no Steve, 16 e 78 no Snoop. Memórias e personalidades idênticas. |
| Contas | Notion, Supabase e Wispr conectadas. |
| Rotina do Wispr | Rodou duas vezes na 1.0.8, com o conserto, sem erro. |
| Contêineres | Nenhum reiniciou. |
| Tela do WhatsApp no painel | Indisponível, como previsto. Os três serviços dela estão parados e desabilitados. |

O que o roteiro não previa:

- **Preparação parou duas vezes, com os agentes no ar.** Primeiro, uma pasta de downloads vazia e suas travas eram de root; o dono foi corrigido. Depois, o instalador da 1.0.8 deixou de repassar o caminho da `libatomic`, que nesta instalação não está no sistema. A biblioteca foi mostrada só ao processo do instalador, com uma montagem temporária; nada foi instalado no servidor. O serviço em uso continua recebendo o caminho. Uma próxima preparação esbarra no mesmo ponto.
- **Um índice de busca do Steve tem defeito, anterior à troca.** A cópia tirada com tudo parado, ainda na 0.23.1, acusa o índice auxiliar de busca por trechos (`messages_fts_trigram`). O operador só leu esse resultado depois de trocar, quando o roteiro pedia antes. O banco em uso mostra o mesmo defeito e nenhum outro. As mensagens não são afetadas; a busca por trechos pode falhar. O conserto oficial recria o índice e fica para outra janela, com ok próprio.
- **Tarefas delegadas ficaram sem limite de passos.** A rotina oficial retirou o limite de 250, que era o padrão antigo.

## O que muda depois

| Ponto | Depois da troca |
| --- | --- |
| Conversas, memórias, Skills, canais e contas | Continuam. |
| Tela do WhatsApp do Steve no painel (situação, política, grupos e contatos) | **Fica indisponível** até uma atualização própria do painel. Hoje ela só mostra a situação: no Steve, grupos e contatos já não podem ser editados por ali. A conversa pelo WhatsApp não depende dela. |
| Resumo de reuniões do Wispr | Precisa de um conserto de quatro linhas no mesmo momento, já testado. Sem ele, a rotina para. |
| Primeira busca em conversas antigas | Pode levar até 49 segundos. O remédio oficial, `optimize-storage`, fica para outro dia, porque a volta não foi testada depois dele. |
| Diagnóstico de código (LSP) | A atualização desliga. |

## O que está comprovado

Fora do servidor, com o Hermes real, contas falsas e nenhuma mensagem enviada. Repete a cada PR na checagem [Hermes Compat](../../../.github/workflows/hermes.yml).

| O que o ensaio de 23/12 não cobriu | Prova | Resultado |
| --- | --- | --- |
| WhatsApp | [`native-channels-smoke.py`](../../../scripts/native-channels-smoke.py): gateway e ponte reais; só a conexão com o WhatsApp é falsa | Responde à menção e no privado, cala sem menção, reage só no grupo escolhido, e `hermes send` entrega. |
| [Ajuste do Steve na ponte](../../../deploy/hermes_patches/whatsapp-reacoes/README.md) | A mesma prova, mais os testes da própria ponte | O mesmo ajuste serve às duas versões. Além da reação, ele conserta uma falha de fila que continua na 1.0.8 pública: por isso fica. |
| Slack | A mesma prova, com um Slack falso | Responde à menção na mesma conversa e no privado autorizado; cala sem menção, em canal fora da lista e com estranho. |
| Contas conectadas | A mesma prova, com três contas falsas | O login guardado pela 0.23.1 vale na 1.0.8; o vencido se renova uma vez; ferramenta fora da lista não chega à conta. |
| Regras de grupos do WhatsApp | O código do painel lendo as duas versões | Autorizar só um grupo cala os outros nas duas. Mas a tela só aceita os arquivos exatos da 0.23.1, e na 1.0.8 leria errado quem pode falar no privado. Por isso, liberar a versão nova na tela não basta: a leitura precisa mudar. |
| Instalar, trocar e voltar | [`hermes-swap-rehearsal.sh`](../../../scripts/hermes-swap-rehearsal.sh): o script desta janela, em Ubuntu 24.04 como o do servidor | A versão nova sobe, a anterior volta idêntica, e uma troca interrompida no meio se desfaz. |
| Rotina do Wispr | O programa real, com o conserto, nas duas versões e com respostas falsas | Sem o conserto, para na 1.0.8. Com ele, funciona nas duas. |

Do [ensaio de 23/12](../../decisoes/23-aproveitar-o-hermes.md#atualização-e-volta-com-uma-cópia-dos-dados-do-steve-23122026), com cópia dos dados: conversas e memórias iguais, e volta à 0.23.1 sobre os dados já usados pela 1.0.8.

## O que não está comprovado

- WhatsApp, Slack, Notion, Supabase e Wispr **reais** na 1.0.8. Só a janela mostra.
- O modelo real (login do Codex) na 1.0.8.
- Os plugins próprios do Steve que encaminham contatos e consultam a Fazenda. As funções do Hermes que eles usam existem na 1.0.8; o comportamento não foi testado.
- Controle do computador, Spotify e Home Assistant.
- A lista de contatos do WhatsApp na 1.0.8. Hoje a tela já não a mostra, porque o Steve aceita contato novo por pareamento.
- O tempo real de parada com os dados do Steve.

## Antes da janela, com o agente no ar

1. O ok do titular para esta janela.
2. Combinar com a sessão que publica o Work: nenhuma publicação do painel até o fim. Conferir que não há uma em curso.
3. PR desta preparação mesclado, com Hermes Compat verde nas duas versões. Levar `deploy/ops` e `deploy/hermes_patches` desse commit para uma pasta nova em `/srv/doers/platform/hermes-<commit>/deploy/`, de dono root.
4. Pelo menos 20 GB livres. Eram 40 GB em 29/12.
5. Registrar o estado atual, para comparar no fim: versão, canais conectados, número de conversas e mensagens de cada agente, `sha256` de `config.yaml`, e contêineres com a hora de início.
6. Preparar a versão nova ao lado. Isso não muda a que está em uso:

   ```bash
   sudo bash /srv/doers/platform/hermes-<commit>/deploy/ops/trocar-hermes.sh preparar
   ```

   Precisa terminar com `PREPARADO: 1.0.8`. Os arquivos de root dentro da instalação antiga não atrapalham, porque a nova tem pastas próprias.
7. Primeira cópia dos dados, com o agente no ar, para encurtar a parada:

   ```bash
   sudo rsync -aHAX --delete --exclude=/cache /srv/doers/steve/ /srv/doers/private-backups/antes-do-hermes-1.0.8/steve/
   ```

## A janela

Um comando por vez. Qualquer resultado diferente do esperado leva aos [critérios de parada](#quando-parar-e-voltar).

1. **Confirmar que ninguém está sendo atendido.** Perguntar ao próprio gateway (`active-work`), e não só ao número do arquivo de estado. Com trabalho em curso, esperar; não interromper.
2. **Parar os serviços**, nesta ordem. O relay do Chief, os contêineres e o painel ficam no ar.

   ```bash
   sudo systemctl stop doers-whatsapp-native-activation.timer doers-whatsapp-native-pairing doers-whatsapp-status doers-office doers-provider-office doers-control steve-gateway
   ```

   O gateway pode levar minutos para terminar. Não forçar.
3. **Fechar a cópia dos dados**, repetindo o `rsync` da preparação. Conferir a integridade do `state.db` da cópia.
4. **Trocar:**

   ```bash
   sudo bash /srv/doers/platform/hermes-<commit>/deploy/ops/trocar-hermes.sh trocar
   ```

   O script recusa se algum processo ainda usa a versão antiga. Precisa mostrar `"baseVersion": "1.0.8"`.
5. **Consertar a rotina do Wispr**, só se o arquivo ainda for o que foi testado. O conserto está nas notas privadas, porque o programa tem dados internos. Guardar o original na cópia.
6. **Atualizar os dados dos dois agentes** com a rotina oficial. Rodar uma vez com a casa do Steve, `/srv/doers/steve`, e outra com a do Snoop, `/srv/doers/steve/profiles/<perfil do Snoop>`. Todos os passos precisam sair sem erro.

   ```bash
   sudo runuser -u steve-staging -- env -i HOME=/srv/doers/steve-linux-home HERMES_HOME=<casa> HERMES_RUNTIME_DIR=/srv/doers/steve-runtime/tools XDG_CACHE_HOME=/srv/doers/steve/cache LD_LIBRARY_PATH=/srv/doers/steve-runtime/os-libs/usr/lib/x86_64-linux-gnu HERMES_DISABLE_LAZY_INSTALLS=1 PYTHONDONTWRITEBYTECODE=1 PATH=/usr/local/bin:/usr/bin:/bin sh -c 'cd /srv/doers/steve-runtime/source && exec "$(/usr/bin/python3 -c "from pathlib import Path; from pm.environments import project_python; print(project_python(Path.cwd()))")" -m hermes_cli.post_update --scope home'
   ```

7. **Subir só o gateway** e esperar até 4 minutos: `sudo systemctl start steve-gateway`.
8. **Conferir** WhatsApp, Slack e API conectados, sem reinício extra. Só então subir `doers-control`, `doers-provider-office` e `doers-office`.
9. **Deixar parados** `doers-whatsapp-native-activation.timer`, `doers-whatsapp-native-pairing` e `doers-whatsapp-status`: eles reconhecem só a ponte antiga. Usar `systemctl disable`, para não voltarem em um reinício do servidor.

## Conferência

| Quem | O quê |
| --- | --- |
| Operador | Versão 1.0.8 nos dois agentes; canais conectados; contagem de conversas e mensagens igual à registrada; Notion, Supabase e Wispr conectados; nenhum erro novo no registro; a próxima execução da rotina do Wispr termina sem erro. |
| Operador | Nenhum contêiner reiniciado, comparando com a hora de início registrada. |
| Titular | No painel: continuar uma conversa antiga com o Steve e outra com o Snoop. |
| Titular | No WhatsApp: uma mensagem no privado e uma menção em grupo. No Slack: uma menção. |
| Titular | Pedir ao Steve uma consulta no Notion. |

Os testes do titular são dele: ninguém envia mensagem em nome dele. Guardar a versão anterior e a cópia por pelo menos 7 dias.

## Quando parar e voltar

Antes do passo 4, desistir é só ligar os serviços de novo. Depois dele, voltar se acontecer qualquer um:

- a troca ou a atualização dos dados termina com erro;
- o gateway não fica pronto em 4 minutos ou reinicia sozinho;
- WhatsApp ou Slack não conectam, ou o WhatsApp pede novo código;
- faltam conversas, mensagens ou memórias;
- Steve ou Snoop não responde, ou responde a quem não deveria;
- a parada passa de 30 minutos.

Uma conta conectada que falhe sozinha não obriga a voltar: o titular decide.

## Voltar

1. Parar os mesmos serviços do passo 2.
2. Devolver a versão anterior. Pode ser repetido:

   ```bash
   sudo bash /srv/doers/platform/hermes-<commit>/deploy/ops/trocar-hermes.sh voltar
   ```

3. Subir `steve-gateway`, esperar até 4 minutos e subir os demais, inclusive os três de WhatsApp. Se algum foi desabilitado, reabilitar.
4. **Não restaurar os dados.** A 0.23.1 lê o que a 1.0.8 gravou, e restaurar apagaria as mensagens recebidas depois da troca. A cópia é só para o caso de dados corrompidos, e usá-la pede ok do titular.
5. O conserto do Wispr pode ficar: funciona nas duas versões.

Voltar deixa de ser simples depois do `optimize-storage` ou de ligar uma sala. Nenhum dos dois faz parte desta janela.

## Depois

- Atualizar a tela do WhatsApp no painel para a 1.0.8: falar com a ponte com a senha da sessão, aceitar os arquivos novos e ler o acesso no privado de outra fonte. Depois, religar os três serviços parados.
- As rotinas pausadas do Steve que leem a ponte precisam do mesmo conserto antes de voltar a rodar.
- Registrar o resultado aqui, na [decisão 23](../../decisoes/23-aproveitar-o-hermes.md) e na etapa 1D do [plano](../../PLANO.md).

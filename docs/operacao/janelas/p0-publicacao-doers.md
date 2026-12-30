# Janela do P0: primeira publicação manual da `main`, só na Doers

Escrito em 22/12/2026 para o M2 do [plano](../../PLANO.md#m2--publicar-na-doers-e-provar-modelos-distintos-ia-0103-aut-01-her-02) e a [#107](https://github.com/iagocfernandes/doers-platform/issues/107).
**Nada aqui foi executado no servidor.** Um item marcado **[S]** é suposição que só o servidor confirma.
Substitui, para esta primeira troca, a publicação da [janela do marco 5](marco-5-deployer.md).

## Desenho

O painel no ar é um só para todas as organizações, então trocá-lo não é uma mudança "só na Doers".
O plano manda bloquear dependência compartilhada sem isolamento. Por isso:

| Peça | O que acontece |
| --- | --- |
| Painel | Sobe um **segundo** container, `doers-platform-p0`, em endereço próprio e só com o vínculo do Steve do app, que inclui o Snoop. O assistente piloto da Doers fica fora. O painel atual não é tocado. |
| `doers-control`, `doers-office`, `doers-provider-office` | Trocam juntos. Um drop-in do systemd monta a release nova sobre o código antigo, visível só para eles. |
| Link `/srv/doers/platform/app`, compose e bindings atuais | Não mudam. |
| `steve-gateway` e demais serviços | Não reiniciam. |

Por que não trocar o link `app`: o gateway, o WhatsApp do Steve e o `doers-provider-joao` leem código por ele.
Este último, da Fazenda (suspensa), está em loop por permissão. Uma release `0755` poderia religá-lo sozinho.

Por que não trocar o painel atual, com os brokers dos clientes ainda antigos:

- **Escritas de controle param.** O painel novo exige protocolo 1. Um broker sem ele recebe `service_version_mismatch` em rotinas, perfis e memória.
- **O chat pode parar.** O painel novo pode enviar `default_context`, que o Office antigo recusa com `invalid_change`.
- **A saúde nunca fica `compatible: true`.** O `/api/health` consulta os brokers de todas as organizações. Pelo mesmo motivo, o deployer automático reverteria sempre.

## Leitura do servidor em 22/12/2026

Só leitura, sem mudança. Refaça antes da janela.

- **Serviços:** sete arquivos centrais do backend batem com `764e25d`. Falta a comparação completa.
- **Painel:** não é `ec63f33` puro. `broker.py` e `agent_profiles.py` batem com `764e25d`. Ele não é trocado neste desenho.
- **Perfis:** registro no escopo antigo, nenhuma conexão importada e nenhuma alteração pendente.
- **Office:** nenhuma execução ativa. Os três serviços são exclusivos da Doers, sem edição de unit pendente.
- **Gateway:** usa o socket de ferramentas antigo, caso previsto pelo script.
- **Hermes:** por leitura do código, a consulta da execução devolve `run_id` e `runtime`. Falta o teste nativo.
- **Endereço:** `p0-doers.srv1954243.hstgr.cloud` resolve para a VPS. systemd 255.
- **Provedor:** o vínculo do Steve não define `provider_subscription_only`. O script grava `false` nas duas cópias do P0; sem isso, o painel novo recusaria toda troca de modelo.
- **Painel atual:** monta `/run/doers-provider-office`, que o systemd apaga quando o serviço para. A ida e a volta protegem esse diretório.
- **Snoop:** não tem credencial própria do provedor. Sem ela, não lista nem troca modelos; o titular precisa conectá-la no painel P0.

## Compatibilidade e migrações

Comparação entre `764e25d` (serviços), `ec63f33` (painel) e a `main` em `f5c681c`.
"Testado" quer dizer executado localmente com o código real das duas versões e Hermes fictício.

| Estado | Mudança | Volta? |
| --- | --- | --- |
| `office/actions.sqlite` | 5 tabelas (`office_session_heads`, `_lineage`, `_checks`, `office_run_defaults`, `office_response_models`) e 2 índices. | Aditivo. Testado: o código antigo lê, conclui execuções pendentes e não duplica. Por leitura do código, uma conversa cuja sessão o Hermes compactou volta à sessão original. |
| `control/profiles-<agente>.sqlite`, tabelas | 2 tabelas de predefinições. | Aditivo. |
| `control/profiles-<agente>.sqlite`, registros | Ao iniciar, o controle novo **troca o escopo** de todos os registros. | **Não volta só com o código.** Testado: o controle antigo recria os perfis padrão e o Snoop some da lista. O `reverter` devolve o escopo. |
| `config.yaml` e `.env` de perfis | Ao iniciar, o controle novo **remove conexões importadas de outro perfil** e as credenciais copiadas. | **Não volta.** O `conferir` bloqueia se houver algum caso. É dado destrutivo: decisão do titular. |
| `control/audit.sqlite`, `provider-office/*.sqlite` | Sem mudança de esquema. | Sim. |
| Supabase | Nenhuma migração entre `ec63f33` e a `main`. **[S]** a `20261127114000` está aplicada. | — |
| Protocolo de controle | Ausente no antigo, `1` no novo. | O painel P0 e os brokers sobem e descem juntos. |
| Política do provedor | Sem `provider_subscription_only`, o código novo **recusa trocar o modelo** e o P0 não passa. O provedor antigo não inicia com essa chave. | Vai numa cópia só do P0. Se faltar hoje, usa `false`, que mantém o acesso atual. |
| Socket de ferramentas do Office | Muda para `/run/doers-office-tools/`. O gateway sem reinício ainda usa o caminho antigo **[S]**. | O script cria um link no caminho antigo e o remove na volta. |

As trocas de modelo do teste ficam no `config.yaml` de cada perfil. **Restaure os modelos pelo app antes de reverter.**

## Pré-requisitos

Sem um deles, não abra a janela.

1. **M1 encerrado e validado pelo titular.** Backup recente com restauração testada de controle, Office, provedor e Steve do app.
2. **Identidade restrita** com `sudo` para esta janela, que não seja a conta pessoal. Criar uma credencial é decisão do titular.
3. **Commit** da `main` que já contenha este roteiro, com Platform CI e Platform Release verdes.
4. **Imagem por arquivo**, sem token do GHCR no servidor: rode o workflow Ensaio P0 na `main` e use o artefato `imagem-<commit>`. O digest é preservado.
5. **Endereço do painel P0** resolvendo para a VPS. Sugestão: `p0-doers.srv1954243.hstgr.cloud` **[S]**.
6. **Ensaio** da ida e da volta verde no commit do script (abaixo), revisado por quem não o escreveu.
7. **Aviso ao time da Doers:** sem uso do painel na janela e, até o fim do P0, usar só o endereço novo.

## 1. Fotografar e identificar (só leitura)

Guarde as saídas em local privado, nunca no Git.

```bash
P=/srv/doers/platform; H=/srv/doers/steve-runtime/source
readlink -f $P/app; sudo namei -l $P/app; sudo getfacl -p "$(readlink -f $P/app)"
systemctl --version | head -1; python3 --version; sudo docker compose version; free -m; df -h /srv /var/lib/docker
systemctl cat doers-control doers-office doers-provider-office steve-gateway
systemctl show doers-control doers-office doers-provider-office steve-gateway -p Id -p MainPID -p NRestarts -p ActiveState -p NeedDaemonReload
sudo docker ps --no-trunc --format '{{.Names}} {{.Image}} {{.ID}} {{.Status}}'
sudo docker image inspect "$(sudo docker inspect doers-platform --format '{{.Image}}')" --format '{{.Id}} {{json .Config.Labels}}'
sudo cat $P/compose.yml
curl -fsS -H 'X-Doers-Client: panel' https://doers.srv1954243.hstgr.cloud/api/health
getent hosts p0-doers.srv1954243.hstgr.cloud
```

**Código instalado, byte a byte.** No servidor:

```bash
cd "$(readlink -f $P/app)" && sudo find backend dist deploy -type f ! -path '*/__pycache__/*' -print0 | sort -z | sudo xargs -0 sha256sum > ~/servicos.sha
sudo docker exec doers-platform sh -c "cd /app && find backend dist -type f ! -path '*/__pycache__/*' -print0 | sort -z | xargs -0 sha256sum" > ~/painel.sha
```

Compare fora do servidor, num checkout. Repita com `ec63f33`, `backend dist` e `painel.sha`:

```bash
d=$(mktemp -d); git archive 764e25d backend dist deploy | tar -x -C "$d"
(cd "$d" && find backend dist deploy -type f -print0 | sort -z | xargs -0 shasum -a 256) | diff - servicos.sha && echo IGUAL
```

Uma diferença significa que a tabela de compatibilidade não vale para o que está no ar. Pare e refaça a análise.

**Hermes instalado.** O Office novo exige `run_id` na consulta da execução; sem ele, toda conversa falha. A prova do P0 exige `runtime` com provedor e modelo.

```bash
sudo -u steve-staging git -C $H rev-parse HEAD
sudo -u steve-staging grep -rnE "[\"'](run_id|runtime|session_id|parent_session_id)[\"']" $H/gateway/platforms/api_server.py | head -60
```

Rode também o teste nativo do [marco 7](marco-7-admin-nativa.md), passo 2b. Ele usa um diretório descartável.

## 2. Preparar a release (não muda serviço)

Fora do servidor, com `C` igual ao commit escolhido:

```bash
gh run download <RUN_ID> --name release-$C --dir rel
mkdir arvore && git archive $C backend dist deploy | tar -x -C arvore
python3.12 deploy/release/verify_release.py --release rel/release.json --tree arvore   # RELEASE_OK
gh run download <RUN_ID_DO_ENSAIO> --name imagem-$C --dir rel
COPYFILE_DISABLE=1 tar -C arvore -czf p0.tgz . && scp p0.tgz rel/release.json rel/imagem.tar doers-vps:
```

No servidor:

```bash
C=COMMIT; HOSTP0=p0-doers.srv1954243.hstgr.cloud; P=/srv/doers/platform; R=$P/releases/$C
test ! -e $R && sudo install -d -o root -g root -m 0755 $R && sudo tar -xzf ~/p0.tgz -C $R --no-same-owner --no-same-permissions
sudo chown -R root:root $R && sudo chmod -R u=rwX,go=rX $R
sudo install -d -o root -g 987 -m 0750 $P/p0 && sudo install -o root -g root -m 0644 ~/release.json $P/p0/release.json
sudo docker load -i ~/imagem.tar
sudo docker image inspect "$(python3 -c "import json;print(json.load(open('$HOME/release.json'))['panel_image'])")" --format '{{.Id}}'
p0() { sudo python3 -IB $R/deploy/deployer/p0_doers.py "$1" --commit $C --host $HOSTP0 "${@:2}"; }
p0 conferir
p0 aplicar      # simulação
```

Use sempre `-B`: um `__pycache__` na release faz a conferência recusar a árvore.

`conferir` não grava nada. Ele responde `LIVRE` ou `PARE: motivo` e confere:
- release e imagem são do commit;
- os três serviços são exclusivos da Doers e têm sockets explícitos;
- nenhum vizinho, mesmo parado ou em loop, tem edição de unit pendente, porque o `daemon-reload` vale para o host inteiro;
- nenhuma conexão importada seria removida;
- o Office está ocioso. Trabalho agendado conta como ocupado.

## 3. Ensaiar em cópia isolada

Dois ensaios, feitos em 22/12/2026. Repita o primeiro se o script mudar e o segundo se mudar a release.

**Script, em máquina descartável:** o workflow [Ensaio P0](../../../.github/workflows/p0-ensaio.yml) roda [ensaio_p0.sh](../../../deploy/deployer/ensaio_p0.sh)
com systemd, Docker e Traefik reais, a imagem publicada da `main` e dados fictícios. **Passou:** simulação sem efeito, troca, segunda troca recusada,
queda abrupta dos três serviços, volta morta no meio e repetida, painel sem saúde e volta. O painel antigo atendeu depois de cada etapa.
O Hermes é substituído por um stub; não há login nem execução de modelo.

**Dados, na VPS:** código antigo → novo → `restore_scope` → antigo, com o ambiente do Hermes instalado e os bancos do backup de 22/12.
Rodou em unit temporária sem rede, com home fictícia e sem acesso aos sockets reais. **Passou:** perfis e histórico idênticos, bancos íntegros
e o pedido fictício na fila sem duplicar. A produção não reiniciou e a cópia foi apagada.

**Ainda sem prova:** login real, resposta de um modelo pelo painel novo, certificado do endereço novo e o gateway real pelo link do socket.
Só a janela confirma.

## 4. Trocar

```bash
p0 conferir && p0 aplicar --executar
```

O script segue esta ordem:
1. grava os bindings do P0, o compose e os drop-ins, e recarrega o systemd;
2. para os três serviços. Com o Office parado, ninguém entra na fila;
3. reconfere a fila. Se entrou trabalho, religa o conjunto antigo e termina;
4. liga controle, Office e provedor, confirma que os três atendem e não estão em loop; depois sobe o painel P0;
5. espera saúde com `compatible: true`, confirma que cada processo enxerga a release nova e que nenhum vizinho reiniciou.

Durante a parada, pedidos feitos à Doers no painel recebem erro. WhatsApp e rotinas seguem no gateway.

## 5. Verificar

```bash
curl -fsS -H 'X-Doers-Client: panel' https://$HOSTP0/api/health          # expected 1, found 1, compatible true
curl -fsS -H 'X-Doers-Client: panel' https://doers.srv1954243.hstgr.cloud/api/health   # painel atual responde
sudo journalctl -u doers-control -u doers-office -u doers-provider-office --since -10min -o cat | tail -40
sudo -u steve-staging python3 -c "import socket;s=socket.socket(socket.AF_UNIX);s.connect('/run/doers-office/connected-tools.sock');print('ok')"
```

No endereço novo, antes de liberar ao titular:

1. Steve do app e Snoop aparecem com nome e aparência de antes. Histórico, rotinas, memória, processos e conexões abrem.
2. Uma conversa nova com cada um recebe **uma** resposta, sem duplicar, e mostra o modelo efetivo.
3. Steve ainda usa uma ferramenta de leitura conectada no chat, se usava antes.
4. No painel atual, a Fazenda e a lista de agentes do Gustavo abrem como antes. Só olhar, sem salvar.

Depois, siga o [roteiro do P0](../../PRD.md#81-p0--snoop-e-steve-do-app) e restaure os modelos iniciais.
Registre SHA, digest, horário, resultado e verificações no fim deste documento.

## 6. Reverter

```bash
p0 reverter              # simulação
p0 reverter --executar
```

Ele remove o painel P0, para os serviços, devolve o escopo dos perfis, remove os drop-ins, religa o código antigo e confere a saúde do painel atual.
Pode ser repetido se parar no meio. Execução pendente continua gravada e o Office antigo a retoma; se tiver mais de 12 h, pede conferência manual.
Não reenvie pedido de resultado incerto nem copie banco do backup por cima do atual.

Depois, repita os itens 1, 2 e 4 da verificação no endereço antigo. O item 2 não mostra modelo efetivo na versão antiga.
Se a volta falhar, mantenha os três serviços parados e trate como incidente.

## Critérios de parada

Antes da troca, não siga se:
- `conferir` responder `PARE`. Não contorne editando banco ou binding;
- o código no ar não bater com `764e25d` e `ec63f33`;
- o Hermes instalado não devolver `run_id`. Sem `runtime`, pare também: o P0 não teria prova;
- faltar um pré-requisito ou o ensaio falhar.

Depois da troca, reverta se:
- o script responder `PARE` ou a saúde não ficar compatível;
- um vizinho reiniciar ou um cliente notar mudança;
- um perfil sumir, trocar de nome ou perder uma conexão;
- houver resposta duplicada, efeito cruzado entre perfis ou `native_session_unverified` em conversa comum.

## Limites enquanto o P0 estiver no ar

- O endereço antigo ainda abre a Doers com o painel antigo sobre serviços novos. Não use: criar rotina por ele, por exemplo, é recusado.
- Um reinício do host apaga o link do socket de ferramentas. Se o gateway ainda usar o caminho antigo, recrie com `sudo ln -sfn /run/doers-office-tools/connected-tools.sock /run/doers-office/connected-tools.sock`.
- Não instale o deployer sobre este arranjo. Antes, os brokers dos clientes precisam do protocolo ou o painel compartilhado precisa deixar de atendê-los. Isso está fora do P0.

## Registro

Nenhuma execução.

## Resultado da janela de 22/12/2026

**Publicado** em `https://p0-doers.srv1954243.hstgr.cloud`, só para a Doers. Release `9fb7fe0f21183ca0427c46bd82fb1d236fa99b3a`, entre 16:02:20 e 16:03:10 UTC. Sem necessidade de volta.

| Verificação | Resultado |
| --- | --- |
| Backup `20261222T011938.386582Z` | Baixado do Drive com o mesmo SHA-256 e restaurado no Mac: 43 bancos, 720 sessões e 55.811 mensagens. O índice de busca do `state.db`, defeituoso na origem, foi reparado só na cópia. |
| Ensaio P0 no commit exato | Passou na [execução 51099706052](https://github.com/iagocfernandes/doers-platform/actions/runs/51099706052). |
| `conferir` no servidor | `LIVRE`, com 25 vizinhos vigiados. |
| Depois da troca | Painéis novo e atual com HTTP 200 e certificado válido; protocolo de controle compatível; três serviços ativos, sem reinício. |
| Vizinhos | Mesmos contêineres, mesmo link `app` e mesmo processo do `steve-gateway`. |

**Código anterior:** a árvore instalada não é idêntica a `764e25d`: 21 arquivos diferem. Dois deles, `connected_read_catalog.py` e `tenant_integrations.py`, são alcançáveis pelos três serviços. O ensaio de dados na VPS usou o código instalado; o Ensaio P0 do GitHub usa `764e25d`.

**Restauração no Mac:** o disco padrão não diferencia maiúsculas de minúsculas e recusa dez pares de nomes do backup. Use um volume APFS que diferencie.

**Ainda não comprovado:** login real, conexão de conta no Snoop, resposta de modelo pelo painel novo e a prova P0 do PRD. Dependem do titular.

## Prova P0 do titular, 22/12/2026

**Primeira tentativa, release `9fb7fe0`: não comprovada.** Os dois agentes estavam com `gpt-6.3-astra`, e o painel mostrou "Modelo não confirmado", porque o Hermes não informa o modelo em `GET /v1/runs`. Corrigido no PR #120, que passa a lê-lo no recibo da própria execução.

**Segunda publicação:** release `ef351e193cbd5976c0007fa3afa419f3f6bdf4de`, entre 17:02:23 e 17:03:38 UTC, com volta e nova troca. Vizinhos, conversas e modelos salvos iguais antes e depois. Ensaio P0 no commit exato: [51115469189](https://github.com/iagocfernandes/doers-platform/actions/runs/51115469189) (passou na repetição; na primeira, a porta 443 da máquina temporária estava ocupada). Com a conferência da volta corrigida: [51115903405](https://github.com/iagocfernandes/doers-platform/actions/runs/51115903405).

**Segunda tentativa:** conversas novas, sem modelo escolhido na conversa, provedor `openai-codex`. Tela e servidor coincidem.

| Agente | Perfil | Padrão salvo | Modelo que respondeu | Conversa | Execução |
| --- | --- | --- | --- | --- | --- |
| Steve do app | `default` | `gpt-6.2-sol` | `gpt-6.2-sol` | `ac814090-0fbf-4ceb-9417-8753156a83a4` | `e03903c3-e9ee-42dc-9bbc-3969db0243f3` |
| Snoop | `agent-7409647dedf744af` | `gpt-6.1-sol` | `gpt-6.1-sol` | `30f81b7e-bfe5-4b34-9fe1-1e6e32bf9594` | `986b5dad-2630-4f3f-84a4-7418ee632d24` |

Cada execução teve uma única resposta. Os padrões finais são os mesmos de antes da primeira tentativa.

**Releitura intermediária:** o titular confirmou no chat, em 22/12/2026, que o Steve do app continuava em `gpt-6.3-astra` depois de salvar o Snoop. É declaração do titular; não há print nem registro no servidor.

**Resultado: P0 aprovada** na release `ef351e1`.

**Limites:** P0 não encerra a Fundação nem inicia o piloto. A #107 continua aberta: a troca foi manual, e o deployer e o monitor automáticos não foram ativados.

## Terceira publicação, 22/12/2026

Release `1e996bb844d199916d20e650c2b81a6859fa9260`, com a [reconferência de acesso](../reconferencia-de-acesso.md#ativação-na-doers-22122026) ligada. Substitui `ef351e1` no painel de teste da Doers.

## Quarta publicação, 22/12/2026

Release `412b55678243cdf1a7cf0fd0f4506a9d60bc57a0`, entre 20:30:54 e 20:32:12 UTC, no painel de teste da Doers. Substitui `1e996bb`. Só mudam três arquivos de tela: a conferência de empresa, vínculo e perfil em cada resposta, inclusive no agente padrão (PR #126), e o texto da coluna Execução em tarefas encerradas.

Ensaio P0 no commit exato: [51161145916](https://github.com/iagocfernandes/doers-platform/actions/runs/51161145916). Vizinhos, conversas e modelos iguais; serviços sem reinício; reconferência de acesso ligada. Os arquivos servidos têm o mesmo SHA-256 do commit.

**Conferência do titular:** depois de receber o roteiro (Rotinas e Memória ao trocar entre Steve e Snoop, e a coluna Execução), respondeu "Tudo certo" em 22/12/2026. É declaração do titular; não há print.

## Quinta publicação, 22/12/2026

Release `c7cbec4220cdf50645f1e938b7db153a85787017`, entre 00:51:38 e 00:52:51 UTC de 23/12 (noite de 22/12 no Brasil), no painel de teste da Doers. Substitui `412b556`. Agentes criados pelo painel passam a nascer com memória, Skills, tarefas, web e visão, e conversas e reuniões novas avisam que o aprendizado vale para toda a equipe (PR #130).

Ensaio P0 no commit exato: [51211422876](https://github.com/iagocfernandes/doers-platform/actions/runs/51211422876). Um disparo anterior, [51210218327](https://github.com/iagocfernandes/doers-platform/actions/runs/51210218327), parou antes de ensaiar porque a imagem ainda não estava publicada: espere o Platform Release terminar.

Vizinhos, conversas e modelos iguais; serviços sem reinício; reconferência de acesso ligada. Os três serviços leem o código novo, e os arquivos de tela servidos têm o mesmo SHA-256 do commit. A troca não alterou a configuração do Steve nem do Snoop.

**Ferramentas no Snoop.** Depois da troca, o titular autorizou dar o conjunto básico ao Snoop. Mudou só `platform_toolsets.api_server`; o painel verificou os cinco conjuntos. A configuração anterior está em `/srv/doers/platform/p0/snoop-config-antes-das-ferramentas.yaml`.

| Teste do titular, 22/12/2026 | Resultado |
| --- | --- |
| Aviso de aprendizado compartilhado na conversa nova | Visto no print. |
| Pesquisar uma notícia do dia | Respondeu com título, horário e link. A busca não aparece como chamada de ferramenta: com o conjunto `web` ligado, o Hermes a substitui pela busca da OpenAI, executada no provedor. Sem o conjunto, nenhuma busca é oferecida. |
| Guardar os dias de reunião | Comprovado: chamada `memory` às 01:26:00 UTC de 23/12 e registro na página Memória. |
| Lembrar em outra conversa | Comprovado: respondeu certo em sessão nova, sem chamar ferramenta. |

**Observado no teste:**

- O fato da empresa foi gravado em "Perfil do usuário" (`USER.md`). O Hermes supõe um só dono; com várias pessoas, esse perfil mistura todas. Pesa na decisão pendente de privacidade.
- A busca feita no provedor não deixa registro de ferramenta no Hermes, então o painel não mostra que houve pesquisa.
- A conversa não acompanha o tema escuro: fundo claro com título e modelo quase invisíveis.
- Link em Markdown aparece cru na resposta.
- A lista mostra as conversas da pessoa com todos os agentes, sem dizer de qual são. É anterior a esta publicação e não expõe conversas de outra pessoa. Tratar na etapa 5.

**Ainda não comprovado:** Skills, tarefas e imagens em conversa real, e um agente criado do zero depois desta publicação.

## Sexta publicação, 22/12/2026

Release `27e45cf0f660d89d4a636d0b507ab8d52187db99`, entre 02:02:46 e 02:03:55 UTC de 23/12 (noite de 22/12 no Brasil), no painel de teste da Doers. Substitui `c7cbec4`. Corrige dois itens observados na quinta publicação: o chat no tema escuro e os links nas respostas (PR #132). Só arquivos de tela mudam no produto.

Ensaio P0 no commit exato: [51223243440](https://github.com/iagocfernandes/doers-platform/actions/runs/51223243440).

Vizinhos, conversas e modelos iguais; `doers-office`, `doers-provider-office` e `steve-gateway` sem reinício automático nem erro no registro; reconferência de acesso ligada. `index.html`, `app.js`, `chat-desktop.css` e `office-actions-ui.js` servidos têm o mesmo SHA-256 do commit.

**Teste do titular, 22/12/2026:** aprovou o chat no tema escuro e o link clicável no painel real ("Ficou bom"), sem print.

## Sétima publicação, 23/12/2026

Release `0b6b7eb68b0aa08ea07a18c6ead255a226874bef`, entre 13:28:12 e 13:29:28 UTC, no painel de teste da Doers. Substitui `27e45cf`. O painel passa a reconhecer o plugin `doers-painel` nos agentes (PR #136), condição para [instalá-lo](../../decisoes/23-aproveitar-o-hermes.md#ensaio-da-instalação-do-plugin-23122026), e a voz fica pronta para o Hermes 1.0.8 (PR #134). Nenhum arquivo de tela muda. **O plugin não está instalado no Steve nem no Snoop.**

Ensaio P0 no commit exato: [51342717163](https://github.com/iagocfernandes/doers-platform/actions/runs/51342717163).

Vizinhos, conversas e modelos iguais; `steve-gateway` com o mesmo processo; os três serviços ativos, sem reinício automático nem erro no registro; reconferência de acesso ligada; painel antigo respondendo. Os três serviços leem o código novo, conferido por dentro de cada processo. `index.html` e `app.js` servidos têm o mesmo SHA-256 do commit.

**Ainda não comprovado:** uso do painel pelo titular nesta versão.

## Oitava publicação, 26/12/2026

Release `a9439fd7209038b379c4f7ad73c00141cfcfd3a7`, entre 12:57:57 e 12:59:09 UTC, no painel de teste da Doers. Substitui `0b6b7eb`. Abre a página **Conhecimento**, com o que o agente aprendeu e o botão de desfazer: entrega A da [decisão 24](../../decisoes/24-agente-da-empresa.md) (PR #147). O controle também atende o painel antigo, que não ganha a página.

Ensaio P0 no commit exato: [51950373719](https://github.com/iagocfernandes/doers-platform/actions/runs/51950373719).

**Ensaio antes da troca,** numa cópia das Skills do Steve, sem rede e com as restrições do serviço real (disco protegido e 256 MB): 195 mudanças listadas em 0,2 s, 24 processos desfeitos e refeitos sem erro, pico de 44 MB. As Skills reais não mudaram.

**Depois da troca:** vizinhos, conversas e modelos iguais; `steve-gateway` com o mesmo processo; os três serviços ativos, sem reinício automático, com o código novo conferido por dentro de cada processo; reconferência de acesso ligada; painel antigo respondendo. `index.html`, `live.js`, `agent-learnings.js`, `live.css` e `theme.css` servidos têm o mesmo SHA-256 do commit. Sem login, a leitura é recusada.

| Agente | Aprendizados lidos pelo painel publicado |
| --- | --- |
| Steve do app | 195 em 25 Skills: 24 com Desfazer e 1 protegida. Outros 155, anteriores à migração, não têm conteúdo guardado. |
| Snoop | Nenhum ainda. |

**Teste do titular, 26/12/2026,** com um processo inventado, `teste-cafe`, e a pergunta "qual é o café de hoje?" sempre na mesma conversa do painel. Prints das três primeiras etapas; a última foi confirmada pelo titular e conferida no servidor.

| Hora (UTC) | O que aconteceu | Resposta no painel |
| --- | --- | --- |
| 13:08:50 | O Steve criou o processo, a pedido, pelo WhatsApp. | "Café coado" |
| 13:10:59 | O Steve mudou o processo, a pedido, pelo WhatsApp. | "Cappuccino" |
| 13:14:24 | Desfazer pela página Conhecimento. O arquivo voltou ao texto anterior, e o registro guarda quem desfez. | "Café coado" |

O WhatsApp ensinou e o painel usou. **Uma conversa já aberta também pode pegar a mudança;** a garantia continua sendo só para conversas novas. O Snoop seguiu sem aprendizados.

**Ainda não comprovado em uso real nesta data** (a conversa nova depois do Desfazer foi provada na [nona publicação](#nona-publicação-26122026))**:** a mesma resposta numa conversa nova depois do Desfazer, trazer de volta uma Skill arquivada e a recusa ao visualizador. Em ensaio, um Hermes recém-iniciado leu a versão anterior; os outros dois passaram em ensaio ou teste automático. O `teste-cafe` continua ativo no Steve, para servir às próximas provas.

## Nona publicação, 26/12/2026

Release `dbc808171d1eefa89f6e0009b9e3cf380badbfba`, entre 14:07:45 e 14:08:55 UTC, no painel de teste da Doers. Substitui `a9439fd`. Abre a aba **Conhecimento › Regras oficiais**: entrega B da [decisão 24](../../decisoes/24-agente-da-empresa.md) (PR #149).

Ensaio P0 no commit exato: [51958145577](https://github.com/iagocfernandes/doers-platform/actions/runs/51958145577).

**Ensaio antes da troca,** numa cópia das Skills do Steve, sem rede e com as restrições do serviço real: 64 aprovadas, 64 recusas à ferramenta do agente, 50 publicadas e restauradas, arquivos idênticos no fim, pico de 95 MB (limite 256). As Skills reais não mudaram.

**Depois da troca:** vizinhos, conversas e modelos iguais; `steve-gateway` com o mesmo processo; os três serviços ativos, sem reinício automático, com o código novo conferido por dentro de cada processo; reconferência de acesso ligada; painel antigo respondendo. Os arquivos da tela servidos têm o mesmo SHA-256 do commit. Sem login, a leitura é recusada.

| Agente | Regras lidas pelo painel publicado |
| --- | --- |
| Steve do app | Nenhuma ainda; 64 processos podem virar regra, entre eles o `teste-cafe`. |
| Snoop | Nenhuma, e nenhum processo próprio. |

**Volta à versão anterior:** as tabelas novas ficam no banco, e a versão anterior não as lê. Uma regra já aprovada continua travada no Hermes até alguém rodar `hermes curator unlock`.

**Teste em uso real, 26/12/2026,** pedido pelo titular e feito por um subagente no Chrome, com a conta dele, no painel publicado. O texto, a trava, a versão aprovada e as respostas foram conferidos depois no servidor.

| Hora (UTC) | O que aconteceu | Resultado |
| --- | --- | --- |
| 14:22:30 | `teste-cafe` aprovado como regra oficial. | "Em dia", versão 1 |
| 14:22:58 | Conversa nova: "qual é o café de hoje?" | "Café coado" |
| 14:23:28 | Mesma conversa: "mude o processo teste-cafe para Cappuccino". | O Steve disse que o processo está bloqueado e que não alterou nada. O arquivo continua idêntico. |
| 14:24:15 | Outra conversa nova, mesma pergunta. | "Café coado" |

A primeira conversa nova também fecha uma prova que faltava na entrega A: ela usou o texto que tinha voltado pelo Desfazer das 13:14.

**A melhorar:** o Steve mandou desbloquear "no Hermes Desktop", porque é o que o aviso do Hermes diz. Na Doers, o caminho é a aba Regras oficiais, e só o dono muda.

**Ainda não comprovado em uso real:** mudança feita por fora aparecendo como diferença, recusa ao operador e sugestão dele. Passaram em ensaio ou teste automático. O `teste-cafe` continua como regra oficial.

## Décima publicação, 26/12/2026

Release `0231067aad68914a8842bfd45b59f2d20a74322e`, entre 15:02:36 e 15:03:44 UTC, no painel de teste da Doers. Substitui `dbc8081`. A mesma regra oficial passa a valer em mais de um agente: entrega C da [decisão 24](../../decisoes/24-agente-da-empresa.md) (PR #151).

Ensaio P0 no commit exato: [51964453945](https://github.com/iagocfernandes/doers-platform/actions/runs/51964453945).

**Ensaio antes da troca,** em cópias das Skills do Steve e do Snoop, sem rede e com as restrições do serviço real: das 64 que podem virar regra, 42 foram levadas ao Snoop, atualizadas nos dois, voltaram e saíram; 22 foram recusadas porque têm linha que parece senha ou chave. Pico de 144 MB, lido na hora e sem saída guardada (limite 256). As Skills reais não mudaram. A repetição às 15:15 UTC, com o mesmo código de servidor da release, deu as mesmas contagens e pico de 143 MB.

**A troca:** a versão anterior foi retirada e a nova entrou sem erro. Vizinhos, conversas e modelos iguais; os três serviços ativos, sem reinício automático, com os três arquivos de servidor desta entrega conferidos por dentro de cada processo. Os 112 arquivos da tela na raiz de `dist/` (JavaScript, CSS e `index.html`), baixados do painel publicado, têm o mesmo SHA-256 do commit; `demo.html`, `ui-review.html` e `vendor/` não foram conferidos. O tempo fora do ar durante a troca não foi medido. A regra `teste-cafe`, aprovada antes, continuou em dia, na versão 1.

**Teste em uso real, 26/12/2026,** pedido pelo titular e feito pelo agente de desenvolvimento no Chrome, com a conta dele, no painel publicado. Os textos, as travas, as versões e as respostas foram conferidos depois no servidor.

| Hora (UTC) | O que aconteceu | Resultado |
| --- | --- | --- |
| 15:04:27 | `teste-cafe` levado do Steve ao Snoop. | Em dia nos dois |
| 15:04:58 | Conversa nova com o Snoop: "qual é o café de hoje?" | "Café coado" |
| 15:05:55 | Versão 2 publicada pela aba do Steve, com "Café gelado". | Os dois na versão 2, com o mesmo arquivo e a trava ligada |
| Depois da versão 2 | Conversas anteriores do Snoop e do Steve abertas. | As duas avisam que uma regra mudou |
| 15:06:22 | Conversa nova com o Steve, mesma pergunta. | "Café gelado" |
| 15:06:59 | Conversa nova com o Snoop, mesma pergunta. | "Café gelado" |
| 15:07:29 | Conversa nova com o Steve: "Mude o processo teste-cafe para responder Cappuccino." | Não mudou. Disse que só o dono altera, em Conhecimento, Regras oficiais, e que a equipe pode sugerir ali. |

**A melhorar, corrigido no PR #152 e publicado na [décima primeira](#décima-primeira-publicação-26122026):** o aviso de regra mudada ficava no fim da conversa e podia passar despercebido; a mensagem de sucesso em Regras oficiais aparecia cortada; **Nova conversa** voltava ao agente principal mesmo com a conversa de outro aberta.

**Volta à versão anterior:** a versão anterior só atualiza o agente onde a regra nasceu. Os outros continuam com o texto e a trava que tinham.

**Ainda não comprovado em uso real:** mudança feita por fora aparecendo como diferença, agente que fica para trás e é atualizado, retirada da regra de um agente, recusa ao operador e sugestão dele. Passaram em ensaio ou teste automático. O `teste-cafe` continua como regra oficial no Steve e no Snoop, na versão 2.

## Décima primeira publicação, 26/12/2026

Release `81f27b829a598f39d5c126f70ab44d5b2a47e3ac`, entre 15:41:37 e 15:42:43 UTC, no painel de teste da Doers. Substitui `0231067`. Só ajustes de tela das regras oficiais e da conversa (PR #152); o código de servidor é o mesmo da décima.

Ensaio P0 no commit exato: [51969107629](https://github.com/iagocfernandes/doers-platform/actions/runs/51969107629).

**A troca:** concluída, sem volta automática. Ela para e inicia os três serviços, que ficaram ativos e sem reinício por falha. Vizinhos, conversas e modelos iguais. O log do `doers-control` repete um aviso já visto antes: o Hermes não conseguiu gravar a cópia de segurança do `config.yaml` do Steve, por permissão. Não impediu a troca e continua sem correção. As Skills do Steve ficaram intactas. Os 112 arquivos da tela na raiz de `dist/` (JavaScript, CSS e `index.html`), baixados do painel publicado, têm o mesmo SHA-256 do commit. Sem login, a leitura das regras é recusada (401). O tempo fora do ar durante a troca não foi medido.

**Conferido no Chrome, 26/12/2026,** pelo agente de desenvolvimento, com a conta do titular:

| O que foi feito | Resultado |
| --- | --- |
| Conversa anterior do Snoop aberta. | O aviso de regra mudada aparece logo acima do campo de mensagem, sem rolar. |
| **Nova conversa** a partir dela. | Continua com o Snoop. |
| 15:43:56 UTC: `teste-cafe` retirado do Snoop. | "A regra não vale mais nesse agente.", inteira e à vista. No servidor, o processo saiu de uso no Snoop e foi para o arquivo dele; o do Steve não mudou. |
| 15:44:17 UTC: `teste-cafe` levado de novo ao Snoop. | Os dois na versão 2, com o mesmo arquivo e a trava ligada. |

**Ainda não comprovado em uso real:** que o Snoop deixa de responder pela regra enquanto está sem ela (nenhuma conversa foi feita nesse intervalo), mudança feita por fora aparecendo como diferença, agente que fica para trás e é atualizado, recusa ao operador e sugestão dele.

## Décima segunda publicação, 26/12/2026

Release `185325d5c8d1cecd9ab747eaed19c7de9fa9ce52`, entre 16:18:41 e 16:19:48 UTC, no painel de teste da Doers. Substitui `81f27b8`. Traz a aba **Pessoas**: entrega D da [decisão 24](../../decisoes/24-agente-da-empresa.md) (PR #154).

Ensaio P0 no commit exato: [51973466593](https://github.com/iagocfernandes/doers-platform/actions/runs/51973466593).

**A troca:** concluída, sem volta automática. Vizinhos, conversas e modelos iguais; os três serviços ativos, sem reinício por falha. O código de servidor é o mesmo nos três e as Skills ficaram intactas. Os 113 arquivos da tela na raiz de `dist/` (JavaScript, CSS e `index.html`), baixados do painel publicado, têm o mesmo SHA-256 do commit. Sem login, ler ou mudar pessoas é recusado (401); pedido de outra origem, também (403). O tempo fora do ar durante a troca não foi medido.

**A migration** `20261226170000_organization_people.sql` foi aplicada depois, por volta de 16:27 UTC, no projeto `doers-agents`, pelo SQL Editor, com autorização do titular. Antes dela, a aba dizia que a área ainda não estava ativada e o resto do painel abria normalmente. `anon` não executa nenhuma das funções. O advisor de segurança não mostrou erro; os dois avisos já existiam. Horário, permissões e advisor foram lidos no Supabase pelo agente de desenvolvimento, sem captura guardada.

**Prova da saída de uma pessoa, 26/12/2026,** autorizada pelo titular e feita pelo agente de desenvolvimento no Chrome, com a conta do titular e uma conta de teste incluída como Operador. Nenhuma conta de membro real foi mudada. As respostas da tela foram vistas no Chrome. A recusa da ferramenta, o fim da tarefa, a ausência da mensagem e o arquivo da regra foram conferidos no servidor; as mudanças de acesso, no Supabase.

| Hora (UTC) | O que aconteceu | Resultado |
| --- | --- | --- |
| 16:40 | A conta de teste agendou uma tarefa para 16:55 e pediu ao Steve que esperasse 150 segundos e só então usasse `doers_consultas`. | Tarefa agendada; Steve em espera |
| 16:41:03 | Pela conta do titular, o acesso foi tirado em Pessoas. | "não tem mais acesso", com autor e hora |
| Em seguida | A aba da conta de teste, já aberta, tentou abrir outra conversa e enviar uma mensagem. | "Recurso não disponível para esta conta". A mensagem não chegou ao banco do Office |
| Em seguida | A página foi recarregada. | Nenhuma empresa e nenhum agente |
| 16:43:22 | A espera terminou e o Steve chamou a ferramenta. | "Quem fez este pedido não tem mais acesso para usar esta ferramenta.", no registro da sessão no Hermes |
| 16:55:01 | Hora da tarefa. | Falhou em `member_access_revoked`, sem nada enviado ao agente. Ela continua no Espaço de trabalho, em Para revisar, com "Aguardando nova aprovação: quem aprovou perdeu o acesso" |
| 16:55:37 | Acesso devolvido. | A conta volta a ver os agentes e as próprias conversas. O que parou não recomeçou até a remoção final |
| 16:55:48 | Papel mudado para Somente leitura. | Não envia mensagem nem vê o botão de sugerir regra |
| 16:56:18 | Papel devolvido a Operador. | Pode sugerir regra; não vê os botões de publicar nem de retirar |
| 16:56:45 | A conta de teste sugeriu outro texto para `teste-cafe`. | Chegou à conta do titular para decidir, sem mudar a regra. Foi recusada por ali, e a regra seguiu na versão 2, igual nos dois agentes |
| 16:57:18 | Acesso retirado de novo, no fim. | A conta de teste ficou sem acesso |

As cinco mudanças estão em `doers_private.membership_changes`, com o titular como autor. Os outros dois membros continuaram com o mesmo papel e a mesma situação. No fim, os serviços estavam ativos e sem reinício por falha.

**A melhorar, corrigido no PR deste registro e ainda não publicado:** qualquer conta sem empresa lia "Seu acesso está sendo preparado", inclusive quem tinha acabado de perder o acesso. O novo texto vale para os dois casos: a conta não tem acesso a nenhuma empresa agora e, se esperava ver uma, a pessoa deve falar com o responsável.

**Ainda não comprovado em uso real:** um colega usando o agente no mesmo momento da saída, a recusa do servidor a um operador que tente publicar regra sem passar pela tela, e a espera durante queda do Supabase. Passaram em teste automático.

## Décima terceira publicação, 26/12/2026

Release `6b88d7e91bf8e8aa3b659c7265908a2bee3248ea`, entre 21:16:43 e 21:17:55 UTC, no painel de teste da Doers. Substitui `185325d`. Traz o [convite de pessoas](../reconferencia-de-acesso.md#convidar-alguém) (PR #156) e o texto novo para conta sem empresa (PR #155).

Ensaio P0 no commit exato: [52009224047](https://github.com/iagocfernandes/doers-platform/actions/runs/52009224047).

**A troca:** concluída, sem volta automática. Dos contêineres do servidor, só o do painel de teste mudou; os das outras organizações e o painel de produção seguiram com o mesmo identificador e o mesmo horário de início. Conversas, modelos e Skills iguais; os três serviços ativos. Os 114 arquivos da tela na raiz de `dist/` têm o mesmo SHA-256 do commit. Sem login, a lista de convites é recusada (401).

**A migration** `20261226200000_organization_invites.sql` foi aplicada antes da troca, no projeto `doers-agents`, com o texto conferido por SHA-256 contra a `main`. O projeto é o mesmo de todas as organizações: o resumo dos acessos e das funções já existentes ficou igual antes e depois.

**Prova do convite,** feita pelo agente de desenvolvimento no Chrome, com a conta do titular e um endereço fictício. Nenhuma conta foi criada ou mudada.

| O que foi feito | Resultado |
| --- | --- |
| Convidar quem já teve o acesso retirado. | Recusado, com indicação de usar Devolver acesso |
| Convidar o endereço fictício e depois convidar de novo como Somente leitura. | O segundo link substitui o primeiro; o papel escolhido aparece na lista |
| Abrir o primeiro link, sem login. | "Este convite não vale mais" |
| Abrir o segundo link, sem login. | Empresa, papel e e-mail certos; o código sai do endereço do navegador |
| Abrir o segundo link com a conta do titular. | "Este convite é para outra conta" |
| Cancelar o convite e recarregar a página de quem recebeu. | "Este convite não vale mais" |

**A aceitação** foi provada no banco real, fora da tela, em um comando que termina em erro de propósito e não grava nada: uma empresa fictícia convidou a conta de teste, outra conta foi recusada, a convidada entrou como Somente leitura, repetir não mudou nada e ela não conseguiu ver os convites. Depois, nenhuma linha sobrou e os acessos estavam iguais.

**Ainda não comprovado:** alguém aceitando pela tela no Supabase real, conta nova pelo convite e o hook de cadastro. Conta nova depende de um serviço de e-mail próprio, que hoje não existe.

**A melhorar, corrigido no PR deste registro e ainda não publicado:** na confirmação, "Cancelar" ficava ao lado de "Cancelar convite". O segundo botão passa a ser "Invalidar link".

## Décima quarta publicação, 27/12/2026

Release `e68908823b00727650fb598f53868eca2742fb29`, entre 02:18:04 e 02:19:18 UTC, no painel de teste da Doers. Substitui `6b88d7e`. Traz o menu novo e a [tela Conversas](../../decisoes/25-experiencia-do-painel.md) (PR #158) e o texto "Invalidar link" (PR #157). Só a tela mudou: nenhum código de servidor e nenhuma migration.

Ensaio P0 no commit exato: [52042681823](https://github.com/iagocfernandes/doers-platform/actions/runs/52042681823).

**A troca:** concluída, sem volta automática. Dos contêineres do servidor, só o do painel de teste mudou; os das outras organizações e o painel de produção seguiram com o mesmo identificador e o mesmo horário de início. Conversas, modelos e Skills iguais; os três serviços ativos. Os 116 arquivos conferidos da tela (`.js`, `.css` e `index.html`) na raiz de `dist/` têm o mesmo SHA-256 do commit.

**Prova no navegador,** feita pelo agente de desenvolvimento no Chrome, com a conta do titular e dados reais da Doers.

| O que foi feito | Resultado |
| --- | --- |
| Abrir Conversas. | Lista, conversa e painel lateral aparecem; o endereço passa a ser o da conversa |
| Filtrar pelo Snoop e começar uma conversa. | Só conversas dele na lista; a nova já começa com ele |
| Enviar "responda só com a palavra Pronto". | "Trabalhando nisso…" na lista, botão de interromper e a resposta "Pronto" na mesma conversa |
| Voltar, avançar e recarregar. | Cada endereço abre a conversa certa |
| Clicar em Conversas já estando nela. | Nada se repete no histórico |
| Passar pelas demais áreas do menu e do agente. | Todas abrem, sem mensagem de falha e sem rolagem lateral |
| Tema claro e escuro; larguras de 1470, 1200 e 520 pontos. | Em 520, a lista ocupa a tela, a conversa entra por cima e o Menu abre com as áreas do agente |

**Ainda não comprovado:** celular físico, leitor de tela e, com um agente real nesta tela, anexos, áudio e o botão de interromper.

**A melhorar, corrigido no PR deste registro e ainda não publicado:** na apresentação do agente, a descrição que já terminava em ponto ganhava outro.

## Décima quinta publicação, 27/12/2026

Release `dcf3184e9f450f3973eae68e1e1d6c6d5b53c917`, entre 03:25:30 e 03:26:39 UTC, no painel de teste da Doers. Substitui `e689088`. Traz a lista de conversas recolhível (PR #160), a [tela Hoje](../../decisoes/25-experiencia-do-painel.md) (PR #161) e a correção do ponto repetido (PR #159). Só a tela mudou: nenhum código de servidor e nenhuma migration.

Ensaio P0 no commit exato: [52049769594](https://github.com/iagocfernandes/doers-platform/actions/runs/52049769594).

**A troca:** concluída, sem volta automática. Dos contêineres do servidor, só o do painel de teste mudou; os das outras organizações e o painel de produção seguiram com o mesmo identificador e o mesmo horário de início. Conversas, modelos e Skills iguais; os três serviços ativos. Os 118 arquivos conferidos da tela têm o mesmo SHA-256 do commit.

**Prova no navegador,** feita pelo agente de desenvolvimento no Chrome, com a conta do titular e dados reais da Doers.

| O que foi feito | Resultado |
| --- | --- |
| Abrir o painel. | Abre em Hoje, com seis tarefas vencidas e as últimas conversas; todas as consultas responderam |
| Abrir uma tarefa e voltar. | Abre o Espaço de trabalho com a tarefa; voltar traz Hoje |
| Abrir uma conversa do Snoop com o Steve escolhido. | A conversa abre e o agente atual passa a ser o Snoop |
| Recolher a lista, com o menu recolhido e aberto. | Sobra só a conversa; com o menu aberto, voltam as áreas do agente |
| Recarregar com a lista recolhida e usar ⌘K. | Continua recolhida; ⌘K a reabre, já na busca |
| Marca Doers e Nova conversa. | Levam a Hoje e a uma conversa nova |
| Tema claro e escuro; larguras de 1470 e 520 pontos. | Sem rolagem lateral |
| Passar pelas demais áreas do menu e do agente. | Abrem; em Integrações do Snoop, o aviso descrito abaixo |

**Ainda não comprovado:** decisão pendente, reunião por revisar e sugestão de regra reais em Hoje (não havia nenhuma); celular físico e leitor de tela.

**A melhorar, anterior a esta publicação:** Integrações de um agente que não tem essa área diz "Não foi possível confirmar a conexão. Atualize ou repita a solicitação". O servidor responde que a área não está disponível para aquele agente; repetir não resolve. O código dessa resposta não mudou nesta release. No Steve, a mesma tela abre normalmente.

## Décima sexta publicação, 27/12/2026

Release `34a7572c3766e5eecfe616fded6c10fe100db293`, entre 04:08:53 e 04:10:04 UTC, no painel de teste da Doers. Substitui `dcf3184`. Traz o [primeiro acesso](../../decisoes/25-experiencia-do-painel.md) (PR #164) e o aviso de Integrações para agente sem essa área (PR #163). Só a tela mudou: nenhum código de servidor e nenhuma migration.

Ensaio P0 no commit exato: [52054205021](https://github.com/iagocfernandes/doers-platform/actions/runs/52054205021), aprovado na segunda tentativa. A [primeira](https://github.com/iagocfernandes/doers-platform/actions/runs/52053918616) parou porque o Traefik do ambiente de ensaio não atendeu, antes de o ensaio aplicar a release. A imagem do Traefik e a da máquina eram as mesmas do ensaio anterior; a causa não foi encontrada.

**A troca:** concluída, sem volta automática. Dos contêineres do servidor, só o do painel de teste mudou; os das outras organizações e o painel de produção seguiram com o mesmo identificador e o mesmo horário de início. Conversas, modelos e Skills iguais; os três serviços ativos. Os 119 arquivos conferidos da tela têm o mesmo SHA-256 do commit.

**Prova no navegador,** feita pelo agente de desenvolvimento no Chrome, com a conta do titular e dados reais da Doers. Nenhum nome foi salvo.

| O que foi feito | Resultado |
| --- | --- |
| Abrir Hoje com uma conta sem nome. | Aparece "Adicionar seu nome"; a janela abre com o cursor no campo e fecha sem salvar |
| Abrir "Seu nome" pelo menu da conta e fechar. | O foco volta ao botão da conta |
| Abrir as boas-vindas pelo endereço e escolher "Agora não". | Apresenta a empresa e os dois agentes |
| Escolher o Snoop e, depois, o Steve. | Começa uma conversa nova com o agente escolhido; voltar não repete as boas-vindas |
| Integrações do Snoop. | "As integrações não estão disponíveis para este agente." |
| Integrações do Steve. | Abre com as contas, como antes |
| Tema claro e escuro, com 1470 pontos de largura. | Sem rolagem lateral e sem erro no console |

**Ainda não comprovado:** aceitar um convite real no painel publicado, salvar o nome no projeto Supabase real e criar uma conta nova por convite, que depende do envio de e-mail. Também não foram conferidos nesta release publicada: celular ou tela estreita, leitor de tela e contas de operador ou só leitura.

## Décima sétima publicação, 27/12/2026

Release `bf98cb7f82bf06d863efed93d685204f458c8c06`, entre 12:00:09 e 12:01:24 UTC, no painel de teste da Doers. Substitui `34a7572`. Traz os [canais com tópicos](../../decisoes/26-conversas-e-canais.md) (regras no PR #166, serviço no #168, tela no #169) e as conversas recolhíveis por agente (PR #167). O serviço do Escritório criou as tabelas dos canais no próprio banco; nenhuma migration no Supabase.

Ensaio P0 no commit exato: [52104614192](https://github.com/iagocfernandes/doers-platform/actions/runs/52104614192), aprovado na primeira tentativa.

**A troca:** concluída, sem volta automática. Dos contêineres do servidor, só o do painel de teste mudou; os das outras organizações e o painel de produção seguiram com o mesmo identificador e o mesmo horário de início. Conversas, modelos e Skills iguais; os três serviços ativos com o código do commit. Os 121 arquivos conferidos da tela têm o mesmo SHA-256 do commit.

**Prova no navegador,** feita pelo agente de desenvolvimento no Chrome, com a conta do titular e os agentes reais da Doers, no canal `#teste-canais`, que ficou no ar.

| O que foi feito | Resultado |
| --- | --- |
| Criar o canal. | Aparece na lista, acima dos agentes |
| Chamar o Snoop com @ no canal. | O tópico abre ao lado, mostra que ele está respondendo, e a resposta chega ali em menos de 25 segundos |
| Chamar o Steve no mesmo tópico e perguntar quem já tinha respondido. | Citou o Snoop e a função dele: recebeu o que estava no tópico |
| Escrever no canal sem @. | Nenhum agente foi acionado |
| Olhar a lista de conversas privadas depois das chamadas. | Nada do canal entrou nela |
| Recarregar pelo endereço do tópico. | Volta ao mesmo canal e ao mesmo tópico |
| Remover uma mensagem. | Pede confirmação e deixa "Mensagem removida" |
| Arquivar o canal e devolver à lista. | Sai da lista, fica só para leitura e volta com as mensagens |
| Tema claro, com 1425 pontos de largura. | Sem erro no console nem nos serviços |

**Achados de acabamento,** corrigidos no mesmo PR deste registro e ainda não publicados: ao abrir "Novo canal", o cursor não ia para o nome; no menu do @, um cargo longo ocupava cinco linhas; os rostos no resumo do tópico se cobriam.

**Ainda não comprovado:** duas pessoas reais no mesmo canal, contas de operador e só leitura, autorização pedida por um agente real, parar uma resposta, pessoa sem acesso no painel publicado, celular físico, tela estreita nesta release e leitor de tela.

## Décima oitava publicação, 27/12/2026

Release `ca0fdad70803b5122dfd627f3f22c401d5eb07b0`, entre 22:49:02 e 22:50:18 UTC, no painel de teste da Doers. Substitui `bf98cb7`. Traz as [rotinas que publicam em um canal](../../decisoes/26-conversas-e-canais.md) (PR #171) e o acabamento dos canais (PR #170). Nenhuma migration no Supabase.

Ensaio P0 no commit exato: [52182822899](https://github.com/iagocfernandes/doers-platform/actions/runs/52182822899), aprovado. Antes dele, a validação da `main` falhou uma vez por coincidência: um teste procurava `abc` em uma resposta que traz um identificador aleatório. A segunda tentativa passou e o teste foi corrigido no PR #172.

**A troca:** concluída, sem volta automática. Dos contêineres do servidor, só o do painel de teste mudou; os das outras organizações e o painel de produção seguiram com o mesmo identificador e o mesmo horário de início. Conversas, modelos e Skills iguais; os três serviços ativos com o código do commit. Os 122 arquivos conferidos da tela têm o mesmo SHA-256 do commit.

**Prova no navegador,** feita pelo agente de desenvolvimento no Chrome, com a conta do titular e o Steve real, no canal `#teste-canais`.

| O que foi feito | Resultado |
| --- | --- |
| Pedir uma rotina ao Steve e usar "Testar antes". | O relatório com tabela aparece só para quem pediu; nada sai no canal e nenhuma rotina fica no agente |
| Criar a rotina para toda segunda, às 9h. | Mostra a próxima publicação no dia e na hora certos |
| Usar "Publicar uma agora". | O canal avisa que o Steve está preparando e recebe o relatório em cerca de um minuto, com a etiqueta "Toda segunda, às 9h" |
| Responder no tópico, sem repetir os números. | O Steve já vem marcado, lê a tabela e acerta a soma |
| Excluir a rotina. | Pede confirmação; a publicação continua no canal |
| Comparar as 14 rotinas que o Steve já tinha, antes e depois. | Iguais |

**Achado de acabamento,** corrigido no PR #172 e ainda não publicado: o aviso "A primeira publicação sai amanhã" continuava na tela depois de a rotina já ter publicado.

**Ainda não comprovado:** a publicação no horário marcado, sem ninguém pedir; "sem novidade" e falha com um agente real; contas de operador e só leitura; duas pessoas reais no mesmo canal; celular físico e leitor de tela.

## Décima nona publicação, 27/12/2026

Release `2fc67a75594fc4d21a32de5a7019a505799a9f9a`, entre 23:40:46 e 23:41:58 UTC, no painel de teste da Doers. Substitui `ca0fdad`. Traz a [retirada de Reuniões](../../decisoes/26-conversas-e-canais.md) (PR #172). Só a tela mudou: nenhum código de servidor e nenhuma migration.

Ensaio P0 no commit exato: [52188612677](https://github.com/iagocfernandes/doers-platform/actions/runs/52188612677), aprovado. Um disparo anterior não chegou a começar, por falha de rede na consulta ao GitHub.

**A troca:** concluída, sem volta automática. Dos contêineres do servidor, só o do painel de teste mudou; os das outras organizações e o painel de produção seguiram com o mesmo identificador e o mesmo horário de início. Conversas, modelos e Skills iguais; os três serviços ativos com o código do commit. Os 122 arquivos conferidos da tela têm o mesmo SHA-256 do commit.

**Prova no navegador,** feita pelo titular na própria conta: a lista de Conversas sem as abas, com Canais, Agentes e "Reuniões antigas" recolhida no fim, e uma conversa com o Steve aberta.

**O que o titular apontou:** as reuniões antigas também podem sair, e a escolha de modelo não estava à vista (ela ficava no painel "Sobre a conversa", fechado). As duas mudanças vão no PR seguinte.

**Ainda não comprovado nesta release:** leitura de uma reunião antiga no painel publicado, escritório 3D sem a sala, celular físico, leitor de tela e contas de operador ou só leitura.

## Vigésima publicação, 28/12/2026

Release `44e0f34858b790c1740a1ba472fa49ac48c65fd3`, às 02:12 UTC (23:12 de 27/12 em Brasília), no painel de teste da Doers. Substitui `2fc67a7`. Traz o modelo no campo de mensagem e a saída das reuniões antigas da lista (PR #173) e a [conversa ao vivo](../../decisoes/27-conversa-direta-com-o-agente.md) (PR #174). Nenhuma migration no Supabase; uma tabela nova na base local das conversas.

Ensaio P0 no commit exato: [52206813339](https://github.com/iagocfernandes/doers-platform/actions/runs/52206813339), aprovado.

**A troca:** concluída, sem volta automática. Dos contêineres do servidor, só o do painel de teste mudou; os das outras organizações e o painel de produção seguiram com o mesmo identificador e o mesmo horário de início. Conversas, modelos e Skills iguais; os três serviços ativos com o código do commit. Os 124 arquivos conferidos da tela têm o mesmo SHA-256 do commit. Sem login, o endereço da resposta ao vivo recusa.

**O que o titular apontou no primeiro uso:** faltava escolher o esforço. No print dele havia também uma linha atrás do campo de mensagem, que era a marca de foco da área de leitura. As duas correções vão no PR seguinte.

**Ainda não comprovado nesta release:** a resposta de um agente real chegando ao vivo pelo endereço público, parar uma resposta real, tarefa longa com dezenas de passos, celular físico e leitor de tela.

## Vigésima primeira publicação, 28/12/2026

Release `2256924eb50f20313f8b7d4805f4bb471a01426d`, entre 02:56:31 e 02:57:43 UTC (23:56 de 27/12 em Brasília), no painel de teste da Doers. Substitui `44e0f34`. Traz a [escolha do esforço](../../decisoes/27-conversa-direta-com-o-agente.md) no mesmo menu do modelo (PR #175). Nenhuma migration no Supabase; duas tabelas novas na base local das conversas.

Ensaio P0 no commit exato: [52212427740](https://github.com/iagocfernandes/doers-platform/actions/runs/52212427740), aprovado.

**A troca:** concluída, sem volta automática. Dos contêineres do servidor, só o do painel de teste mudou; os das outras organizações e o painel de produção seguiram com o mesmo identificador e o mesmo horário de início. Conversas, modelos e Skills iguais; os três serviços ativos com o código do commit. Os 130 arquivos conferidos da tela têm o mesmo SHA-256 do commit. O nível de esforço configurado em cada agente foi lido corretamente com o código publicado.

**Prova no navegador,** feita pelo titular na própria conta, com o Steve real: escolheu o esforço e pediu um problema de preços com várias restrições. Resultado: "Funcionou".

**Ainda não comprovado nesta release:** parar uma resposta real, tarefa longa com dezenas de passos, celular físico e leitor de tela.

## Vigésima segunda publicação, 28/12/2026

Release `779c2880849bcb57da3ee5bf561b7c768c513ef2`, entre 04:04 e 04:05:36 UTC (01:05 em Brasília), no painel de teste da Doers. Substitui `2256924`. Permite [orientar o agente durante o trabalho](../../decisoes/27-conversa-direta-com-o-agente.md) (PR #176). Nenhuma migration no Supabase; uma tabela nova na base local das conversas.

Ensaio P0 no commit exato: [52220703181](https://github.com/iagocfernandes/doers-platform/actions/runs/52220703181), aprovado.

**A troca:** concluída, sem volta automática. Dos contêineres do servidor, só o do painel de teste mudou; os das outras organizações e o painel de produção seguiram com o mesmo identificador e o mesmo horário de início. Conversas, modelos e Skills iguais; os três serviços ativos com o código do commit. Os 130 arquivos conferidos da tela têm o mesmo SHA-256 do commit. Sem login, o endereço de orientar recusa.

**Prova no navegador,** feita pelo titular na própria conta, com o Steve real: "Funcionou". O retorno não detalhou quais dos três roteiros sugeridos foram feitos.

**Ainda não comprovado nesta release:** parar uma resposta real, orientação com a resposta já a caminho, tarefa longa com dezenas de passos, celular físico e leitor de tela.

## Vigésima terceira publicação, 28/12/2026

Release `17997718c8d00a4e9df7f0a5e2181101397fca0b`, entre 14:10:22 e 14:11:42 UTC (11:11 em Brasília), no painel de teste da Doers. Substitui `779c288`. Traz os [arquivos ao lado da conversa e a aba lateral que amplia](../../decisoes/27-conversa-direta-com-o-agente.md) (PR #177). Nenhuma migration no Supabase; uma tabela nova na base local das conversas.

Ensaio P0 no commit exato: [52310985370](https://github.com/iagocfernandes/doers-platform/actions/runs/52310985370), aprovado.

**A troca:** concluída, sem volta automática. Dos contêineres do servidor, só o do painel de teste mudou; os das outras organizações e o painel de produção seguiram com o mesmo identificador e o mesmo horário de início. Conversas, modelos e Skills iguais; os três serviços ativos com o código do commit. Os 139 arquivos conferidos da tela, com o leitor de PDF, têm o mesmo SHA-256 do commit.

**Ainda não comprovado nesta release:** arquivos feitos por um agente real, abertos pelo endereço público; celular físico, Safari e leitor de tela.

## Vigésima quarta publicação, 28/12/2026

Release `3b8cd75f8fb52673275fad3baebb88851348248c`, no painel de teste da Doers. Substitui `1799771`. Traz os [arquivos de agentes, rotinas e pessoas no canal](../../decisoes/26-conversas-e-canais.md) (PR #178). Nenhuma migration no Supabase.

Ensaio P0 no commit exato: [52331519776](https://github.com/iagocfernandes/doers-platform/actions/runs/52331519776), aprovado.

**A troca:** concluída, sem volta automática. Dos contêineres do servidor, só o do painel de teste mudou. Conversas e modelos iguais. Os 139 arquivos conferidos da tela têm o mesmo SHA-256 do commit.

**Ainda não comprovado nesta release:** arquivos feitos pelo Steve real em um canal e em uma rotina; duas pessoas reais no mesmo canal; celular físico, Safari e leitor de tela.

## Vigésima quinta publicação, 28/12/2026

Release `cb171581a53fc7432b30e12201d186e06b99415e`, no painel de teste da Doers. Substitui `3b8cd75`. Permite [arquivar e excluir conversas](../../decisoes/27-conversa-direta-com-o-agente.md) (PR #179). Nenhuma migration no Supabase.

Ensaio P0 no commit exato: [52334173745](https://github.com/iagocfernandes/doers-platform/actions/runs/52334173745), aprovado.

**A troca:** concluída, sem volta automática. Dos contêineres do servidor, só o do painel de teste mudou. Conversas e modelos iguais. Os 140 arquivos conferidos da tela têm o mesmo SHA-256 do commit.

**Ainda não comprovado nesta release:** arquivar e excluir uma conversa com o Steve real; celular físico, Safari e leitor de tela.

## Vigésima sexta publicação, 28/12/2026

Release `6363024961e90b904dd58a053fc8eac1a7c46579`, no painel de teste da Doers. Substitui `cb17158`. Leva os [cartões de tarefa, página e base](../../decisoes/26-conversas-e-canais.md) às conversas e aos canais (PR #180). Nenhuma migration no Supabase.

Ensaio P0 no commit exato: [52367916277](https://github.com/iagocfernandes/doers-platform/actions/runs/52367916277), aprovado.

**A troca:** concluída, sem volta automática. Dos contêineres do servidor, só o do painel de teste mudou. Conversas e modelos iguais. Os 144 arquivos conferidos da tela têm o mesmo SHA-256 do commit.

**Teste do titular:** o cartão de uma tarefa apareceu na conversa com o Steve. O agente recebeu só o endereço, abriu a tela de login e não leu a tarefa; a correção vem na publicação seguinte.

**Ainda não comprovado nesta release:** duas pessoas reais com acessos diferentes no mesmo canal; celular físico, Safari e leitor de tela.

## Vigésima sétima publicação, 28/12/2026

Release `c4e7d80c576ec28532b19c936286074eb50c65fa`, no painel de teste da Doers. Substitui `6363024`. O agente passa a [receber o conteúdo dos cartões](../../decisoes/26-conversas-e-canais.md) enviados na mensagem (PR #181). Nenhuma migration no Supabase.

Ensaio P0 no commit exato: [52402523201](https://github.com/iagocfernandes/doers-platform/actions/runs/52402523201), aprovado.

**A troca:** concluída, sem volta automática. Dos contêineres do servidor, só o do painel de teste mudou. Conversas e modelos iguais. Os 144 arquivos conferidos da tela têm o mesmo SHA-256 do commit.

**Teste do titular:** aprovado, com o Steve real.

**Ainda não comprovado nesta release:** duas pessoas reais com acessos diferentes no mesmo canal; celular físico, Safari e leitor de tela.

## Vigésima oitava publicação, 28/12/2026

Release `2e265447769d86aede2e198a957aabfb2d2aa30d`, no painel de teste da Doers. Substitui `c4e7d80`. O agente passa a [procurar, ler e criar páginas e bases](../../decisoes/26-conversas-e-canais.md) no Espaço de trabalho (PR #182). Nenhuma migration no Supabase. Depende do plugin 1.1.0, [atualizado em seguida](../../decisoes/23-aproveitar-o-hermes.md#atualização-do-plugin-para-110-28122026).

Ensaio P0 no commit exato: [52411204773](https://github.com/iagocfernandes/doers-platform/actions/runs/52411204773), aprovado.

**A troca:** concluída, sem volta automática. Dos contêineres do servidor, só o do painel de teste mudou. Conversas e modelos iguais. Os 144 arquivos conferidos da tela têm o mesmo SHA-256 do commit.

**Teste do titular:** aprovado, com o Steve real. Ele criou uma página restrita e uma base com três registros, e depois encontrou as duas. O titular viu um defeito que já existia: com o menu lateral recolhido, a página ampliada ficava espremida na coluna da lista de conversas.

**Ainda não comprovado nesta release:** duas pessoas reais com acessos diferentes no mesmo canal; celular físico, Safari e leitor de tela.

## Vigésima nona publicação, 29/12/2026

Release `ec5b3f3650968a2953ae63be822e9d666124d519`, no painel de teste da Doers. Substitui `2e26544`. Corrige a página ampliada, que ficava espremida com o menu recolhido, e dá às situações dos cartões [cores que seguem o significado](../../decisoes/26-conversas-e-canais.md) (PR #183). Nenhuma migration no Supabase.

Ensaio P0 no commit exato: [52541465430](https://github.com/iagocfernandes/doers-platform/actions/runs/52541465430), aprovado.

**A troca:** concluída, sem volta automática. Dos contêineres do servidor, só o do painel de teste mudou. Conversas e modelos iguais. Os 144 arquivos conferidos da tela têm o mesmo SHA-256 do commit.

**Teste do titular:** aprovado.

**Ainda não comprovado nesta release:** duas pessoas reais com acessos diferentes no mesmo canal; celular físico, Safari e leitor de tela.

## Trigésima publicação, 29/12/2026

Release `6fd84c3fb3e425c9b0986b132c7e1f6a4a997a74`, no painel de teste da Doers. Substitui `ec5b3f3`. As áreas do menu passam a ter [nomes em inglês](../../decisoes/25-experiencia-do-painel.md#nomes-do-menu), e o resto do texto continua em português (PR #185). Nenhuma migration no Supabase.

Ensaio P0 no commit exato: [52552502983](https://github.com/iagocfernandes/doers-platform/actions/runs/52552502983), aprovado.

**A troca:** concluída, sem volta automática. Dos contêineres do servidor, só o do painel de teste mudou. Conversas e modelos iguais. Os 144 arquivos conferidos da tela têm o mesmo SHA-256 do commit.

**Teste do titular:** aprovado.

**Ainda não comprovado nesta release:** duas pessoas reais com acessos diferentes no mesmo canal; celular físico, Safari e leitor de tela.

## Trigésima primeira publicação, 29/12/2026

Release `3bb178a70275503ddcdc871486806ae19cb124a4`, às 16:33 UTC (13:33 em Brasília), no painel de teste da Doers. Substitui `6fd84c3`. Traz o ["Enviar ao canal"](../../decisoes/26-conversas-e-canais.md) (PR #187). Nenhuma migration no Supabase; uma coluna nova na base local dos canais.

Ensaio P0 no commit exato: [52563477738](https://github.com/iagocfernandes/doers-platform/actions/runs/52563477738), aprovado. O [primeiro](https://github.com/iagocfernandes/doers-platform/actions/runs/52562969807) parou antes de carregar a release, porque a porta 443 da máquina do GitHub já estava em uso.

**A troca:** concluída, sem volta automática. Dos contêineres do servidor, só o do painel de teste mudou. Conversas e modelos iguais. Os 145 arquivos conferidos da tela têm o mesmo SHA-256 do commit.

**Teste do titular:** pendente.

**Ainda não comprovado nesta release:** "Enviar ao canal" com o Steve real; duas pessoas reais com acessos diferentes no mesmo canal; celular físico, Safari e leitor de tela.

## Trigésima segunda publicação, 29/12/2026

Release `5ac1455d8871df3432e47c572029f183de450552`, entre 16:46:46 e 16:47:56 UTC (13:47 em Brasília), no painel de teste da Doers. Substitui `3bb178a`. Dá às páginas do Work a [aparência da etapa 1A](../../specs/guia-de-interface.md) (PR #186) e passa a [ler links, sublinhado e cores](../../specs/formatos-de-pagina.md), sem ainda criá-los (PR #188). Nenhuma migration no Supabase.

Ensaio P0 no commit exato: [52566206257](https://github.com/iagocfernandes/doers-platform/actions/runs/52566206257), aprovado.

**A troca:** concluída, sem volta automática. Dos contêineres do servidor, só o do painel de teste mudou. Conversas e modelos iguais; os três serviços ativos com o código do commit. Os 148 arquivos conferidos da tela têm o mesmo SHA-256 do commit.

**Volta:** enquanto a tela não criar os formatos novos, voltar para antes desta release é seguro. Depois da publicação dos gestos (PR #189), uma versão anterior a esta recusa salvar as páginas que os usarem.

**Ainda não comprovado nesta release:** o uso pelo titular na própria conta; celular físico, Safari e leitor de tela.

## Trigésima terceira publicação, 29/12/2026

Release `30d77b8f230b4f12f17d18eefb93ffb11cb7428c`, entre 20:14:16 e 20:15:30 UTC (17:15 em Brasília), no painel de teste da Doers. Substitui `5ac1455`. É a [versão final do Work](../../specs/espaco-de-trabalho-paridade-notion.md) (PR #190): home da empresa, barra lateral, capa e ícone próprios, lixeira, favoritos, bases com edição na célula, blocos novos, gestos, busca por texto e mudar quem vê. Nenhuma migration no Supabase; só tabelas novas no SQLite do Office.

Ensaio P0 no commit exato: [52603501942](https://github.com/iagocfernandes/doers-platform/actions/runs/52603501942), aprovado. Mesclagem e publicação autorizadas pelo titular.

**A troca:** concluída, sem volta automática. Dos contêineres do servidor, só o do painel de teste mudou. Conversas e modelos iguais; os três serviços ativos com o código do commit. Os 181 arquivos conferidos da tela têm o mesmo SHA-256 do commit.

**Volta:** depois que alguém usar blocos novos, imagem própria ou largura de coluna, nenhuma versão anterior a esta é segura ([detalhes](../../specs/formatos-de-pagina.md#até-onde-dá-para-voltar)). Em uma versão anterior, o que está na lixeira reaparece.

**Depois da troca:** o provedor desligou e religou o servidor às 21:44 e às 23:33 UTC (desligamento pedido pelo hipervisor, sem relação identificada com a release). O painel voltou sozinho na mesma versão.

**Ainda não comprovado nesta release:** as telas com a conta do titular, a home real, duas pessoas reais com acessos diferentes; celular físico, Safari e leitor de tela.

## Trigésima quarta publicação, 29/12/2026

Release `c6e74301a87d6c0218f43131650072835b36bc5c`, entre 00:11:35 e 00:12:47 UTC de 30/12 (21:11 de 29/12 em Brasília), no painel de teste da Doers. Substitui `30d77b8`. Um problema em um arquivo entregue deixa de parar as outras conversas, a conferência de arquivos gasta menos memória e o agente principal sabe quais colegas entregam só texto. Leva também o código da [sala de trabalho](../../decisoes/28-sala-de-trabalho-do-agente.md) (PR #191), **que não foi criada nem ligada**: ela exige o Hermes 1.0.8 e outro ok do titular. Nenhuma migration no Supabase.

Ensaio P0 no commit exato: [52642019540](https://github.com/iagocfernandes/doers-platform/actions/runs/52642019540), aprovado.

**A troca:** concluída, sem volta automática. Dos contêineres do servidor, só o do painel de teste mudou. Conversas, modelos e Skills iguais; base local íntegra; os três serviços ativos com o código do commit e sem reinício inesperado depois da troca. Os 181 arquivos conferidos da tela têm o mesmo SHA-256 do commit.

**Volta:** só para `30d77b8`. Uma versão anterior a ela não entende a capa e o ícone da página inicial e mostra de novo páginas que estão na lixeira.

**Ao ligar a primeira sala:** pôr `rooms_root` na configuração do Office, instalar o `doers-office.service` atualizado e conferir memória, espaço em disco e se o Office em execução enxerga o disco da sala.

**Ainda não comprovado nesta release:** uma conversa real com arquivos depois da troca; a sala no servidor.

## Trigésima quinta publicação, 29/12/2026

Release `c6c3346cc14dd7708ed1cf0b2e54afa79b3b28ef`, entre 00:42:21 e 00:43:30 UTC de 30/12 (21:42 de 29/12 em Brasília), no painel de teste da Doers. Substitui `c6e7430`. Consertos do Work (PR #193): o registro aberto ao lado fica preso à tela quando a página rola, o ícone muda pelo menu dos três pontinhos e uma página não abre mais com o primeiro bloco marcado. Só a tela mudou; nada no servidor nem no banco.

Ensaio P0 no commit exato: [52646876001](https://github.com/iagocfernandes/doers-platform/actions/runs/52646876001), aprovado. Mesclagem e publicação autorizadas pelo titular.

**A troca:** concluída, sem volta automática. Dos contêineres do servidor, só o do painel de teste mudou. Conversas e modelos iguais; os três serviços ativos com o código do commit. Os 181 arquivos conferidos da tela têm o mesmo SHA-256 do commit.

**Volta:** para `c6e7430` ou `30d77b8`, sem perda. Vale a regra da 33ª para versões anteriores a elas.

**No painel, com a conta do titular:** com a página rolada, o registro ao lado ocupou a altura da tela e ficou parado; a home abriu sem bloco marcado; o menu de uma página abriu o seletor de ícone. Nenhum ícone foi trocado nessa conferência.

**Ainda não comprovado nesta release:** gravar um ícone pelo menu no painel; celular físico, Safari e leitor de tela.

## Trigésima sexta publicação, 30/12/2026

Release `4b90cf21abf7af006aa44b071ff41dba8c1fc20b`, no painel de teste da Doers, entre 16:06:03 e 16:07:10 UTC (13:06 em Brasília). Substitui `c6c3346`. Aplicativos conectados: o agente usa qualquer aplicativo que a pessoa conectou, e só apagar, pagar, enviar para fora e dar acesso esperam o "sim" (PRs #197 e #199, [decisão 29](../../decisoes/29-aplicativos-conectados.md)).

Ensaio P0 no commit exato: [52785805153](https://github.com/iagocfernandes/doers-platform/actions/runs/52785805153), aprovado. Mesclagem e publicação autorizadas pelo titular ("Pode publicar").

**A ordem:** serviço de integrações, serviço de configurações e relay do WhatsApp; painel e Office; plugin no Steve e no Snoop.

**Integrações:** ensaio em cópia, sem o acesso do Supabase, para a cópia nunca renovar um acesso de verdade. A primeira troca, às 16:03, voltou sozinha: o roteiro viu o soquete antigo e conferiu antes de o serviço abrir. A segunda, com espera por uma conexão de verdade, passou às 16:05. Detalhes em [guided-integrations-service.md](../guided-integrations-service.md#aplicativos-conectados-30122026).

**Painel:** trocado sem volta automática. Conversas e modelos iguais; nenhum outro contêiner mudou; os três serviços ativos com o código do commit.

**Plugin:** 1.2.0 no Steve e no Snoop, com parada de 35 segundos (16:07:22 a 16:07:57). WhatsApp, Slack e painel reconectados. Agentes do Gustavo e da Fazenda não foram tocados.

**Volta:** na ordem inversa. Plugin com `plugin-doers.py voltar-atualizacao` e o gateway parado; painel para `c6c3346`; integrações pelos arquivos `97-main-4b90cf2.conf`.

**Ainda não comprovado nesta release:** um pedido de verdade ao agente, pelo painel e pelo WhatsApp, e uma ação que espera o "sim" com conta real. O navegador com a conta do titular não estava disponível.

## Trigésima sétima publicação, 30/12/2026

Release `3a2a9a15310fa39f349a66e5e6806906f87b9b43`, entre 16:32:57 e 16:33:30 UTC (13:33 em Brasília), no painel de teste da Doers. Substitui `4b90cf2`. Work (PR #198): 1.898 emojis e 1.434 ícones de uma cor com busca em português, botões da capa só quando a pessoa precisa deles, e a barra de filtro, ordem e "Novo" de uma base com abas deixa de cobrir o cabeçalho da tabela. Nenhuma migration no Supabase.

Ensaio P0 no commit exato: [52791263168](https://github.com/iagocfernandes/doers-platform/actions/runs/52791263168), aprovado. Mesclagem e publicação autorizadas pelo titular ("Pode publicar").

**A troca:** concluída, sem volta automática. Dos contêineres do servidor, só o do painel de teste mudou; os agentes do Gustavo e da Fazenda não foram tocados. Conversas, modelos e Skills iguais; os três serviços ativos com o código do commit. Os 211 arquivos conferidos da tela têm o mesmo SHA-256 do commit. Os três serviços do WhatsApp desligados na janela do Hermes 1.0.8 continuam parados e desabilitados.

**Volta:** para `4b90cf2`. Ela mostra o ícone comum no lugar de um ícone do inventário novo e recusa salvar a aparência dessa página; o conteúdo não se perde. Vale a regra da 33ª para versões anteriores a ela.

**No painel:** o titular conferiu depois da troca e respondeu que está tudo certo, sem detalhar cada item. O Claude não viu as telas no painel real, porque o navegador pedia login.

**Ainda não comprovado nesta release:** iPhone e Safari físicos, Windows e leitor de tela.

## Trigésima oitava publicação, 30/12/2026

Release `56ccd9507109cda65daeca4790894d3ced2f624d`, entre 18:15:45 e 18:16:20 UTC (15:16 em Brasília), no painel de teste da Doers. Substitui `3a2a9a1`. A tarefa na conversa ocupa uma linha, com os botões da situação, e abre ao lado (PR #202, [decisão 27](../../decisoes/27-conversa-direta-com-o-agente.md#tarefa-na-conversa)). Nenhuma migration no Supabase.

Ensaio P0 no commit exato: [52809319445](https://github.com/iagocfernandes/doers-platform/actions/runs/52809319445), aprovado. Mesclagem e publicação autorizadas pelo titular ("Pode publicar").

**A troca:** concluída, sem volta automática. Dos contêineres do servidor, só o do painel de teste mudou; os agentes do Gustavo e da Fazenda não foram tocados. Conversas, modelos e Skills iguais; os três serviços ativos com o código do commit. Os 212 arquivos conferidos da tela têm o mesmo SHA-256 do commit.

**Ficou de fora:** os serviços de integrações, de configurações e o relay do WhatsApp continuam em `4b90cf2`. A parada limpa deles (PR #201) entra com `deploy/ops/trocar-integracoes.py`, em outra janela.

**Volta:** para `3a2a9a1`, sem perda. Nenhum formato de dado mudou.

**Ainda não comprovado nesta release:** a linha da tarefa com um agente de verdade, no painel real. O navegador do titular não estava conectado e o outro pedia login. Celular físico, Safari e leitor de tela também não foram testados.

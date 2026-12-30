# Integrações de leitura no privado do Steve original

O Steve relê as ferramentas autorizadas no painel na mensagem seguinte da mesma conversa privada. Descoberta e execução dependem do vínculo do remetente com o titular, da autorização atual da conta e do perfil `default` do Steve original. O turno continua com as ferramentas nativas se o relay, a autoridade do titular ou o broker estiverem indisponíveis.

## Entradas do Hermes

1. `gateway/run_turn.py` vincula o evento bruto admitido à sessão e à mensagem. O bridge pode entregar um PN atestado ou o próprio JID LID de um privado. Para o privado LID, o relay exige o par LID e PN provisionado e faz a associação quando o bridge só entrega o LID. Wildcard, texto, nome de exibição, grupos, ecos e replays sem evento bruto ficam fora da autorização.
2. `gateway/run_turn_runner.py` consulta o relay na thread do turno, antes de resolver o agente em cache. A lista de toolsets nativos recebe somente as consultas disponíveis nessa mensagem. O hook Office e as configurações de skills, MCP e Notion permanecem intactos.
3. `model_tools.py` retira a projeção do catálogo implícito e de agentes delegados. Schemas com toolsets explícitos do painel passam pela autorização do turno sem usar o cache genérico. A execução confirma a sessão e o autor vivos. Revogar consentimento impede novas execuções, inclusive por um handler descoberto antes da revogação.

## Contrato com C e identidade

| Interface | Configuração do Steve original |
| --- | --- |
| Perfil do Hermes | `default`, fixado para a organização e o vínculo do Steve original |
| Entrada do gateway | `/run/doers-chief-whatsapp/relay.sock`, modo `0660`, usuário do relay e grupo `steve-staging` (GID observado `987`). Pai `0750`. O relay verifica credenciais Unix, `MainPID`, cgroup e início do gateway. |
| Entrada em C | Host `/run/doers-guided-integrations-f962982e/whatsapp-relay.sock`, container `/run/guided/whatsapp-relay.sock`. Configure `DOERS_WHATSAPP_RELAY_SOCKET` e `DOERS_WHATSAPP_RELAY_UID` no C com o caminho interno e o UID efetivo numérico do relay. O listener aceita esse UID. O socket geral recusa o contexto privado. |
| Serviço host | `doers-chief-wa-relay`, com UID de sistema provisionado, diferente de `0`, `999` e `10002`. Grupo primário `steve-staging` observado como `987`. Grupo suplementar `doers-chief-wa-relay` exclusivo. |
| Vínculo privado | `/srv/doers/platform/chief-whatsapp-identity/binding.json`, regular, `root:doers-chief-wa-relay`, `0640`. Pai `root:doers-chief-wa-relay` `0750`. JSON com exatamente `actor_id`, `chat` e `sender`. Use o UUID confirmado, a rota privada observada e o PN canônico do bridge. Cada operação relê o vínculo. |
| Autoridade de titular | C exige `--chief-owner-membership-file /config/chief-owner-membership.json` e consulta a autoridade da coordenação a cada descoberta e execução. Perda da titularidade, resposta inválida ou falha bloqueiam o acesso. Chaves ficam fora do relay. |

C recebe `integration_action_tools` e devolve `{tools, coverage}`, com cobertura `confirmed`, `partial` ou `unavailable`. Em cobertura parcial, só as ações confirmadas aparecem. C recebe `integration_action_read` com `tool_name` e `arguments` e relê o consentimento da conta. As duas operações usam `context=whatsapp_private`, com identidade derivada pelo relay.

C também recebe `connected_action`, com `action`, `arguments` e `turn`. O relay monta `turn` com a mensagem comprovada, o texto dela e os códigos de confirmação que a resposta anterior mostrou; o limite de espera sobe para 50 s. As regras estão na [decisão 29](../decisoes/29-aplicativos-conectados.md).

A frente C está na `main` em `backend/whatsapp_integration_ingress.py` e `backend/guided_integration_service.py`. O backport da frente C para a imagem guiada instalada `doers-platform:20261118-integration-details-5819018d` está em `93c2513f732829366f71c5ff3661cded3809d0b0`. Exporte o catálogo da revisão exata usada na imagem. A captura de `93c2513` produziu nove descritores de leitura e SHA-256 `55d16eab3dabcf5e651ee3e588a95d65e292d47331b7a6d22987f1c2488796cd` antes da normalização feita pelo builder.

## Build e stage isolados

Use os bytes oficiais de `gateway/run_turn.py`, `gateway/run_turn_runner.py` e `model_tools.py`. Os três hashes estão no builder. A captura da unit deve conter apenas `User`, `Group`, `Environment=PYTHONPATH`, `TimeoutStopSec` e eventual `ExecReload`. A instalação observada usa `User=steve-staging`, `Group=steve-staging`, `PYTHONPATH=/srv/doers/platform/app`, `CanReload=no` e `TimeoutStopSec=1860`.

```sh
python -B deploy/chief_whatsapp/export_read_catalog.py \
  --broker-tree "$C_TREE" --broker-sha "$C_SHA" > "$CAPTURE/read_catalog.json"
python -B deploy/chief_whatsapp_release.py build \
  --run-turn "$CAPTURE/run_turn.py" --run-turn-runner "$CAPTURE/run_turn_runner.py" \
  --model-tools "$CAPTURE/model_tools.py" --catalog "$CAPTURE/read_catalog.json" \
  --catalog-source-sha "$C_SHA" --output "$ARTIFACT"
python -B deploy/chief_whatsapp_release.py check --artifact "$ARTIFACT"
python -B deploy/chief_whatsapp_release.py stage \
  --artifact "$ARTIFACT" --root "$STAGE" --gateway-unit-capture "$CAPTURE/gateway-unit.capture"
python -B deploy/chief_whatsapp_release.py rollback --artifact "$ARTIFACT" --root "$STAGE"
```

Stage e reversão aceitam somente uma raiz isolada. O manifesto registra destinos, pins de origem e hashes dos arquivos do pacote. O código do gateway fica numa árvore root-owned versionada por conteúdo sob `/usr/local/lib/doers-chief-whatsapp/releases`. O drop-in `90-doers-chief-whatsapp.conf` monta três arquivos somente leitura no namespace da unit e acrescenta o módulo ao `PYTHONPATH`. Os arquivos oficiais e o drop-in `50-doers-connected-integrations.conf` ficam fora do overlay.

## Aplicação coordenada e reversão

1. A coordenação deixa a unit e o drop-in novos inativos. Confira UID e GID via `getent`, UID visível no container C, acesso via GID `987`, `kernel.yama.ptrace_scope=1` e os pins oficiais. O UID `999` deve ficar fora do grupo suplementar do relay. Concilie qualquer divergência antes de ativar.
2. Valide o listener privado com a autoridade de titular, preservando a configuração legada e o volume do painel. Confirme a associação fora dos logs e provisione o vínculo por substituição atômica. Confira o modo do socket, a aceitação do UID dedicado e a negação do UID `999` antes de ativar o gateway.
3. Inicie o relay após confirmar a identidade. Drene as filas de WhatsApp e as execuções em andamento. Instale o drop-in via operação atômica, recarregue o systemd e reinicie o gateway. Confira `MainPID`, os três hashes na namespace da unit, a sessão original em `/health` e as filas. No aceite coordenado, use a conversa privada já aberta antes da conexão, no turno seguinte à conexão e após revogar. Confira o Notion nativo e a ausência da projeção em grupos ou outros contatos.
4. Para desabilitar o acesso imediatamente, retire o vínculo ativo de forma atômica ou pare o relay. Para reverter o código, drene as filas, retire somente o drop-in novo após conferir seu hash, recarregue o systemd e reinicie o gateway. Confira unit, hashes oficiais, sessão e filas. Pare a unit nova e reverta a imagem guiada se a causa exigir, preservando o volume e a sessão. A reversão dispensa novo QR e manipulação de credenciais.

## Ensaios

```sh
DOERS_CHIEF_HERMES_SOURCE="$CAPTURE" python -B -m unittest -v \
  deploy.test_chief_whatsapp_contract deploy.test_chief_whatsapp_native \
  deploy.test_chief_whatsapp_relay deploy.test_chief_whatsapp_release
```

As fixtures cobrem a mesma sessão após concessão e revogação, recursos nativos preservados, autoridade e broker indisponíveis, outro perfil, grupos, falso remetente, isolamento de subprocessos e reversão do stage. O teste opcional com a captura confronta as assinaturas com a fonte instalada. Mensagens e ativação real ficam para o aceite coordenado.

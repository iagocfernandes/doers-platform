# Leitura do Chief no WhatsApp pelo broker de integrações

## Contrato privado

O relay encaminha `integration_action_tools` e `integration_action_read` com `context=whatsapp_private`. Ele deriva organização, agente, perfil e ator da mensagem privada admitida e da associação vigente. O broker confere o UID dedicado no kernel e chama a autoridade do titular antes de cada operação. A consulta devolve `{tools, coverage}`, com `confirmed`, `partial` ou `unavailable`. Só leituras confirmadas aparecem. A execução relê a mesma conta e o consentimento registrado pelo painel.

O segundo socket aceita apenas o contexto do WhatsApp e as duas operações acima. O socket geral recusa esse contexto. A perda da associação no relay, da membresia do titular ou do consentimento da conta impede leituras já descobertas.

## Backport da instalação original

Use a revisão da branch `codex/frente-c-whatsapp-legacy`, baseada em `5819018d`, para a imagem `doers-platform:20261118-integration-details-5819018d`. A revisão da branch de desenvolvimento usa o catálogo moderno, enquanto o backport preserva o serviço antigo e reaproveita o mesmo banco Composio, os IDs de conta e a aprovação feita no painel. O backport inclui apenas o listener, o serviço guiado, o leitor de escopos e adaptadores fixos de leitura. Confira a base dos arquivos do container antes de aplicar o delta.

1. Mantenha o socket atual e o volume de dados. No serviço guiado, configure `DOERS_WHATSAPP_RELAY_SOCKET=/run/guided/whatsapp-relay.sock` e `DOERS_WHATSAPP_RELAY_UID` com o UID dedicado do relay visto pelo kernel no container. Use um UID diferente do gateway, do peer geral e do próprio serviço guiado. No host, o relay usa o socket correspondente no diretório mapeado de `/run/guided`.
2. Inclua `backend/chief_owner_membership.py` da coordenação no mesmo artefato. Monte o arquivo privado de autoridade em modo somente leitura e acrescente `--chief-owner-membership-file /config/chief-owner-membership.json` aos argumentos do serviço guiado. Habilitar o relay exige esse arquivo e suporte do kernel a `SO_PEERCRED`.
3. Aplique apenas as inserções do overlay Hermes descritas em `0196c90` na preparação conjunta do relay. A admissão do evento privado em `gateway/run_turn.py` vincula a mensagem ao turno. A seleção em `gateway/run_turn_runner.py` consulta o relay antes de resolver o agente. Preserve o seletor do Office, as ferramentas nativas e a identidade da sessão. Antes de publicar, confirme a assinatura das fontes locais e a identidade PID, UID e início do processo no relay.

Valide com `python -m unittest backend.test_whatsapp_integration_ingress backend.test_guided_integration_service -v`. A fixture usa a autorização do serviço do painel, a leitura por relay, a perda de escopo, falha do provedor, revogação de conta e perda da membresia. A verificação do UID real depende do Linux. O ensaio coordenado no Steve usa a mesma conversa privada, com consulta antes da conexão, no turno seguinte e após revogar.

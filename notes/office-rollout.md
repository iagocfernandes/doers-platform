# Office real · implantação e aceite de 11/11/2026

Publicado em [doers.srv1954243.hstgr.cloud](https://doers.srv1954243.hstgr.cloud/). Este registro separa o aceite real do Office da demo e das validações históricas de controles.

## Aceite funcional real

| Fluxo na interface autenticada | Resultado |
|---|---|
| Conversa com Steve | Enviada pela ponte privada, concluída com `OFFICE_OK`; histórico conferido na interface |
| Tarefa Ops Operator | Concluída; resposta `TAREFA_OK` e resultado 42 |
| Aprovação nativa | A tarefa solicitou aprovação para `python3 -c 'print(17+25)'`; a UI exibiu o comando e as escolhas, e o operador negou para preservar o pedido de não usar ferramentas. A tarefa concluiu depois da negação |
| Reunião Steve + Comercial | Concluída; duas contribuições reais e consolidação real do Steve |
| Interrupção | Tarefa do perfil principal confirmada em andamento; “Interromper” levou a “Interrompida”, preservando a saída parcial |

Nenhuma mensagem externa foi enviada e nenhuma rotina de cliente foi disparada ou alterada pelos controles durante esses testes. Os pedidos técnicos solicitaram respostas sem ferramentas; a aprovação solicitada pelo Ops Operator foi negada. Não há afirmação de que um parâmetro da API desabilite ferramentas por pedido.

## Serviços e fronteiras

- **Observação:** broker de controles por AF_UNIX, com `office_profiles` na lista privada. Consulta nativa `active-work` por perfil, validação de escopo/PID e cache de 15 segundos. Ausência ou antiguidade vira estado desconhecido; movimento do mapa é ambientação.
- **Ações:** `doers-office.service` separado, socket `/run/doers-office/broker.sock`, fila/histórico em `/srv/doers/platform/office/actions.sqlite`. Chama somente a API nativa em `127.0.0.1:8642`, com dez chaves distintas e privadas por perfil.
- **Painel:** container sem privilégios, raiz somente leitura e capacidades removidas; recebe bindings e sockets. Não monta home Hermes, cron, chaves nativas ou SQLite Office. Sessão e membership são verificadas antes do vínculo empresa/agente; escrita exige owner/operator. Conversas pertencem também ao usuário autenticado.
- **Sessões:** plataforma cria novos IDs no servidor. O cliente não escolhe sessões/execuções nativas nem acessa conversas antigas de WhatsApp. Idempotência local e nativa recupera respostas perdidas sem criar uma segunda execução.
- **Reuniões:** dois a quatro participantes autorizados; contribuições independentes reais, seguidas de uma execução de consolidação pelo Steve. Cancelamento, falha e aprovação mantêm estados reais. Histórico recente tem limite explícito (`history_limited`) e resposta total limitada a 1 MiB em UTF-8.

Equipe autorizada: `default`, `comercial`, `diagnostic-lead`, `doers-marketing`, `front-office`, `ops-operator`, `organizer`, `product-engineer`, `project-manager` e `visual-production-director`. Marina, Eduardo, eContabi e outros clientes não fazem parte desse Office.

## Estado operacional conferido

Gateway Hermes v0.23.1 reiniciado de forma supervisionada após confirmar ausência de trabalho e entregas pendentes: PID anterior `1602433`, novo PID `1661845`, ativo e `NRestarts=0` na conferência final. Broker de controles PID `1664291` e ponte Office PID `1665227`, saudáveis. WhatsApp, Slack e API nativa conectados. O listener nativo permaneceu apenas em loopback.

O cadastro vivo tinha **12 rotinas: seis habilitadas e seis pausadas**. O registro histórico de sete/cinco pertence à implantação anterior; a causa da diferença não foi investigada, e não houve mutação pelos controles nesta validação.

Imagem final publicada: `sha256:078ae823ffb20c6aaa9bc9fa00b6c5239549bc6108fbadc735af2293ebd314b0`. A imagem do aceite funcional foi `sha256:56539eb62686f91ac5bc8f8bf4948c76020aa01efd8185f56e84102655e33f84`; a republicação alterou somente textos estáticos de plural e do quadro visual, sem mudanças no backend validado pelos 71 testes.

## Verificação

**71 testes passaram**, localmente e na imagem Linux com `--network none` e `--cap-drop ALL`. Incluem os 52 controles anteriores, sete testes de observação Office e 12 testes de ações: isolamento, autorização, idempotência, recuperação de resultado após admissão perdida, cancelamento sem execução posterior, aprovação exata/geração e consolidação. Fixtures usam PID determinístico, sem relaxar a rejeição de PID ≤ 1 em produção.

A API nativa respondeu HTTP 200 para os dez perfis autorizados; sem autenticação e com chave de outro perfil retornou 401. Health público com `X-Doers-Client: panel` retornou 200. Office e conversas públicos sem sessão retornaram 401. Nenhuma chave ou resposta privada bruta foi publicada como evidência.

Os 52 testes, a imagem `sha256:08ebe3e43a4561dd32732275ae3d49a9af5207e7e01ff5609871ddc4a020d99a` e o PID `1602433` registrados no README/plano continuam como evidência histórica da revisão anterior. Não constituem o estado atual. O Escritório foi conferido em tela estreita (355 px efetivos), sem transbordamento horizontal da página. O mapa mantém rolagem própria. Em desktop (1309 px efetivos), a página também não transbordou. O histórico da reunião permaneceu após recarregar a versão final.

## Limites e próximos fluxos

O Office implementa conversas, tarefas, reuniões, histórico privado, interrupção e aprovações nativas; não representa o produto completo. Salas configuráveis, Kanban completo, handoff entre perfis, agenda/recorrência pelo Office, exportação/auditoria ampliada, gestão de provedores e onboarding WhatsApp seguem pendentes. Os controles anteriores de rotinas, memória, processos e conexões preservam seus próprios limites.

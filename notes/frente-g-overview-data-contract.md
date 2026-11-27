# Frente G · dados reais para a Visão geral

A Visão geral deve montar suas três listas com registros confirmados pelas fontes das frentes. Cada cartão precisa manter destino acionável e identidade de organização, agente e perfil. Não gerar tarefas, aprovações ou execuções a partir de contagens, horários estimados ou estado visual do escritório.

## Contrato comum

- `source`: área/provedor que confirmou o registro e a versão da leitura.
- `organization_id`, `agent_id` e `profile_id`: escopo autorizado do item.
- `id` estável na origem, `title`, `status` nativo e `updated_at`/`observed_at`.
- `href` ou chave de navegação que abra o registro real na conversa, gestor ou detalhe correspondente.
- `available`, cobertura e erro de leitura. Fonte indisponível ou incompleta aparece como tal; não vira lista vazia nem sucesso.
- Deduplicação pela identidade da origem e do item, sem apagar divergências entre fontes.

## Dados que as frentes devem fornecer

| Frente | Registros para a Visão geral | Campos adicionais necessários | Destino ao abrir |
| --- | --- | --- | --- |
| D · Gestores e Workspace | Itens de trabalho em aberto que vencem hoje ou estão atrasados; estado confirmado de criação/edição quando concluída | `due_at` com fuso, responsável, provedor/board/lista, estado nativo, link canônico, última confirmação da escrita | Item no gestor conectado ou página da tarefa no Workspace |
| E · Conversas e Slack | Pedidos em thread aguardando decisão/revisão e entregas concluídas que ainda precisam ser revistas | `conversation_id`, `thread_id`, canal, participantes, tipo de decisão, autor, `result_id`, estado de revisão e link da thread/mensagem | Conversa ou thread específica, preservando participantes e agente/perfil autor |
| F · Memória, Skills e Rotinas | Rotinas que vencem hoje, falharam ou aguardam entrega; confirmação de disparo/entrega e estado pausado quando relevante | ID Hermes do cron, próximo horário real e fuso, última execução, estado e saída/erro nativo, resultado da entrega e perfil executor | Detalhe da rotina ou conversa de entrega correspondente |

## Regras de composição

- **Vence hoje:** D fornece prazos de tarefas; F fornece próximas execuções Hermes no dia local da organização. Mostrar os dois tipos com rótulos e destinos próprios.
- **Precisa de decisão:** E é a fonte de aprovações/revisões de conversa; D pode fornecer bloqueios que o gestor expõe como decisão, identificando a origem.
- **Entregue:** E confirma resultado de conversa/reunião e revisão; D confirma a operação externa; F confirma execução e entrega. “Executado” não significa “entregue”.
- Cada item conserva autor, perfil Hermes, timestamp e link real. A ação de abrir um item não altera seu estado de revisão.
- A tela só anuncia atualização recente quando as fontes retornarem seus tempos observados. Falha ou cobertura parcial permanece visível por fonte.

## Pendências de integração

D, E e F ainda precisam retornar os nomes/versionamento dos contratos efetivamente implementados, os links canônicos e exemplos de respostas anonimizadas. A Frente G não assume novos endpoints nem tenta completar lacunas com dados simulados.

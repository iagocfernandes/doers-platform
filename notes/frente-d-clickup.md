# Frente D — auditoria e entrega isolada

Base: `0b45ac698b2f19f874ec6057fc0d92243824d323`. Referência do adaptador: `ab68f10`. Nenhuma chamada externa de escrita foi feita neste ensaio.

| Destino | Evidência na base | Falta para o aceite |
| --- | --- | --- |
| Gestor Doers | `backend/office_work.py` cria/atualiza tarefas; `office_work_blocks.py`, `office_work_files.py` e `office_workspace_pages.py` tratam páginas e arquivos. | Validar quadro, atribuição, anexos e visibilidade; suprimir tarefas e ferramentas internas quando gestor externo estiver ativo, sem afetar documentos. |
| ClickUp | `connected_read_catalog.py` lista workspaces e tarefas; esta branch adiciona adaptador e serviço isolado de criação/edição. | Integrar confirmação e autorização ao percurso Hermes/Steve e testar com conta e lista reais. |
| Notion | `connected_read_catalog.py` oferece busca de páginas/bases. | Abrir base, criar item, editar propriedade e verificar acesso e destino. |
| Trello | Há catálogo de integração, sem ações de cartões no catálogo de leitura conectado. | Implementar seleção de conta/quadro/lista, criação e movimento com confirmação e releitura. |

## Estado anterior à integração com C

`ClickUpTaskService` continua sendo o protótipo isolado; a integração Office abaixo usa o registro durável e a confirmação de C. O callback `authorize(scope, actor, operation, list_id)` é uma fronteira obrigatória, não uma autorização implementada: deve verificar organização, agente, perfil, ator, conta ativa, operação de escrita e lista autorizada a cada preparação e confirmação. A consulta em progresso de C (`integration_action_capabilities`, com contexto e referência opaca da conta) ainda não inclui operações ClickUp ou escopo por lista; leitura concedida não autoriza escrita. Integrar somente depois de acordar esse contrato, vincular confirmação humana ao turno e ao destino apresentado, e garantir armazenamento protegido e ciclo de vida das propostas. A referência C ainda não estava commitada quando esta branch foi preparada.

O serviço persiste a reivindicação antes da escrita. Uma resposta ou releitura incerta permanece `submitted` e não é repetida automaticamente; a reconciliação operacional e a expiração/cancelamento de propostas ainda precisam de desenho integrado. Antes de homologar, validar também concorrência e recuperação após reinício no processo real, revogação/troca de conta, confirmação explícita, e apresentação do link no Steve. Não ativar o serviço com um callback permissivo.

## Ensaio local

`python3 -m unittest backend.test_clickup_write backend.test_clickup_task_service` usa somente proxies simulados. Exercita destino autorizado e negado, criação e edição do mesmo ID, link, releitura, repetição e falha incerta sem nova escrita. Isso não demonstra o caminho do Steve nem uma operação real no ClickUp. Publicação e ensaio real dependem da coordenação no chat principal.

## Integração Office/Hermes sobre a candidata cb12609

As ferramentas `clickup_create_task` e `clickup_update_task` são expostas somente em `office_chat`, com conta ativa e consentimento do ator no perfil da execução. A primeira fatia edita o título; outros campos ainda não são oferecidos pelo Steve. O destino é uma lista explícita, apresentada junto ao ID e nome da tarefa antes da aprovação única. Na edição, a tarefa precisa pertencer à lista; destino e conta são conferidos novamente antes da escrita. O resultado inclui o link canônico e só é confirmado após uma releitura. A chave da aprovação é persistida antes do envio; um resultado incerto não é reenviado automaticamente.

A implantação deve configurar, no binding privado do serviço guiado, `composio.clickup_lists` como mapa de perfil para lista de IDs numéricos, por exemplo `{"sales":["123"]}`. A lista vazia ou ausente nega escrita. O consentimento da conta deve pertencer ao ator, a conta deve permanecer ativa e o ClickUp ainda aplica suas próprias permissões na execução. A configuração privada autoriza criação e edição para cada lista; não há interface administrativa para essa política, nem revogação dinâmica sem recarregar o serviço. Não preencha o exemplo como configuração real. É necessário também configurar a conta ClickUp, o banco de aprovação Office e os serviços/overlay da frente C na mesma revisão. A publicação e a confirmação do destino real pertencem ao chat principal.

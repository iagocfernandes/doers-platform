# Frente D — auditoria e entrega isolada

Base: `0b45ac698b2f19f874ec6057fc0d92243824d323`. Referência do adaptador: `ab68f10`. Nenhuma chamada externa de escrita foi feita neste ensaio.

| Destino | Evidência na base | Falta para o aceite |
| --- | --- | --- |
| Gestor Doers | `backend/office_work.py` cria/atualiza tarefas; `office_work_blocks.py`, `office_work_files.py` e `office_workspace_pages.py` tratam páginas e arquivos. | Validar quadro, atribuição, anexos e visibilidade; suprimir tarefas e ferramentas internas quando gestor externo estiver ativo, sem afetar documentos. |
| ClickUp | `connected_read_catalog.py` lista workspaces e tarefas; esta branch adiciona adaptador e serviço isolado de criação/edição. | Integrar confirmação e autorização ao percurso Hermes/Steve e testar com conta e lista reais. |
| Notion | `connected_read_catalog.py` oferece busca de páginas/bases. | Abrir base, criar item, editar propriedade e verificar acesso e destino. |
| Trello | Há catálogo de integração, sem ações de cartões no catálogo de leitura conectado. | Implementar seleção de conta/quadro/lista, criação e movimento com confirmação e releitura. |

## Contrato pendente com C

`ClickUpTaskService` não está registrado como ferramenta Hermes nem exposto por rota. O callback `authorize(scope, actor, operation, list_id)` é uma fronteira obrigatória, não uma autorização implementada: deve verificar organização, agente, perfil, ator, conta ativa, operação de escrita e lista autorizada a cada preparação e confirmação. A consulta em progresso de C (`integration_action_capabilities`, com contexto e referência opaca da conta) ainda não inclui operações ClickUp ou escopo por lista; leitura concedida não autoriza escrita. Integrar somente depois de acordar esse contrato, vincular confirmação humana ao turno e ao destino apresentado, e garantir armazenamento protegido e ciclo de vida das propostas. A referência C ainda não estava commitada quando esta branch foi preparada.

O serviço persiste a reivindicação antes da escrita. Uma resposta ou releitura incerta permanece `submitted` e não é repetida automaticamente; a reconciliação operacional e a expiração/cancelamento de propostas ainda precisam de desenho integrado. Antes de homologar, validar também concorrência e recuperação após reinício no processo real, revogação/troca de conta, confirmação explícita, e apresentação do link no Steve. Não ativar o serviço com um callback permissivo.

## Ensaio local

`python3 -m unittest backend.test_clickup_write backend.test_clickup_task_service` usa somente proxies simulados. Exercita destino autorizado e negado, criação e edição do mesmo ID, link, releitura, repetição e falha incerta sem nova escrita. Isso não demonstra o caminho do Steve nem uma operação real no ClickUp. Publicação e ensaio real dependem da coordenação no chat principal.

# Página nativa de tarefa: contrato

A fonte continua sendo `office_work_pages.document`. Entregas, aprovações e PDFs preservam suas fontes existentes; não são copiados para o corpo editável.

## Leitura e IDs

`GET /api/agents/{agent_id}/work/{work_id}/page?organization_id=...` retorna `work_id`, `revision`, `title`, `description`, `properties`, `document` e `capabilities.patch_blocks`.

Blocos estruturais têm `attrs.blockId` UUID. `doc`, `text` e `hardBreak` não têm ID. Documentos legados recebem IDs UUID5 determinísticos por tarefa/caminho na resposta, sem escrita ou migração no startup. Se `document` for null, a descrição legada é apresentada como parágrafos literais. A primeira edição persiste os IDs. O GET de tarefa antigo preserva seu formato armazenado; o editor pode carregar `/page` ou gerar UUIDs e persistir ao editar.

Conteúdo lógico continua limitado a 32 KiB e texto a 16 mil caracteres, com até 1000 nós e profundidade 12. IDs não consomem o orçamento lógico; documento serializado e HTTP de escrita de tarefa/blocos têm teto 128 KiB. Arquivos continuam usando `fileAttachment.attrs.attachmentId`, sem URLs.

## Alteração atômica

`PATCH /work/{work_id}/blocks`:

```json
{"expected_revision":7,"idempotency_key":"UUID","operations":[
  {"op":"insert","parent_id":null,"after_id":null,"block":{"type":"paragraph","content":[{"type":"text","text":"Novo bloco"}]}},
  {"op":"replace","block_id":"UUID","block":{"type":"heading","attrs":{"level":2},"content":[{"type":"text","text":"Título"}]}},
  {"op":"move","block_id":"UUID","parent_id":null,"after_id":"UUID"},
  {"op":"remove","block_id":"UUID"}
]}
```

Máximo 20 operações por transação. `parent_id:null` é a raiz; `after_id:null` é o início. `replace` conserva o ID da raiz substituída; `move` conserva a subárvore. IDs ausentes nos blocos novos são gerados. O resultado completo é validado antes de gravar: estrutura, referências, IDs únicos, limites e tarefa sem execução ativa. Remover o último bloco deixa um parágrafo vazio.

Resposta: `{work_id,revision,document,item}`. Revisão conflitante: `work_revision_conflict` (409). Alvo ou posição ausente: `work_block_not_found` (409). Replay com mesmo conteúdo devolve o estado atual sem repetir a edição; mesma chave com outro conteúdo retorna `idempotency_conflict`.

## Visualização vinculada

Bloco `linkedWorkView`, atributos `{blockId,viewId}`. `viewId` deve referenciar uma view do catálogo da mesma organização/binding. Não há organização, URLs, linhas ou filtros arbitrários dentro do bloco.

`GET /work/{work_id}/blocks/{block_id}/rows?limit=50&offset=0` retorna `{view,rows,total,has_more,next_offset,revision}`. A consulta aplica a view atual à base real; não expande outros documentos nem inclui conversas, resultados privados ou entregas. A paginação máxima é 50.

Filtros aceitam `equals`, `not_equals`, `contains`; campos de tarefas e propriedades cadastradas são permitidos. Ordenação aceita até três campos `asc`/`desc`. `quick_view` aceita somente `equals` com `today`, `mine`, `review`: hoje usa America/Sao_Paulo e prazo/execução; minhas usa o ator que está lendo; revisão usa status waiting. Filtros legados de responsável `user:UUID` e `agent:perfil` são resolvidos para a identidade correta. Campos/operadores desconhecidos são rejeitados, não ignorados.

## Agentes e autorização

`office_create`/`office_message` aceita referência opcional `work_page:{work_id,expected_revision}`. Ela exige owner/operator, tarefa autorizada e revisão atual. O servidor lê a página real e persiste `trusted_pages` na autoridade do run. Documento incluído no texto cliente não concede autoridade.

O agente pode emitir `work-action` com `{intent:"patch_blocks",work_id,expected_revision,operations}` apenas para a página e revisão presentes nesse contexto confiável. O mesmo handler valida a revisão atual; idempotência vem do run. Não há nova execução, perfil alternativo ou bypass de bloqueio de tarefa ativa. A aprovação de execução e pedidos de revisão armazenam o documento estruturado aprovado, além do texto e referências explícitas de PDF existentes.

Todas as rotas mantêm sessão, organização/binding, ator e fronteira same-origin. Viewer lê; owner/operator altera. O runtime continua no perfil original da conversa/execução.

### Snapshot informativo de visualizações para agentes

Ao vincular `work_page`, o servidor acrescenta `linked_views` em `trusted_pages`: no máximo duas referências da própria página e dez linhas por view, resolvidas pelo mesmo endpoint/serviço de linhas com a organização, binding e ator atuais. Não segue documentos das linhas. O snapshot completo (incluindo metadados e escapes JSON) tem teto de 16 KiB; corta somente linhas inteiras. Se a primeira linha não couber, retorna `rows:[]`, `has_more:true`, `truncated:true`.

Cada referência informa `view_id`, `block_id`, `name`, `view_revision`, `available`, `total`, `rows`, `has_more`, `truncated`. Referências indisponíveis retornam `available:false` e erro seguro, sem nome ou dados da view estrangeira; isso não impede o contexto da página. `linked_views_total`/`linked_views_has_more` informam referências omitidas pelo limite de duas. As linhas são informação do instante do envio; não acrescentam tarefas autorizadas a `patch_blocks`, não criam ferramenta HTTP e não alteram a revisão da página.

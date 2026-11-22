# Anexos privados de páginas e registros

Depende do controle de acesso de itens de `office_workspace_access.py`.
A coleção `/api/agents/{agent_id}/work/workspace-pages/{page_id}/files`
aceita o UUID de página independente ou de registro de uma base.

- `GET`: lista paginada de arquivos finalizados (`files`, `total`, `capabilities.upload_files`).
- `POST`: inicia upload com `filename`, `mime_type`, `size_bytes`, `sha256` e `idempotency_key`.
- `GET /{file_id}`: estado do upload e `chunk_size`; uploads pendentes são privados ao autor.
- `POST /{file_id}/chunks`: `offset` e `data_base64`; `complete` e `discard` recebem `{}`.
- `GET /{file_id}/content`: download autenticado; `inline=true` permite imagem/PDF, nunca JSON inline.

O begin/info/write retorna `file` e `chunk_size`. Os chunks têm até 8.192 bytes.
PDF, PNG, JPEG e JSON usam validação de extensão/MIME, assinatura/conteúdo e SHA-256.
O limite é 20 MiB por arquivo, 50 arquivos e 100 MiB por item, além das cotas
existentes por ator e organização. Um PDF sintético de 2.488.788 bytes cobre
o tamanho do maior anexo inventariado, sem incorporar dados reais ao teste.

Os bytes permanecem no SQLite privado com `storage_scope=workspace`.
O download exige sessão e vínculo de organização na requisição HTTP e verifica
o acesso atual do item em cada leitura de chunk no broker. Retorna `no-store`,
`nosniff` e CSP sandbox. Não há URL pública, token em query ou acesso por chat.
Upload também exige owner/operator na API e permissão de edição do item.

Documentos usam `fileAttachment` com `attrs.attachmentId`. Só podem referenciar
arquivos finalizados do próprio item. Remover um bloco não apaga seus bytes;
`discard` remove apenas uploads não finalizados. Não há exclusão de arquivos
finalizados nem compartilhamento de um arquivo entre itens nesta etapa.

Verificação: `python -m unittest backend.test_office_workspace_files -v`.
Os testes usam somente dados sintéticos, incluindo dois atores da mesma organização,
estado de upload, retomada após restart, ACL, referências e rotas HTTP reais.

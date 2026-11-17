# Integrações: configuração local para revisão

Pedido do titular: logos por ferramenta e configurações específicas de API, OAuth
e MCP. Após o alerta de segurança, o titular restringiu esta etapa a código e testes
locais: sem publicação, ativação de serviços ou acesso a credenciais reais.

## Interface

Os cards e o catálogo usam logos locais de 14 ferramentas comuns. Integrações
desconhecidas usam um símbolo genérico de API; MCP tem símbolo próprio. Arquivos,
fonte e licença estão em `integration-brand-assets.md`. Nenhuma URL recebida do
catálogo ou digitada pelo usuário vira endereço de imagem.

**Outras integrações** oferece três formulários:

- **API:** URL base; chave em cabeçalho, bearer token, usuário/senha ou sem auth.
- **OAuth 2.0:** autorização, token, client ID, scopes, redirect URI e client secret
  opcional para clientes públicos.
- **MCP:** URL, Streamable HTTP/SSE, sem auth, chave, bearer ou dados OAuth.

O card de um serviço abre a escolha do método quando o broker confirma suporte.
Notion, GitHub, HubSpot, Slack e os serviços Google têm presets e rótulos de token.
A autorização guiada existente continua pelo provedor hospedado, que solicita os
campos específicos do toolkit; sem habilitação, sua ação fica desabilitada e há
alternativas para preparar os dados. Esta etapa não habilitou esse provedor.

As configurações podem ser salvas, editadas e removidas. A tela mostra sempre
**Salva · não verificada**, nunca Conectado a partir de um simples salvamento.
Atualização de status não desmonta o formulário nem apaga o rascunho.
Ao mudar autenticação ou fechar a edição, os campos sensíveis são limpos.
Alterar o destino exige informar novamente as credenciais obrigatórias.
Valores previamente salvos não voltam para o navegador; uma edição com campos
sensíveis vazios preserva os valores apenas quando método e destino permanecem iguais.

## API e armazenamento

Novas rotas, com organização e perfil explícitos:

```text
GET  /api/agents/{agent_id}/integrations/configurations
POST /api/agents/{agent_id}/integrations/configurations
POST /api/agents/{agent_id}/integrations/configurations/{id}/remove
```

Escritas exigem JWT verificado, vínculo ativo owner/operator, mesma origem,
Content-Type JSON, revisão esperada e UUID de idempotência. Viewer consulta.
O corpo tem limite incremental de 12 KiB; até 24 registros são aceitos.
O limite inclui a expansão Unicode na serialização do protocolo privado.
Respostas do broker são reconstruídas por allowlist, incluindo o escopo completo.
Não há fallback de outro perfil, organização ou agente.

Metadados ficam em SQLite privado e valores sensíveis em vault separado, com
arquivos atômicos 0600 em diretório 0700. O vault rejeita symlinks, FIFO, permissões
inadequadas e arquivos acima do limite. Os testes criam apenas arquivos fictícios
em diretórios temporários. Nenhum arquivo real `.env`, `auth.json` ou de provedor
foi consultado. Valores sensíveis, referências de arquivo e respostas nativas não
aparecem em GET, erros ou logs.

Revisão evita sobrescrever outra edição. Retentativas idempotentes devolvem o
snapshot atual, sem criar duplicatas ou esconder alterações posteriores. O broker
revalida escopo e perfil antes do armazenamento. O serviço existente suporta somente
`default`; outros perfis recebem erro explícito, preservando a separação existente.
`configuration_setup.available` é capacidade explícita; sem store/vault, a interface
não oferece escrita funcional. Brokers antigos continuam compatíveis.

## Limites desta etapa

Esta entrega prepara e persiste configurações. Não contém cliente HTTP genérico,
handshake MCP, callback OAuth próprio, execução de ferramentas ou carregamento de
configurações em um runtime Hermes real. Essas partes precisam de implementação e
validação próprias antes de uma configuração personalizada virar integração ativa.
A autorização guiada Composio já existente é preservada, sem ativação nesta entrega.
Não há rota nova de ativação, teste remoto ou execução; caminhos extras são recusados.

URLs têm validação lexical HTTPS, sem credenciais/query/fragmento e sem destinos
locais/privados óbvios. Nenhuma resolução DNS ou conexão é feita ao salvar. Isso não
substitui a validação de rede/DNS/TLS por requisição que um executor futuro exigirá.
Uma falha abrupta entre vault e SQLite pode deixar arquivo privado órfão; nenhuma
configuração é publicada antes do commit. Retenção de histórico de idempotência e
limpeza operacional devem ser revisadas antes de qualquer publicação.

## Evidência local

- `npm run check`, `npm run check:office3d`, `npm run check:tenant` e
  `node scripts/check-agent-context.mjs` passaram.
- Suíte Python: 504 testes, 1 ignorado. Inclui aplicação HTTP completa, papéis,
  isolamento, corpo limitado, redaction, CAS concorrente, replay atualizado,
  troca de destino, vault privado, falha atômica e URLs inválidas sem DNS/rede.
- DOM: logos locais, API/OAuth/MCP, presets, rascunho durante polling, campos
  sensíveis, limpeza ao fechar/trocar método, retentativa, leitor e respostas tardias.
- Chromium em 1470px e 390px: browser real → API FastAPI real → broker/store reais
  com Auth, contas e credenciais fictícias. Criar três configurações, recarregar,
  editar destino, verificar leitor e remover. Todas as requisições fora do endereço
  de loopback foram bloqueadas; nenhuma foi observada.

Para reproduzir, em um ambiente Python com `backend/requirements.txt` instalado:

```sh
PYTHONPATH=. python tests/serve-integrations-fixture.py
# O servidor imprime sua porta efêmera, escutando somente em 127.0.0.1.
DOERS_FIXTURE_BASE_URL=http://127.0.0.1:PORTA \
DOERS_BROWSER_MODULE=/caminho/playwright/index.mjs \
DOERS_BROWSER_EXECUTABLE=/caminho/chrome \
node tests/integrations-local.browser.mjs
```

O servidor de teste é descartável. O fluxo padrão da aplicação não o importa.
Não houve SSH, deploy, push, migration hospedada, conexão de conta, autorização
OAuth real, execução de agente ou envio externo nesta etapa autorizada.

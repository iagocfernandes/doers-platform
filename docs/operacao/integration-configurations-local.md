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
- **OAuth 2.0:** URL do recurso, autorização, token, client ID, scopes, redirect URI e client secret
  opcional para clientes públicos.
- **MCP:** URL, Streamable HTTP/SSE, sem auth, chave, bearer ou dados OAuth.

O card de um serviço abre a escolha do método quando o broker confirma suporte.
Notion, GitHub, HubSpot, Slack e os serviços Google têm presets e rótulos de token.
A autorização guiada existente continua pelo provedor hospedado, que solicita os
campos específicos do toolkit; sem habilitação, sua ação fica desabilitada e há
alternativas para preparar os dados. Esta etapa não habilitou esse provedor.

As configurações podem ser salvas, editadas e removidas. Salvar mostra
**Salva · não verificada**, nunca Conectado a partir de um simples salvamento.
Quando o runtime é injetado explicitamente, a tela oferece autorização, verificação,
catálogo, execução com confirmação dos argumentos e desconexão local. O estado só
muda para **Conexão verificada** após resposta válida do protocolo.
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

## Autorização e execução opt-in

O pedido seguinte autorizou implementar essas partes também, mantendo código e
testes locais. `IntegrationRuntime(store, protocols)` recebe o executor por injeção.
O entrypoint normal do broker **não o instancia**. O transporte HTTPS permanece
`enabled=False` por padrão; habilitação e origens permitidas exigem configuração
privada explícita em uma etapa futura. Não houve alteração de configuração real.

Rotas novas, sob o mesmo escopo e fronteira autenticada:

```text
GET  /api/agents/{agent_id}/integrations/runtime
GET  /api/agents/{agent_id}/integrations/configurations/{id}/runtime
POST /api/agents/{agent_id}/integrations/configurations/{id}/authorize
POST /api/agents/{agent_id}/integrations/configurations/{id}/complete-authorization
POST /api/agents/{agent_id}/integrations/configurations/{id}/verify
POST /api/agents/{agent_id}/integrations/configurations/{id}/execute
POST /api/agents/{agent_id}/integrations/configurations/{id}/disconnect
```

OAuth usa authorization code com PKCE S256, state aleatório de uso único por dez
minutos, vinculado ao ator, organização, pai, perfil, configuração e revisão. A URI
de retorno é negada por padrão e precisa estar na allowlist privada do runtime.
O recurso configurado é enviado como audience via parâmetro `resource` na autorização,
troca e refresh. Códigos são consumidos antes da troca; refresh rotacionado é salvo
antes da próxima operação. Tokens, verifier, recibos de resultado e fingerprints
ficam no vault, nunca em SQLite público ou respostas HTTP.

`GET /integrations/oauth/callback` é uma página estática de retorno: remove query da
URL visível e do scope de access-log, transmite code/state via BroadcastChannel na
mesma origem ou permite copiar o retorno manualmente. Não troca tokens, não importa
o SDK de sessão e não faz chamadas externas. A conclusão exige POST autenticado na
janela original, mesma origem, state, PKCE e revisão. Não usa local/sessionStorage.

API suporta chave em cabeçalho, Bearer, Basic, OAuth ou sem autenticação. A prova
usa GET ao recurso configurado; a ferramenta `request` recebe método, caminho
relativo, query e JSON. Headers arbitrários, mudança de origem, traversal, redirects
e cabeçalhos de controle são recusados. A resposta pública exclui headers e redige
valores conhecidos de credenciais, chaves sensíveis e Bearer no conteúdo.

MCP suporta Streamable HTTP e SSE legado: initialize, initialized, paginação de
tools/list e tools/call com correlação JSON-RPC. Cada operação cria sessão isolada;
o canal SSE é fechado no finally. Sessões remotas Streamable HTTP ficam sujeitas à
expiração pelo servidor; não há persistência de sessão entre configurações.

Executar exige catálogo verificado da revisão atual, schema suportado, argumentos
limitados, aprovação literal e chave de idempotência. A interface mostra ferramenta,
schema, JSON e confirmação desmarcada. Alterar argumentos limpa a aprovação. A ponte
`IntegrationAgentTools` oferece handles por configuração a um host confiável, mantém
escopo explícito e exige callback de aprovação; argumentos do modelo não concedem
aprovação. Ela também permanece opt-in, sem registrar ferramentas em Hermes real.

Cada comando grava intenção antes de I/O. Resultado incerto bloqueia novas execuções,
inclusive com outra chave; repetir chave concluída retorna recibo sem executar de
novo. Editar/remover invalida autorização e catálogo atomicamente, preservando
recibos para não contornar esse bloqueio. Desconectar elimina autorização local;
a revogação no serviço de origem deve ser conferida lá.

## Limites para uma ativação futura

O serviço atual continua suportando somente `default`; outros perfis recebem erro
explícito. O runtime isolado é testado com perfis nomeados, mas isso não habilita
fallback no broker nem conecta um Hermes real.

URLs são HTTPS sem credenciais/query/fragmento ao configurar. Salvar não resolve DNS
nem conecta. O transporte opt-in revalida origem privada permitida, DNS/IP público e
TLS com hostname original, fixa o IP validado e aplica limites de tamanho/tempo.
Não usa proxies do ambiente, redirects, subprocessos ou stdio. A compatibilidade de
uma integração real ainda precisa de homologação autorizada. O subset de JSON Schema
é conservador: schemas não suportados são recusados antes de liberar ferramentas.
Não há descoberta OAuth/DCR automática nem cobertura de todos os métodos proprietários.

Uma falha abrupta entre vault e SQLite pode deixar arquivo privado órfão. O histórico
de comandos é limitado a 256 por escopo e falha fechado ao atingir o limite; retenção,
resolução operacional de resultados incertos e alinhamento de timeout do socket
privado com o transporte precisam ser definidos antes da publicação. Não há limpeza
silenciosa de recibos nem promessa de revogação remota automática.

Referências técnicas: [OAuth PKCE, RFC 7636](https://www.rfc-editor.org/rfc/rfc7636),
[MCP transports](https://modelcontextprotocol.io/specification/2025-06-18/basic/transports)
e [MCP authorization](https://modelcontextprotocol.io/specification/2025-06-18/basic/authorization).

## Evidência local

- `npm run check`, `npm run check:office3d`, `npm run check:tenant` e
  `node scripts/check-agent-context.mjs` passaram.
- Suíte Python: 572 testes, 1 ignorado. Inclui aplicação HTTP completa, papéis,
  isolamento, corpo limitado, redaction, CAS concorrente, replay atualizado,
  troca de destino, vault privado, falha atômica e URLs inválidas sem DNS/rede.
  Inclui PKCE/state, refresh concorrente, API/MCP, schemas, aprovação confiável,
  revisão invalidada, resultados incertos e projeção da ponte do agente.
- DOM: logos locais, API/OAuth/MCP, presets, rascunho durante polling, campos
  sensíveis, limpeza ao fechar/trocar método, retentativa, leitor e respostas tardias.
- Chromium em 1470px e 390px: browser real → API FastAPI real → broker/store reais
  com Auth, contas e credenciais fictícias. Criar três configurações, recarregar,
  editar destino, autorizar OAuth fictício, verificar API/MCP, executar ferramentas
  com aprovação, desconectar localmente, verificar leitor e remover. Todas as requisições fora do endereço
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
OAuth real, execução de agente real ou envio externo nesta etapa autorizada.

## Publicação com armazenamento privado sem rede

O rollout usa `backend.integration_configuration_service` em um container separado
por organização, com `--network none`, raiz somente leitura, UID 999 e um volume
privado para SQLite/vault. Esse serviço não monta homes nem credenciais nativas e
não instancia runtime de API/OAuth/MCP. Inicialização e CRUD não chamam o legado.

`integration_configuration_socket` é um binding distinto de `integration_socket`.
As rotas de integrações preferem o socket de configuração do mesmo contexto. O
serviço encaminha operações legadas explícitas ao socket original quando existe;
`whatsapp_access_client` continua derivando `access.sock` do socket original.
Sockets e volumes de organizações diferentes permanecem separados.

Publicar somente os arquivos do painel não era suficiente para habilitar os
formulários persistentes em bindings antigos. O serviço privado disponibiliza
somente configuração; os botões de autorização e execução seguem ausentes enquanto
`runtime_setup.available` for falso. A publicação não cria contas externas, não
consulta credenciais de aplicativos e não autoriza conexões.

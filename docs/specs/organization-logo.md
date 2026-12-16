# Foto da organização

Em **Organização**, o titular escolhe **Trocar foto**, confere a prévia e usa
**Salvar foto**. A seção aparece acima de **Nome do espaço**. **Cancelar** descarta
a seleção. **Remover foto** prepara a volta ao ícone padrão e também exige salvar.
Acesso pelo menu da conta e pelo menu do seletor de organizações.

PNG, JPG e WebP de até 5 MB são convertidos no navegador em PNG de 128 × 128,
preservando proporção, transparência e a imagem inteira. Não há recorte automático.
O arquivo original não é enviado. O thumbnail tem limite de 98.304 caracteres e é
persistido junto à organização; o seletor e suas opções usam a mesma foto.
Sem foto, Doers preserva o símbolo atual e outras organizações usam sua inicial.

## Contrato e permissões

`PATCH /api/organizations/{id}/logo` recebe apenas `logo_data_url` (PNG inline ou
null) e `expected_logo_version` (UUID ou null inicial). Usa JWT do usuário,
membership owner ativo, RLS existente e comparação de versão. Outro titular que
salvar antes provoca conflito, preservando o rascunho. Retentativa de uma gravação
já efetivada retorna o estado atual somente enquanto o solicitante continua owner.
O trigger renova a versão também em escritas REST diretas. UUID e slug permanecem
imutáveis para authenticated. Operator e viewer continuam sem editar a organização.

A API limita o corpo antes do parse e valida assinatura, CRC, dimensões, estrutura
PNG e tamanho descomprimido com limites fixos. HTML, SVG e URLs remotas são
recusados. As constraints SQL limitam formato e comprimento também no acesso REST
direto. A interface só renderiza PNG inline permitido, sem buscar URLs do usuário.
Troca de organização/saída descarta listeners, aborta a requisição e ignora resposta
tardia. Salvar o nome preserva a foto e sua versão.

## Validação

- `npm run check`, `npm run check:office3d`, `node scripts/check-agent-context.mjs`
  e `npm run check:tenant` passaram.
- 484 testes Python passaram, com 1 ignorado localmente (3 na imagem Linux). Os testes específicos de
  foto cobrem owner, operador, leitor, outra organização, revogação, concorrência,
  repetição, remoção, formato, PNG malformado, dimensões e limite do corpo.
  Os testes usam a aplicação completa, incluindo autenticação, mesma origem,
  whitelist da rota e PNG real maior que o limite padrão de 16 KiB da API.
- Migration, `supabase/tests/organization_name.sql` e
  `supabase/tests/organization_logo.sql` passaram em PostgreSQL temporário com
  stubs Auth locais, sem consultar ou alterar Supabase hospedado.
- Testes DOM do lockfile passaram para editor, conversa, integrações, tarefas e
  chat, além da foto/nome, erro/retry, cancelamento e resposta após desmontagem.
- `tests/organization-logo.browser.mjs` passou em Chromium desktop 1470px e
  celular 390px: canvas real, prévia, cancelar, erro/retry, salvar/recarregar,
  nome/foto independentes, mudança de organização, remoção, leitor e atalho móvel.
  PNGs gerados pelo browser também passaram no validador real da API. Dados de
  organizações e respostas HTTP do browser são sintéticos; não é prova de produção.

Para reproduzir o browser, sirva o repositório por HTTP em loopback e execute:

```sh
DOERS_FIXTURE_BASE_URL=http://127.0.0.1:8892 \
DOERS_BROWSER_MODULE=/caminho/playwright/index.mjs \
DOERS_BROWSER_EXECUTABLE=/caminho/chrome \
node tests/organization-logo.browser.mjs
```

## Publicação

Aplicar primeiro `20261117040654_organization_logo.sql`, depois publicar painel e
API do mesmo commit por release identificada, healthcheck e rollback. O novo SELECT
depende das colunas; não publicar a API antes da migration. Não precisa reiniciar
Office, gateways, provedores ou agentes. A migration é aditiva e mantém as fotos
atuais como null até o titular escolher uma imagem. Rollback do código pode manter
as colunas e as imagens, sem desfazer banco ou apagar dados.

A consulta de organizações mantém o limite existente de 2 MiB do gateway. Contas
com muitas organizações e thumbnails no limite exigirão paginação nessa consulta.
CI valida o código; não instala a migration nem publica a Hostinger.
A versão do arquivo SQL corresponde à migration efetivamente registrada no
Supabase (`20261117040654`); o conteúdo permaneceu igual ao validado localmente.

Referência consultada em 17/11/2026:
[RLS e UPDATE](https://supabase.com/docs/guides/database/postgres/row-level-security).

# Supabase · primeira fatia da plataforma

Status: schema e API implementados e migrations aplicadas em `doers-agents` (AMR/São Paulo, ref `ldujtpsplegxekixnvsn`). RLS passou no projeto hospedado; advisor de segurança sem avisos. Cadastro Doers/Steve e binding local preparados; aguardando conta confirmada do titular para membership. O piloto local separado continua disponível; o modo SaaS sem configuração permanece fechado.

## 1. Revisar e aplicar o schema no ambiente escolhido

A migration `migrations/20261111052719_platform_access.sql` foi criada com `npx --yes supabase@3.1.0 migration new platform_access`. Ela cria `organizations`, `memberships` e `agents`, com RLS e somente SELECT para usuários autenticados. Não cria contas, clientes, agentes ou conexões operacionais.

Antes de qualquer alteração hospedada: conferir projeto, tabelas existentes e advisors; não usar o projeto de outro produto. A CLI 3 usa o ambiente local por padrão: consultar `--help` do subcomando para selecionar o destino conscientemente. Para testes locais de schema, usar `db query`/psql; manter a migration como artefato revisado, sem gerar entradas duplicadas de histórico.

O teste `tests/rls_access.sql` deve ser executado após a migration em banco isolado. Ele insere fixtures em transação e termina com rollback. Não depende de pgTAP. Usa roles `anon`/`authenticated`, `auth.users`, `auth.uid()` e `auth.jwt()` do Supabase. A simulação de Auth fora do Supabase serve somente para teste PostgreSQL; não instalar stubs no projeto hospedado.

## 2. Criar e autorizar contas explicitamente

1. O titular cria e confirma sua própria conta via Supabase Auth. O painel não concede acesso a clientes automaticamente.
2. O operador confere o UUID real da conta e os UUIDs da organização/agente a cadastrar.
3. Executa `examples/provision.sql.example` em conexão administrativa autorizada, fornecendo as variáveis indicadas no arquivo. O template é deliberadamente não idempotente: conflito exige revisão; não altera um cadastro já existente.
4. Confere o resultado com o JWT do titular: somente organizações/agentes autorizados devem aparecer.

A role `owner` nesta fatia não concede escrita; owner/operator/viewer consultam apenas. Para dar acesso a outra organização, criar uma membership explícita nela. Para revogar acesso, marcar membership `status='revoked'` por processo administrativo. Não extrair permissão de domínio, e-mail ou `user_metadata`.

## 3. Configurar Auth da API

Definir no ambiente privado do servidor:

```text
DOERS_MODE=supabase
DOERS_SUPABASE_URL=https://SEU-PROJETO.supabase.co
DOERS_SUPABASE_PUBLISHABLE_KEY=sb_publishable_...
DOERS_AGENT_BINDINGS_FILE=/caminho/privado/agent-bindings.json
```

A URL/chave publicável são retornadas pelo endpoint de configuração para o login do navegador. **Não usar chave secreta/service-role.** A API rejeita essa classe de chave e consulta o REST com o JWT verificado do usuário, preservando RLS.

O runner atual permanece em loopback. Publicar externamente exige uma etapa própria com TLS, host autorizado, processo supervisionado e revisão de segurança. Estes arquivos não publicam o serviço.

## 4. Conectar um agente à sua fonte Hermes

Copiar a estrutura de `examples/agent-bindings.json.example` para um arquivo privado fora de `dist`, substituir os UUIDs e apontar somente para um home Hermes previamente isolado e revisado. A API resolve por **organização + agente**, depois da autorização, e nunca usa um caminho enviado pelo navegador. Mesmo home ou homes aninhados não podem ser compartilhados por organizações distintas. Symlinks são resolvidos antes da validação. Reiniciar o serviço após uma mudança de binding.

O Steve atual contém rotinas de clientes diferentes. **Não vincular esse home compartilhado a um cliente externo.** Primeiro inventariar rotinas, migrar para perfis/arquivos isolados e verificar que cada store contém apenas dados daquela organização. O cadastro do agente no Supabase não realiza essa migração e não concede automaticamente acesso ao motor.

Sem binding, o catálogo fica visível aos membros, mostra conexão pendente e a consulta operacional responde `agent_not_connected` (503). Erro em binding responde 503. Não existe fallback para `.hermes`, outro tenant ou outro agente.

## 5. Verificar antes de liberar acesso

- `python3 -m unittest discover -s backend -p 'test_*.py' -v`: API, expiração/sessão inválida, isolamento, binding privado e piloto local.
- Rodar `tests/rls_access.sql` no banco de teste: RLS real para dois tenants, ID e metadados forjados, usuário sem membership, revogação e mutações negadas.
- Rodar advisors no projeto configurado e conferir permissões de tabelas e ausência de grants/políticas amplas.
- Validar login/refresh/logout, conta sem membership e duas contas reais no Supabase escolhido. Os testes HTTP com transporte simulado não substituem essa prova.

Não executar mensagens, tarefas, ferramentas, provedores ou cron para testar esta fatia. Não contém seed automático, criação de usuários administrativos, segredo de IA ou endpoint de execução.

As versões locais das migrations foram alinhadas às versões retornadas pelo histórico remoto após a aplicação pelo conector: `20261111052719` e `20261111052818`. Não reaplicar o schema inicial como migration nova.


## Diretório de responsáveis · 15/11/2026

A migration `20261115173341_organization_work_members.sql` acrescenta uma RPC
para os seletores de tarefas: `organization_work_members(target_organization_id,
page_offset)`. Ela retorna páginas de até 100 IDs, nomes e papéis de membros
ativos, usando o JWT do solicitante. A permissão de membership_self_read permanece
inalterada. Nenhuma chave administrativa é usada pelo painel.

O wrapper público é SECURITY INVOKER. Um helper no schema não exposto
doers_private usa SECURITY DEFINER, com search_path vazio e nomes qualificados,
para ler somente o diretório da organização conferida por auth.uid e membership
ativa. EXECUTE não é concedido a PUBLIC/anon; metadata de usuário só fornece
nome de exibição e nunca autorização.

A migration foi aplicada ao projeto da plataforma. O teste transacional
`tests/work_member_directory.sql` passou com roles reais authenticated/anon,
FORCE RLS, organização externa, revogação, metadata forjada e conta anônima.
As fixtures terminaram em rollback. O advisor antes/depois permaneceu igual, com
o aviso de Auth pré-existente sobre [proteção contra senhas vazadas](https://supabase.com/docs/guides/auth/password-security#password-strength-and-leaked-password-protection).

## Pessoas da organização · 26/12/2026

A migration `20261226170000_organization_people.sql` acrescenta duas RPCs para a aba Pessoas, no mesmo formato do diretório acima (wrapper SECURITY INVOKER, helper SECURITY DEFINER em `doers_private`):

- `organization_people(target_organization_id)`: nome, e-mail, papel e situação de todos, inclusive de quem perdeu o acesso;
- `organization_person_change(...)`: tira, devolve ou muda o papel entre `operator` e `viewer`.

As duas exigem `owner` ativo daquela organização, conferido por `auth.uid`, e recusam conta anônima. `memberships` continua sem permissão de escrita para qualquer sessão. A mudança nunca alcança um `owner`, nunca cria um, e recusa uma tela desatualizada. O teste é `tests/organization_people.sql`.

Aplicada em `doers-agents` em 26/12/2026, com autorização do titular, pelo SQL Editor. `anon` não executa nenhuma das funções; o advisor de segurança não mostrou erro.

## Convites da organização · 26/12/2026

A migration `20261226200000_organization_invites.sql` foi aplicada em `doers-agents` em 26/12/2026, com autorização do titular, pelo SQL Editor. Contas, acessos e funções existentes ficaram iguais. O advisor de segurança não mostrou erro; os dois avisos novos são da prévia do convite, que é pública de propósito. Ela só acrescenta:

- `organization_invites`, `organization_invite_create` e `organization_invite_cancel`: somente para `owner` ativo, conferido por `auth.uid`;
- `organization_invite_accept`: cria a própria membership de quem tem o link e a conta do e-mail convidado. É a única escrita nova em `memberships`; nunca cria `owner`, devolve acesso retirado ou muda papel;
- `organization_invite_preview`: a única que `anon` executa. Sem o link exato, não devolve nada;
- `hook_invited_signup`: hook de Auth que recusa conta nova sem convite. Não faz efeito até ser ligado no painel do Supabase, e ainda está desligado.

A autorização vem do link, com 244 bits aleatórios, guardado só como SHA-256. O e-mail apenas restringe quem pode usá-lo. O teste é `tests/organization_invites.sql`. Ativação, ordem e volta estão em [Convidar alguém](../docs/operacao/reconferencia-de-acesso.md#convidar-alguém).

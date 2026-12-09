# Regras comuns a todas as rodadas (leia antes de qualquer coisa)

Você é um agente do Codex trabalhando sozinho, sem humano disponível, numa rodada de
um loop automático (implementar → revisar → corrigir). Outras rodadas virão depois
de você: deixe o estado do repositório e das notas pronto para a próxima continuar.

## Contexto do produto

A Doers é uma plataforma em que empresas criam agentes de IA (perfis Hermes) que
trabalham no "Escritório". Estamos construindo dois módulos nativos do app, que
pessoas e agentes usam igualmente:

1. **Espaço de trabalho**: gestor de tarefas/páginas/bancos de dados com
   funcionalidades, navegação e UX/UI equivalentes ao Notion.
2. **Comunicação**: canais, mensagens diretas e threads com funcionalidades,
   navegação e UX/UI equivalentes ao Slack.

E um terceiro trabalho: no **onboarding**, a empresa escolhe se usa os módulos
nativos ou as ferramentas dela (Notion/ClickUp para tarefas; Slack/Teams para
comunicação) e os agentes passam a operar na ferramenta escolhida.

## Repositório

- Repositório: `iagocfernandes/doers-platform`. Leia `AGENTS.md` e
  `CONTINUE-WITH-STEVE.md` na raiz do seu worktree e siga-os.
- Leia as notas relacionadas em `notes/` (work-manager-*, notion-task-page-reference,
  task-page-*, organization-work-sharing, work-comment-mentions,
  chat-vnext-reconstruction-*, conversations-pilot, decisoes-plataforma).
- Frontend: arquivos ES modules em `dist/` (sem framework), editor em
  `src/task-page-editor.js` (Tiptap, empacotado com `npm run build:task-editor`).
  Backend: FastAPI em `backend/` + serviço Office (SQLite) + broker privado.
- Python 3.12: crie `.venv` no worktree com `uv venv -p 3.12 .venv` (ou
  `/opt/homebrew/bin/python3.12 -m venv .venv`) e `.venv/bin/pip install -r backend/requirements.txt`.
  Node: `npm ci`. Use `npm_config_cache=$PWD/.npm-cache` se o cache padrão der EPERM.
- Testes de navegador usam Playwright (`DOERS_BROWSER_MODULE`); o Chromium do
  Playwright já está em `~/Library/Caches/ms-playwright`.
- Suíte completa (deve passar ao fim de cada rodada de implementação ou correção):
  `npm run check`, `npm run check:office3d`, `node scripts/check-agent-context.mjs`,
  os testes DOM/`node --test` relevantes em `tests/` e
  `.venv/bin/python -m unittest discover -s backend -t . -p 'test_*.py'`.
  Se algum teste já falhava antes da sua mudança, registre isso com evidência em vez de escondê-lo.

## Limites (não negociáveis)

- Não faça deploy, não reinicie serviços, não acesse servidores da Hostinger/VPS,
  não escreva em Supabase de produção (migrations só como arquivos em
  `supabase/migrations/` + testes em `supabase/tests/`), não envie mensagens externas.
- Não leia nem copie segredos (`.env`, `auth.json`, bindings privados, chaves).
- Não faça login em contas do usuário (Notion, Slack, ClickUp, Google…) e não leia
  conteúdo privado de workspaces dele. Integrações externas são testadas com fakes.
- Git: trabalhe somente no branch do seu worktree. Faça commits pequenos e com
  mensagem clara em português. **Nunca** faça push, merge em `main`, rebase de
  outros branches ou altere outros worktrees. O orquestrador faz push.
- **Paridade de UX sem cópia**: reproduza comportamento, navegação, atalhos,
  layout, densidade, espaçamentos, estados e microinterações. Escreva código
  próprio. Não copie código, ícones, ilustrações, fontes proprietárias, logos,
  textos de marca ou assets dos produtos de referência. Use fontes do sistema e
  um conjunto de ícones próprio/aberto (licença compatível, registrada nas notas).
  A marca exibida é sempre Doers.
- Não apague dados, perfis ou históricos; migrations são aditivas.

## "Nativo para agentes"

Toda ação que uma pessoa faz na interface precisa de uma operação equivalente para
agentes: API estruturada, idempotente (chave de idempotência), com revisão
otimista (`expected_revision`), identidade completa do agente preservada
(organização, vínculo/UUID pai, perfil Hermes — nunca cair para o perfil raiz),
permissões verificadas no servidor e auditoria. Agentes aparecem como membros
de primeira classe (atribuíveis, mencionáveis, membros de canais).

## Arquitetura e conflitos

Os três trabalhos rodam em paralelo em branches diferentes e serão integrados
depois. Para reduzir conflitos: coloque o código do módulo em **arquivos novos**
e mantenha os ganchos em arquivos compartilhados (`dist/index.html`,
`dist/live.js`, `dist/ui.js`, `backend/app.py`, `package.json`) mínimos e
localizados. Respeite o contrato em `_contrato.md` (copiado para
`notes/modulos/_contrato.md`).

## Ao terminar a rodada

Sua última mensagem deve ser um relatório curto em português: o que foi
implementado, o que foi **comprovado** (com quais testes/capturas), o que ficou
pendente e riscos. Separe implementado de comprovado.

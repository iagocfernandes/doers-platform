# Gestor Notion — auditoria e protótipo local

Base `e6bcb7d`. Esta branch **não conclui o percurso de escolha no painel e não está pronta para ativação**. A seleção existente de uma fonte Notion autoriza apenas um destino para uma conta, ator e perfil; ela ainda não seleciona o gestor de tarefas da organização. O Steve continua usando o gestor Doers por padrão na implantação existente.

## Evidência e protótipo

- `TaskManagerPolicy` é uma store SQLite isolada com escolha Doers/Notion, revisão e repetição idempotente, sem rota de configuração pública ou conexão automática a um runtime.
- `OfficeActions` aceita uma autoridade injetada. Com `notion`, a fixture bloqueia operações nativas de tarefa e `work-action`, orienta o Steve a consultar capacidades Notion e preserva as APIs de páginas e bases do Workspace. A política inválida ou indisponível falha fechada quando a autoridade foi injetada.
- A fixture liga a mesma autoridade a dois Offices com bancos separados e confirma bloqueio nos dois, mantendo outra organização em Doers. A interface `mountWork` aceita a política injetada numa fixture, oculta tarefas e mantém páginas e bases.
- Os testes existentes de Notion criam e editam a mesma página em um provedor simulado com confirmação e releitura. Eles não demonstram seleção de gestor pelo titular.

## Dependências para completar

1. Criar uma autoridade central de política por organização, acessível a todos os runtimes. `deploy/tenants/supervise.py` usa `/tenant/state/office.sqlite` em cada tenant; gravar a escolha no SQLite de um Office não informa os demais. Não compartilhar arquivos privados dos tenants como atalho.
2. Fornecer transporte autenticado e com organização fixada no binding de cada runtime. O painel deve permitir a escolha apenas ao titular após validar conta, perfil, destino e capacidades Notion; dados do navegador não podem ser a autoridade.
3. Definir e testar um fence/lease de revisão cobrindo a decisão e o commit de cada ação nativa. Uma releitura antes de escrever, isoladamente, não impede que a política mude entre essa leitura e a gravação em outro processo.
4. Ligar a projeção ao painel e ao Hermes, garantindo que falha da conta/destino externo não retorne silenciosamente ao gestor Doers. Verificar a política para todos os agentes/canais alcançados, sem remover páginas, bases, anexos ou dados anteriores.
5. Integrar o percurso real de escolha do titular e criação/edição pelo Steve na mesma fixture; só depois coordenar publicação e ensaio real. Os guardas injetáveis desta branch não devem ser ativados em produção antes dessas dependências.

Nenhuma conta real ou deploy foi usado. A preferência org-wide e a atomicidade entre runtimes não foram demonstradas por este protótipo.

## Autoridade central preparada, ativação bloqueada

`OrganizationTaskManagerPolicy` agora pode persistir a escolha por organização no
serviço central de configurações. O painel dispõe das operações privadas
`task_manager_policy_get` e `task_manager_policy_set`; a segunda permanece
indisponível quando não existe uma prova autenticada e completa de cobertura dos
runtimes da organização. A lista local de bindings não é tratada como diretório
completo.

O contrato de runtime usa um socket separado e fixo por organização/agente. Ele
oferece somente leitura e leases; não oferece o setter. Um lease pendente não
expira automaticamente e bloqueia a troca do gestor até o mesmo runtime conciliar
o resultado como concluído ou abortado. Isso evita liberar uma troca enquanto um
processo pausado ainda pode confirmar uma gravação.

O listener experimental de identidade fixa ainda não está ligado ao Office real;
não há mount, provisionamento, nem diretório autenticado completo e versionado.
A ativação está desabilitada e `runtime_ready` permanece falso. A publicação exige
fechar essas dependências e comprovar cobertura de todos os agentes.

Um `operation_key` cujo lease já esteja `completed` falha fechado no adapter do
Office; ele não reabre o corpo fora de um fence. A repetição segura desse caso
depende de uma projeção explícita do resultado idempotente, ainda não integrada.

## Validação local

`/private/tmp/doers-round2-integration-venv/bin/python -m unittest discover -s backend -t . -p 'test_*.py'`: 1.228 testes executados, 12 ignorados, sem falhas. `node scripts/check-work-external-manager-dom.mjs`, `node scripts/check-work-ui.mjs` e `node scripts/check-work-manager-dom.mjs` passaram com jsdom local. As integrações são simuladas; não houve conexão ou escrita em conta real.

## Atualização sobre a base c9d765d

O seletor autenticado, a política compartilhada, os leases e um listener local por identidade foram implementados. A fixture percorre painel → escolha Notion → Steve/Hermes → criação e edição com confirmação, releitura e repetição; também verifica bloqueio de tarefas Doers e preservação de documentos. O diretório e a cobertura dos runtimes nessa fixture são simulados.

A ativação está expressamente desligada por padrão (`task_manager_activation_enabled=False`): o listener experimental não prova que cada processo Office esteja usando a política, e não há diretório autoritativo completo, ligação do cliente ao Office real, montagem de sockets ou provisionamento de agentes novos. Não habilitar essa opção apenas com um heartbeat separado. Antes de publicar, implementar e provar essas garantias, incluindo atualização atômica do diretório ao criar agente e recuperação segura de leases pendentes. A seleção Notion do painel permanece indisponível até lá. A validação futura com o titular deve confirmar conta, fonte e capacidades autorizadas e ensaiar criação/edição no Steve com releitura e revogação, depois da integração coordenada.

Repetições de uma mutação nativa cujo lease já foi concluído são bloqueadas por segurança; ainda falta reconciliar e devolver o resultado idempotente sem reexecutar fora do lease. A repetição de escrita Notion é coberta separadamente pela fixture do provedor.

# Gestor de tarefas nos chats do app

Cada turno de chat do Office usa a preferência de tarefas da organização, lida
pelo painel com a sessão autenticada. O gestor Doers é o padrão quando a
organização ainda não escolheu um provedor. A política vale em todos os perfis
do Office, incluindo novos agentes e o Steve lateral. Perguntas comuns e
entregas imediatas continuam na própria conversa.

Com Doers, pedidos explícitos de registrar, delegar ou agendar trabalho podem
gerar uma ação `work-action`. A ponte valida a ação com as permissões, os
responsáveis e as revisões do turno antes de persistir. O cartão confirma o
resultado após a gravação. Um prazo de entrega por si só não agenda execução.

Para conversas que retornam o protocolo legado `work-task`, o servidor valida
campos, limites, perfil e datas, define a origem e expõe somente a proposta da
resposta concluída mais recente. **Revisar tarefa** abre um rascunho no gestor.
**Salvar**, **Agendar execução** e **Executar agora** confirmam o rascunho nos
controles existentes. Nova rodada, erro ou cancelamento retiram a proposta
anterior.

Nesta rodada, Notion e ClickUp podem ser escolhidos e ficam pendentes de
integração. Se o pedido envolver o gestor de tarefas, o agente orienta a
configuração da organização. Uma preferência temporariamente indisponível dá a
mesma orientação. A ponte mantém o chat disponível e ignora blocos automáticos
de tarefa desses turnos. Cartões de turnos anteriores e a edição manual do
Espaço de trabalho continuam acessíveis. A resposta não deve recorrer ao gestor
Doers nem a ferramentas externas para cumprir a operação pendente. Mencionar um
serviço ou já ter uma ferramenta MCP configurada não confirma a integração de
tarefas. Esta rodada não adiciona OAuth, migração ou sincronização de bases.

A preferência autenticada fica registrada por run na ponte Office. O primeiro
envio registra o horário, o fuso de São Paulo e os perfis autorizados, preservando
o corpo em novas tentativas. A próxima mensagem pode usar uma preferência nova,
sem alterar a política aplicada aos turnos anteriores. A política preserva o
SOUL e as integrações de cada perfil. Entrevistas de criação, reuniões e
execuções já originadas de tarefas ficam fora do protocolo.

O padrão cobre chats atendidos pela ponte Office do app. Outros canais nativos,
como WhatsApp, não passam automaticamente por essa ponte. A instrução ao modelo
orienta o uso das ferramentas do perfil. O bloqueio no servidor cobre os
protocolos `work-action` e `work-task` do Office.

Publicação exige painel e ponte Office na mesma versão, drenagem de entradas e
ausência de runs ativos antes da parada. As tabelas de contexto por run
preservam o banco e permitem rollback do código sem restaurar dados sobre
trabalho novo. Gateway, controle de perfis e provedores não precisam ser
reiniciados.

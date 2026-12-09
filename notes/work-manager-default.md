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

Notion e ClickUp usam a escolha da organização. Com o runtime configurado, o
Office oferece as ferramentas doers_tasks. Cada chamada consulta a preferência
e o papel atuais e exige autorização do perfil para a conexão e o destino
verificados. Para canal e mensagens, doers_chat resolve a preferência de
comunicação. Envios e reações exigem pedido explícito na conversa.

Se a leitura da preferência falhar, o chat continua com as operações de gestor
restritas. Com um gestor externo, a ponte bloqueia work-action, work-task e as
propostas laterais work_open e work_update. Os documentos Doers vinculados ficam
fora do contexto confiável desses turnos. A pessoa pode abrir e editar o acervo
manualmente em Trabalho.

A resposta orienta a conferência nas Configurações da organização quando o
perfil não tem autorização. O catálogo do Hermes encaminha operações por
vínculo e perfil, e o Office verifica a associação com o run ativo antes de
executar. A revisão otimista faz parte do contrato. Atualizações de tarefas
externas ficam indisponíveis até que o provedor ofereça escrita condicional.

A preferência autenticada fica registrada por run na ponte Office. O primeiro
envio registra o horário, o fuso de São Paulo e os perfis autorizados, preservando
o corpo em novas tentativas. A próxima mensagem pode usar uma preferência nova,
sem alterar a política aplicada aos turnos anteriores. A política preserva o
SOUL e as integrações de cada perfil. Entrevistas de criação, reuniões e
execuções já originadas de tarefas dispensam a consulta da preferência e
seguem seus próprios protocolos.

O padrão cobre chats atendidos pela ponte Office do app. Outros canais nativos,
como WhatsApp, não passam automaticamente por essa ponte. A instrução ao modelo
orienta o uso das ferramentas do perfil. A ponte aplica a política aos protocolos de tarefa e às propostas do painel lateral.

Publicação exige painel e ponte Office na mesma versão, drenagem de entradas e
ausência de runs ativos antes da parada. As tabelas de contexto por run
preservam o banco e permitem rollback do código sem restaurar dados sobre
trabalho novo. Gateway, controle de perfis e provedores não precisam ser
reiniciados.

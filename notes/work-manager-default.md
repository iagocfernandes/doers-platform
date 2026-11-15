# Gestor padrão nos chats do app

O gestor Doers é o caminho padrão para compromissos e trabalho delegado em todos
os perfis do Office, incluindo novos agentes e o Steve lateral. Perguntas comuns
continuam sendo respondidas na conversa. Entregas futuras viram uma proposta de
tarefa com responsável, briefing, entrega esperada, execução e prazo distintos.

O usuário escolhe **Revisar tarefa**. Isso abre um rascunho no gestor, preservando
a conversa e a resposta que originaram a proposta. Nenhuma tarefa é salva nesse
clique. **Salvar**, **Agendar execução** ou **Executar agora** são as confirmações
nos controles já existentes. Não afirmar que algo foi agendado antes dessa etapa.

A política vem da ponte Office, em cada turno; não altera o SOUL personalizado
nem copia integrações para agentes novos. Entrevistas de criação, reuniões e
execuções já originadas de tarefas ficam fora desse protocolo para evitar
recursão. O horário atual, o fuso de São Paulo e os perfis autorizados são
registrados no primeiro envio de cada run, preservando o mesmo corpo em retries.

`work-task` é um rascunho estrito, não uma chamada de ferramenta. O servidor valida
campos, limites, perfil e datas; define a origem com seus próprios IDs e expõe
somente a proposta da resposta concluída mais recente. Nova rodada, erro ou
cancelamento retiram a proposta anterior. A interface impede revisão de propostas
de outro contexto ou por usuários com acesso somente de leitura.

Uma empresa pode optar por outro gestor quando houver escolha explícita e uma
integração autorizada e comprovadamente funcional para a operação. Ter um servidor
MCP ou mencionar Notion/Trello não comprova conexão, escrita ou agendamento. Esta
versão não adiciona adaptadores externos, OAuth, migração ou sincronização de bases.
Sem conexão comprovada, o agente deve orientar a configuração e evitar duplicar
silenciosamente trabalho no gestor interno.

O padrão cobre chats atendidos pela ponte Office do app. Outros canais nativos,
como WhatsApp, não passam automaticamente por essa ponte. A instrução compartilhada
orienta o modelo; ela não é uma barreira de isolamento das ferramentas nativas.

Publicação exige painel e ponte Office na mesma versão, drenagem de entradas e
ausência de runs ativos antes da parada. A tabela adicional de contexto por run
preserva o banco e permite rollback do código sem restaurar dados sobre trabalho
novo. Gateway, controle de perfis e provedores não precisam ser reiniciados.

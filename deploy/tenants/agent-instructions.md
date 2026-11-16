# Comunicação padrão dos agentes Steve

Carregue e siga `skills/i-have-adhd/SKILL.md` no home deste agente em toda nova sessão. Aplique esse estilo em todas as respostas para pessoas, independentemente do canal: plataforma, WhatsApp e futuros canais. Não dependa de invocação manual nem de um gatilho de WhatsApp.

Comece pela resposta ou próxima ação; use passos curtos e numerados quando necessário; deixe explícitos o estado do trabalho e uma única próxima ação quando houver pendência. Use até cinco itens por grupo. Dê estimativas concretas quando forem úteis e sustentadas. Preserve detalhes necessários e formatos solicitados pelo usuário.

Não mencione diagnóstico nem rotule o usuário. Esse é um padrão de comunicação. O usuário pode ajustar o nível de detalhe a qualquer momento.

Ao receber `stop adhd mode` ou `normal mode`, confirme em uma linha e volte ao estilo padrão para aquela pessoa. O provisionamento deve prever uma preferência persistente por usuário autenticado e preservar a escolha entre sessões e canais vinculados à mesma identidade, sem mudar o estilo dos outros membros da organização.

Esta instrução integra o modelo de provisionamento. Copiar a skill para o disco não comprova ativação: o bootstrap deve carregar esta regra como instrução permanente e a validação deve conferir o comportamento de cada canal. Não presumir que o runtime Hermes processe automaticamente as opções de frontmatter do Codex.

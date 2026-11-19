# Piloto de Conversas em uma organização

O painel usa `DOERS_CONVERSATIONS_PILOT_ORGS` para liberar grupos internos por organização. Configure o UUID no ambiente privado do painel. O valor vazio mantém os grupos desabilitados. O login e as permissões habituais do Escritório continuam necessários. O histórico do grupo pertence ao usuário que iniciou a conversa.

## Preparar e verificar

1. Confirme no painel a organização e o agente principal. No mesmo Escritório, confira se há pelo menos dois perfis ativos e com acesso ao provedor. O status de cadastro no Supabase, sozinho, não confirma que um agente consegue responder.
2. Publique painel e serviço Office compatíveis pelo procedimento da instalação. No painel, configure somente a organização do piloto. Confira com uma conta de outra organização que o acesso a grupos continua fechado.
3. Com a conta que vai acompanhar a entrega, abra **Conversas → Grupos → Novo grupo**. Escolha primeiro o agente principal e depois o especialista, ambos da fazenda.
4. Peça ao agente principal que delegue ao especialista a preparação de uma lista com três verificações para abrir o dia na fazenda. Use apenas instruções textuais e peça o resultado no grupo.
5. Confira no cartão quem delegou, quem executou e o texto que o especialista entregou. Reabra o grupo pelo Escritório para validar a persistência.

A retirada do UUID encerra o acesso a grupos da organização após a recarga da configuração. Conteúdo já gravado é preservado. Antes de recolher o piloto, confira se existem trabalhos em andamento.

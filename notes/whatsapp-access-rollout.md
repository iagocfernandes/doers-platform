# Permissões WhatsApp e aplicação sem reiniciar o gateway

O owner gerencia pessoas e grupos em **Canais → Permissões do WhatsApp**. O
perfil, binding e organização seguem explícitos na API. O papel do WhatsApp não
altera memberships Supabase, não cria uma conta e não envia convite.

## Estado e ativação

A publicação inicial instala o broker e as fronteiras nativas em uma imagem
coerente. Essa instalação requer a recarga supervisionada do runtime. Depois,
salvar permissões faz uma transação SQLite, aumenta a revisão e invalida
autorizações pendentes. Não escreve `config.yaml`, não cria o marcador de
recarga, não desconecta o WhatsApp e não reinicia o gateway.

O serviço precisa estar ativo para atender. A interface confirma as fronteiras
Python e Node por heartbeat antes de permitir o salvamento; ambiente legado ou
desconectado não exibe uma confirmação falsa de aplicação. Somente runtimes
explicitamente inscritos com `DOERS_WHATSAPP_ACCESS_MANAGED=1` usam o novo
caminho. Novos ambientes preparados pelo bootstrap recebem esse padrão.

O primeiro cadastro permite conversa pública por DM. Pessoas observadas ficam
como visitantes até receberem concessões explícitas. Grupos novos começam sem
autorização; aparecer no catálogo não os autoriza. A implantação deve registrar
qual grupo real foi autorizado pelo titular, sem escolher grupos homônimos.

## Fronteira de dados e ações

O WhatsApp gerenciado não entra no `AIAgent` privado. Usa SDK de modelo com
instrução pública Steve, skill completa de comunicação e histórico segregado
por organização, agente, perfil, remetente, destino e revisão. Não carrega SOUL,
memória, conversas Hermes, arquivos, plugins, terminal ou ferramentas nativas.
O resolvedor usa somente o provedor OpenAI/ChatGPT próprio selecionado, sem
adotar outro login, seguir redirects, usar proxies herdados ou mudar para API
paga automaticamente. Outros provedores não recebem fallback implícito.

Capacidades concretas são leitura de tarefas selecionadas, criação/atualização
quando concedidas e envio de texto a destinos autorizados. Criar uma tarefa
registra o trabalho; não inicia uma execução nativa. Briefing é projetado como
texto, sem atributos de links, IDs de anexos ou vínculos de conversas privadas.
Com a transcrição local instalada e habilitada, contatos com papel de membro,
operador ou administrador podem enviar áudios de até um minuto no privado.
Cada download depende de autorização vinculada à mensagem e à revisão atual.
O áudio é processado em memória e o texto segue as mesmas permissões do chat.
Grupos, visitantes, anexos e execução automática mantêm seus limites existentes.

Membro lê recursos atribuídos; operador pode criar/atualizar conforme concessões.
Administrador delegado gerencia outras pessoas somente dentro dos próprios
recursos, destinos e ações, sem editar a si mesmo/outros administradores nem
criar administradores. Essa gestão usa o prefixo **Acessos:** em DM e um contexto
administrativo separado, sem histórico de tarefas, exportações ou ferramentas
de trabalho. A gestão global e a ampliação de escopo pertencem ao owner no painel.

Pessoas e grupos limitam conjuntamente os dados. Selecionar uma tarefa para um
grupo autoriza publicá-la naquele destino: todos os participantes poderão ler
as respostas no WhatsApp. A concessão individual controla quem pode consultar
e agir pelo agente; não esconde mensagens do próprio WhatsApp dos demais membros.
Menção usa identificadores
estruturados do transporte; número escrito no texto, slash ou nome declarado
não concedem autoridade. As regras `mention`, `either`, `both`, `all`, `observe`
e `off` têm semântica própria. Reação, digitação, observação e autorização de
envios vindos de outras conversas são controles separados.

Nome/alias resolve somente destinos autorizados. Homônimos exigem escolha;
o modelo não pode escolher sozinho um candidato após ambiguidade. Proveniência
de dados continua no histórico: uma resposta posterior não perde as restrições
das tarefas já consultadas. Persistência de conteúdo em outra tarefa também
precisa respeitar as audiências dos recursos de origem e destino.

## Aplicação e revogação

Autorização ocorre antes do contexto, em cada capacidade e na entrega. A ponte
valida o ticket novamente dentro da fila, imediatamente antes de cada envio,
inclusive entre chunks, reações e digitação. Uma mudança invalida resultados em
preparação e tickets antigos. Um efeito já iniciado não pode ser desfeito pela
revogação; a fronteira é o checkpoint imediatamente anterior ao despacho.

Admissão persiste antes do ACK; o worker registra `running` antes da inferência.
Fila recuperável e idempotência não repetem operações com resultado incerto.
Reinício inesperado não reexecuta um item que já estava em andamento. Histórico
e configuração antigos não são apagados ou copiados como contexto público.

O socket administrativo aceita somente UID do painel (999); o socket de gateway
aceita somente o UID do runtime. O painel revalida owner por membership atual.
Não confiar no `actor_id` declarado por um remetente nem no nome/`fromOwner` do
WhatsApp. Os próprios modelos públicos não têm acesso a IPC, arquivos ou código.

## Validação e publicação

Rodar testes de engine, controller, transporte SDK, rotas e overlay, além do CI
normal. Cobrir revogação durante inferência/fila, separação de pessoas/grupos,
escrita entre audiências, delegação contaminada, homônimos, campos maliciosos,
papel revogado e falha do broker. Testes devem usar recursos fictícios e nenhum
envio real a pessoas ou grupos.

O procedimento de recarga deve considerar `wa_inbox` em
`state/whatsapp-access.sqlite`, além dos contadores nativos e Office. `queued` ou
`running` impedem manutenção; leitura do WAL é necessária. Não usar SQLite
`immutable=1`, não restaurar um banco antigo, não desconectar a sessão nem
apagar credenciais. Publicar código validado não comprova a instalação: registrar
imagem/commit, saúde, reconexão, UI e aplicação de uma revisão com PID do gateway
preservado. Registrar separadamente o teste humano posterior no WhatsApp.

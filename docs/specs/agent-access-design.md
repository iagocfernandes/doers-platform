# Permissões e comportamento do Steve — proposta para validação

Estado: desenho, sem RBAC por remetente implementado. O titular escolheu manter
o acesso WhatsApp atual durante esta etapa. Steve é o nome do agente; o cliente
e a organização são entidades distintas.

## Separar entrada, dados e ações

Permitir que uma pessoa envie mensagem não autoriza leitura do workspace,
memória, integrações ou ferramentas do agente. Na implementação atual,
`WHATSAPP_ALLOW_ALL_USERS` e o wildcard do canal passam pela autorização nativa;
não existe um papel visitante separado. Sessões de conversa separadas não
isolam os dados e as capacidades do perfil.

Modelos de papel propostos: visitante (conteúdo público e informações próprias),
membro (recursos explicitamente compartilhados), operador (execução no escopo
atribuído) e administrador (gestão de acesso). Papel não substitui permissões
por recurso, ação e destino. Administrador não recebe automaticamente acesso
às conversas privadas das outras pessoas.

Vincular uma pessoa ao WhatsApp exige verificação do identificador entregue
pelo canal e aprovação/vínculo no painel. Nome de contato, número escrito na
mensagem e marcador `fromOwner` não provam membership. A identidade de acesso
inclui organização, binding, perfil e pessoa; grupo não substitui a pessoa.

## Controles de grupo propostos

- Acionamento: somente @menção; @menção OU resposta ao Steve; @menção E resposta;
  qualquer mensagem; apenas observar; desligado.
- Reação de recebimento, indicador de digitação e observação sem acionamento
  são controles independentes. Reagir não significa aprovar uma ação.
- Participantes conservam suas permissões individuais. O grupo também limita
  quais informações podem ser usadas e publicadas naquele destino.
- Dados privados não devem entrar no contexto de uma resposta pública de grupo.
  Nem um pedido de administrador transforma o grupo em destino privado.

Hoje `require_mention` aceita também reply, comandos e padrões nativos. Uma
configuração de produto chamada “somente @menção” precisa de um gate exato;
não basta trocar o texto desse checkbox. `group_allow_from` limita grupos,
não identifica participantes autorizados.

## Aplicação necessária, fora do prompt

O sistema deve validar acesso antes de montar o contexto, antes de cada leitura
ou ferramenta e antes de entregar o resultado. Atendimento público precisa de
contexto e execução públicos, sem o home e as credenciais privadas apenas
ocultados da lista de ferramentas.

Delegações, tarefas agendadas, aprovações e entregas devem carregar o principal
original, recursos, ação, destino e versão de política. A execução verifica de
novo o acesso; uma revogação invalida caches/sessões com contexto privilegiado
e bloqueia resultados ou ações pendentes. Auditoria registra decisões e
identificadores, sem copiar conteúdo privado para o log.

Implementar interface e autorização efetiva juntas. Uma tela de permissões sem
aplicação no contexto, nas ferramentas e na entrega não resolve a exposição.
As regras de papel e os defaults de grupo ainda dependem de validação do titular.

## Identificação e escolha de grupos

O painel administrativo lista os grupos do WhatsApp vinculado à organização por
nome/foto, usando somente metadados necessários. Entrar no grupo e autorizar o
agente a atuar nele são estados separados. O sistema guarda o identificador
estável do canal; nome ou link de convite não são autoridade nem autorização.

Em um pedido de envio, o agente resolve nomes/aliases apenas no catálogo de
destinos que aquela pessoa pode usar. Grupos homônimos exigem escolha explícita.
Acesso a um grupo não libera todos os participantes, e autorização de leitura
não implica autorização de envio. Os destinos são verificados de novo antes
de entregar resultados, inclusive em rotinas e delegações.

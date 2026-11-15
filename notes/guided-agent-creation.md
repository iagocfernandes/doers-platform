# Criação de agente acompanhada pelo Steve

Branch `feat/steve-guided-agent`, baseada no catálogo ampliado de aparência (main 9731c80). Esta entrega fica preparada para revisão visual antes da publicação. Nenhum agente real é provisionado pelos testes de interface.

## Comportamento

Ao escolher Novo agente, o formulário continua editável e Steve aparece na lateral. Abertura, sugestões e mudanças de campo não iniciam inferência. A primeira mensagem enviada cria uma conversa Office dedicada, com `purpose: agent_setup`, `kind: chat` e apenas o perfil `default`. Ocultar a ajuda preserva a conversa e pausa as leituras; trocar de espaço destrói o componente e cancela respostas tardias.

Steve recebe instruções de entrevista contextual e retorna uma explicação com uma proposta opcional. A ponte valida exatamente `name`, `role`, `department` e `soul`; IDs, aparência, credenciais, integrações, tipos inválidos ou campos adicionais não entram no rascunho. Somente a última execução concluída fornece a proposta. O bloco válido é removido da exibição, mantendo o texto natural. Blocos inválidos permanecem visíveis e não habilitam aplicação.

Aplicar ao rascunho preenche somente os quatro campos de identidade. Aparência e integrações são preservadas. O cadastro usa o fluxo existente de Criar agente, com autorização, revisão e idempotência. Nenhuma proposta chama essa operação automaticamente. O retrato de perfil agora recorta o mesmo personagem para rosto e ombros; o guarda-roupa e o escritório continuam usando o personagem completo.

## Limites e publicação

O Hermes instalado não expõe uma lista de ferramentas por execução no endpoint `/v1/runs`. A entrevista instrui Steve a não usar ferramentas nem realizar ações externas; isso é orientação ao modelo, não isolamento adicional do runtime. A proposta estruturada nunca concede acesso a novas ferramentas. As permissões de integração continuam sendo administradas pelo cadastro existente.

O propósito é uma coluna SQLite nullable e aditiva; conversas anteriores permanecem comuns. A publicação exige atualizar o painel e reiniciar a ponte Office de forma coerente, após conferir execuções em andamento e preservar o banco. O gateway, provedores e outros clientes não precisam ser reiniciados. Não restaurar backup por cima de conversas posteriores.

## Verificação

- Backend: parser estrito, limites, migração legada, reinício, continuações, isolamento por organização/agente/ator, idempotência e permissões.
- DOM: conversa dedicada, nenhum envio na abertura, retry com a mesma chave, respostas tardias, leitura, aplicação e criação explícitas, preservação de aparência e rascunhos.
- Navegador: fixture com respostas sintéticas em 1470, 390 e 320 pixels; não comprova autenticação ou inferência em produção. `tests/agent-guided-browser.mjs` aceita o navegador e diretório de capturas por variáveis de ambiente.

Validação local final: 217 testes Python e verificações de UI, contexto e aparência passaram. Uma solicitação isolada à API nativa do Steve, com seu provedor real, concluiu e retornou uma explicação com as quatro propriedades válidas do rascunho. Isso valida o formato gerado pelo modelo; não substitui o teste autenticado do fluxo publicado. Nenhum serviço foi reiniciado nem release alterado.

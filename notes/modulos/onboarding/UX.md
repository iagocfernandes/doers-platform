# UX · Ferramentas da equipe

Use o shell da Doers, suas cores neutras e a tipografia existente. Os nomes dos
provedores identificam opções. As escolhas aparecem em texto com rádios nativos
e marca de seleção, sem logos externos.

## Entrada

- Pós-convite de um titular: oferecer a configuração na primeira entrada após
  ativar a senha, com saída para a visão geral.
- Configurações da organização: painel **Ferramentas da equipe** com duas linhas,
  resumo da escolha e estado de cada área. O titular abre **Escolher ferramentas**.
  Operador e viewer veem o resumo e a indicação de acesso.
- O URL da escolha é `#organization-tools`. Ao trocar de organização, consulte
  o estado daquele espaço e reinicie a etapa. Recarregar retoma escolhas salvas.

## Escolha

Área central com largura máxima de 560 px, uma coluna. Use 28 px no título no
desktop e 24 px no mobile. Separe título e descrição por 8 px, introdução e
opções por 24 px, e opções por 8 px. Cada opção ocupa largura total, no mínimo
64 px de altura, com borda de 1 px, raio de 10 px e preenchimento de 14 px.
Na tela de 390 px, preserve no mínimo 16 px entre conteúdo e borda e reorganize
os botões se precisarem de mais espaço. A escolha ativa ganha uma borda de
maior contraste e fundo discreto. O radio e o texto ficam alinhados à esquerda.

1. **Onde sua equipe organiza tarefas?** Espaço de trabalho Doers (recomendado),
   Notion e ClickUp. A escolha inicial é a preferência salva ou Doers.
2. **Onde sua equipe conversa?** Comunicação Doers (recomendado), Slack e
   Microsoft Teams. Use a mesma estrutura e densidade.
3. **Ferramentas escolhidas.** Mostre as duas áreas e identifique destino
   nativo, conexão pendente ou estado verificado. Ofereça retorno ao painel
   de origem e acesso a Integrações quando houver uma escolha externa.

Cabeçalho com texto **Etapa 1 de 2** ou **Etapa 2 de 2** e duas barras curtas de
progresso. **Continuar** ou **Concluir** salva a etapa. **Voltar** retorna à
primeira pergunta. **Pular para depois** deixa a etapa aberta
como estava no servidor e sai da configuração. Uma etapa anterior confirmada
continua salva.

Uma escolha externa revela a consequência antes de salvar. Use **Conexão
pendente** enquanto faltar a verificação de leitura e escrita. Trocar de
ferramenta mantém dados existentes. Exiba ação para abrir Integrações depois
de salvar a escolha externa. Autorização, destino, mapeamento de campos e
verificação pertencem ao próximo passo do roteiro.

## Interação e estados

- Tab percorre os grupos e botões. Setas mudam o rádio, Espaço seleciona,
  Enter confirma no botão. Ao mudar de etapa, foque o título e mostre progresso.
- Durante a consulta inicial, mostre **Consultando ferramentas…**. Durante a
  gravação, preserve a posição e mostre **Salvando…** com controles temporariamente
  indisponíveis. Use região de estado e mantenha foco visível.
- Erro de gravação conserva a escolha e permite tentar com a mesma chave.
  Conflito pede recarregar a preferência atual e conferir antes de gravar.
  Mudança de conta/organização invalida as respostas em andamento.
- A tela é estática e funciona com preferência de movimento reduzido. Sem
  permissão, use uma visão legível das escolhas e a indicação **Somente o titular
  pode alterar as ferramentas.**

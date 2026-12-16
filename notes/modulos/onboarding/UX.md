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
de salvar a escolha externa.

## Integrações e destino

- Identifique o espaço, o agente e as ferramentas escolhidas. O titular
  autoriza a conta do perfil selecionado e abre **Configurar e verificar
  destino**. Configurações da organização apresenta a **Última verificação
  registrada**. Integrações confere a autorização atual naquele perfil.
- Inclua **Cancelar conexão** durante a autorização. Quando expirar, mostre
  **Gerar novo link**. Ao retornar à aba deste perfil, consulte o estado da
  conta. Após a autorização, ofereça a verificação do destino.
- Use uma coluna de até 560 px. Cada seletor tem rótulo visível, altura mínima
  de 44 px, texto de pelo menos 16 px e um intervalo de 12 px entre grupos.
  Preserve a margem móvel do shell. Abra o próximo seletor a partir da
  seleção anterior. Limpe seletores descendentes quando o item pai mudar.
- Notion mostra as fontes de dados autorizadas e depois as propriedades
  compatíveis com cada campo. Mostre as opções da propriedade Situação
  escolhida. ClickUp pede workspace, espaço e pasta ou lista. Slack mostra
  os canais do workspace autorizado. Teams pede time e canal.
- Em Notion e ClickUp, o titular pode escolher um responsável padrão no
  catálogo e ligar situações Doers a opções do destino. Coloque o mapeamento
  de situações após a propriedade escolhida no Notion e após os campos da
  lista no ClickUp. Comece com o mapeamento fechado. Se o titular trocar a
  propriedade Situação, limpe os valores ligados à propriedade anterior.
- Preserve a seleção ao usar **Carregar mais** ou **Tentar novamente** na mesma
  página. Informe lista vazia e cursor expirado junto ao seletor. O último
  destino verificado ganha uma indicação no catálogo quando está disponível.
- Mostre o efeito da gravação de teste antes de solicitar confirmação. Tab
  percorre os controles. Escape fora do seletor fecha o formulário disponível.
  Se houver responsável padrão ou situação inicial mapeada, mostre esses
  valores na confirmação da tarefa de teste.
  Durante a verificação, mantenha o foco no botão. No sucesso, foque o resultado
  e ofereça **Fechar**. Em Integrações, uma prova válida permite **Alterar
  destino**. Perda de autorização orienta a reconexão e uma nova verificação.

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

# Presença e circulação no escritório — 14/11/2026

Implementação restrita ao frontend; não altera runtimes, workers, conectores ou backend.

## Comportamento

- Perfis com leitura atual sem execução começam no café, lounge ou biblioteca. As primeiras saídas são escalonadas entre 1,8 e 8,8 segundos; depois de cada chegada, pausam entre 20 e 42 segundos. A circulação é cenográfica e não representa ferramenta, tarefa ou evento de trabalho.
- Há onze pontos de parada para até dez perfis. Cada destino fica reservado para um perfil, inclusive os destinos neutros. Os destinos mudam sem reiniciar a cada polling, seleção de perfil ou atualização da UI.
- Execução observada direciona à mesa; término observado atualiza o rótulo imediatamente e interrompe o trajeto para a mesa, inclusive numa tarefa curta antes da chegada. Não há duração mínima fictícia nem retenção do estado “Em execução”.
- Respostas nativas de criação/mensagem e leituras de execução alimentam o estado antes do polling mais lento de perfis. Só entram execuções identificadas para o perfil, recentes e explicitamente conectadas; histórico antigo, status desconhecido e status isolado da conversa não criam trabalho. Solicitações aceitas em fila mostram “Na fila”; aprovação/inicialização/interrupção preservam seus rótulos reais.
- Reuniões prevalecem sobre mesa/circulação. Participantes permanecem nos assentos durante contribuições, consolidação e revisão; revisão não encerra a reunião. Encerramento libera os participantes.
- Leitura desconhecida, antiga ou offline usa posição neutra estável fora das mesas e preserva “Sem leitura”, “Leitura antiga” ou “Sem conexão”. Não há circulação de lazer atribuída a esses estados.
- Movimento reduzido elimina a circulação periódica e reposiciona sem caminhada. Aba oculta suspende o único frame compartilhado, o único timer de pausa e os passos CSS; voltar não acelera o tempo que ficou oculto. Remoção/desmontagem limpa frames, timers, classes e listener de visibilidade.

## Trajetos

O grafo liga os corredores reais aos pontos de parada e à porta da reunião. O corredor à direita do estúdio foi deslocado de x=1125 para x=1175 para evitar a planta inferior. Redirecionamento começa na posição atual e retorna pelo segmento válido antes de escolher outro caminho; não corta móveis nem paredes.

## Validação

Comando: `DOERS_UI_DOM_MODULE=/tmp/doers-ui-check/node_modules/jsdom/lib/api.js node scripts/check-office-movement.mjs`.

Resultado: 676 pares de rotas, 4.134 segmentos verificados contra paredes e móveis, dez perfis com destinos únicos por seis minutos simulados, ciclo disponível → trabalho → reunião → disponível, tarefa curta interrompida antes da mesa, criação nativa real na UI → execução → conclusão, estados inválidos/antigos/desconectados ignorados, polling estável, revisão/encerramento, visibilidade, movimento reduzido e limpeza.

Também passaram `scripts/check-office-meeting-ui.mjs` e `npm run check`.

## Limites preservados

Uma execução que começa e termina entre leituras e não aparece em nenhuma resposta não gera um evento inventado. Uma conclusão nativa não apaga trabalho externo/cron observado no perfil: a projeção pública de perfil remove os identificadores de sessão, portanto não permite provar que uma execução nativa encerrada corresponde a todo o trabalho independente daquele perfil. A leitura seguinte de perfil resolve esse estado. Os rótulos seguem as evidências disponíveis; a caminhada não prolonga trabalho.

Verificação determinística de geometria cobre a posição dos pés no piso; não é uma simulação de colisão entre personagens em trânsito. Paradas reservadas evitam empilhamento de destinos, enquanto personagens podem compartilhar corredores.

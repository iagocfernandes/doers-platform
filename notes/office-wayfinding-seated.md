# Identificação dos recursos e postura de trabalho · 16/11/2026

Atualização: o comportamento de etiquetas permanentes desta etapa foi substituído por [indicações contextuais](office-contextual-hints.md), a pedido do titular. A postura sentada permanece.

O quadro e a biblioteca têm os nomes Tarefas e Processos junto dos próprios objetos. Em 3D, as etiquetas seguem os limites físicos do mobiliário com o movimento da câmera. Hover, foco e pressão destacam o objeto e revelam a ação; somente o alvo atual recebe destaque. Os controles continuam acessíveis por teclado e toque. Na vista superior os nomes permanecem nas mesmas zonas de clique. Os popups e a expansão da entrega anterior são reutilizados. Computadores permanecem para a próxima etapa.

Os dez postos têm coordenadas próprias da cadeira e teclado, independentes da expansão do piso. O avatar usa articulações de quadril/joelho e ombro/cotovelo; ao chegar à mesa durante trabalho confirmado, ocupa a cadeira com as mãos no teclado. Durante o percurso usa a postura de caminhada; ao terminar, volta à postura em pé. Espera por aprovação/fila pode manter o agente sentado com mãos paradas no colo. Evidência antiga, offline ou sem trabalho não é exibida como digitação. Reuniões preservam a movimentação e as posições existentes, sem encaixar agentes nas cadeiras de trabalho.

A vista superior usa uma pose SVG sentada da mesma aparência normalizada. A prévia padrão de personalização permanece igual. O modo de movimento reduzido mantém a postura correta e elimina a animação. Nada inicia execução ou altera tarefas para demonstrar a cena.

Validação: geometria nos dez postos (quadril no assento, joelhos, pés no chão, mãos no teclado, retorno à caminhada, mãos paradas em espera), testes DOM de evidência por perfil e de etiquetas/projeção/descarte. Chrome/WebGL em 1470, 700, 390 e 320 px verifica nomes e dicas, foco/Enter, estados trabalhando/espera/ocioso/leitura antiga, vista superior, descarte, hover sobre o quadro físico, arrasto sem ativação e caminhada real com retorno à cadeira. Fixtures sintéticas, sem backend, inferência ou escrita em produção.

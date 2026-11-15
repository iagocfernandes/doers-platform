# Retratos 3D circulares dos agentes

O retrato usa o mesmo `createOfficeActor` do escritório com a aparência normalizada do perfil. A câmera e as luzes reproduzem a prévia circular aprovada. A imagem PNG transparente tem 768 × 768 pixels, enquadra rosto e ombros e recebe fundo neutro e borda circular por CSS.

`renderAgentPortrait(appearance,index)` cria um placeholder SVG seguro. Depois da inserção no DOM, `hydrateAgentPortraits(root)` gera ou recupera a imagem estática. Um único estúdio WebGL atende a fila e libera renderer, ator e contexto ao terminar. Não existe canvas nem animação permanente em cada avatar. O cache em memória retém até 48 imagens e compartilha pedidos da mesma aparência. Não há chamadas a modelos de IA nem armazenamento de credenciais.

Nome, organização e perfil não entram na imagem: a chave depende apenas da aparência normalizada e da versão do estúdio. Defaults de posição são resolvidos antes da chave e o ator do retrato usa sempre o mesmo índice, evitando diferenças por posição na lista. Resultados atrasados são descartados quando o placeholder é removido ou muda de assinatura. Falhas de WebGL/captura mantêm o SVG e permitem nova tentativa.

No editor, alterações de aparência atualizam o retrato do rascunho imediatamente. A foto salva na equipe e no seletor permanece intacta até Salvar alterações. O fluxo existente de revisão, autorização e idempotência continua sendo responsável pela gravação. Cabeçalho, seletor lateral, perfil, equipe e detalhes do escritório usam o mesmo componente; miniaturas do guarda-roupa e personagens do cenário continuam completos.

Verificação: DOM com entradas inválidas e sem WebGL; Chrome com PNG real, transparência, círculo, cache/coalescência, respostas obsoletas, retry e liberação de contextos; fluxo do editor em 1470, 390 e 320 pixels com alteração, salvamento, sincronização e preservação dos demais agentes. Os testes de interface usam perfis sintéticos e não gravam em produção.

Esta entrega contém somente mudanças de interface. Publicar uma imagem identificada pelo commit após CI, preservando a configuração atual. Backend, brokers, gateway, provedores e dados dos perfis não precisam de alteração ou reinício.

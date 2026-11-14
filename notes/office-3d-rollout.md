# Sede Doers em 3D — 14/11/2026

## Entrega publicada

Endereço: `https://doers.srv1954243.hstgr.cloud/#office`. Imagem `doers-platform:20261114-office-3d`, ID `sha256:60f2a3353381862db4e3bc80388a094c3495f737a94da1dbecd2b41912b6a877`. Fonte em `/srv/doers/platform/releases/20261114-office-3d`. Conferidos 79 hashes de fonte/assets e, após publicar, 10 assets públicos por SHA-256, health 200 e rota privada Trabalho sem sessão 401.

Three.js 0.187.0 com licença MIT, empacotado em `dist/vendor/three.js`; licença junto ao bundle. Geometria e personagens originais, sem importar backend/assets dos repositórios pesquisados. O único arquivo de imagem carregado pelo cenário é a logo oficial da própria plataforma, na mesma origem. Não há CDN externo, editor Godot, Wasm ou novo serviço de execução.

Interior de 23,2 × 14,5 unidades virtuais, aproximadamente 2,1 vezes a área anterior, com móveis/pessoas mantendo escala. Sala do Steve/CEO, reunião, cafeteria, lounge e biblioteca têm divisórias de vidro e passagens compatíveis com os trajetos. Equipe em espaço compartilhado central. Sede total de 36 × 30 unidades, com gramado, árvores, estacionamento decorativo, caminhos, bancos, postes e placa da Doers. Estacionamento/ambientes são decoração; não representam ocupação física real.

## Navegação e estado

Arrastar com botão esquerdo desloca, scroll aproxima/afasta, botão direito gira. Ajustar enquadra a sede, Escritório foca no interior, Preencher aproxima. Tela cheia e luz ambiente continuam funcionais. Vista superior alterna para a implementação anterior sem duplicar agentes, canvases ou perder rascunho da conversa. Dispositivo sem WebGL2 ou perda do contexto mantém a vista superior funcional.

As coordenadas lógicas são preservadas em `data-office-x/y`; o render 3D aplica o mapa espacial e projeta os mesmos botões acessíveis. O movimento nunca sobrescreve a posição projetada do rótulo. Perfil, status, observação, reuniões e execução continuam vindo dos mesmos transportes; nenhuma escrita, geração ou duração artificial foi adicionada. Clique/hover atravessam vidro; paredes opacas preservam oclusão. Nomes aparecem em foco/hover/seleção ou aproximação; a visão geral mantém indicadores compactos.

Render limitado a 30 fps, DPR máximo 1,5, sombras 1024, objetos estáticos instanciados e recursos compartilhados. Janela oculta e vista desativada interrompem o render. Desmontar remove listeners/frames, libera geometrias, materiais, texturas, mapas de sombra e contexto WebGL. A mudança de vista reutiliza o contexto.

## Validação

- Sintaxe de todos os módulos e suítes DOM existentes de movimento, reuniões, integração da call, Trabalho, contexto, mídia e gravação passaram.
- 72 cenários de câmera para vista anterior/interior ampliado/campus/interior deslocado, tamanhos de viewport e rotações; 5 casos reais de raycast, vidro e oclusão.
- 57 segmentos de trajetória, 5.216 amostras físicas e 17 paredes conferidos. Pessoas não são ampliadas junto com as distâncias. Construção/descarte da sede e dez atores passaram em Three real sem GPU.
- Navegador fixture com transporte real sobre dados nativos fictícios: WebGL2 renderizou o exterior e os ambientes; arraste e scroll mudaram a câmera; Escritório mudou o enquadramento; clique no personagem abriu perfil e conversa; alternância 3D/2D preservou o rascunho, dez atores e um canvas. Nenhuma mensagem de teste foi enviada.
- Viewport estreito observado 333 px CSS, sem overflow horizontal; botões ajustados para não se sobrepor. Override temporário de viewport removido. Warning de PCFSoftShadowMap removido usando PCFShadowMap, conforme a versão instalada.

O backend é byte a byte idêntico à versão Work que já passou 152 testes Python locais/Linux. Não houve migração nem nova credencial. A primeira abertura de uma nova aba pública encontrou login; a verificação visual autenticada da publicação depende de retomar a sessão do titular. Os assets servidos já são idênticos aos conferidos no navegador fixture.

## Operação e reversão

Apenas panel foi recriado. Office PID 2294720, controle PID 2027681, provedor João PID 2186704 e gateway Steve PID 2205554 permaneceram ativos com NRestarts 0 antes/depois. Não reiniciamos agentes nem interrompemos suas conversas/rotinas. O symlink da fonte foi atualizado após conferir que o backend não mudou.

Rollback em `/srv/doers/platform/rollback-before-office-3d-20261114`: compose, alvo do symlink e estados dos serviços. Imagem anterior preservada em `doers-platform:rollback-before-office-3d-20261114`. Restaurar compose/symlink e recriar somente panel; não restaurar banco, apagar histórico ou reiniciar gateway. O controle Vista superior também permite voltar à apresentação anterior dentro da própria versão.

Limite de validação: render/gestos foram conferidos em Chromium; o webview do aplicativo Mac não foi operado por estas ferramentas. O app carrega a mesma origem e pode ser atualizado com ⌘R; WebGL2 indisponível cai para a vista superior. Não foi criado novo instalador.

Imagens da prévia local (dados fictícios, sem mensagem enviada): `test-results/office-3d/campus-preview.jpg` e `test-results/office-3d/interior-preview.jpg`. A aba pública ficou aberta para o titular retomar o login; não foi declarada validação visual autenticada de produção.

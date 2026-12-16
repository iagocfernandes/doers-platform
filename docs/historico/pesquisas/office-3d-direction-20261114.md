# Escritório em perspectiva — direção de 14/11/2026

Pedido: aproximar o escritório da perspectiva da referência Grok Bot Office, com navegação pelo mouse. Feedback posterior: ampliar a planta e incluir sala do Steve/CEO, reunião, cafeteria, lounge e biblioteca. O conjunto é um único escritório conectado, com equipe em área compartilhada, sem criar uma sala individual por agente.

Novo feedback incorporado no mesmo ciclo: criar uma sede com exterior decorado, estacionamento, gramado e aplicação da marca Doers. A câmera passa a ter dois enquadramentos explícitos: sede inteira e interior do escritório. A placa usa a imagem oficial existente, com recorte UV das margens para preservar as letras, sem redesenhar a logo.

Escolha: Three.js0.187.0, MIT, empacotado localmente; câmera ortográfica com OrbitControls. Não importar a aplicação/backend de outro projeto. Godot é viável, mas seu export web e a ponte JavaScript adicionariam outra integração ao painel existente. A escolha se baseia no código atual em JS/CSS e na preservação das interações do produto, não em benchmark comparativo.

Referências consultadas: [Isometric Agent Office](https://github.com/hr1d0y/isometric-agent-office), [Agent Office](https://github.com/SaidislomSaidazimovv/agent-office), [Munizada Agent Office](https://github.com/Munizada/agent-office), [OrbitControls](https://threejs.org/docs/pages/OrbitControls), [export web Godot](https://docs.godotengine.org/en/stable/tutorials/export/exporting_for_web.html). Repositórios usados como referências; a geometria e os personagens da Doers são procedurais originais. Não foram copiados assets/execuções desses projetos. Licença da dependência em dist/vendor/THREE-LICENSE.txt.

Interações: arrastar para deslocar, scroll para aproximar/afastar, botão direito para girar, Ajustar para reenquadrar; clique em pessoa abre o perfil real. Dock, conversas, documentos e reuniões mantêm seus fluxos. Nomes ficam compactos na visão geral e aparecem em foco/hover/seleção/aproximação. Vista superior preservada como alternativa e fallback.

O motor 3D lê as mesmas coordenadas e estados do escritório. Ele não cria execuções, não altera duração do trabalho, não dispara ferramentas e não transfere contexto entre clientes. A movimentação continua sendo ambientação sobre observações reais.

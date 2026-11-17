# Ícones locais de integrações

Os ícones de marcas em `dist/assets/integrations/` vêm do pacote
[Simple Icons 11.15.0](https://www.npmjs.com/package/simple-icons/v/11.15.0),
[fonte](https://github.com/simple-icons/simple-icons/tree/11.15.0/icons),
licenciado sob [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/).
Marcas continuam sujeitas aos direitos dos seus titulares. `api.svg` e `mcp.svg`
são desenhos originais deste projeto; representam categorias genéricas.

`renderIntegrationBrand(item)` usa somente IDs mapeados localmente e retorna
uma imagem com texto alternativo fixo; desconhecidos usam API, ou MCP quando
`kind` é `mcp`. A classe `integration-brand` tem tamanho sugerido de 32 × 32 px.
Nenhum campo recebido define o caminho do arquivo ou o conteúdo SVG.

# Pesquisa de editor de personagens — 14/11/2026

## Decisão de implementação

Manter os atores low-poly do escritório e seu renderer Three.js. A interface de guarda-roupa é código original do Doers, inspirado no padrão de interação do CharacterStudio: categorias visuais, seleção de peças, cores e randomização. Nenhum código, modelo 3D, textura ou outro asset dos projetos pesquisados foi copiado ou instalado.

A prévia 3D usa a mesma construção de personagem do escritório. O botão Randomizar altera apenas o rascunho da aparência, sem salvar automaticamente nem modificar nome, função, SOUL, integrações ou histórico. A persistência continua explícita em Salvar alterações.

## Projetos comparados

Stars verificadas pela API pública do GitHub em 14/11/2026; os números podem mudar.

| Projeto | Stars | Código | Arte e adequação |
| --- | ---: | --- | --- |
| [M3-org/CharacterStudio](https://github.com/M3-org/CharacterStudio) | 383 | MIT | Editor Three.js para glTF/VRM, roupa modular, cor e randomização. Melhor referência de interação 3D. Reutilizar personagens completos exigiria adaptar rig, animações e carregamento. |
| [dicebear/dicebear](https://github.com/dicebear/dicebear) | 10.084 | MIT | Geração SVG local e determinística. [Open Peeps](https://www.dicebear.com/styles/open-peeps/) é CC0. Adequado a retratos; não substitui a geometria/roupa dos atores 3D do escritório. |
| [LiberatedPixelCup/Universal-LPC-Spritesheet-Character-Generator](https://github.com/LiberatedPixelCup/Universal-LPC-Spritesheet-Character-Generator) | 2.012 | GPL-3.0 | Guarda-roupa 2D extenso. Arte com licenças CC0, CC-BY, CC-BY-SA, OGA-BY e GPL por peça, documentadas em CREDITS.csv. Exigiria adaptação visual e cumprimento das licenças específicas; não foi reutilizado. |

### Evidências primárias

- [API CharacterStudio](https://api.github.com/repos/M3-org/CharacterStudio), [LICENSE](https://github.com/M3-org/CharacterStudio/blob/main/LICENSE), [README](https://github.com/M3-org/CharacterStudio/blob/main/README.md), [CharacterManager](https://github.com/M3-org/CharacterStudio/blob/main/src/library/characterManager.js).
- O próprio CharacterStudio separa programa e pacotes de assets. As APIs de [loot-assets](https://api.github.com/repos/M3-org/loot-assets) e [character-assets](https://api.github.com/repos/memelotsqui/character-assets) retornaram `license: null`. O MIT do editor não deve ser presumido como licença desses modelos. Não foram reutilizados.
- [API DiceBear](https://api.github.com/repos/dicebear/dicebear), [MIT LICENSE](https://github.com/dicebear/dicebear/blob/11.x/LICENSE), [licença CC0 de Open Peeps](https://www.dicebear.com/styles/open-peeps/), [documentação de geração determinística](https://www.dicebear.com/understand/how-avatars-are-made/).
- [API Universal LPC](https://api.github.com/repos/LiberatedPixelCup/Universal-LPC-Spritesheet-Character-Generator), [licenças de arte e créditos](https://github.com/LiberatedPixelCup/Universal-LPC-Spritesheet-Character-Generator#licensing-and-attribution-credits), [CREDITS.csv](https://github.com/LiberatedPixelCup/Universal-LPC-Spritesheet-Character-Generator/blob/master/CREDITS.csv).

## Referência visual adicional

[wass08/r3f-ultimate-character-configurator](https://github.com/wass08/r3f-ultimate-character-configurator): 140 stars verificadas pela [API](https://api.github.com/repos/wass08/r3f-ultimate-character-configurator). Não há licença declarada (`license: null`); por isso nenhum código ou asset foi copiado.

## X/Twitter e privacidade

Foram feitas buscas por publicações dos autores e tentativas de abrir os perfis oficiais [M3](https://x.com/m3org) e [Wawa Sensei](https://x.com/wawasensei). O acesso direto retornou HTTP 403. Nenhuma publicação do X foi apresentada como evidência verificada; as conclusões usam os repositórios e documentação primária acima.

A implementação do Doers usa geometrias e cores locais. Não envia foto, nome, SOUL, configuração ou referência de agente para serviço de avatar remoto.

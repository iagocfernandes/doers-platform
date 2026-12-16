# Editor de personagens e catálogo de aparência

## Problema observado

A mecha frontal antiga era um bloco assimétrico escolhido pelo índice do agente. Sua geometria invadia a área de uma lente, criando o aspecto de cabelo solto no rosto. Os óculos usavam caixas opacas inteiras. As miniaturas arredondadas em 2D também divergiam da silhueta 3D, e o formulário exigia rolagem longa.

## Comportamento implementado

- Cabelo ajustado ao crânio; rosto e olhos livres. Penteado explícito não muda com a posição no catálogo. Armação de óculos aberta, com ponte e hastes.
- Prévia usa o mesmo `createOfficeActor` do escritório. Giro direto pelo mouse/toque e botões de frente, costas, detalhe e restauração de vista. Renderização sob demanda; fallback SVG e descarte de recursos ao sair.
- Categorias Roupa, Cabelo e Rosto. Miniaturas e cores acompanham o rascunho. Randomizar, restaurar e salvar continuam sendo operações separadas. Não há salvamento automático ou alteração de outros perfis.
- 7 roupas: camiseta, social, moletom, polo, jaqueta, colete e macacão.
- 7 opções de cabelo: curto, comprido, sem cabelo, cacheado, chanel, rabo de cavalo e moicano.
- 4 acessórios: nenhum, óculos, óculos escuros e fones.
- Cabeça: sem chapéu, boné e gorro. Barba: nenhuma, por fazer, curta e cheia.
- Cabeça e barba são independentes do acessório: boné + óculos + barba é uma combinação válida. Chapéu acompanha a cor da roupa; barba acompanha a cor do cabelo. O formulário informa essa relação.

## Contrato e compatibilidade

Os campos existentes permanecem: `skin`, `hair`, `shirt`, `pants`, `hairstyle`, `accessory`, `outfit`. Novos campos opcionais `headwear` e `beard` assumem `none`. Registros antigos continuam válidos e não são regravados ao abrir a página. O catálogo é local e allowlisted; não aceita URL de modelo, caminho, HTML ou comandos. Backend e frontend compartilham as mesmas opções, verificadas por comparação direta dos enums, dos dez defaults e de um payload combinado.

A aparência fica no JSON do perfil da plataforma. Não exige migração SQL, troca de provedor ou reinício do gateway Hermes. A publicação precisa atualizar o broker de controles antes da nova interface para que o salvamento aceite o catálogo ampliado. Não restaurar a base SQLite sobre alterações novas no rollback.

## Verificação

`check-agent-appearance.mjs` cobre diferença real entre geometrias, face livre, olhos visíveis, continuidade, combinação de chapéus/fones e descarte de materiais. `check-agent-editor-ui.mjs` cobre rascunhos, atualização passiva, conflitos, permissões, seleção combinada, randomização e salvar explicitamente. A fixture de navegador usa dados sintéticos e não deve ser exposta como configuração de agentes reais.

A revisão visual cobre desktop e larguras de 320/390 px; a interação em teclado físico móvel ainda exige verificação no dispositivo. Produção, imagem e serviços devem ter readback independente antes de declarar a publicação concluída.

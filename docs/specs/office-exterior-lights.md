# Luzes externas do Office · 17/11/2026

Implementação em branch isolada, base `2d6e254`. Sem merge, deploy, backend ou execuções reais de agentes.

Os cinco balizadores existentes agora emitem luz quente localizada na calçada e no acesso. Dois postes low-poly de 2,38 m delimitam as vagas, junto à faixa de circulação. Os pontos de luz coincidem com os difusores visíveis. A curva de iluminação interna já existente controla intensidade e emissão: apagadas às 10h–14h, acendimento gradual no entardecer, intensidade máxima à noite. O horário continua automático em Brasília, sem novos controles.

## Orçamento e ciclo de vida

- Sete PointLights externas: cinco balizadores de alcance 3,8 e intensidade máxima 4; dois postes de alcance 7,5 e intensidade máxima 26; decaimento quadrático. Total: dez PointLights contando as três interiores existentes.
- Zero novos mapas de sombra, texturas, timers ou loops. Preservados o único mapa solar de 1024², atualização de sombras de até 2 Hz, atualização da luz de até 10 Hz e suspensão com documento oculto.
- Luzes ficam alocadas de dia com intensidade zero para evitar recompilar shaders no entardecer. Há custo adicional de luzes no shader também de dia; não foi medido desempenho em aparelho físico.
- Geometria externa continua instanciada. Material dos difusores pertence a cada campus, sem afetar outra montagem. Descarte idempotente libera as sete luzes e o material.
- `prefers-reduced-motion` aplica o horário sem interpolação adicional; modo normal utiliza a suavização existente.

## Comprovado localmente

| Verificação | Resultado |
| --- | --- |
| Bundles, `npm run check`, `check:office-time` | Passaram |
| `npm run check:office3d` | 72 cenários de câmera; 57 segmentos/5.216 amostras de circulação; seleção; três novos testes de luzes |
| `npm run test:office-time` | 22 testes passaram |
| DOM do CI, contexto e aparência | 32 comandos DOM + 2 checks passaram |
| Python 3.12.13 | 437 testes executados, OK, 1 ignorado (Hermes native YAML depende da imagem runtime) |
| Browser de luzes | 12 capturas: desktop 1440×900 e celular 390×844; 14h, 18h30 e 0h; movimento normal/reduzido; uniforms GPU, câmera, vista 2D/3D e remontagem |
| Browser de horário automático | UTC e Tóquio, desktop/celular; horário de Brasília, preferências antigas ignoradas, seleção e remontagem |

Node local: 22.22.3; CI usa Node 24. Browser: Playwright 1.56.1/Chromium 141 com SwiftShader. Todos os dados são sintéticos. Nenhuma requisição externa ou erro de página nos testes browser. A inspeção visual confirma luz localizada, preservando o estilo e o enquadramento existentes. Testes de viewport móvel não equivalem a GPU de celular físico.

## Evidências

[Relatório browser das luzes](../historico/evidencias/office-exterior-lights/browser-results.json) · [Relatório de horário automático](../historico/evidencias/office-exterior-lights/automatic-browser-results.json)

| Desktop · dia | Desktop · meia-noite |
| --- | --- |
| ![Desktop de dia](../historico/evidencias/office-exterior-lights/desktop-day.png) | ![Desktop à meia-noite](../historico/evidencias/office-exterior-lights/desktop-night.png) |

| Celular · dia | Celular · meia-noite |
| --- | --- |
| ![Celular de dia](../historico/evidencias/office-exterior-lights/mobile-day.png) | ![Celular à meia-noite](../historico/evidencias/office-exterior-lights/mobile-night.png) |

## Reproduzir o browser

Instale Playwright 1.56.1 em `.local/qa` e seu Chromium, ou informe `OFFICE_PLAYWRIGHT_MODULE`. Em dois terminais:

```sh
OFFICE_FIXTURE_PORT=4207 python3 scripts/serve-office-time-fixture.py
```

```sh
node tests/office-exterior-lights.browser.mjs
OFFICE_PLAYWRIGHT_MODULE=../.local/qa/node_modules/playwright/index.mjs OFFICE_FIXTURE_URL=http://127.0.0.1:4207/ node tests/office-time.browser.mjs
```

Capturas completas e logs locais: `test-results/exterior-lights/`. O novo teste unitário faz parte de `check:office3d` e portanto do CI existente. O browser é executado separadamente.

Integração e eventual publicação ficam no chat original, junto à mudança paralela de revisão de tarefas.

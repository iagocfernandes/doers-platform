# Iluminação por horário do Office

## Comportamento

O modo inicial é **Automático (Brasília)**. A hora civil é convertida do instante atual para `America/Sao_Paulo` por `Intl.DateTimeFormat`, `formatToParts` e ciclo `h23`. Não depende do fuso configurado no sistema/navegador e não fixa UTC−3 no código. Não consulta localização, IP ou APIs externas.

A implementação fornece manhã, dia, entardecer e noite com transições de luz suaves, sol/ambiente/fundo e luzes internas quentes à noite. É ambientação visual aproximada, não simulação astronômica ou sinal de trabalho de um agente. Não altera o tema da interface, permissões, dados ou rotinas.

O ciclo automático é o único comportamento público. Não há painel, seletor, horário ou textos de iluminação na interface. Preferências antigas de Dia/Noite/Prévia em v1 ou v2 são ignoradas sem ler ou gravar localStorage, para que ninguém continue preso a uma simulação anterior. Na vista superior 2D, a iluminação original permanece, também sem painel.

Fuso por usuário é evolução futura. `officeHourAt` e o controlador já aceitam um parâmetro IANA sem dependência de renderização, mas esta entrega não cria seletor, cadastro ou detecção de fuso por usuário. Futuramente a zona do navegador pode ser sugerida e confirmada/corrigida pelo usuário, sem geolocalização.

## Arquitetura e reuso

- `dist/office-time-controller.js`: relógio/preferências sem Three, atualização automática a cada 30s e suspensão com aba oculta.
- `dist/office-time-controls.js`: adaptador sem interface que mantém a assinatura de montagem, força uso automático e não lê preferências antigas.
- `dist/office-day-night.js`: paleta cíclica contínua e compatibilidade dos exports anteriores; carregada na perspectiva lazy.
- `dist/office-lighting.js`: integra Color/MathUtils e luzes do Three existente, sem nova dependência runtime. Luzes internas não adicionam sombras.
- `dist/office-3d.js`: utiliza o loop existente; iluminação limitada a 10Hz, sombras até 2Hz, render até 30fps ou 10fps com movimento reduzido. Aba oculta pausa o render; destroy limpa luzes, timers/listeners e recursos. Cap de render não equivale a benchmark/cap de callbacks rAF.
- `dist/office-live.js` e `dist/office-3d.css`: integração pequena, preservando aparência individual, perfis canônicos e câmera.

Three 0.187.0, MIT, já era dependência da plataforma; licença preservada em `dist/vendor/THREE-LICENSE.txt`. Exemplos oficiais Sky e projeto Drei foram pesquisados, mas seu código não foi incorporado: a câmera ortográfica cutaway não exige um shader de horizonte. Ciclo/relógio/controles são integração própria sobre as primitivas existentes, não um plugin dia/noite pronto.

## Reproduzir

```sh
npm ci --ignore-scripts
npm run build
npm run build:office
npm run check
npm run check:office3d
npm run check:office-time
TZ=UTC npm run test:office-time
TZ=Asia/Tokyo npm run test:office-time
```

A suíte unitária também abre processos com TZ distintos e valida meia-noite, virada de ano, segundos, horário de verão histórico, storage, modos, migração, transições e teardown. Seguir AGENTS.md para os demais testes de backend/DOM/contexto/controle de aparência.

## Browser sintético

```sh
OFFICE_FIXTURE_PORT=4213 python3 scripts/serve-office-time-fixture.py
# Em outro terminal, Playwright instalado fora das dependências do produto:
OFFICE_FIXTURE_URL=http://127.0.0.1:4213/ OFFICE_EVIDENCE_DIR=/caminho/qa \
  OFFICE_PLAYWRIGHT_MODULE=/caminho/playwright/index.mjs node tests/office-time.browser.mjs
```

O runner também aceita `PLAYWRIGHT_BROWSERS_PATH`, `FONTCONFIG_FILE` e `LD_LIBRARY_PATH` conforme o host. `tests/office-brasilia.browser.mjs` cobre desktop/mobile × UTC/Tokyo com o mesmo instante e os mesmos valores efetivos de iluminação enviados ao WebGL. `tests/reviewed-dependency.browser.mjs` exercita carregamento lazy/falhas do vendor.

A fixture monta os módulos reais com dez perfis fictícios, sem backend/login/agentes ou tráfego externo. As capturas não são prova de interface autenticada em produção. A fixture não reproduz todo o shell/product.css; o acabamento global e Safari/iOS/WebKit nativo precisam de homologação própria. Software WebGL não é medição de GPU física. Erro exato de contexto WebGL provocado pelo cenário de fallback é marcado separadamente dos erros inesperados; falhas normais continuam reprovando a suíte.

## Publicação

Esta feature não cria pipeline nem autorização de deploy. A CI do repositório valida, mas não publica. Git push não atualiza o app da Hostinger. Seguir `CONTINUE-WITH-STEVE.md`, conferir diferenças entre repo e release publicada, usar operação/credencial restrita, healthcheck e rollback. Não copiar arquivos completos sobre produção ou publicar alterações não relacionadas sem revisão da release coerente.

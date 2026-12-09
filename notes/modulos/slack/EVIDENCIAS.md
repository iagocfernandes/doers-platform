# Evidências de paridade

**Coleta em 09/12/2026, America/Sao_Paulo.** O escopo inclui pacote instalado, bytes do CDN, páginas públicas e fontes locais da Doers. Foram preservadas evidências estáticas, documentação e testes com fixtures. O Slack autenticado, caches da conta e execução dos binários do aplicativo ficaram fora da coleta. As imagens públicas têm escala editorial. A consulta arquitetural de RLS usou o [changelog Supabase](https://supabase.com/changelog.md) e os guias de [RLS](https://supabase.com/docs/guides/database/postgres/row-level-security) e [Data API](https://supabase.com/docs/guides/api/securing-your-api).

## Desktop e REA

| ID | Alvo | SHA-256 do alvo | Evidence REA 6.9.0 |
| --- | --- | --- | --- |
| R01 | `/Applications/Slack.app/Contents/Resources/app.asar`, Slack 4.50.128, build 450000128, commit do manifesto `3cb4570`, 23.402 bytes | `a1bcece4e346e5042f3343cbd3345543158b8941b912bf9b7be10fb1e657de68` | Principal `ev_b3b7f8c76a0c3bc3dc0cb6b7abe33fd36582a6844e10fc2a5856d99f854ea1c5` [bundle](artefatos/rea/desktop.bundle.json). Resumo `ev_575816ce1f90657b7eba8e2ed426540a42cfcaff666a9474350f23b9cf8dc3f3` [JSON](artefatos/rea/desktop.summary.json) |
| R02 | `/Applications/Slack.app/Contents/Resources/app-arm64.asar`, mesma instalação arm64, 9,9 MiB | `14947ecca05ea1357ca0359d8dad1189dbd2cd4036eb88d7dbeedbecccd31d61` | `ev_26b63937c9c81f63141d947538545a01722d43a2cbd55034a16c1b63b01209b0` [evidência parcial no envelope do timeout](artefatos/rea/desktop-arm64.summary.json) |
| R03 | Árvore `artefatos/cdn` inventariada pelo REA, com seleção de três arquivos JS | `5335ef142c73c0ae880c2219bba9a165005b8fb2fb4a08445dfb1803b545700c` | Principal `ev_c1da4ed63212f90e96adcd835567c850547fc1ae79aa0a7d34f944e2bb54a909` [bundle](artefatos/rea/web.bundle.json). Resumo `ev_6f63c77eee19bdc8896fee1a7913fa5d53fac7547896067bb8bc1835c5513696` [JSON](artefatos/rea/web.summary.json) |
| R04 | Mesmo ASAR de R01, nova execução com Node 24.24.0 portátil | `a1bcece4e346e5042f3343cbd3345543158b8941b912bf9b7be10fb1e657de68` | Mesmo Evidence `ev_b3b7f8c76a0c3bc3dc0cb6b7abe33fd36582a6844e10fc2a5856d99f854ea1c5` [bundle](artefatos/rea/desktop-revisao.bundle.json), [resumo](artefatos/rea/desktop-revisao.summary.json) |
| R05 | Árvore R03 com seleção só de `client-boot.79a40abaf9498b8a.min.js` | `5335ef142c73c0ae880c2219bba9a165005b8fb2fb4a08445dfb1803b545700c` | Principal `ev_8e0dfe005b0df0e696b653712fd62e6d0ac4417843a60826fbba7c4f67eeaf4f` [bundle](artefatos/rea/web-boot-revisao.bundle.json). Resumo `ev_0a704fc26437aff982c4b5ec4bda10826f9dd259bab6b9a13bc456d295808d22` [JSON](artefatos/rea/web-boot-revisao.summary.json) |

- **R01.** `index.js` e `package.json` são os únicos arquivos do ASAR. O REA analisou uma fonte JS, encontrou oito fatos e 59 incógnitas semânticas. A entrada seleciona `app-arm64.asar` ou `app-x64.asar` e carrega o arquivo adjacente. Zero BrowserWindows diz respeito ao lançador.
- **R02.** Seleção de manifesto, boot, main e preload em 787 arquivos relevantes. Uma fonte JS projetada, 104 findings e 68 módulos. O timeout de 95 s ocorreu em main e deixou main e preload sem projeção REA completa. Oito contradições de integridade em membros nativos foram retidas como conteúdo não confiável. Leitura direta de `dist/main.bundle.cjs` localizou a URL inicial `https://app.slack.com/ssb/first` no byte 76.124, criação de BrowserWindow perto de 132.416 e chamadas `loadURL` em 133.108 e 516.784. A última pertence a boot com alvo calculado. Isso sustenta o shell Electron com navegação web e componentes locais, incluindo autenticação e configuração. A rota final de sessão e o comportamento do renderer ficam sem verificação dinâmica. [Slack Engineering sobre o CDN](https://slack.engineering/traffic-101-packets-mostly-flow/)
- **R03.** Seleção de `client-boot.79a40…`, `webpack.manifest.9d5273…` e `TS.web.4f265…`. Das 14 fontes JS inventariadas, três passaram pelo parser, nenhuma falhou e 11 ficaram fora do recorte. Foram recuperados 3.235 módulos e 19.195 findings. Grafo semântico parcial por limites e fontes omitidas. O inventário automático trouxe `/signin` e `/developer-program/join`, ambas de baixa confiança. As rotas da UI abaixo são leituras dirigidas em contexto no JS.
- **R04–R05.** Reexecução estática na revisão. Evidência do desktop repete dois arquivos, uma fonte JS e oito achados. No CDN, o boot foi a única fonte analisada entre 14 inventariadas, com 3.234 módulos e 19.185 achados. Ambos gravaram resumo e bundle antes do erro de limpeza `spawn EPERM`. Validei os IDs dos JSON e confirmei que os dois processos informados já haviam terminado. A revisão anterior registrou limite de heap de 1.900 MiB para o chunk compartilhado, Evidence parcial `ev_4db610fef027a9b0da11350f78eb2ca48cef572e7e43f784f6fd5c294a893783`, com zero fontes projetadas. Os offsets desse chunk vêm da leitura direta do arquivo. [Revisão anterior](REVISAO-01.md#escopo-verificado)
- **Execução do REA.** Node 22.22.3 rejeitado pelo requisito de engine. Usei Node 24.24.0 arm64 portátil, tarball SHA-256 `a729e07b7a04780eaf657544ab0a6d6c25a64a06f835cbc4caf50d9fe4126e14`, conferido no manifesto oficial. Em R01 e R03, o CLI gravou bundle e resumo antes de sair com `ProviderCleanupError`, pois a inspeção de processos recebeu `spawn EPERM`. A escalada para recuperação de R01 foi rejeitada com `approval request failed`. Os JSON gravados antes da limpeza foram lidos e validados. R02 preserva a evidência parcial do timeout. [Checksums oficiais do Node](https://nodejs.org/dist/v24.24.0/SHASUMS256.txt)

## Artefatos públicos

**E01.** A entrada web anônima forneceu 19 referências JS/CSS da família `bv1-13`. São assets da página pública, inclusive design system legado. O HTML temporário não ficou na entrega. Uma visita anônima ao signin e um boot antigo do CDN retornaram 403 no curl. [Entrada pública do cliente](https://app.slack.com/client)

**C01/J01.** O CSS principal é da geração gantry `1771000051`. O boot e o chunk compartilhado JS são da geração `1793171853`. Os locais exatos foram publicados em registros públicos da Mozilla. Foram feitas requisições apenas aos assets, sem cookies. Os dois JS retornaram Brotli e foram decodificados com Node antes da análise e do hash. Os snapshots são de versões distintas e a coleta não determina a versão deferida a um workspace atual. [Registro público do CSS](https://bugzilla.mozilla.org/show_bug.cgi?id=2016775), [registro público do JS](https://bugzilla.mozilla.org/show_bug.cgi?id=2086778)

**C02.** `legacy-style-libs-lato-2-compressed…` e `application…` complementam a leitura da entrada anônima. Medidas e variantes do cliente vêm de C01, com regra e coluna indicadas em [UX](UX.md#medidas-e-tokens). A variante ativa em cada SO, plano, flag ou viewport permanece desconhecida.

**C03.** Duas ilustrações públicas 1920×1080 mostram cabeçalho/abas, linha do tempo e reações, e organização de composer e ações de mensagem. As ilustrações foram inspecionadas. A escala é editorial. Os valores da Doers vêm da tabela de UX. [Guia de início do Slack](https://slack.com/help/articles/360059928654-How-to-use-Slack--your-quick-start-guide), [imagem de canal local](artefatos/ajuda/canal-publicado.png), [imagem de composer local](artefatos/ajuda/composer-publicado.png)

Os arquivos baixados estão em `artefatos/cdn/` e `artefatos/ajuda/`. Da raiz da especificação, `shasum -a 256 -c artefatos/SHA256SUMS` verifica esses bytes e os JSON/saídas retidos.

| Arquivo e URL de origem | Versão ou família | Bytes | SHA-256 |
| --- | --- | ---: | --- |
| [canal-publicado.png](https://slack.zendesk.com/hc/article_attachments/34911020115091) | C03 · Ajuda | 65624 | `534861abb8726c0ea9411724d6e23e43500aa9a0c3669aa398043b5b9a41f29c` |
| [composer-publicado.png](https://slack.zendesk.com/hc/article_attachments/32815380873619) | C03 · Ajuda | 79712 | `df8172b319a8af33ab9c3a20fb38b5b6cab1246a9172400a5772b4ca91209a49` |
| [TS.web.4f265a4a76952bf8.min.js](https://a.slack-edge.com/bv1-13/TS.web.4f265a4a76952bf8.min.js) | E01 · bv1-13 | 10449 | `58f6ff69a4040572d412e3093daac4ec2f0ba13079824ed1abc815e5406dcc89` |
| [application.3aefc6d764ec8b36.min.css](https://a.slack-edge.com/bv1-13/application.3aefc6d764ec8b36.min.css) | E01 · bv1-13 | 471672 | `30429c16b0e3dc966a0f3771763b03f4e216a3a6718d03c196a5a4f45d5ba860` |
| [application.9a33db065486f881.min.js](https://a.slack-edge.com/bv1-13/application.9a33db065486f881.min.js) | E01 · bv1-13 | 4955838 | `c49687975ac895276b373402b116c899c6153ea144d0f9a40a10b1a6d4166982` |
| [client-boot-styles.120db23f89526ef2b143.min.css](https://a.slack-edge.com/bv1-13-br/client-boot-styles.120db23f89526ef2b143.min.css?cacheKey=gantry-1771000051) | C01 · gantry 1771000051 | 4202228 | `e8df51bb10658cd2cc4ef8f6b684ffbf8c6409b680cea4e16b16d277a001d0c1` |
| [client-boot.79a40abaf9498b8a.min.js](https://a.slack-edge.com/bv1-13-br/client-boot.79a40abaf9498b8a.min.js?cacheKey=gantry-1793171853) | J01 · gantry 1793171853 | 7192828 | `fb44190fbcf3305050dfe27ded090047e6eb210d475d39224d8a6b78cfd0c5ed` |
| [footer.66e7e59f3d7a47fe.min.js](https://a.slack-edge.com/bv1-13/footer.66e7e59f3d7a47fe.min.js) | E01 · bv1-13 | 653 | `84cd245e26997f6f4803fd5ac8468ff668ca657450171be330c40f1b19b772bc` |
| [gantry-v2-async-client-boot-shared.b1c6adfffd3a0fdb.min.js](https://a.slack-edge.com/bv1-13-br/gantry-v2-async-client-boot-shared.b1c6adfffd3a0fdb.min.js?cacheKey=gantry-1793171853) | J01 · gantry 1793171853 | 15752981 | `ae65e5b9c192a099e8fdc15d97f324fcb9a538e1633f4b13844003097beb8aa4` |
| [legacy-style-deprecate.69f2b1358b65a9a1.min.css](https://a.slack-edge.com/bv1-13/legacy-style-deprecate.69f2b1358b65a9a1.min.css) | E01 · bv1-13 | 5621 | `5245c16f169dbb4c8a45618c9b7f419af8dd267c3761af939c549294d26621c7` |
| [legacy-style-libs-lato-2-compressed.f97f6fd36fc9636d.min.css](https://a.slack-edge.com/bv1-13/legacy-style-libs-lato-2-compressed.f97f6fd36fc9636d.min.css) | E01 · bv1-13 | 2193 | `9d2b00047d43b1a596896661576bd9ba9038bff85955a44afce9b12b21fc2f55` |
| [legacy-style-sticky-nav.b1a468dcd804f5e2.min.css](https://a.slack-edge.com/bv1-13/legacy-style-sticky-nav.b1a468dcd804f5e2.min.css) | E01 · bv1-13 | 11599 | `9db4e84c19306a9e433a403cd8a44bcc7ed7cb068d6363bb2f651ab781955e30` |
| [modern.vendor.53b5c7b037eba94a.min.js](https://a.slack-edge.com/bv1-13/modern.vendor.53b5c7b037eba94a.min.js) | E01 · bv1-13 | 31556859 | `277d3c9609d6e92995a28bc69a3b120db5e9815441d11b64b208619395763f51` |
| [modern.vendor.9eca50ff3ec0a93d.min.css](https://a.slack-edge.com/bv1-13/modern.vendor.9eca50ff3ec0a93d.min.css) | E01 · bv1-13 | 2560976 | `6b982f9646899eeaccbc870f7b9b67a156ce30fdc8f7e3a0d9d1f83bff8bed7a` |
| [rollup-core_required_libs.87b482c4f808da2c.min.js](https://a.slack-edge.com/bv1-13/rollup-core_required_libs.87b482c4f808da2c.min.js) | E01 · bv1-13 | 3721520 | `2882ffd81f21f6fd84cbe8975ad14b537bd8355e1e27174d9fd6fb1721a41cb1` |
| [rollup-core_required_ts.3c1795b8a5cbb7d3.min.js](https://a.slack-edge.com/bv1-13/rollup-core_required_ts.3c1795b8a5cbb7d3.min.js) | E01 · bv1-13 | 38452 | `bb3354272ca22d180fe9b0bc05401a61dff9ef8f437feb66889aa77e6f44196a` |
| [rollup-core_web.30803c66e47d6705.min.js](https://a.slack-edge.com/bv1-13/rollup-core_web.30803c66e47d6705.min.js) | E01 · bv1-13 | 52006 | `3b5f807a4d7d0bd300c738352624041bf3e69cbe703c59f0f2401eb3ffc99f92` |
| [rollup-secondary_a_required.f721cb1f88c92766.min.js](https://a.slack-edge.com/bv1-13/rollup-secondary_a_required.f721cb1f88c92766.min.js) | E01 · bv1-13 | 141052 | `01d2fc57e7492073e0f47ee6c478edf5abf051a0ccb6555e5de6cea0c5511ff1` |
| [rollup-secondary_b_required.83e4120757b57b5d.min.js](https://a.slack-edge.com/bv1-13/rollup-secondary_b_required.83e4120757b57b5d.min.js) | E01 · bv1-13 | 796128 | `3192f3756f2b743367c314831403584fd96116406da6417c82ff55569145e52e` |
| [rollup-style-plastic.de864f2d07fea91a.min.css](https://a.slack-edge.com/bv1-13/rollup-style-plastic.de864f2d07fea91a.min.css) | E01 · bv1-13 | 329056 | `20632929c5e5238812271510cbe993e2d4645baf34a2bbc440e969e0703fe33d` |
| [rollup-style-slack-kit-helpers.0d06400e9baf06b0.min.css](https://a.slack-edge.com/bv1-13/rollup-style-slack-kit-helpers.0d06400e9baf06b0.min.css) | E01 · bv1-13 | 18113 | `a4efa370045b195cdb328f36a822b2cff63d60b1d5f5ed1c3ab2f358a60d5c72` |
| [rollup-style-slack-kit-legacy-adapters.726b7ad55e1a157c.min.css](https://a.slack-edge.com/bv1-13/rollup-style-slack-kit-legacy-adapters.726b7ad55e1a157c.min.css) | E01 · bv1-13 | 29944 | `def68e0ff30d664ff26c29797f89711bf4ab5a6768639cdaea92e4c4334832c9` |
| [signals.fd2b6169bd87816c.min.js](https://a.slack-edge.com/bv1-13/signals.fd2b6169bd87816c.min.js) | E01 · bv1-13 | 3644 | `c66b8f94f9736eb4d45c0930ddd6d183198ce76639a7c3b6663111781e0e2192` |
| [sticky_nav.156cc867165739a5.min.js](https://a.slack-edge.com/bv1-13/sticky_nav.156cc867165739a5.min.js) | E01 · bv1-13 | 1512 | `8955ffff978bb7c8d7d5d2345d4e0a7d1c35c95dfa63ca65e6e20ab13538b6bf` |
| [webpack.manifest.9d5273c3350e86eb.min.js](https://a.slack-edge.com/bv1-13/webpack.manifest.9d5273c3350e86eb.min.js) | E01 · bv1-13 | 116571 | `14795d9c76a69575f8aabbcd4e64ae39ba9b51828d554254089ccea8698ad048` |

## Componentes, rotas e eventos

Offsets JS em bytes a partir de zero. As coordenadas CSS são as do parser tinycss2 1.4.0, com linha e coluna indicadas na UX.

| Pergunta | Localização e observação | Limite |
| --- | --- | --- |
| Regiões | C01 contém `.p-ia4_top_nav`, `.p-channel_sidebar`, `.p-view_header`, `.p-threads_flexpane`, `.p-activity_ia4_page__item`, `.p-workspace__secondary_view` | Seletores identificam famílias estilizadas e suas dimensões. A variante efetivamente exibida depende do cliente |
| Mensagem e composer | C01 contém `.c-message_kit__message`, `.c-message_kit__gutter`, `.c-texty_input`, `.c-texty_autocomplete`, `.c-reaction`, `.c-virtual_list__item`. Chunk compartilhado contém `c-message_kit` em 2.761.038 e `c-texty_input` em 11.981.725 | Pistas de componentes, sem nomes de classes React garantidos |
| Threads e Atividade | J01 boot, 5.714.210 e 5.714.240, contém `/:entityId/thread/:threadId` e `/:entityId/thread/:threadId/:replyTs`. Em 5.715.427, `/:entityId/activity` e variantes | Rotas relativas em mapa estático. Não se testou a navegação autenticada |
| Permalink e teclado | Boot, 4.536.704, helper de permalink com `/archives/` e timestamp. `quick_switcher` em 4.801.886. Chunk, `keydown` em 893.786 e `keyboard_shortcuts` em 2.475.747 | Literais de rota e tecla corroborados pelo guia A01/H16. A tabela por SO depende de H16 |
| Modelo de mensagem | Boot, `thread_ts` 1.312.616, `client_msg_id` 2.452.771, `conversations.history` 1.903.302, `conversations.replies` 1.905.904. Chunk, `reply_users` 4.841.231 e `latest_reply` 1.187.297 | Evidencia referências de raiz, estado e paginação da API pública. Persistência interna e garantias de envio não são observadas |
| Eventos | Boot, `channel_marked` 2.314.948, `presence_change` 2.315.174, `user_typing` 2.315.253. Chunk, `reaction_added` 2.276.716, `message_changed` 4.342.298 e `message_deleted` 4.347.477 | Vocabulário estático sem garantia de entrega, TTL ou ordenação |
| Preferências | Boot, `drafts` 652.077 e `saved_items` 1.940.966, junto com H04 e H09 | Rascunhos e salvos são conceitos separados. Os literais não definem sincronização nem níveis de assinatura |
| Abas e pastas | Boot, `channel_folder` em 2.442.414. Chunk compartilhado, `channel_folder` em 3.083.724 e `RemoveFileTabConfirmationModal` em 6.454.555 | Pistas de pasta e modal de retirada. Reordenação, ocultação, visibilidade e concessão são documentadas em H05 |
| Conexão externa | Boot, `is_ext_shared` em 4.406.598 e `ExternalDmInvite` em 5.862.577 associado a `external_invite` em 5.862.601 | Marcadores separados para conversa compartilhada e convite de DM. Escopo ACL e experiência de aceite vêm da ajuda |
| Variantes e breakpoints | C01 `1:3829672` altura 40 da barra IA4, `1:3833017` campo 28, `1:4181134` busca sem max-width até 1440, `1:92248` botões speedbump até 640, `1:4183070` lateral flutuante do workspace | São regras de CSS. A grade e a animação de thread Doers são decisões de design. As capturas editoriais C03 mostram a organização visual |

## Conferência dirigida da revisão 02

**Reuso de REA, não nova execução do Slack.** Os bundles R04/R05 foram lidos integralmente como JSON e seus IDs principais comparados ao `parent_evidence_id` dos resumos. O CLI REA 6.9.0 executou `inspect-evidence-bundle` sobre R05 com filtro pelo ID exato: um registro completo, zero links ausentes. Não houve nova análise integral: a seleção do boot já coincide com o alvo. Os limites semânticos de R05 continuam válidos. O chunk compartilhado não tem projeção completa; suas observações abaixo são leitura estática comum, não Evidence REA novo. [Registro verificável](artefatos/verificacao/evidencias-revisao-02.json)

| Questão da revisão | Evidência reconferida | Classificação e limite |
| --- | --- | --- |
| 9 · A fazer/Salvos | J01 boot: `LATER_PAGE_OPENED` byte 3.464.598, `SAVED_PAGE_OPENED` 3.464.636; H21 | Literais coexistentes. A variante escolhida vem da documentação de outubro de 2026; não se inferiu rollout por workspace |
| 10 · visão dividida/Foco | J01 boot: `open_in_split_view` 913.229 e `focus_mode_status` 3.751.522; H22 | Presença estática; duração, superfícies e status vêm da ajuda |
| 11 · triagem e notificações | J01 compartilhado: `mark_all_as_read` 2.425.018 e `follow_every_thread` 8.022.770; H23 | Nomes candidatos. Semântica de lote/ACL/transação da Doers é contrato de produto |
| 12 · abas | J01 boot: `channel_folder` 2.442.414; compartilhado: `RemoveFileTabConfirmationModal` 6.454.555; H24 | Presença de pasta/modal; criação automática e exceção de participantes são documentadas |
| 13 · IA/workflow | J01 compartilhado: `openAiMessageTranslationsSettingsModal` 3.405.149; boot: `workflow_trigger` 5.261.519; H25 | Literais não provam autorização nem execução. Gatilho manual de atualização de Lista existe; o gerador de workflows por IA exclui Lista e webhook |
| 14 · teclado | H26 | Declaração pública por ambiente. Atalhos e restauração Doers continuam critérios de fixture, sem prova autenticada do Slack |
| 15 · medidas | C01, seletores abaixo | Declarações estáticas de variantes diferentes; não são medições de tela renderizada |

Coordenadas C01 em linha 1, coluna inicial de selector a partir de 1; conferidas diretamente no texto UTF-8 preservado. Não combinar os placeholders como se fossem um único layout ativo.

| Superfície e variante | Selector completo | Coluna | Declaração relevante |
| --- | --- | ---: | --- |
| Lateral de placeholder IA4 | `.p-ia4_client_container_placeholder--sidebar` | 865 | largura 260 px; esquerda 70 px; topo 40 px; fundo 4 px |
| Barra de destinos de placeholder IA4 | `.p-ia4_client_container_placeholder--tab_rail` | 1.258 | largura 70 px; esquerda 60 px; topo 40 px; fundo 4 px |
| Atividade, cartão denso | `.p-activity_ia4_page__item.p-activity_ia4_page__item--card__dense` | 1.698.548 | altura 46 px; margem `0 12px`; padding `10px 10px 12px 12px` |
| Separador de thread genérico | `.p-thread_separator_row_generic .p-threads_flexpane__separator_line` | 2.090.421 | transição apenas de `box-shadow`, 160 ms, `cubic-bezier(.36,.19,.29,1)` |

A barra horizontal, a grade e o movimento de abertura da thread da Doers são decisões próprias. A regra de sombra do separador não mede o movimento de abertura do painel. Agrupamento em cinco minutos, acompanhamento a 96 px, desfazer lote em 10 s e política de atualização de Catch-up também são escolhas Doers sem sustentação quantitativa nestes artefatos.

## Documentação pública

| ID | O que sustenta | URLs |
| --- | --- | --- |
| H01 | Navegação, resize e filtros de sidebar, alternar workspace, personalizar abas e visão dividida | [Central](https://slack.com/help), [início](https://slack.com/help/articles/360059928654-How-to-use-Slack--your-quick-start-guide), [preferências da lateral](https://slack.com/help/articles/212596808-Adjust-your-sidebar-preferences), [visão dividida](https://slack.com/help/articles/47144721728275-Use-split-view-in-Slack) |
| H02 | Seções pessoais, mover e ordenar, compartilhar por plano | [Seções](https://slack.com/help/articles/360043207674-Organize-your-sidebar-with-custom-sections), [compartilhar seção](https://slack.com/help/articles/29873996048019-Share-sidebar-sections-in-Slack) |
| H03 | Criar público e privado, arquivar e restaurar. Exclusão física é capacidade da referência e fica fora do produto desta trilha | [Criar canal](https://slack.com/help/articles/201402297-Create-a-channel), [arquivar canal](https://slack.com/help/articles/213185307-Archive-or-delete-a-channel) |
| H04 | Composer, rascunhos, agendadas, enviadas, não lidas e Catch-up | [Enviar e ler](https://slack.com/help/articles/201457107-Send-and-read-messages-in-Slack), [formatação](https://slack.com/help/articles/202288908-Format-your-messages-in-Slack), [marcação](https://slack.com/help/articles/360039953113-Format-your-messages-in-Slack-with-markup) |
| H05 | Abas, organização de links e recursos em canais e diretas | [Abas](https://slack.com/help/articles/32562841868307-Add-and-manage-tabs-in-channels-and-direct-messages), [guia de canais](https://slack.com/help/articles/360058495654-Collaborate-effectively-in-channels) |
| H06 | Diretas de até nove, nome de grupo, inclusão com recorte de histórico e conversão a canal privado | [Diretas](https://slack.com/help/articles/212281468-Understand-direct-messages), [adicionar pessoas](https://slack.com/intl/en-gb/help/articles/1500002969782-Add-people-to-a-direct-message), [converter](https://slack.com/help/articles/217555437-Convert-a-group-direct-message-to-a-private-channel) |
| H07 | Responder, publicar também na conversa, acompanhar e receber avisos segundo tipo e participação | [Threads](https://slack.com/help/articles/115000769927-Use-threads-to-organize-discussions-) |
| H08 | Modificadores, tipos de resultado, prefixo e teclas de busca | [Busca](https://slack.com/help/articles/202528808-La-b%C3%BAsqueda-en-Slack-Search-in-Slack-) |
| H09 | Editar, excluir, encaminhar, agendar e salvar. “Later”, “To-dos” e “Saved” coexistem entre fases da documentação. A revisão 02 fixa a variante de outubro de 2026: A fazer separado de Salvos (H21) | [Editar/excluir](https://slack.com/help/articles/202395258-Edit-or-delete-messages), [encaminhar](https://slack.com/help/articles/203274767-Forward-messages-in-Slack), [salvar](https://slack.com/help/articles/360042650274-Save-messages-and-files-for-later), [lembretes](https://slack.com/help/articles/208423427-Set-a-reminder), [mudança de Later para To-dos](https://slack.com/help/articles/55757634348435-Later-is-now-To-dos) |
| H10 | Tipos de Atividade, filtros salvos, ação contextual, DND e meios de entrega | [Atividade](https://slack.com/help/articles/19693583638803-Get-your-work-done-from-the-Activity-view), [notificações](https://slack.com/help/articles/201355156-Configure-your-Slack-notifications) |
| H11 | Status manual, emoji, expiração e presença | [Status e disponibilidade](https://slack.com/help/articles/201864558-Set-your-Slack-status-and-availability) |
| H12 | Emoji, menções, grupos, upload e prévias | [Emoji](https://slack.com/help/articles/202931348-Use-emoji-and-reactions), [menções](https://slack.com/help/articles/205240127-Use-mentions-in-Slack), [grupos](https://slack.com/help/articles/212906697-Create-and-edit-user-groups), [arquivos](https://slack.com/help/articles/201330736-Add-files-to-Slack), [prévia de links](https://slack.com/help/articles/204399343-Share-links-and-set-preview-preferences) |
| H13 | Huddles, Canvas, Listas e diferenças por plano, sem confirmar rollout | [Huddles](https://slack.com/help/articles/4402059015315-Use-huddles-in-Slack), [Canvas](https://slack.com/help/articles/203950418-Use-a-canvas-in-Slack), [Listas](https://slack.com/help/articles/27452748828179-Use-lists-in-Slack), [planos](https://slack.com/help/articles/115003205446-Slack-plans-and-features-) |
| H14 | Apps, workflows, automação e mudanças de navegação | [Guia de início](https://slack.com/help/articles/360059928654-How-to-use-Slack--your-quick-start-guide), [automação recorrente](https://slack.com/help/articles/23814859584659-Automations--Schedule-recurring-messages-in-a-channel), [mudanças](https://slack.com/help/articles/115004846068-Slack-updates-and-changes), [changelog técnico](https://docs.slack.dev/changelog/) |
| H15 | Não lidas e a11y em desktop e mobile | [Não lidas](https://slack.com/help/articles/226410907-View-all-your-unread-messages), [acessibilidade](https://slack.com/help/articles/4455747966739-Accessibility-in-Slack), [changelog de acessibilidade](https://slack.com/help/articles/50668520513939-Accessibility-Changelog) |
| H16 | Todas as seções de atalhos, comandos de barra e escopo por plataforma | [Atalhos](https://slack.com/help/articles/201374536-Slack-keyboard-shortcuts), [guia de teclado](https://slack.com/help/articles/115003340723-Navigate-Slack-with-your-keyboard), [comandos](https://slack.com/help/articles/360057554553-Use-shortcuts-to-take-actions-in-Slack), [teclado em Canvas](https://slack.com/help/articles/15680435184531-Canvas-accessibility) |
| H17 | Capacidades por papel e plano | [Papéis](https://slack.com/help/articles/201314026-Permissions-by-role-in-Slack), [gestão de canais](https://slack.com/help/articles/360047512554-Use-channel-management-tools-Use-channel-management-tools) |
| H18 | Janela independente de conversa ou thread no desktop | [Janelas separadas](https://slack.com/help/articles/4403608802963-Open-separate-windows-in-Slack) |
| H19 | Detalhes comportamentais consultados na revisão. Abas e pastas em DM, Slack Connect, coletivas por público, triagem, desfazer desktop, itens pessoais e Huddle com permissão separada | [Abas e pastas](https://slack.com/help/articles/32562841868307-Add-and-manage-tabs-in-channels-and-direct-messages), [Conexões externas](https://slack.com/help/articles/115004151203-Slack-Connect-guide--work-with-external-organizations), [Coletivas](https://slack.com/help/articles/202009646-Notify-a-channel-or-workspace), [Atividade](https://slack.com/help/articles/19693583638803-Get-your-work-done-from-the-Activity-view), [Não lidas](https://slack.com/help/articles/226410907-View-all-your-unread-messages), [To-dos](https://slack.com/help/articles/55757634348435-Later-is-now-To-dos), [Desfazer](https://slack.com/help/articles/202395258-Edit-or-delete-messages), [Huddles](https://slack.com/help/articles/4402059015315-Use-huddles-in-Slack) |
| H20 | Channel Expert configurado responde a menção em canal. É precedente de UX. A admissão, deduplicação e identidade Hermes são arquitetura Doers | [Changelog do Slack, setembro de 2025](https://slack.com/help/articles/115004846068-Slack-updates-and-changes) |
| H21 | Variante de outubro de 2026: A fazer na barra; Salvos em Início; mensagem/arquivo como A fazer, concluir lembrete na Atividade e limpar em lote. `A` cria A fazer; prevalece sobre tabela geral antiga | [Migração](https://slack.com/help/articles/55757634348435-Later-is-now-To-dos), [acessibilidade, outubro](https://slack.com/help/articles/50668520513939-Accessibility-Changelog#october-2026) |
| H22 | Destinos, ativos por 30 dias, visão dividida de conversa/Canvas/Lista; janelas de Atividade/A fazer no desktop. Foco por 30 min, 1 h, 2 h ou indefinido, ponto discreto, status preexistente preservado e exceção VIP | [Lateral](https://slack.com/help/articles/212596808-Adjust-your-sidebar-preferences), [visão dividida](https://slack.com/help/articles/47144721728275-Use-split-view-in-Slack), [janelas](https://slack.com/help/articles/4403608802963-Open-separate-windows-in-Slack), [Foco](https://slack.com/help/articles/51416500176147-Use-focus-mode-in-Slack), [guia](https://slack.com/help/articles/360059928654-How-to-use-Slack--your-quick-start-guide), [Diretórios/Arquivos/Ferramentas, setembro de 2025](https://slack.com/help/articles/50668520513939-Accessibility-Changelog#september-2025) |
| H23 | Atividade densa/detalhada, seleção/lida/limpeza em lote, swipe mobile e preferências de entrada. Canal/DM de grupo elegível permite badge por mensagem e seguir toda thread. Mudo temporário documentado para canal, por 1 h ou até amanhã | [Atividade](https://slack.com/help/articles/19693583638803-Get-your-work-done-from-the-Activity-view), [notificação por conversa](https://slack.com/help/articles/360056534254-Manage-notifications-for-specific-channels-and-direct-messages), [mudo](https://slack.com/help/articles/204411433-Mute-channels-and-direct-messages), [filtros por pessoa/app, changelog](https://slack.com/help/articles/115004846068-Slack-updates-and-changes) |
| H24 | Abas automáticas quando há arquivos/workflows/pins; Mensagens inicial; ordem/ocultação; participantes podem alterar pastas e seu conteúdo mesmo quando edição de abas é restrita | [Abas e exceção de pastas](https://slack.com/help/articles/32562841868307-Add-and-manage-tabs-in-channels-and-direct-messages) |
| H25 | Tradução pessoal reversível, resumos de conversa/arquivo e citações em respostas. Gatilhos de reação/entrada em canal/campo de Lista; passo terminal de conversa com agente. Disponibilidade depende de plano/papel/admin | [IA](https://slack.com/help/articles/25076892548883-Guide-to-AI-features-in-Slack), [gatilhos](https://slack.com/help/articles/17542172840595-Build-a-workflow--Create-a-workflow-in-Slack/), [passos IA](https://slack.com/help/articles/32843655109395-Use-AI-to-build-Slack-workflows) |
| H26 | Teclado diferencia desktop de browser; menu de atalhos tem botão, recentes e busca; comandos de navegação/mídia. Correções de foco de preview/reordenação e ações secundárias registradas no changelog | [Teclado](https://slack.com/help/articles/115003340723-Navigate-Slack-with-your-keyboard), [comandos](https://slack.com/help/articles/360057554553-Use-shortcuts-to-take-actions-in-Slack), [acessibilidade](https://slack.com/help/articles/50668520513939-Accessibility-Changelog) |
| A01 | Conversa, mensagem, paginação, permalink e broadcast de resposta na API pública | [Conversa](https://docs.slack.dev/reference/objects/conversation-object/), [mensagens](https://docs.slack.dev/messaging/), [histórico](https://docs.slack.dev/reference/methods/conversations.history/), [postagem](https://docs.slack.dev/reference/methods/chat.postMessage/), [permalink](https://docs.slack.dev/reference/methods/chat.getPermalink/) |
| A02 | IDs de evento, retry, payload de atualização e representação de texto rico | [Mensagem](https://docs.slack.dev/reference/events/message/), [Events API](https://docs.slack.dev/apis/events-api/), [Rich text](https://docs.slack.dev/reference/block-kit/blocks/rich-text-block/) |

## Doers

Checkout inspecionado em leitura, HEAD destacado `b2ee2bfc406f919ac282d24ca280ba242dd615b3`. `origin/main` local segue em `7dfc4d34a80bd2bf2023b322c331fc17ea986db9`. A revisão 01 viu `codex/modulos-base` em `c9cbc2f7524b363c9b561c5aedb4755afaa3285e`. Durante a rodada o ref passou por `661a8553a395ac8ba15fb5c85c388242949de991` e chegou a `e0127a6c7c3ead8649018b31437880fc53946708` na conferência final. Os três commits acima de main acrescentam notas de revisão, e `notes/modulos/base/ESTADO.md` segue ausente do ref. PR #66 `ffbd162ac75e8088c7dd129c4a8c0b73ecb671fa` e PR #61 `666e021789aad6fd2b2c90a57ea7dfdfa55496d5` são sementes verificadas separadamente.

### D01

**Chat privado do Escritório.** No HEAD, `dist/live.js:1160`–`1190` monta e encaminha ações. `backend/office_actions.py:559` tem conversas, pedidos e mensagens. As funções `_owned`, `add_message` e `snapshot` ficam nas linhas 621, 777 e 1018. `dist/office-actions-ui.js` renderiza editor e histórico. `notes/chat-vnext-reconstruction-20261114.md` e `origin/feat/chat-vnext-desktop` `0f5471f` registram reconstrução de chat, rascunhos, arquivos e replay de execução. É o histórico de um ator com agente. DM multi-humano, workspace de Comunicação e transporte da timeline permanecem em aberto.

### D02

**Catálogo e autoridade.** HEAD `backend/platform.py:166` consulta diretório autorizado da organização. `backend/agent_profiles.py`, `dist/agent-appearance.js`, `dist/office-live.js:109` e `CONTINUE-WITH-STEVE.md` descrevem ou renderizam nome, função e aparência do perfil Hermes. A identidade completa consta do contrato operacional pai+perfil. Controles do Office e `office_work_audit` em `backend/office_work.py:101` servem de padrão. A auditoria da nova Comunicação precisa de implementação.

### D03

**Canal fixo e revisão PR #66.** `origin/feat/doers-identity-workspace-release:backend/office_channels.py:12` define `marketing`. Linhas 32–41 aplicam gate e ACL da revisão, 49–70 listam, 72–116 tratam pai, publicação e recibo, 118–141 registram e leem eventos de revisão. No mesmo ref, `backend/office_reviews.py`, `dist/shared-communications.js:34`, `:44`, `:75` e `dist/review-channel.js:14`–`17` ligam UI e backend. `backend/test_office_reviews.py:169` comprova mensagens gerais e respostas de revisão com ACL separada. `test_channel_capability_and_message_contract` em 255 cobre a borda API. A entidade de canal geral, ACL de associação, threads universais e operações pelo provider nativo seguem pendentes. Conferência da revisão 02: `ffbd162:backend/office_channels.py:84–85` aceita exatamente `text`, `parent_id` e `idempotency_key`; não aceita menções estruturadas nem implementa a ferramenta `doers_chat_post_message`. S-332 é ausente. S-280 tem cobertura somente na semente de revisão privada de marketing, pendente na base `e0127a6`.

### D04

**Grupo e delegação PR #61.** `origin/pilot/conversas-fazenda:backend/app.py:315` repassa o gate organizacional. `backend/office_actions.py:640`, `:767` e `:817` delimitam identidade e participantes. `dist/live.js:50`, `dist/conversations-page.css`, `notes/conversations-pilot.md` e `tests/conversations-workspace.browser.mjs:27`–`64` registram grupo, cartão de delegação e retorno ao Office. O grupo admite dois a quatro perfis no piloto e o histórico pertence ao criador. O marcador de delegação abrange esse fluxo. O Playwright de grupo existente não foi executado nesta rodada. `666e021:backend/office_actions.py:632` mantém `_owned` restrito ao criador; o roster é insumo parcial de S-061, sem provar histórico acessível a todos. S-279 tem cobertura apenas no cartão do piloto, pendente na base `e0127a6`.

### D05

**Texto e arquivos privados.** HEAD `dist/office-actions-ui.js:91` e `:126` ligam copiar mensagem textual ao clipboard. `dist/chat-file-preview.js:81`, `dist/live.js:513`, `backend/office_media.py` e a nota do chat-vnext cobrem componentes de upload, painel de prévia, cópia de texto e download do Office. O fluxo de cópia de texto existe no chat e pede ligação ao novo shell. S-101 é parcial para Comunicação; sua ligação fica na onda 07. O mesmo componente está em `codex/modulos-base=e0127a6`.

### D06

**Atividade e salvos limitados.** `origin/feat/doers-identity-workspace-release:dist/shared-communications.js:44` monta inbox restrita e polling de 15 s. `backend/office_reviews.py` tem pin pessoal de revisão. `backend/office_actions.py` e a nota chat-vnext registram replay de atividade de runs Hermes com cursor. Feed de mensagens geral, centro de notificação e salvos de canal demandam entrega própria.

### D07

**Diretório e menções de Trabalho.** HEAD `notes/work-comment-mentions.md:3–11`, `notes/organization-work-sharing.md`, `backend/platform.py` e testes de Trabalho informam catálogo, seletor, token tipado e validação de pessoa/Hermes. Menção informativa no Trabalho gera referência. Notificação e execução continuam ausentes desse fluxo. Por isso S-146 e S-147 reutilizam partes do mecanismo e S-274 segue ausente. `origin/feat/comments-mentions-and-channel-permissions` em `97f471e` também trata configuração de regras de WhatsApp.

### D08

**Reunião e mídia.** HEAD `backend/office_actions.py`, `backend/office_media.py` e `notes/office-rollout.md` registram reuniões, gravações e artefatos do Office. Servem como base de consentimento e disponibilidade de mídia. Sessão de voz em tempo real vinculada à conversa permanece no P2.

### D09

**Espaço de trabalho.** Lidos `notes/work-manager-default.md`, `notes/work-manager-rollout.md`, `notes/notion-task-page-reference.md`, `notes/task-page-blocks.md`, `notes/task-page-clean-layout.md`, `notes/organization-work-sharing.md`, `notes/work-comment-mentions.md` e `notes/decisoes-plataforma.md`. Os refs indicados em `00-base.md` foram comparados contra main. Documentos, bancos e anexos de Trabalho informam integração de abas, sem contar como entrega de Canvas/Lista da Comunicação.

| Ref origin | SHA curto | Mudança relevante |
| --- | --- | --- |
| `feat/workspace-restricted-attachments` | `5f41baa` | Upload restrito em lote e ganchos em Office, páginas, ACL e arquivos |
| `fix/workspace-restricted-import` | `305a080` | Importação de itens novos com acesso verificado |
| `fix/workspace-migration-fidelity` | `c4fb78d` | Base de reparo e fidelidade de dados |
| `fix/workspace-document-repair` | `b7eae4c` | Reparo sem sobrescrever edição posterior |
| `feat/workspace-batch-import` | `f1edcda` | Importação verificada em lotes pelo painel |
| `feat/workspace-notion-import` | `504d02a` | Banco, páginas e vistas de Trabalho |
| `feat/workspace-label` | `fceb854` | Rótulo Espaço de trabalho |

### D10

**Rotinas e conexões.** HEAD `dist/live.js`, `backend/app.py` e `notes/tenant-integrations.md` registram gestão de integrações e rotinas por perfil. Sustentam reaproveitamento de catálogo, escopos e identidade técnica. Workflow Builder e registry de provedor de conversa permanecem escopos futuros, conforme as trilhas.

### D11

**Rota e gate na base.** HEAD `backend/platform.py:311–312` resolve Office por organização e agente. Em `666e021:backend/platform.py:64–70`, o piloto lê `DOERS_CONVERSATIONS_PILOT_ORGS` e valida UUIDs. Em `ffbd162:dist/shared-communications.js:75–82`, o catálogo resolve autoria para o canal de revisão. A associação de Hermes ao canal ainda precisa de modelo próprio. A proposta de partição de Comunicação por organização é nova. Os candidatos de consolidação `e10799d148f2e60a599bdc560cc400e0e86553e1` e `642644b5a43184e27b4bd276cf9c5cddcc3dca06` contêm `ESTADO.md` e os commits das duas sementes, conferidos por Git. As revisões da base relatam testes em fixture dos candidatos. O ref observado ainda tem somente relatórios de revisão. Confira `661a855:notes/modulos/base/revisao-02.md` e `e0127a6:notes/modulos/base/revisao-03.md`. A reconferência da revisão 02 manteve HEAD/main/base nos SHAs acima: `git diff --name-only origin/main codex/modulos-base` retorna somente os três relatórios; `merge-base --is-ancestor` retorna 1 para ambas as sementes. Não há SHA integrado validado de implementação nesta entrega; os estados são os da base observada e devem ser refeitos no SHA congelado antes de ligarem os adapters.

### D12

**Execução e Trabalho no chat privado.** HEAD `backend/office_actions.py:817–842` enfileira por perfil em `office_runs`. `_advance_locked` em :1132 usa o perfil e chave nativa estável, e `_finish` em :1230 persiste resultado e rastro do run. `dist/chat-work-actions.js:10–11,29–32` traz campos, revisão e retry para ações de Trabalho a partir do chat privado. A reconferência mostra `_enqueue` na transação do chamador e `_finish` chamando `chat_work.finish` em :1242. Logo supressão de efeitos de Trabalho não existe como garantia da Comunicação na base: exige propósito persistido e teste com essas rotinas reais. As pontes post → admissão → resposta e botão de nova tarefa → provedor são propostas Doers desta especificação. [Referência de execução por menção, H20](#documentação-pública)

### D13

**Tema reaproveitado.** HEAD `dist/styles.css:4,13` declara paleta base, sombra e foco. `dist/work-ui.css:160–172,255–266` fornece cores de Trabalho para tema escuro e papéis de aviso/perigo. Valores resolvidos estão em [UX](UX.md#composição-por-tela). O restante da grade, elevação escura e movimento da thread são decisões desta especificação para verificação em fixture.

## Verificação executada

- **PR #66.** Nove testes de `backend.test_office_reviews` passaram em Python 3.12 com SQLite temporário, FastAPI/TestClient e fakes. Incluem revisão privada, anexo, idempotência, canal habilitado e distinção de viewer. [Saída](artefatos/verificacao/doers-pr66.txt)
- **PR #61.** Três testes de `OfficeActionTests` passaram com fakes: histórico e idempotência de chat, bloqueio de referências estrangeiras e isolamento de lifecycle/detalhe por ator, org e agente. [Saída](artefatos/verificacao/doers-pr61.txt)
- **Preparação.** A exportação inicial só de `backend/` falhou na montagem de `dist/` pelo FastAPI. Exportar `dist/index.html` dos mesmos SHAs resolveu a falha. A suíte completa pertence à rodada de implementação no worktree integrado. [Saída inicial PR #66](artefatos/verificacao/doers-pr66-preparo.txt)
- **Especificação na revisão 01, antes desta rodada.** 378 IDs em 22 áreas, cada um previsto para conclusão em uma única onda. O inventário tem 4 fluxos existentes, 63 parciais e 311 ausentes no recorte Doers. Os 37 hashes do manifesto, os pares resumo/bundle R04/R05, as coordenadas de C01, os offsets dirigidos de J01 e 10 pares estáticos de contraste foram conferidos. [Saída da verificação documental](artefatos/verificacao/especificacao-revisao-01.txt)
- **Escopo.** Checkout original somente leitura. A suíte de produto e as capturas de fixture Doers pertencem às ondas de implementação. Os testes já preservados verificam sementes locais. As imagens C03 são públicas e editoriais. A interface Slack autenticada, flags por plano e dimensões renderizadas permanecem sem observação.

**Rodada da revisão 02.** As 37 entradas herdadas do manifesto passaram. R04/R05 tiveram pares resumo/bundle validados; 10 offsets JS e quatro variantes CSS foram reconferidos; HEAD/main/base e não ancestralidade de #61/#66 foram verificados em leitura. O registro novo foi acrescentado ao manifesto. A validação documental conferiu 405 IDs únicos em 22 áreas, cobertura de todos os IDs nas 84 ondas de 60–120 min, 156 links locais e os 38 SHA-256 do manifesto. A suíte da Doers e a observação autenticada permanecem fora deste aceite documental. [Resultado](artefatos/verificacao/evidencias-revisao-02.json)

## Resolução da revisão 01

| Nº | Alteração entregue | Onde verificar |
| --- | --- | --- |
| 1 | DM e menção disparam Hermes por tuple. Admissão e resposta têm recibos distintos, ACL, cancelamento e teste de reentrega | [MODELO](MODELO.md#disparos-hermes-e-destino-da-resposta) e ondas 11B/C |
| 2 | Botão Criar tarefa e comando de agente resolvem o provedor, vinculam a origem e retornam ID/link do destino | [MODELO](MODELO.md#criar-tarefa-a-partir-de-mensagem) e ondas 14A/B |
| 3 | Broker resolve partição de Comunicação por org. Socket do binding continua responsável pelo Hermes | [MODELO](MODELO.md#autoridade-e-partição) e onda 02A |
| 4 | Gate de org fixo, com URL/API, retirada e preservação de dados e ACL legados | [MODELO](MODELO.md#entrada-gate-e-revogação) e ondas 01, 02A e 08A |
| 5 | Operações e revisões por onda. Registry preserva distinção dos dois erros de provedor e não encaminha ao nativo por fallback | [ROTEIRO](ROTEIRO.md#portas-de-escrita-por-onda) e [lacuna de contrato](notes/modulos/slack/PROBLEMAS-CONTRATO.md) |
| 6 | Fixture inicial com canal não lido, menção, thread, DM, rascunho e navegação real por teclado e toque | [ROTEIRO](ROTEIRO.md#p0--caminho-principal), onda 01 |
| 7 | Anexo sem texto na 13A, autocomplete na 11A, revogação na 04A/08A/13A, atalhos dependentes na 09B e apps no P1 | [ROTEIRO](ROTEIRO.md) |
| 8 | Tokens Doers resolvidos, grade do módulo, composer, agrupamento de cinco minutos e auto-scroll a 96 px | [UX](UX.md#medidas-e-tokens) |
| 9 | Long polling autorizado, cursor de 24 h, retry e orçamento de 2 s em fixture. Na revisão 02 a espera passou de 20 s para 8 s | [MODELO](MODELO.md#estado-eventos-e-sincronização), ondas 08A/B |
| 10 | Coordenadas IA4, lateral flutuante e busca conferidas. Movimento de thread tem especificação Doers | [UX](UX.md#medidas-e-tokens) e C01 |
| 11 | Tipos de aba, criação, ordem, ocultação, retirada, pastas e grants explícitos em canal/DM | [UX](UX.md#composição-por-tela), ondas 16B/C |
| 12 | Comunicação interempresa fica no Slack Connect do provedor verificado. Teste exige isolamento nativo | [MODELO](MODELO.md#fronteiras-das-extensões), onda 31B |
| 13 | Menções tipadas e matriz de alcance, pausa, thread, confirmação e deduplicação | [MODELO](MODELO.md#público-das-menções), onda 26A |
| 14 | Atividade com densidades e tipos por onda, Não lidas por conversa e fronteira com desfazer | [UX](UX.md#composição-por-tela), ondas 13B, 22A/B e 25B |
| 15 | Busca, Salvos/A fazer, desfazer envio e rascunhos mobile com exemplos e estados | [UX](UX.md#composição-por-tela), ondas 17C, 19B, 24A/B, 30A e 44 |
| 16 | Huddle de sessão com grant separado de histórico, expiração ao sair e persistência das notas pela ACL da conversa | [MODELO](MODELO.md#fronteiras-das-extensões), ondas 32, 34 e 35 |
| 17 | Atalhos e tabela de testes de precedência. Copiar, colar URL, reação, ↑ e Canvas com escopos de plataforma | [UX](UX.md#teclado), onda 09B |
| 18 | Menção humana parcial, entrega Hermes ausente e autoria do PR #66 separada de associação ao canal | [PARIDADE](PARIDADE.md) e D03/D07/D11 |
| 19 | HEAD, main, ref da base, candidato e as duas sementes em estados distintos | [EVIDÊNCIAS](EVIDENCIAS.md#doers) e [preparo](ROTEIRO.md#preparar-a-base) |

## Resolução da revisão 02

| Nº | Decisão incorporada à especificação | Onde verificar |
| --- | --- | --- |
| 1 | Revisões originadas na leitura, envelope explícito e proxy por chamada com o protocolo Python intacto. Mesma prova pelo agente em nativo e externo condicional | [MODELO](MODELO.md#revisão-da-leitura-até-o-commit), ondas 03A/B, 06 e 12 |
| 2 | Listener, configuração versionada e barreira de revogação. Poll 8 s, socket 12 s, HTTP 15 s. Aceite cobre espera, lease, 200 vazio, 404, 503 e reabertura do mesmo banco | [MODELO](MODELO.md#contrato-operacional-da-partição-p0--02a), onda 02A |
| 3 | Propósito persistido do run, admissão e conclusão reais, Hermes fake só na borda e prova de zero efeitos de Trabalho | [MODELO](MODELO.md#disparos-hermes-e-destino-da-resposta), ondas 11B/C |
| 4 | Marca pessoal só se limpa explicitamente. Agendamento exige offset em hora ambígua, rejeita inexistente e expira após 24 h de atraso | [MODELO](MODELO.md#estado-eventos-e-sincronização), ondas 08B e 20A |
| 5 | Portas de consulta e escrita com capacidade, escopo e revisão. Roster, anexo, broadcast posterior e forward agendado têm prova por agente | [ROTEIRO](ROTEIRO.md#portas-de-leitura-por-onda), S-403–S-405 |
| 6 | S-101/S-061 parciais, S-279/S-280/S-332 ausentes em e0127a6 com insumos das sementes registrados | [D03](#d03), [D04](#d04), [D05](#d05), [D11](#d11) |
| 7 | Fixture de 100 min, percurso persistido em duas sessões na 03C antes da administração e teste de legado na primeira ligação de cada adapter | [ROTEIRO](ROTEIRO.md#p0--caminho-principal) |
| 8 | Atividade P0 fixa fontes, abertura, contexto e retorno. Filtros e resposta contextual são P1. Foco visível é P0 | [UX](UX.md#composição-por-tela), S-204 e S-207–S-214 |
| 9 | A fazer primário e Salvos em Início, tecla A, criação por origem, edição do lembrete e lote pessoal | [UX](UX.md#mapa-e-navegação), ondas 19B/C, 20B e 22C |
| 10 | Diretórios, Externos, Arquivos, Ferramentas e Hermes. Casos de visão dividida, janelas, 30 dias, compartilhar seção e Foco | [UX](UX.md#mapa-e-navegação), S-379–S-384 e onda 28 |
| 11 | Lote, gesto mobile, filtros por ator e política do feed. Mudo com expiração, seguir todas as threads e contar não lidas por conversa | [MODELO](MODELO.md#estado-eventos-e-sincronização), ondas 22A–C e 23A–C |
| 12 | Abas automáticas e ordem, ocultação pessoal e permissão independente do conteúdo de pasta | [MODELO](MODELO.md#entidades-propostas-para-o-office), ondas 16B/D e 42B |
| 13 | IA, tradução e gatilhos avançados P2 por capacidade. Acesso à origem e ao destino e dedup por evento aparecem no aceite | [UX](UX.md#composição-por-tela), ondas 42B/C e 44B |
| 14 | Bindings web/desktop, ações secundárias, foco após prévia e reordenação, atalhos por menu ou barra com escopo | [UX](UX.md#teclado), ondas 09A/B e 26B |
| 15 | Medidas C01 com seletor e coluna para placeholder de lateral e rail, Atividade compacta e separador de thread. Grade e barra de destinos próprias | [UX](UX.md#medidas-e-tokens), onda 01 |
| 16 | Limiares Doers de 5 min, 96 px e 10 s com casos de igualdade e passagem. Catch-up no mobile distinto da triagem em desktop | [UX](UX.md#estados-feedback-e-acessibilidade), ondas 03B, 08B e 25B |

## Reproduzir o recorte de REA

A versão portátil fica em `.tools/node-v24.24.0-darwin-arm64/bin` e o cache de npm em `.npm-cache`. Em uma nova coleta, use nomes novos para guardar bundles, pois `--evidence_output` recusa sobrescrever. Os comandos reproduzem R01 e R03. Para R05, mantenha somente `--source-path client-boot.79a40abaf9498b8a.min.js` na seleção web.

```sh
export PATH="$PWD/.tools/node-v24.24.0-darwin-arm64/bin:$PATH"
export npm_config_cache="$PWD/.npm-cache"
npx -y rea-agents@6.9.0 analyze-javascript-application \
  /Applications/Slack.app/Contents/Resources/app.asar \
  --detail summary --evidence_output "$PWD/artefatos/rea/desktop-novo.bundle.json" --format json
npx -y rea-agents@6.9.0 analyze-javascript-application "$PWD/artefatos/cdn" \
  --source-path client-boot.79a40abaf9498b8a.min.js \
  --source-path webpack.manifest.9d5273c3350e86eb.min.js \
  --source-path TS.web.4f265a4a76952bf8.min.js \
  --max-semantic-nodes 4500 --max-semantic-nodes-per-file 2200 \
  --max-semantic-unknowns 3000 --max-semantic-unknowns-per-file 1500 \
  --max-heap-mb 1900 --analysis-timeout-ms 120000 \
  --detail summary --evidence_output "$PWD/artefatos/rea/web-novo.bundle.json" --format json
```

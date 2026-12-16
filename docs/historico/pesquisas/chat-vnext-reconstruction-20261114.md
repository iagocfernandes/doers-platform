# Chat Doers: referência de desktop e continuidade

O pedido atual é melhorar o chat com máxima proximidade visual ao Codex/ChatGPT Desktop e reaproveitar o trabalho do Steve. As instruções dos documentos anexados são registros de uma etapa anterior; não alteram automaticamente as autorizações desta sessão. O reset de agentes e a recuperação da assinatura foram concluídos antes desta frente e não precisam ser repetidos.

## Evidência da referência

- Artefato instalado: `/Applications/ChatGPT.app`, versão `26.1111.21308`, build `27194`; pacote `openai-codex-electron`.
- Análise estática REA 6.9.0 do ASAR: Evidence `ev_54329f2f9954044df48d4bf9e9c107400dc350bce89eda10d087a8c23e4d491d`; resumo `ev_34976be09a48a70f9e2c0e5cf31607acd05bc91406ffbf65b5ce95f105ef6d29`.
- SHA-256 ASAR: `64782f30d783c24eb483e92f9a2e884ada6d24dc105fc27659ba16e073da145c`.
- A seleção analisada contém manifesto, HTML de entrada e bootstrap Electron. Não é uma análise completa de cada componente ou uma observação do app em execução.
- O CLI não aceita CSS na seleção de fontes JavaScript. Os tokens abaixo vêm de leitura direta, separada, do CSS empacotado `webview/assets/async/66582da7ee6b.css`, SHA-256 `2d854de60f44d2f236a4bf789cb26ff050fc3c3d44b6ec3b8889b066247cc440`, igual à integridade declarada no ASAR.
- A análise registrou sete divergências de integridade em módulos nativos desempacotados. Foram mantidas como conteúdo não confiável, sem executá-los. Manifesto, HTML e CSS selecionados têm hashes correspondentes. Há limites de semântica e fontes não selecionadas; não alegar paridade funcional certificada.

## Medidas observadas e decisões da Doers

| Elemento | Observado no pacote | Adaptação da Doers |
| --- | --- | --- |
| Fonte | Família de sistema, incluindo `-apple-system` | Usar fontes do sistema; sem distribuir fontes proprietárias |
| Texto de conversa | Token de 16 px | 16 px com largura de leitura contida |
| Espaçamento | Base de 4 px | Ritmo em múltiplos de 4 px |
| Superfícies | Branco; secundária `#f9f9f9`; cinza `#ededed` | Tema neutro, mantendo identidade Doers |
| Composer | Raio calculado em 22 px; afastamento inferior 16 px | Campo compacto com crescimento por conteúdo e ícones acessíveis |
| Cabeçalhos | Tokens 40/46 px; variante de 52 px | Uma barra compacta e hierarquia sem duplicações |
| Conteúdo | Classes responsivas e limites de 42 rem; fallback de 48 rem | Largura confortável, reduzida ao abrir documento |

São padrões reconstruídos em código próprio. Não copiar componentes, fontes, marcas ou assets privados do aplicativo de referência para o produto.

## Trabalho anterior preservado

O pacote `DOERS-CHAT-VNEXT-PACOTE-CODEX.zip` contém o lote 01 de atividade, referências v04 e relatórios históricos. Seus hashes foram conferidos antes da integração. O código é reconciliado com a base atual `51bd1fe`, preservando a proteção para perfis arquivados e os serviços individuais de provedor/perfil.

Atividade pública usa eventos reais permitidos de ferramentas e subagentes, com cursor e reconciliação da mesma run. Não repassar reasoning, argumentos, resultados brutos ou caminhos privados. Eventos de filhos não concluem o coordenador. Texto incremental, fila executável, steering, projetos e fixadas não se tornam funcionalidades reais por existirem em um protótipo.

## Verificação e publicação

Usar fixtures sintéticas, testes DOM e backend. A validação visual local, os testes de transporte e a execução residente são evidências diferentes. Registrar o que foi comprovado sem chamar uma fixture de produção. Publicação exige imagem e serviço Office coerentes; CI sozinho não publica na Hostinger.

## Resultado da implementação desta rodada

- Nova lateral recolhível e cabeçalho único no modo expandido. Conversa com leitura de 16 px, histórico compacto e composer crescente (44–180 px).
- Markdown seguro e cópia da mensagem; anexos, microfone, rascunhos e áudio preservados durante atualização. Interromper também fica disponível ao focar um arquivo.
- Textos e imagens autorizados abrem em painel lateral com foco. TXT/MD/CSV/JSON até 1 MiB na prévia; formatos sem leitor continuam disponíveis por download. Abrir não revisa, aprova nem reexecuta.
- Lote de atividade reconciliado e corrigido: replay terminal, cursor filtrado, limites de transporte, timeout, sequência e ID opaco. Recuperação adicional limitada a três leituras por ciclo; erros aguardam 30 s; recuperação terminal expira em 12 h sem inventar sucesso.
- 205 testes Python passaram. O teste sintético no Hermes real levou 4,74 s: uma admissão, ferramenta de verificação iniciada e concluída, cursor 8, zero duplicatas e reload preservado. Prova o produtor e o leitor/projeção isolados; não substitui prova pelo socket Office residente e navegador autenticado.
- Testes de UI incluem desktop 1440 px, mobile 390 px, prévia/foco, revisão explícita, rascunho durante execução e viewport reduzido. O teclado físico de iOS/Android não foi exercitado.

A implementação continua usando o executor Hermes. Não foi criado um segundo executor e não foi adicionado progresso fictício. A prévia sintética serve apenas para conferir o layout.

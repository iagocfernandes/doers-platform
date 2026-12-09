# Revisão independente da base · rodada 2

Branch revisado em `c9cbc2f7524b363c9b561c5aedb4755afaa3285e`. A correção da rodada anterior está no bundle local `.local/modulos-base-resolucao-01.bundle`, cuja ponta `e10799d148f2e60a599bdc560cc400e0e86553e1` foi conferida por leitura do histórico e execução de uma cópia temporária extraída com `git archive`.

## Apontamentos

1. **Bloqueante — A consolidação ainda está fora do branch.** `git rev-list --left-right --count origin/main...c9cbc2f` retornou `0  1`. O único commit acima de `7dfc4d3` contém `revisao-01.md`. `INVENTARIO.md`, `ESTADO.md`, `_contrato.md` e `_comum.md` estão ausentes nessa árvore. Os 44 commits simples exclusivos e os merges `022bff0` e `c4fb78d` estão preservados e inventariados no candidato `e10799d`. `git bundle verify` confirmou que o repositório tem os pré-requisitos do bundle. A próxima rodada pode avançar o branch por fast-forward a partir de `c9cbc2f`. Se o relatório já estiver no branch, preservar seu commit ao incorporar o candidato.
2. **Bloqueante — O checkout ainda serve a versão anterior dos módulos.** Na fixture autenticada, a navegação exibiu **Trabalho**, com páginas e bases do PR #62. A renomeação, a importação restrita e os anexos privados continuam no candidato. As entradas **Conversas** e **Precisa de mim** estavam ausentes. `GET /office/channels` e `GET /office/reviews` retornaram 404. `GET /office/conversations?kind=chat` retornou 200 e `kind=group` retornou 400 com `invalid_change`. Os mesmos fluxos de listagem respondem 200 no candidato com as capacidades habilitadas na fixture.
3. **Importante — Aceite visual pendente.** Os três testes Playwright de páginas, registros vinculados e abertura de base abortaram ao iniciar o Chromium em `MachPortRendezvousServer`, com `Permission denied (1100)`. O pedido para repetir fora do sandbox retornou `approval request failed`. A navegação foi exercitada no shell real com jsdom e fixture HTTP/SQLite. Capturas e verificações de layout em navegador continuam pendentes.

## Histórico conferido

As contagens de commits simples sem equivalente coincidiram entre `git cherry -v` e `git log --cherry-pick --right-only --no-merges`. `git range-diff` comparou cada ramo com o ramo de workspace e com a base revisada, a partir dos ancestrais comuns. A verificação usou as referências locais de `origin`.

| Branch de origem | Ponta | Sem equivalente em `c9cbc2f` | Sem equivalente em `5f41baa` |
| --- | --- | ---: | ---: |
| `feat/workspace-restricted-attachments` | `5f41baa` | 31 | 0 |
| `fix/workspace-restricted-import` | `305a080` | 30 | 0 |
| `fix/workspace-migration-fidelity` | `c4fb78d` | 29 | 0 |
| `fix/workspace-document-repair` | `b7eae4c` | 24 | 0 |
| `feat/workspace-batch-import` | `f1edcda` | 23 | 0 |
| `feat/workspace-notion-import` | `504d02a` | 22 | 0 |
| `feat/workspace-label` | `fceb854` | 20 | 0 |
| `feat/doers-identity-workspace-release` · PR #66 | `ffbd162` | 11 | 11 |
| `pilot/conversas-fazenda` · PR #61 | `666e021` | 2 | 2 |

Os seis ramos auxiliares de workspace são ancestrais de `5f41baa`. Os dois commits do PR #61 também são exclusivos em relação ao PR #66. Em `e10799d`, as nove pontas são ancestrais, `git cherry` e o log de diferenças retornam vazios para todas, e o histórico contém os merges de workspace (`7c6c6d4`), revisões e canais (`fa307c9`) e piloto (`a6e9179`) nessa ordem. As contagens do `INVENTARIO.md` incluem merges. O `ESTADO.md` identifica a restrição por vínculo do `#marketing`, o piloto de grupos por organização e as operações de agente ainda pendentes.

## Comprovado nesta revisão

- **Checkout `c9cbc2f`.** `npm ci`, os 53 comandos JavaScript do CI (`npm run check`, `npm run check:office3d`, `node scripts/check-agent-context.mjs` e checks DOM incluídos), 84 testes Node e os três bundles reproduzidos byte a byte. O backend executou 829 testes, com 826 aprovados e 3 skips. Passaram os 6 testes da fixture de estrutura e os 92 de `deploy/tenants`.
- **Candidato `e10799d`.** Os 56 comandos JavaScript do CI, incluindo `npm run check:shared-communications`, 110 testes Node e os três bundles reproduzidos byte a byte. O backend executou 978 testes, com 975 aprovados e 3 skips. Passaram os mesmos testes da fixture de estrutura e de `deploy/tenants`. Ambas as execuções usaram Node 24.22.3, jsdom 31.0.1 do lockfile e Python 3.12.13.
- **Espaço de trabalho.** No checkout e no candidato, o shell abriu **Páginas → Projetos → Lançamento**. A API listou páginas e bases, devolveu o mesmo ID ao repetir uma criação com a mesma chave, confirmou a persistência de uma edição e retornou 409 para revisão vencida. O candidato exibiu o rótulo **Espaço de trabalho**.
- **PRs #66 e #61 no candidato.** Na fixture, o shell apresentou `#marketing`, a fila **Precisa de mim** e o piloto de grupos lado a lado. A API do canal persistiu uma mensagem e sua resposta encadeada, com reenvio idempotente. O teste do shell criou e reabriu um grupo, recebeu a entrega da delegação ao perfil Operações e confirmou que canal, fila e piloto ficam indisponíveis ao trocar para a outra organização da fixture. `backend/test_office_reviews.py` e o check DOM de comunicação cobriram pedido de ajuste, nova versão e aprovação pelo revisor autorizado.

## Retomada

Incorporar o candidato preservando os commits de revisão, confirmar a nova ponta de `codex/modulos-base` e completar o aceite em navegador no commit integrado. As evidências da rodada foram geradas em fixtures locais com dados fictícios. O CI da imagem e a validação visual ficaram fora do resultado aprovado pelos testes locais.

O `git add` desta rodada foi bloqueado ao criar `worktrees/modulos-base/index.lock`. O pedido de execução com acesso aos metadados retornou `approval request failed`. O orquestrador precisa commitar este arquivo no branch antes de retomar a integração.

VEREDITO: REPROVADO

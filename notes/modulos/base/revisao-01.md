# Revisão independente da base · rodada 1

Commit revisado: `7dfc4d34a80bd2bf2023b322c331fc17ea986db9` (`codex/modulos-base`, no mesmo SHA de `origin/main` no início da revisão).

## Apontamentos

1. **Bloqueante (P0) — A consolidação ainda não entrou no branch.** `git rev-list --left-right --count origin/main...HEAD` retornou `0  0`. O checkout começou limpo e `git ls-tree -r HEAD -- notes/modulos` retornou vazio. Faltam `INVENTARIO.md`, `ESTADO.md`, `_contrato.md` e `_comum.md`. O histórico local contém 44 commits sem merge de origem sem equivalente por patch na base revisada, mais dois merges do workspace. Parte do histórico é de overlays e precisa de decisão explícita no inventário.
2. **Bloqueante (P0) — A versão de Espaço de trabalho prevista no brief está ausente.** O branch `5f41baa` reúne os seis branches anteriores de workspace. O checkout ainda exibe **Trabalho**, embora as páginas e bases do PR #62 já existam. Continuam fora do branch a renomeação (`fceb854`), os lotes de importação (`f1edcda`, `305a080`), a reparação de documentos (`b7eae4c`) e as mudanças de acesso e de anexos privados (`f6353f1`, `97f1b75`, `5f41baa`).
3. **Bloqueante (P0) — Canais e revisões compartilhadas do PR #66 estão ausentes.** Os 11 commits do PR são exclusivos em relação ao checkout e ao branch de workspace. A navegação servida pela fixture não contém **Conversas** nem **Precisa de mim**. Na sessão sintética autenticada, `GET /api/agents/{id}/office/channels` e `GET /api/agents/{id}/office/reviews` retornaram 404. Os arquivos `backend/office_channels.py`, `backend/office_reviews.py` e `dist/shared-communications.js` existem na origem do PR e estão ausentes no checkout revisado.
4. **Bloqueante (P0) — Grupos e delegação do PR #61 estão ausentes.** `088278f` e `666e021` ainda estão fora do branch. Na mesma fixture, a listagem autenticada `GET /api/agents/{id}/office/conversations?kind=chat` retornou 200 e `kind=group` retornou 400 com `invalid_change`. Também faltam a configuração de piloto por organização e os testes `backend/test_office_groups.py` e `tests/conversations-workspace.browser.mjs`.
5. **Importante (P1) — Aceite visual pendente.** Os testes Playwright `workspace-pages`, `workspace-linked-records` e `workspace-full-database-shell` chegaram ao lançamento do Chromium, que abortou em `MachPortRendezvousServer` com `Permission denied (1100)` no sandbox do macOS. O pedido para repetir fora do sandbox retornou `approval request failed`. A fixture foi conferida localmente por HTML e HTTP, com interações cobertas pela suíte DOM. A rodada ficou sem capturas e sem validação em navegador.

## Conferência do histórico

Foram usados `git cherry -v`, `git log --cherry-pick --right-only --no-merges` e `git range-diff` dos intervalos a partir do ancestral comum com `origin/main`. A tabela usa as refs locais de `origin/`. A terceira coluna conta commits sem patch equivalente no checkout revisado. A quarta conta somente os que também faltam na ponta `5f41baa`.

| Branch de origem | Ponta | Fora do checkout | Fora também de `5f41baa` |
| --- | --- | ---: | ---: |
| `feat/workspace-restricted-attachments` | `5f41baa` | 31 | 0 |
| `fix/workspace-restricted-import` | `305a080` | 30 | 0 |
| `fix/workspace-migration-fidelity` | `c4fb78d` | 29 | 0 |
| `fix/workspace-document-repair` | `b7eae4c` | 24 | 0 |
| `feat/workspace-batch-import` | `f1edcda` | 23 | 0 |
| `feat/workspace-notion-import` | `504d02a` | 22 | 0 |
| `feat/workspace-label` | `fceb854` | 20 | 0 |
| `feat/doers-identity-workspace-release` | `ffbd162` | 11 | 11 |
| `pilot/conversas-fazenda` | `666e021` | 2 | 2 |

Os seis branches anteriores de workspace são ancestrais de `5f41baa`. Os dois merges exclusivos desse histórico são `022bff0` e `c4fb78d`. Os commits exclusivos do PR #66 são `16afade`, `29a67e5`, `d389eac`, `767479f`, `d465779`, `d89b04a`, `8750843`, `45c68ee`, `0fbd8b6`, `98bc095` e `ffbd162`. Os dois commits do PR #61 também são exclusivos em relação ao PR #66.

Para reproduzir a comparação por ref:

```sh
base=7dfc4d34a80bd2bf2023b322c331fc17ea986db9
workspace=origin/feat/workspace-restricted-attachments
ref=origin/feat/doers-identity-workspace-release
git cherry -v "$base" "$ref"
git cherry -v "$workspace" "$ref"
git log --cherry-pick --right-only --no-merges --oneline "$base...$ref"
git range-diff "$(git merge-base "$base" "$workspace")..$workspace" "$(git merge-base "$base" "$ref")..$ref"
```

## Comprovado nesta revisão

- **Suíte local com Node 24.23.0 e jsdom 31.0.1 do lockfile.** Passaram os 53 comandos JavaScript do CI, incluindo `npm run check`, `npm run check:office3d`, `node scripts/check-agent-context.mjs` e os checks DOM. `node --test tests/*.test.mjs` passou com 84 testes. Os bundles de Auth, 3D e do editor de tarefas foram recompilados em diretório temporário e ficaram idênticos aos arquivos versionados.
- **Python 3.12.13.** `.venv/bin/python -m unittest discover -s backend -t . -p 'test_*.py'` executou 829 testes, com 826 aprovados e 3 skips. Passaram também 6 testes da fixture de estrutura e 92 de `deploy/tenants`.
- **Fixture local `scripts/serve-ui-fixture.py --work-preview`.** Com Auth fictício e SQLite descartável, as rotas de Trabalho, páginas e bancos retornaram 200, com 4 tarefas, 6 páginas e 1 base. Repetir a criação com a mesma chave devolveu o mesmo ID. A edição persistiu e uma escrita com revisão vencida devolveu 409. Os testes DOM de páginas, entregas e visualizações vinculadas passaram. A revisão de entrega já existente em tarefas continua distinta da revisão compartilhada do PR #66.

## Retomada

Consolidar as três origens na ordem do brief e preencher as notas de base com o destino dos commits divergentes. Preservar as fronteiras de escopo e as restrições de acesso de cada lado, especialmente nos ganchos compartilhados em `backend/app.py`, `dist/index.html` e `dist/live.js`. Repetir a suíte no commit integrado e completar o aceite em Chromium com dados sintéticos, incluindo as permissões de anexos, as decisões em canais e a ativação de grupos por organização.

VEREDITO: REPROVADO

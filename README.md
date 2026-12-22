# Plataforma Doers

Painel multiplayer para empresas trabalharem em equipe com agentes Hermes, hospedados pela Doers.

Os agentes são do [Hermes](https://github.com/NousResearch/hermes-agent), mantido pela Nous Research. A Doers não desenvolve um agente próprio: cuida de pessoas, permissões, trabalho em equipe e hospedagem. Ver a [decisão 23](docs/decisoes/23-aproveitar-o-hermes.md).

**[PRD · Requisitos e critérios de aceite](docs/PRD.md)** · [Plano · Ordem e estado das entregas](docs/PLANO.md) · [Como contribuir](CONTRIBUTING.md)

## O núcleo do produto

O [plano do ciclo](docs/PLANO.md) prioriza criar, ensinar e conectar agentes,
começando pelo isolamento das habilidades por perfil. O coordenador da empresa
(na Doers, Steve do app) orienta a equipe sem ganhar acesso a conversas privadas.
A [decisão 20](docs/decisoes/20-nucleo-modular.md) define o alvo, não uma lista
de recursos já publicados. Sessões privadas, canais internos com threads e
delegação fazem parte do primeiro Chat; isso não reabre uma suíte completa.

Estão **congelados** até nova decisão: o Escritório 3D e o guarda-roupa dos avatares, o app para Mac e os módulos próprios no estilo Notion e Slack. O 3D e os avatares continuam no repositório e funcionando, mas não recebem novas funcionalidades. O app para Mac saiu da `main` em 16/12/2026 e está guardado na tag `congelado-2026-12`.

## Como está organizado

| Parte | Onde | O que faz |
| --- | --- | --- |
| Interface | `dist/`, `src/` | Painel servido como arquivos estáticos. `npm run build` gera os bundles em `dist/vendor/`. |
| API | `backend/app.py`, `backend/platform.py` | FastAPI autenticada pelo Supabase. Confere organização, vínculo e papel em cada chamada. |
| Serviços privados | `backend/broker.py`, `backend/office_*.py`, `backend/provider_*.py`, `backend/tenant_integration*.py` | Controle dos agentes, Office (conversas e trabalho), provedores de IA e integrações. Falam com o painel por socket Unix. |
| Banco e acesso | `supabase/` | Migrations, RLS e provisionamento de organizações e membros. |
| Clientes | `deploy/tenants/` | Runtime Hermes próprio de cada organização cliente, em container. |
| Publicação | `.github/workflows/`, `deploy/release/`, `deploy/deployer/`, `deploy/monitor/` | CI, imagem por digest, deploy com rollback e alertas. |

## Mapa do repositório

Cada pasta está em um de três estados: **ativa** (recebe trabalho), **congelada** (funciona, mas não recebe funcionalidades novas) ou **histórica** (só registro).

| Pasta ou arquivo | Estado | O que tem |
| --- | --- | --- |
| `backend/` | Ativa | API FastAPI e serviços privados. `office_*.py` é o host do chat e do Trabalho, não o 3D (ver o glossário em [ARQUITETURA.md](ARQUITETURA.md#glossário)). |
| `dist/` | Ativa, com partes congeladas | Painel estático escrito à mão. Congelados: `office-3d*`, `office-lighting.js`, `office-day-night.js`, `office-time-*` e os avatares (`agent-appearance.js`, `agent-avatar-preview.js`, `agent-portrait.*`). Eles continuam importados pelo painel, então não podem ser apagados sem refatorar. |
| `dist/vendor/` | Gerada | Bundles do esbuild a partir de `src/`. Ficam commitados porque o deploy publica `dist/` como está; o CI confere que batem com as fontes. |
| `src/` | Ativa | Fontes dos bundles de `dist/vendor/`. |
| `supabase/` | Ativa | Migrations, RLS e testes SQL. |
| `deploy/` | Ativa | Dockerfile, runtime de cada cliente (`tenants/`), release, deployer, monitor, backup e units systemd que rodam na VPS. |
| `.github/` | Ativa | CI, release e templates de issue (bug e uso interno) e PR. |
| `tests/`, `scripts/` | Ativa | Testes Node/DOM/browser e checagens chamadas pelo CI. |
| `docs/` | Ativa e histórica | Decisões, runbooks, specs e histórico. Índice em [docs/README.md](docs/README.md). |
| `README.office-time.md` | Congelada | Dia e noite do Escritório 3D. |

Fora da `main`: o app para Mac (`desktop/`) e o script de lotes do Codex, guardados na tag `congelado-2026-12`. Os branches dos PRs fechados estão listados em [docs/decisoes/prs-arquivados.md](docs/decisoes/prs-arquivados.md).

Um agente é sempre o trio **organização + vínculo Supabase + perfil Hermes**. Cada organização cliente tem o próprio Hermes, e os agentes dela são perfis dentro dele. Detalhes em [ARQUITETURA.md](ARQUITETURA.md).

## Rodar localmente

Use Node 24 e Python 3.12, as mesmas versões do CI.

```sh
npm ci
npm run build && npm run build:office
python3.12 -m venv .venv && .venv/bin/pip install -r backend/requirements.txt
npm run dev            # piloto local em http://127.0.0.1:4187
npm run dev:platform   # modo plataforma em http://127.0.0.1:4188
```

Para ver o painel com dados fictícios, abra `http://127.0.0.1:4187/?demo=1`. A configuração local fica em `.local/`, fora do Git.

## Testar

```sh
npm run check && npm run check:office3d
.venv/bin/pip install -r backend/requirements-dev.txt && .venv/bin/ruff check .
node scripts/check-agent-context.mjs
node --test tests/*.test.mjs
.venv/bin/python -m unittest discover -s backend -t . -p 'test_*.py'
```

O CI (`.github/workflows/ci.yml`) roda tudo isso e também os testes de `deploy/`, numa imagem sem rede.

## Publicar

A publicação segue em três etapas:

1. Um PR aprovado entra na `main`.
2. O CI passa, e o workflow `release.yml` publica a imagem do painel identificada por digest.
3. No servidor, o deployer instala essa versão e volta à anterior se o healthcheck falhar.

Hoje o deployer e o monitor estão no repositório mas **ainda não foram instalados no servidor**. Até lá, a publicação continua manual. A lista do que falta está no item 12 de [docs/decisoes/decisoes-plataforma.md](docs/decisoes/decisoes-plataforma.md).

Produção: [doers.srv1954243.hstgr.cloud](https://doers.srv1954243.hstgr.cloud/) (VPS Hostinger).

## Como trabalhamos

O plano do ciclo está em [docs/PLANO.md](docs/PLANO.md). Branches, pull requests, issues, revisão e entrega estão descritos em [CONTRIBUTING.md](CONTRIBUTING.md). As regras para agentes de IA estão em [AGENTS.md](AGENTS.md).

## Outros documentos

- [ARQUITETURA.md](ARQUITETURA.md): componentes, fronteiras de segurança e limites que a interface precisa informar.
- [docs/decisoes/decisoes-plataforma.md](docs/decisoes/decisoes-plataforma.md): decisões de produto e de arquitetura, com o que foi implementado e o que foi comprovado.
- [docs/historico/CHANGELOG.md](docs/historico/CHANGELOG.md): histórico de publicações de novembro de 2026, que antes ficava neste README.
- [docs/decisoes/prs-arquivados.md](docs/decisoes/prs-arquivados.md): PRs fechados na organização de 14/12/2026 e onde está o código de cada um.
- [docs/README.md](docs/README.md): índice de toda a documentação. Os números de testes e as versões das notas valem para o momento em que foram escritas.

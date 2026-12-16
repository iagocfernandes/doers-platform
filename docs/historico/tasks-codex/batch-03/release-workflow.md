---
id: release-workflow
title: Workflow de release que publica a imagem do painel por digest depois do CI
scope:
  - .github/workflows/release.yml
  - scripts/test_release_workflow.py
checks:
  - python3 -m unittest scripts.test_release_workflow -v
---
## Contexto

Leia antes `docs/historico/tasks-codex/batch-03/_contract.md`.

Hoje `.github/workflows/ci.yml` só valida o commit: não publica imagem nem
acessa o servidor. Esta tarefa cria o segundo estágio. Ele publica uma imagem
do painel identificada por digest e o `release.json` que o deployer do
servidor vai conferir. O script `deploy/release/build_release.py` está sendo
escrito em paralelo, pela tarefa `release-manifest`, com esta interface:

```
python3 deploy/release/build_release.py --repo . --commit <sha> \
  --panel-image ghcr.io/<owner>/<repo>@sha256:<digest> --output release.json
```

## O que fazer

1. Criar `.github/workflows/release.yml`.
   - **Gatilho:** `workflow_run` do workflow "Platform CI" com
     `types: [completed]`. O job só roda se:
     - `conclusion == 'success'`;
     - `head_branch == 'main'`;
     - o evento original foi `push`.
     Adicionar também `workflow_dispatch`, sem entradas, que publica o
     `github.sha` do `main` e falha se o ref não for `refs/heads/main`.
   - **Permissões mínimas:** `contents: read` e `packages: write` no job.
     Nada de `permissions: write-all`.
   - **Checkout:** exatamente o commit aprovado (`workflow_run.head_sha`), com
     `persist-credentials: false`.
   - **Build:**
     - mesmos passos de bundle do CI antes do build (`npm ci`, `npm run build`,
       `npm run build:office` e `npm run build:task-editor`);
     - `docker build --file deploy/Dockerfile` com o label
       `org.opencontainers.image.revision=<sha>` e
       `org.opencontainers.image.source`.
   - **Publicação:** login no GHCR com `GITHUB_TOKEN`, push com a tag
     `<sha>`, e o digest lido com `docker buildx imagetools inspect` ou
     `docker inspect --format '{{index .RepoDigests 0}}'`. O release.json
     **sempre** referencia `@sha256:`, nunca a tag.
   - **release.json:**
     - gerar com `build_release.py`;
     - validar com `python3 deploy/release/verify_release.py --release release.json --tree <export>`,
       usando um `git archive` do commit extraído num diretório temporário;
     - anexar como artefato `release-<sha>` com retenção de 90 dias.
   - `concurrency`: um release por commit, sem cancelar um que já está
     rodando.
   - Usar as mesmas versões principais de actions que o `ci.yml` usa, mais
     `docker/login-action` e `actions/upload-artifact` nos majors oficiais
     atuais.
   - **Nenhum** passo acessa o servidor, usa SSH ou lê segredos além de
     `GITHUB_TOKEN`.
2. `scripts/test_release_workflow.py` (unittest + PyYAML) confere:
   - os gatilhos e as condições do job;
   - as permissões mínimas;
   - `persist-credentials: false`;
   - o checkout pelo `head_sha`;
   - nenhum `secrets.` além de `GITHUB_TOKEN`;
   - nenhum `ssh`, `scp`, `rsync` ou `curl` para hosts que não sejam do GitHub;
   - o release.json gerado com `--panel-image` contendo `@sha256:`;
   - a presença do upload do artefato.

## Critérios de aceite

- O YAML é válido e o teste passa.
- O workflow nunca publica um commit fora do `main` nem um commit sem CI
  verde.

## Fora do escopo

- Editar `ci.yml` (o Claude inclui o teste no CI na integração).
- `deploy/release/`, `deploy/deployer/` e `deploy/monitor/`.
- Qualquer credencial ou acesso ao servidor.

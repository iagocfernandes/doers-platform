---
id: release-manifest
title: Gerar e verificar o release.json de um commit
scope:
  - deploy/release/
checks:
  - python3 -m unittest discover -s deploy/release -p 'test_*.py' -v
---
## Contexto

Leia antes `docs/historico/tasks-codex/batch-03/_contract.md`. Ele define o formato
`doers-release-v1`, que esta tarefa implementa.

O release.json é o documento que liga um commit, a imagem do painel publicada
por digest e os bytes de `backend/`, `dist/` e `deploy/` que os serviços
systemd vão executar. O workflow de release gera esse arquivo, e o deployer no
servidor o confere de forma independente.

Como referência de estilo: `deploy/tenants/update-runtime.py` já gera e
confere um manifesto de export (`--write-manifest`, `verify_manifest`).

## O que fazer

1. `deploy/release/release_manifest.py`, um módulo importável com:
   - `files_from_git(repo, commit, runner)`:
     - lê, pela saída de `git ls-tree -r -z --full-tree <commit> -- backend dist deploy`,
       o modo e o objeto de cada arquivo;
     - recusa modos 120000 (links simbólicos) e 160000 (submódulos);
     - calcula o sha256 do conteúdo de cada blob com `git cat-file blob`;
     - o `runner` executa os comandos e é injetável.
   - `files_from_tree(root)`: o mesmo mapa calculado a partir de um diretório
     exportado. Não segue links simbólicos, e qualquer link ou arquivo
     especial é erro.
   - `control_protocol_from_source(text)`: lê `CONTROL_PROTOCOL = <int>` com
     `ast`, sem importar nem executar o arquivo.
   - `build(repo, commit, panel_image, runner, now)`: monta o dicionário.
   - `validate(data)`: valida o formato de forma estrita (formato, commit com
     40 hex, `created_at`, protocolo inteiro >= 1, `panel_image` com digest,
     caminhos relativos sem `..`, sha256 válidos, nenhuma chave extra).
   - `dump(data)` e `load(path)`. `load` valida e recusa link simbólico ou
     arquivo acima de 8 MiB.
2. `deploy/release/build_release.py`, a linha de comando:
   - argumentos `--repo`, `--commit`, `--panel-image` e `--output`;
   - recusa sobrescrever o arquivo de saída;
   - grava com permissão 0644 de forma atômica.
3. `deploy/release/verify_release.py`, a linha de comando: `--release` e
   `--tree DIR` conferem um export contra o manifesto e imprimem só
   `RELEASE_OK <commit>` ou um código de erro curto.
4. Testes em `deploy/release/test_release_manifest.py`, com um repositório Git
   temporário criado no teste e o runner real do git (sem rede):
   - o manifesto bate com o `git archive` extraído;
   - um arquivo alterado, sobrando ou faltando no tree falha;
   - um link simbólico no commit falha;
   - um protocolo ausente ou não inteiro falha;
   - uma imagem sem digest falha;
   - uma chave extra falha;
   - a saída é determinística.
5. `deploy/release/README.md`: o que é o release.json e como gerar e verificar.

## Critérios de aceite

- Os testes passam com Python 3.12, só com a biblioteca padrão.
- Nada é importado ou executado do commit analisado.

## Fora do escopo

- O workflow do GitHub, o deployer e o monitor (outras tarefas).
- Editar `.github/workflows/ci.yml`: o Claude inclui os testes no CI na
  integração.

# Manifesto de release da Doers

O `release.json` (`doers-release-v1`) vincula um SHA de commit à imagem do
painel no GHCR por digest SHA-256. Ele registra também a versão de
`CONTROL_PROTOCOL` e o SHA-256 de cada arquivo rastreado em `backend/`,
`dist/` e `deploy/`. O gerador lê os objetos do Git local e analisa o
protocolo com AST, sem executar código do commit.

## Gerar e verificar

Use Python 3.12. Execute a partir da raiz do repositório e mantenha o
manifesto fora do diretório exportado. Defina `PANEL_IMAGE` com a referência
publicada no formato `ghcr.io/<owner>/<repo>@sha256:<digest>`.

```sh
commit=$(git rev-parse HEAD)
python3 deploy/release/build_release.py \
  --repo . --commit "$commit" --panel-image "$PANEL_IMAGE" --output release.json

export_dir=$(mktemp -d)
git archive "$commit" backend dist deploy | tar -xf - -C "$export_dir"
python3 deploy/release/verify_release.py --release release.json --tree "$export_dir"
```

O gerador grava um arquivo novo com modo `0644`. O JSON tem chaves ordenadas
e registra `created_at` em UTC com precisão de segundos. A verificação exige os
mesmos caminhos e hashes do manifesto, além da mesma versão do protocolo.
Em caso de sucesso, imprime `RELEASE_OK <commit>` e sai com status `0`.
Em caso de falha, imprime um código curto em stderr e sai com status não zero.
O export deve conter somente `backend/`, `dist/` e `deploy/`.

Os testes usam um repositório Git temporário e dispensam rede e dependências
externas.

```sh
python3 -m unittest discover -s deploy/release -p 'test_*.py' -v
```

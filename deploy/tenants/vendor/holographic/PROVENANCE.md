# Holographic (provedor de memória local)

- Origem: https://github.com/itpartypattaya/hermes-plugin-holographic
- Commit fixado: `f75c636a2865459600e0a5d8470108032d8f8860` (versão 0.26.5, a mesma fixada no catálogo de plugins do Hermes v0.23.1)
- Licença: MIT (`LICENSE`); dicionários com as licenças em `LICENSES/`.
- Cópia parcial: só o código (`*.py`), `plugin.yaml`, `pyproject.toml`, `README.md`, `LICENSE`, `LICENSES/` e `dictionaries/`. Testes, resultados, documentação e ferramentas de build ficaram de fora.
- Conferência: cada arquivo copiado tem o mesmo hash de blob Git do commit fixado (`git hash-object` contra a árvore do GitHub).

A imagem release copia esta pasta para `/opt/hermes/plugins/memory/holographic`, que é a pasta de provedores embutidos do Hermes. Assim o Hermes encontra o provedor sem tentar instalá-lo pela rede. A dependência `numpy` vem de `memory-requirements.txt`, fixada por hash. `snowballstemmer` 3.1.1 já está na imagem base.

Não edite estes arquivos à mão. Para atualizar, copie o novo commit fixado e refaça a conferência dos hashes.

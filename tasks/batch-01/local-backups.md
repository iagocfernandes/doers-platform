---
id: local-backups
title: Criar backup local com verificação de restauração para os dados da plataforma
scope:
  - deploy/backup/
checks:
  - python3 -m unittest discover -s deploy/backup -p 'test_*.py' -v
---
## Contexto

A plataforma guarda estado em SQLite (auditoria do broker de controle, Office,
provedores, integrações) e em pastas (homes Hermes, mídias). Hoje não existe
procedimento de backup nem teste de restauração no repositório. Os caminhos
reais ficam em configuração privada no servidor; o repositório não pode conter
nenhum deles com dados reais.

## O que fazer

1. Criar `deploy/backup/backup.py` (só biblioteca padrão do Python 3.12):
   - lê um manifesto JSON de origens: `{"name", "kind": "sqlite"|"directory", "path"}`
     e, para diretórios, uma lista `exclude` de padrões;
   - SQLite: copiar com a API online `sqlite3.Connection.backup`, nunca copiando o
     arquivo direto, para funcionar com o serviço rodando;
   - diretórios: `tar.gz` sem seguir links simbólicos e recusando caminhos que saiam da origem;
   - grava em `<destino>/<data-UTC>/` com diretórios `0700` e arquivos `0600`, mais
     um `manifest.json` com nome, tamanho e SHA-256 de cada item;
   - retenção: manter os N backups mais recentes (`--keep`, padrão 14), removendo só
     pastas criadas por este script (identificadas pelo manifest).
2. `--verify <pasta>`: restaurar cada item num diretório temporário, conferir o
   SHA-256, rodar `PRAGMA integrity_check` em cada SQLite e listar o tar. Sair com
   código diferente de zero se algo falhar.
3. Nunca imprimir o conteúdo dos arquivos, só nomes, tamanhos e hashes.
4. `deploy/backup/README.md`: como montar o manifesto, sugestão de timer systemd
   (arquivo de exemplo `doers-backup.service` e `doers-backup.timer`, sem instalar)
   e o aviso de que credenciais dentro dos homes exigem destino protegido.

## Critérios de aceite

- Testes com fixtures temporárias: SQLite com escrita concorrente durante o
  backup, diretório com link simbólico (não seguido), exclusões, permissões
  `0700`/`0600`, retenção, verificação que passa e verificação que falha
  (arquivo corrompido e hash divergente).
- Nenhum caminho real de produção no código, nos testes ou no README.

## Fora do escopo

- Criptografia e envio para fora do servidor (registrar como próximo passo no README).
- Instalar timers, rodar em produção ou ler dados reais.
- Alterar o CI (diga no relatório o comando de teste para incluir).

# Backup local do Doers

Este diretório descreve um backup local, privado e verificável para uma instalação do Doers. Os caminhos abaixo são fictícios. Adapte-os somente na instalação autorizada e mantenha cada organização, vínculo Supabase e perfil Hermes no próprio conjunto de dados. Um perfil nunca deve ser substituído pelos dados da raiz ou de outro perfil.

## Manifesto

O manifesto é um arquivo JSON privado em UTF-8. A raiz é uma lista não vazia. Cada item tem um `name` simples e único, um `kind`, um `path` absoluto e, opcionalmente, `exclude`.

```json
[
  {
    "name": "office-db",
    "kind": "sqlite",
    "path": "/srv/doers-example/office/office.db"
  },
  {
    "name": "control-db",
    "kind": "sqlite",
    "path": "/srv/doers-example/control/control.db"
  },
  {
    "name": "hermes-profile-a",
    "kind": "directory",
    "path": "/srv/doers-example/hermes/profile-a",
    "exclude": [
      "cache",
      "*.log",
      "sessions/tmp"
    ]
  },
  {
    "name": "provider-db",
    "kind": "sqlite",
    "path": "/srv/doers-example/providers/providers.db"
  },
  {
    "name": "integration-db",
    "kind": "sqlite",
    "path": "/srv/doers-example/integrations/integrations.db"
  },
  {
    "name": "office-media",
    "kind": "directory",
    "path": "/srv/doers-example/media"
  }
]
```

Use `kind` igual a `sqlite` para bancos e `directory` para pastas. Comece o nome com letra ASCII ou dígito e use somente letras ASCII, dígitos, pontos, hífens e sublinhados. Os nomes devem ser únicos mesmo quando diferem apenas por maiúsculas e minúsculas. Guarde o manifesto de origens fora do Git com modo 0600.

Em itens `directory`, `exclude` aceita padrões `fnmatch` com distinção entre maiúsculas e minúsculas. Padrões com `/` usam o caminho relativo à origem. Os demais padrões usam o nome-base em qualquer nível. Excluir um diretório omite toda a árvore dele. Use caminhos de origem existentes e absolutos, e mantenha o destino fora das árvores de origem. Em diretórios, os componentes do caminho configurado precisam ser diretórios reais. Links simbólicos encontrados na árvore são omitidos. Inclua sockets, FIFOs e outros arquivos especiais nas exclusões para evitar falha na cópia.

Cadastre cada SQLite como item próprio, inclusive bancos dentro de homes Hermes. Exclua esses bancos e seus arquivos auxiliares `-wal`, `-shm` e `-journal` do tar correspondente para que a cópia do banco use a API online.

Homes Hermes podem conter credenciais. Mantenha o destino em um disco dedicado ou em um filesystem separado, com diretório 0700 pertencente à conta restrita do serviço.

## Execução

O comando de criação usa Python 3.12. `--keep` é opcional e vale 14 por padrão.

```sh
python3.12 deploy/backup/backup.py \
  --manifest /etc/doers-example/backup/manifest.json \
  --destination /var/lib/doers-example/backups \
  --keep 14
```

Cada publicação fica em um subdiretório UTC no formato `YYYYMMDDTHHMMSS.ffffffZ`, com modo 0700 e arquivos 0600. O `manifest.json` registra tipo, nome do artefato, tamanho em bytes e SHA-256. A retenção roda após publicar o novo backup e considera pastas datadas com o manifesto Doers correspondente e apenas os arquivos esperados. Pastas incompletas e pastas com arquivos extras ficam fora da retenção.

Para verificar um backup já publicado, restaure cada artefato em um diretório temporário privado, confira tamanho e SHA-256, execute a verificação de integridade de cada SQLite e liste e extraia cada tar. O resultado temporário é removido ao final, inclusive em falha.

```sh
python3.12 deploy/backup/backup.py \
  --verify /var/lib/doers-example/backups/20261209T021500.123456Z
```

Reserve espaço para uma cópia temporária do backup e a extração dos diretórios. Use um volume protegido como `TMPDIR` se precisar escolher onde a verificação grava os dados restaurados. Cada SQLite é copiado em um estado consistente pela API online. Pastas lidas enquanto há alterações e bancos copiados em momentos diferentes têm pontos de recuperação próprios.

## Instalação exemplificativa

As units de exemplo usam a conta fictícia `doers-backup-example`, o código em `/opt/doers-example/backup` e o destino em `/var/lib/doers-example/backups`. Em uma instalação autorizada, prepare uma conta restrita sem shell interativo com acesso de leitura às origens e ao manifesto. Para bancos em WAL, inclua acesso de leitura aos arquivos auxiliares existentes do SQLite. Prepare o destino em filesystem protegido com proprietário e grupo da conta do serviço e modo 0700.

O timer agenda a criação do backup às 02:15 UTC, com até dez minutos de atraso aleatório. A unit usa identidade restrita, `NoNewPrivileges`, filesystem do sistema protegido, temporário privado, umask 077 e escrita no destino. Adapte os caminhos e `ReadOnlyPaths` antes de usar os exemplos. Execute `--verify` separadamente para testar a restauração.

## Teste local

Os testes criam bancos e diretórios descartáveis e verificam cópia online, retenção, exclusões, links simbólicos e restauração.

```sh
python3 -m unittest discover -s deploy/backup -p 'test_*.py' -v
```

## Próximas etapas de proteção

Adicione criptografia autenticada e teste a recuperação com chaves guardadas fora do servidor. Em seguida, mantenha cópias cifradas fora do host com identidade restrita, retenção independente e alertas de falha.

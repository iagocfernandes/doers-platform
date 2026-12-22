# Backup local do Doers

Este diretório descreve um backup local, privado e verificável para uma instalação do Doers. Os caminhos dos exemplos abaixo são fictícios; o manifesto real do teste controlado está em `manifests/`. Adapte-os somente na instalação autorizada e mantenha cada organização, vínculo Supabase e perfil Hermes no próprio conjunto de dados. Um perfil nunca deve ser substituído pelos dados da raiz ou de outro perfil.

Para M1 na Doers, consulte primeiro a [identidade restrita](M1.md). Ela **não** executa os comandos gerais abaixo nem autoriza o manifesto do teste controlado.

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
    "sqlite": "auto",
    "exclude": [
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

Em itens `directory`, `exclude` aceita padrões `fnmatch` com distinção entre maiúsculas e minúsculas. Padrões com `/` usam o caminho relativo à origem. Os demais padrões usam o nome-base em qualquer nível. Excluir um diretório omite toda a árvore dele **sem inspecionar os descendentes**. Use caminhos físicos absolutos, sem links intermediários, e mantenha o destino fora das origens. Não exclua `cache`, `.cache`, `sockets` ou `*.sock` por conveniência: podem conter arquivos regulares e bancos. Revise também `tmp`, `.npm` e releases antes de adotar o modelo; o volume necessário pode aumentar.

Prefira `sqlite: auto` nos homes. Alternativamente cadastre o banco como item próprio e exclua do tar o banco e seus auxiliares `-wal`, `-shm` e `-journal`. Sem `auto`, o tar copia bytes, não um snapshot online.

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

## SQLite dentro de pastas

Com `"sqlite": "auto"` num item `directory`, cada arquivo que começa com o
cabeçalho do SQLite é copiado pela API online e entra no tar no mesmo caminho,
sem os auxiliares `-wal`, `-shm` e `-journal`. Assim a restauração devolve a
pasta inteira, com bancos consistentes. Se a leitura criar um auxiliar que não
existia, ele volta para o dono e o modo do banco, para o serviço continuar
abrindo o banco depois do backup feito como root.

`--verify` e `--verify-latest DESTINO` também rodam `PRAGMA integrity_check`
nos SQLite restaurados de dentro dos tars.

## Plano antes de gravar

```sh
python3 deploy/backup/backup.py --plan --manifest manifest.json
```

### PRE-01 · Classificar antes de copiar

1. Execute o plano em ambiente privado. Não grava nada; o relatório e os logs de verificação contêm nomes de arquivos. `special` (FIFO, dispositivo ou outro tipo não suportado) bloqueia mesmo sob glob. Sockets Unix ficam em `exclusions` como `socket`, nunca no tar. Se uma entrada desaparecer antes da identificação, repita com a árvore estável.
2. `unclassified_links` lista somente links simbólicos que exigem decisão e bloqueia plano e criação. Confira localmente se os dados necessários estão cobertos por uma origem real do mesmo perfil. **Não aprove em lote.** Para autorizar apenas a omissão, adicione ao item `directory` o mapa `exclude_links` com o caminho relativo exato e o valor de 64 dígitos hexadecimais do plano (SHA-256 dos bytes de `readlink`, sem resolver o alvo). Um alvo classificado alterado exige nova revisão. Omissões explícitas anteriores continuam valendo mesmo para links internos.
3. Repita o plano até saída zero, confira arquivos, bytes, bancos e exclusões; crie a cópia e execute `--verify`. O manifesto privado v1 inclui `exclusions` por artefato (caminho → `pattern`, `socket`, `sqlite-sidecar` ou `symlink:SHA256`) e `exclusions_sha256`. A verificação confere o inventário e rejeita membro excluído no tar. `--publish-status` não o expõe. Cópias v1 antigas sem esses campos continuam legíveis, mas não comprovam exclusões. Hash no próprio manifesto detecta inconsistência, não autentica a origem: preserve uma referência confiável independente. Não publique o manifesto privado com uma versão antiga de `--publish-status`.
4. Para o ensaio, use diretórios novos privados, inclusive no `fetch` (a subpasta UTC não pode existir). Não use `extractall` nem sobreponha um home ativo. Compare separadamente o perfil padrão na raiz e cada `profiles/<id>` com os registros anteriores. A verificação temporária não reativa serviços, não repõe permissões originais nem prova a identidade do conteúdo de arquivos trocados antes do backup. Sockets são recriados pelo serviço. Se falhar, preserve a última cópia verificada e investigue antes de qualquer substituição.

#### Como interpretar os links

- `hardlink_names` conta nomes regulares com `st_nlink > 1`; `hardlink_groups` agrupa por `(st_dev, st_ino)` em cada origem. Todos os nomes precisam estar incluídos no mesmo perfil (raiz ou `profiles/<id>`), em quantidade igual a `st_nlink`. Caso contrário `blocked_hardlink_names` bloqueia a cópia. A contagem não localiza nomes externos, não distingue omissão de caminho externo nem protege contra montagens duplicadas ou alterações concorrentes. Não use bind mounts sobrepostos. Bancos online e auxiliares continuam exigindo um único nome.
- `symlinks` conta os links vistos; `internal_links` conta os que serão recriados, inclusive quebrados com alvo lexical seguro. O plano não segue links. Alvos absolutos internos são rebaseados para relativos. `..` só pode voltar por diretórios conhecidos dentro da origem e do perfil. Travessias, ciclos e cadeias com mais de 40 expansões exigem revisão. A criação recalcula o plano antes de criar o destino e confere os links durante a cópia. Um `--plan` separado não persiste nem fixa a árvore entre comandos.
- A análise das cadeias compara nomes sem distinguir caixa nem formas Unicode canonicamente equivalentes (NFC/NFD). Se dois links tiverem a mesma chave, ambos e as cadeias que dependem deles são recusados, independentemente da ordem. Essa comparação não reescreve os nomes no tar. Os sufixos `/` e `/.` continuam exigindo diretório mesmo após rebase: um link para `regular/` não passa a ler `regular`.
- O inventário fica no próprio tar: o primeiro nome do inode leva os dados; cada referência posterior aponta para ele e traz `DOERS.link` em PAX com tamanho e SHA-256. Para simbólicos o campo contém o SHA-256 do alvo relativo armazenado. `links_sha256` no manifesto privado vincula o conjunto ordenado ao artefato sem inflar o JSON. Use leitores atualizados. Para extração manual com o módulo, use `restore_tar(arquivo, destino_novo, item.exclusions, item.links_sha256)` com o `Artifact` validado.
- `--verify` e `fetch` convencional conferem as referências e restauram arquivos independentes (reserve espaço para `bytes` lógicos, não apenas dados únicos). Só instalam simbólicos após validar o tar e conferem `readlink`. O progressivo valida inventário, confinamento e conteúdo único em fluxo, sem materializar a árvore ou seguir links. As cotas progressivas ainda se aplicam.

Prova sintética: `python3.12 -m unittest discover -s deploy/backup -p test_links.py -v` e `python3.12 -m unittest discover -s deploy/backup -k PolicyTest -v`.

- Use árvores confiáveis e estáveis do plano à cópia e durante a leitura dos artefatos. Não concorra com retenção, renomeações ou trocas de arquivos. A API SQLite reabre por caminho; validar identidade antes e depois não garante conteúdo estável nem atomicidade entre bancos. Se não puder estabilizar a árvore, use snapshot isolado.
- Em `sqlite: auto`, mesmo uma base excluída por padrão pode ter o cabeçalho lido para identificar auxiliares. Com base SQLite, eles constam como `sqlite-sidecar`; sem essa identificação, o sufixo sozinho não exclui nada. Um padrão que exclui diretório impede a inspeção de toda a subárvore.
- Se um link autorizado virar arquivo regular, `exclude_links` não o exclui: ele volta às regras de arquivo e será copiado salvo outra exclusão. Refaça o plano e reclassifique antes de prosseguir. Após restaurar, confira dono, grupo e permissões antes de reativar serviços: diretórios nascem 0700, arquivos 0600, sem restaurar bits de execução.
- Reserve uma árvore exclusiva para `--publish-status`, sem aliases nem sobreposição com os backups. O status sanitizado é legível pelo monitor; não use a pasta privada como destino.

## Cópia externa cifrada

`offsite.py push` pega o backup local mais novo e válido, empacota em tar,
cifra com `age -R` e envia com `rclone rcat`. No servidor fica só a chave
pública. Depois do envio, confere o tamanho do objeto no destino e grava um
recibo em `DESTINO/offsite/STAMP.json`. Se o recibo já existe, não envia de
novo. Use caminhos sem links, inclusive para os recibos. O envio usa o mesmo
lock da criação e retenção. Falha de empacotamento, transmissão ou subprocesso
impede o recibo, mas pode deixar um objeto parcial no destino. O recibo não
prova recuperação: verifique a cópia local e teste o `fetch` separadamente.

`offsite.py fetch` roda fora do servidor, com a chave privada. Baixa, decifra,
extrai com segurança e roda a mesma verificação de `--verify`.

```sh
python3 deploy/backup/offsite.py --rclone-config rclone.conf fetch \
  --object doers-offsite:doers-backups/vps/STAMP.tar.age \
  --identity doers-backup.key --into /caminho/privado
```

### PRE-01 · Capacidade antes da transferência

Com CPython 3.12, prepare `--into` próprio 0700, vazio, fora das origens e
artefatos, no volume a medir. Os comandos abaixo são locais, não chamam age
ou rclone. Use a mesma classe no `fetch --progressive`. Sem a opção vale
`standard` (100.000 membros e 16 MiB de nomes + PAX). Só o operador pode
selecionar `expanded` (130.000 e 32 MiB); não há promoção automática nem
opção no pacote. Não muda o formato ou os limites por entrada.

```sh
set -- --into /volume/privado/ensaio --budget-bytes 1073741824 \
  --reserve-bytes 4294967296 --capacity-class expanded
python3.12 deploy/backup/offsite.py capacity --manifest /controle/origens.json "$@"
# Após criar a cópia, antes de transferir, substituir STAMP pelo diretório exato:
python3.12 deploy/backup/offsite.py capacity --folder /copias/STAMP \
  --sqlite-policy /controle/bancos.json "$@"
```

- `--manifest` é **só estimativa** (`verified=false`), mesmo com saída zero.
  Percorre as origens com as regras de criação e serializa cabeçalhos reais,
  inclusive provas de links de largura fixa. Usa tamanho corrente dos bancos
  e zero para tamanhos ainda desconhecidos do manifesto e dos tar.gz externos.
  Consolidação WAL, PAX de tamanho após compressão e mudanças na árvore podem
  alterar a previsão. Não valida conteúdo, política, tamanho do JSON final,
  nem espaço para criar o backup. Não use o resultado para autorizar envio.
- `--folder` reconstitui o tar do envio num pipe e executa a verificação
  progressiva completa nesse volume. Exija saída zero, `verified=true` e,
  quando exigir bancos nas árvores, `mode=progressive-sqlite-policy` com a
  contagem esperada. Não certifica outra pasta, volume ou momento. Mantenha
  o conjunto estável: `push` continua escolhendo o mais recente, não chama
  `capacity` nem vincula o resultado. O leitor revalida do zero até EOF.
- `members` inclui manifesto, artefatos e entradas internas; some `name_bytes`
  (UTF-8) e `pax_bytes` (payload, sem padding). `allocation_bytes` arredonda
  o maior arquivo temporário; `budget_margin_bytes` desconta essa alocação do
  orçamento e `disk_margin_bytes` desconta do livre local também a reserva e
  uma unidade extra. Não é garantia de espaço futuro. Erro ou ausência de
  relatório não confirma capacidade. A saída de `capacity` omite identificadores.

Prova opcional em filesystem privado com suporte a muitos hard links por inode:
`python3.12 -IB deploy/backup/scale_capacity.py` (reserve 12 GiB livres em
`TMPDIR`). Cria 127.461 entradas internas, 40.675 referências adicionais,
dois perfis e dois SQLite. Compara estimativa e leitor, exige recusa padrão,
mede CPU e RSS por processo e amostra o temporário (pode perder picos breves).
Os tetos ampliados deixam margem sobre esse cenário, não são limites de RSS.

### PRE-01 · Ensaio progressivo (opcional, sem restauração persistente)

Use `progressive.py` ao lado de `offsite.py` e `backup.py`. Exemplo com
`[fixture]` de `type = local` em um arquivo rclone isolado, chave de teste e
`STAMP` substituído pelo identificador UTC exato do objeto gerado por `push`:

```sh
python3.12 deploy/backup/offsite.py --rclone-config local.conf fetch \
  --object fixture:/volume/fixture/STAMP.tar.age --identity teste.key \
  --into /volume/privado/ensaio --progressive \
  --sqlite-policy /volume/controle/bancos.json \
  --budget-bytes 1073741824 --reserve-bytes 4294967296
```

Prepare `bancos.json` **independentemente da cópia**, a partir da configuração
confiável que identifica cada perfil. Mantenha-o protegido contra alterações,
fora da restauração e do objeto; não o derive do manifesto recebido. Exemplo:

```json
{"home.tar.gz": ["state", "profiles/b/state"]}
```

O objeto e as listas devem ser não vazios. Cada chave é o nome exato do artefato
de diretório; cada valor lista caminhos POSIX relativos exatos, sem glob ou
fallback. Neste exemplo ambos os arquivos precisam existir como SQLite com
cabeçalho e `integrity_check` válido, mesmo se o digest tiver sido recalculado.
Exige inventário `explicit-v1`; não aceita caminho excluído, diretório no lugar
do banco ou colisão de caixa/NFC. Bancos avulsos declarados como `sqlite` e
outros bancos detectados por cabeçalho continuam sendo verificados.

Exija saída zero e `mode=progressive-sqlite-policy`, com `required_sqlite=2`
neste exemplo. Sem `--sqlite-policy`, o ensaio anterior (`progressive-check`,
`required_sqlite=0`) **não exige bancos nas árvores**: um banco ausente ou
sem cabeçalho pode passar. O `fetch` convencional não aceita essa opção.

Use um volume protegido e estável, sem outros escritores. `--into` deve ser
novo ou próprio 0700, sem links. O exemplo limita o arquivo temporário a 1 GiB
e exige preservar 4 GiB livres. Ambos os números são obrigatórios e positivos.
O maior **arquivo descomprimido individual**, inclusive cada banco inteiro,
precisa caber, arredondado à unidade de alocação. O programa confere o espaço
antes de criar o arquivo, durante a escrita e após `fsync`; não dimensione pelo
`.age` ou `.gz`. A reserva não é uma quota do sistema: metadados, snapshots,
outras gravações ou falhas do volume ainda podem consumir espaço. ENOSPC é
erro. Cada temporário 0600 é removido antes do próximo, inclusive em falha
tratada; após interrupção abrupta, examine a pasta privada antes de reutilizar.

O ensaio lê os dois níveis de tar em fluxo. Exige o formato produzido aqui
(manifesto primeiro, registros completos), inventário sem faltas
ou sobras, tamanho e SHA-256, exclusões quando presentes, caminhos seguros e
`integrity_check` nos SQLite. Após `fsync`, relê e compara tamanho e SHA-256
de cada temporário com os bytes recebidos. Recusa colisões de caixa/normalização e auxiliares
de bancos não consolidados. Só emite sucesso após fim dos tars, gzip, age e rclone.

Limites dos dois ensaios progressivos (não se aplicam ao `fetch` normal):

- JSON UTF-8 sem chaves repetidas em qualquer nível: manifesto até 4 MiB,
  política até 256 KiB. Antes do parse, até 65.536 ocorrências somadas de
  `,`, `{` e `[` por documento, inclusive em strings. Até 1.024 artefatos e
  20.000 exclusões no total.
- Por padrão até 100.000 membros (inclusive diretórios, manifesto e artefatos), 16 MiB
  somando nomes UTF-8 e payloads PAX nos dois níveis juntos. Caminho até
  4.096 bytes e 128 componentes. No máximo um PAX local de 8 KiB por membro
  (`path`, `size`, `mtime`; em links também `linkpath`, `DOERS.link`); sem PAX global, GNU longname ou sparse. As guardas
  usam detalhes internos do tarfile do CPython 3.12; reteste ao trocar de versão.

São limites de entrada, não limites de RAM, CPU, tráfego ou expansão total.
Use só origem controlada: não é sandbox, não autentica o remetente nem prova
frescor ou identidade do conteúdo (outro SQLite válido pode ocupar o caminho).
`peak_payload_bytes` é o maior arquivo em bytes lógicos, não uma medição do
volume. Em falha, corrija a causa e repita desde o início.

**Não sobra uma cópia utilizável.** O ensaio não prova que todos os caminhos
podem coexistir no destino, que as origens esperadas estavam no manifesto,
que perfis tinham o conteúdo correto na captura, nem que bancos e arquivos
representam um instante comum. Para recuperar, faça `fetch` normal em pasta
nova com espaço para o conjunto e `TMPDIR`, confira a restauração integral e
releia separadamente os marcadores da raiz e de cada `profiles/<id>`.

Prova local opcional com `age`, `age-keygen` e `rclone` no PATH:
`DOERS_LOCAL_AGE_TEST=1 python3.12 -m unittest discover -s deploy/backup -v`.
Gera chave efêmera, dois perfis e uma árvore com oito arquivos aleatórios de
1 MiB, compara os picos amostrados de arquivos em `--into` + `TMPDIR` (sem
origem e objeto local; amostragem pode perder picos breves) e trunca a cópia
sintética para conferir a recusa.

## Instalação no teste controlado

O manifesto real fica em `manifests/teste-controlado.json`: só caminhos, sem
segredos. As units `doers-backup.*` e `doers-backup-offsite.*` são as usadas no
servidor. O procedimento completo, com verificação e reversão, está em
[docs/operacao/janelas/marco-4-backup.md](../../docs/operacao/janelas/marco-4-backup.md).

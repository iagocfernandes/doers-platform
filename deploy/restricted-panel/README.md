# Publicador restrito do painel Doers

Este mecanismo autoriza **uma atualização estática específica de Brasília e seu rollback**, não deploy arbitrário de commits nem Docker/root geral para o agente. A instalação é uma ação explícita do administrador da VPS, com checksum do instalador e execução do mesmo buffer verificado. Até o administrador instalar e o estado externo ser relido, nenhuma autorização é considerada ativa.

## Escopo

- Base aprovada: `doers-platform:20261114-mobile-labels`, image ID fixado no código e três checksums do source publicado.
- Destino aprovado: `doers-platform:20261114-office-brasilia-796d413`.
- Exatamente sete assets públicos são embutidos e verificados por SHA-256; não há caminhos, comandos, imagens, SHAs ou ambiente fornecidos pela requisição.
- O backport parte do source realmente publicado, preservando o backend anterior. A main mais nova contém personalização/backend ainda não publicados e não deve ser implantada integralmente a cegas para levar apenas a iluminação.
- A imagem deriva da base imutável local e apenas faz COPY dos sete assets. Não possui RUN, npm/pip install ou migração. O container mantém as mesmas permissões e mounts do compose existente.

## Fronteira administrativa

O administrador instala `/usr/local/libexec/doers-panel-publisher.py` e as units `doers-panel-publisher.path/.service`. O processo do Steve continua sem sudo e sem acesso ao socket Docker. Apenas o worker fixo, root-owned, pode usar Docker; ele nunca recebe argumentos arbitrários.

O grupo Unix 987 pode criar os marcadores em `/srv/doers/platform/panel-publisher/requests`; somente marcadores regulares pequenos, sem hardlinks, de UID0/999 são aceitos. Conteúdo não é interpretado. Essa autorização é do usuário Unix compartilhado, não constitui isolamento adversarial entre perfis Hermes desse mesmo UID.

- `deploy.request`: publica somente a versão embutida aprovada.
- `rollback.request`: restaura somente a base aprovada.
- Dois marcadores simultâneos são rejeitados.
- Symlinks, marcadores oversized e destinos diferentes são rejeitados.
- Estado externo root-owned para leitura: `/srv/doers/platform/panel-publisher/status.json`.

O worker é oneshot, sem porta de rede. O systemd observa somente os dois nomes fixos de marcador. O caminho do worker, unidades, backups de compose e payload instalado não são graváveis pelo agente. O instalador recusa sobrescrever uma autorização administrativa existente; aprovar uma versão nova exige revisão administrativa separada, não substituir um SHA na requisição.

## Publicação e reversão

Há trava exclusiva, nova verificação da base/compose, preservação do modo original do compose (inclusive 0600), release distinta e imagem anterior preservada. Só `panel` é recriado, com `--no-deps`; gateway, Office, controles e provedor não são reiniciados. PIDs/restarts desses serviços são comparados antes/depois.

O sucesso exige container saudável, hashes dos sete assets obtidos pelo HTTPS público e backend byte a byte igual antes de atualizar o symlink do source. Em falha após a troca do compose, o worker tenta restaurar o painel anterior. Se uma operação expirar/ficar ambígua, ler estado, imagem/release e assets antes de qualquer nova solicitação. Não apagar a pasta de release para forçar retry: colisões e alterações administrativas externas exigem inspeção.

## Testes

`python3 -m unittest discover -s deploy/restricted-panel -p 'test_*.py' -v`

São testes com filesystem temporário e Docker/serviços simulados, não comprovação de publicação. Cobrem payload, bloqueio sem root, ambiente filtrado, argumento panel-only, modos de arquivo, idempotência, rollback, mudanças administrativas, symlinks e marcadores. As units também foram validadas offline por `systemd-analyze verify`.

O frontend de backport foi exercitado separadamente em fixture sintética: 18 testes unitários, 19 checks gerais browser e 9 checks desktop/mobile × UTC/Tokyo com horário e uniforms de iluminação equivalentes. Não houve deploy real nesses testes e não se certifica Safari/iOS nem GPU física.

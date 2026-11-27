# Publicação do WhatsApp do Steve original

## Atualizar o piloto para pareamento autônomo

Este procedimento avança a instalação que já recebeu o piloto do Steve original. A base Git para calcular o delta é `8fb6d9bf2e5d29f765bc032c92d6d99b71f9d4cc`. O inventário registra a identidade do predecessor ativo e permite preservar correções instaladas em cada superfície.

### Preparar o pacote

1. Gere o modelo em uma pasta privada da estação de trabalho.

   ```sh
   umask 077
   python3 -B deploy/restricted-panel/make-steve-whatsapp-bundle.py \
     --inventory-template > "$inventory"
   ```

2. Preencha as tags e IDs integrais das imagens em execução para os containers `doers-platform` e `doers-integration-settings-f962982e`. Confirme a árvore efetiva do observador e anote os hashes SHA-256 das configurações atuais. Registre apenas o hash do binding de settings. Use `null` para uma ausência verificada. Reserve dois GIDs distintos e disponíveis para os grupos do painel e do executor. A preparação confirma os grupos pelo NSS e a aplicação os cria como grupos de sistema vazios se necessário.
3. Capture apenas os arquivos de aplicação listados em `files` e calcule seus hashes. Organize as cópias como `$capture/panel/backend/tenant_integrations.py`, `$capture/settings/backend/integration_configuration_service.py` e `$capture/observer/backend/whatsapp_status_service.py`. Arquivos ausentes têm valor `null` e ficam sem cópia. Se o Git e a captura divergem, o builder usa uma mesclagem de três vias e interrompe no arquivo que precisa de conciliação. Revise essa mesclagem antes de aprovar o manifesto. Guarde a captura e as configurações administrativas em armazenamento privado.
4. Forneça as duas wheels pinadas documentadas abaixo e a cópia de `libatomic.so.1.2.0` cujos bytes conferem com SHA-256 `9d8a34468e614a71a6427dbabb0ac24eb8cb1e324dc6aa3bf95eb6f59201f000`. Monte o bundle com o SHA final da release consolidada.

   ```sh
   inventory_sha=$(shasum -a 256 "$inventory" | cut -d' ' -f1)
   python3 -B deploy/restricted-panel/make-steve-whatsapp-bundle.py \
     --revision "$commit" --onboarding-inventory "$inventory" \
     --inventory-sha256 "$inventory_sha" --capture "$capture" \
     --wheel-dir "$wheels" --libatomic "$libatomic" --output "$bundle"
   ```

### Conferir, preparar e publicar no Linux

Um operador transfere o bundle para um diretório administrativo de propriedade root com escrita de grupo e outros desativada. Antes de executar, ele compara o SHA-256 do instalador e do manifesto com os valores aprovados localmente. As etapas usam o mesmo pacote.

```sh
/usr/bin/python3 -I "$bundle/steve-whatsapp-release.py" check \
  --bundle "$bundle" --manifest-sha256 "$manifest_sha"
/usr/bin/python3 -I "$bundle/steve-whatsapp-release.py" stage \
  --bundle "$bundle" --manifest-sha256 "$manifest_sha"
/usr/bin/python3 -I "$bundle/steve-whatsapp-release.py" apply \
  --bundle "$bundle" --manifest-sha256 "$manifest_sha"
```

- **check** compara a identidade das imagens e o predecessor arquivo por arquivo. Confere o hash separado do executor ativo no piloto, seu drop-in `90-doers-node-library.conf`, binding, metadados da sessão 0700, diretório do socket 0750, Yama, GID primário 987 do painel, cgroup v2 com driver systemd, grupos dedicados, gateway ativo e ausência de pareamento ou recuperação em andamento.
- **stage** prepara somente as duas camadas aprovadas a partir das imagens locais. Testa as importações dos containers sem rede, a sintaxe das units, o renderizador com texto sintético e o Node pinado sob UID 999, sem executar o bridge. O overlay do observador carrega apenas os módulos usados pelos serviços privados e pelo worker root.
- **apply** refaz o preflight, instala a chave de 32 bytes uma única vez com publicação exclusiva e metadados `root:doers-whatsapp-panel-ticket 0440`, instala a slice e atualiza em lugar os metadados do diretório do socket. O mount readonly do painel aponta só para o arquivo da chave. O executor recebe apenas o grupo de replay. O publicador comprova origem do peer do settings, grupos em execução, abertura da chave pelo painel sem ler seu conteúdo, saúde, hashes e sockets. A última etapa habilita o timer. A migração Supabase e o ensaio de WhatsApp no painel seguem a coordenação do release.

Para reverter, use o mesmo manifesto com `rollback`. O publicador fecha a entrada de novos pareamentos parando o timer, verifica se o worker acabou e usa uma leitura privada de status do executor antes de parar sua unit. Se existir preparação, sessão candidata, manutenção, drenagem ou recuperação, reconcilie a operação antes da reversão. A reversão repõe os bytes das configurações anteriores, os digests das imagens e os metadados do diretório do socket. Guarda a chave, os grupos dedicados, o banco de replay, os registros de ativação e as credenciais da sessão. A revisão de arquivos administrativos e digests recusa sobrescrever mudanças posteriores.

A prova de CI executa a unit e o timer da release em uma VM Ubuntu descartável com uma sessão sintética vazia. O preflight e o `stage` do host verificam Node, libatomic e as imagens efetivamente instaladas. Trate qualquer divergência como pedido de conciliação do inventário.

## Primeira publicação com janela manual

O pacote deriva do painel Hostinger já publicado com o filtro de agentes arquivados e da imagem ativa do serviço de configurações da Doers. O observador segue em uma árvore de código própria. O gateway, o serviço de voz, Office, controles, provedores, Gustavo e os outros serviços de configuração ficam fora da troca.

A publicação instala o executor de pareamento inativo. A janela de QR e a promoção da sessão têm procedimento e aprovação próprios. As listas de contatos e grupos continuam sem escrita enquanto os opt-ins do observador estiverem desligados. A interface usa a observação efetiva e mostra quando a política ainda aguarda recarga.

## Preparar o pacote local

1. Use o commit aprovado do worktree. Salve duas cópias do código de aplicação vivo obtidas por leitura do container. O empacotador verifica os hashes fixados e mescla somente o delta do WhatsApp sobre as duas cópias. Preserve as cópias em diretório privado.

   ```text
   /app/backend/integration_configuration_service.py  doers-integration-settings-f962982e
   /app/backend/tenant_integrations.py                 doers-platform
   ```

2. Baixe as wheels oficiais com hash fixado na estação de trabalho. O estágio na Hostinger usa as wheels do pacote, sem baixar nem instalar pacotes no Python global.

   ```sh
   python3 -m pip download --index-url https://pypi.org/simple --no-deps \
     --only-binary=:all: --require-hashes \
     -r deploy/restricted-panel/steve-whatsapp-qr-requirements.txt \
     --dest /caminho/privado/wheels
   ```

3. Empacote os arquivos. Guarde os SHA-256 informados para conferência administrativa.

   ```sh
   python3 deploy/restricted-panel/make-steve-whatsapp-bundle.py \
     --revision COMMIT_APROVADO \
     --live-settings /caminho/privado/settings-integration_configuration_service.py \
     --live-panel-tenant /caminho/privado/panel-tenant_integrations.py \
     --wheel-dir /caminho/privado/wheels \
     --output /caminho/privado/steve-whatsapp-bundle
   ```

4. Transfira a pasta do pacote para um diretório administrativo na Hostinger. Mantenha owner root e retire escrita de grupo/outros em todos os diretórios e arquivos. Confira o SHA-256 do instalador e do manifesto contra os valores locais antes de executar.

## Preparar e aplicar na Hostinger

A identidade administrativa confere o hash prévio do binding de configurações da Doers localmente, sem revelar seu conteúdo. O instalador valida o mount readonly e a identidade original, acrescenta apenas `whatsapp_pairing_socket` no vínculo exato e guarda a cópia anterior como root 0600. O processo repete a comparação de bytes no rename. A mudança não depende da leitura do binding pelo agente.

```sh
bundle=/root/steve-whatsapp-bundle
manifest_sha=SHA256_APROVADO_DO_MANIFESTO
binding_sha=$(sha256sum /srv/doers/platform/integration-settings/f962982e-bb37-4799-9313-237e7f0a62fa/bindings.json | cut -d' ' -f1)

/usr/bin/python3 -I "$bundle/steve-whatsapp-release.py" stage \
  --bundle "$bundle" --manifest-sha256 "$manifest_sha" --binding-sha256 "$binding_sha"

/usr/bin/python3 -I "$bundle/steve-whatsapp-release.py" apply \
  --bundle "$bundle" --manifest-sha256 "$manifest_sha" --binding-sha256 "$binding_sha"
```

O **stage** prepara duas imagens derivadas da base local, verifica importações offline e grava o backup e o código no diretório da release. Um serviço transitório sem rede roda o interpretador do host como UID 999/GID 987 e verifica um PNG de texto sintético com as wheels privadas. O **apply** troca somente a imagem do painel, a imagem de configurações Doers, a árvore do observador e os metadados de socket/pareamento. O socket novo é montado readonly somente no container Doers. A unit do executor fica inativa e sem arquivo de armamento. O código confere health do painel, hashes HTTP de assets, os dois digests em execução, sockets e continuidade dos serviços protegidos.

Após `applied`, o titular verifica **Canais → WhatsApp** no Steve original. Registre somente estados, que a conta autorizada foi reconhecida, o número de arquivos conferidos e os digests. Qualquer QR real depende da janela separada descrita em [procedimento de pareamento](../../notes/legacy-whatsapp-qr-rollout.md).

O manifesto da troca é instalado como root `0600` em `/etc/doers/whatsapp-native-pairing-cutover.json` e fixa o utilitário da release e o hash esperado do bridge. O operador habilita a janela somente após `--check-qr`. O comando abaixo é para a janela coordenada, após a publicação.

```sh
release=/srv/doers/platform/releases/steve-whatsapp-COMMIT12
env -i PATH=/usr/bin:/bin PYTHONPATH="$release/observer" /usr/bin/python3 -B \
  "$release/whatsapp_native_pairing_cutover.py" --check-qr
```

## Reverter

Confirme que não há janela armada ou executor ativo. Execute com os mesmos bytes do pacote e o mesmo hash de manifesto:

```sh
/usr/bin/python3 -I "$bundle/steve-whatsapp-release.py" rollback \
  --bundle "$bundle" --manifest-sha256 "$manifest_sha"
```

A reversão restaura as duas imagens anteriores, os três arquivos administrativos e os bytes anteriores do binding de configurações. A imagem anterior do painel já inclui o filtro de arquivados. Os bancos, o gateway e a sessão permanecem em uso. Se outro operador alterou o binding, os arquivos administrativos ou uma imagem depois da preparação, pare na mensagem de divergência e compare o registro local antes de tentar novamente.

Uma saída interrompida depois de `applying` pode ser reconciliada com `rollback`. Estado `staging` pede inspeção do diretório e das imagens derivadas antes de uma nova preparação. Não reutilize um pacote apenas pelo nome da tag. A publicação exige os hashes aprovados e os digests observados.

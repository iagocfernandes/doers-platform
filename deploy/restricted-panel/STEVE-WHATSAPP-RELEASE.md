# Publicação do WhatsApp do Steve original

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

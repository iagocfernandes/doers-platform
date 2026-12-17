# Publicador de apps (legado)

`doers-app-publisher.py` foi copiado sem alterações de
`/usr/local/libexec/doers-app-publisher.py` em 17/12/2026, só para leitura. No
servidor, ele roda como root por `doers-app-publisher.timer`, a cada 10
segundos.

O publicador aceita um pedido em `/srv/doers/platform/app-publisher/requests`.
O pedido pode trocar arquivos de `dist/` e `.py` de `backend/`. Com ele, o
publicador gera uma imagem só com COPY, recria o painel e desfaz tudo se a
verificação pública falhar.

Estado em 17/12/2026:
- O status registra a release `20261114-office-auto-only-07e3794`. O painel no
  ar já é outro build. Por isso, um pedido novo seria recusado: o ponteiro
  `app` não bate com o registro. Na prática, o publicador está parado.
- As units estão no próprio script (função `install`). Elas são iguais às
  instaladas em `/etc/systemd/system/doers-app-publisher.{service,timer}`.

Destino: o marco 5 do [PLANO](../../docs/PLANO.md) troca a publicação para o
deployer (`deploy/deployer/`) e desliga este timer. Não instale de novo.

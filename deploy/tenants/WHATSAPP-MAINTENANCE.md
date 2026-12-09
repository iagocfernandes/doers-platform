# WhatsApp conectado: manutenção separada do preflight

Uma sessão real conectada continua bloqueando o updater, mesmo quando o gateway informa `fatal / adapter_unavailable`. Esse estado foi observado com bridge conectado e fila zero: faltavam os fatos PM do Node da própria imagem. Não é permitido tratar esse telefone como desconectado nem chamar `whatsapp_disconnect`, `/doers/disconnect`, `logout()` ou arquivar suas credenciais para contornar a proteção.

`record_tool_facts.py` funciona somente no build root com `DOERS_IMAGE_BUILD=1`. Confere versão e binário contra o lock Hermes, usa `Facts.record` e `tree_digest` nativos e grava apenas o Node de `/opt/tools/node`, com facts legíveis e imutáveis na imagem. Não copia facts de outro runtime. O smoke `verify_whatsapp_adapter.py` verifica seleção nativa, digest e `_preflight()` do adapter em home descartável, com rede desativada e sem autenticar/enviar mensagens.

## Procedimento proposto; exige autorização da janela antes de executar

A imagem é um único container, com raiz imutável. Corrigir a descoberta PM exige trocar a imagem e reiniciar o transporte. Não há reload seguro que mantenha o processo Node atual dentro de uma imagem nova. A janela deve ser anunciada como **45–90 segundos**, considerando os15s de drenagem do protocolo e o startup observado do runtime; não prometer5–15s.

1. Prepare o commit/CI, imagem e testes antes da janela. Confira identidade do container, gateway/API/Office sem runs, nenhuma autorização de provedor ou comando pendente, cron vazio e bridge `/health` com sessão própria e fila zero. Preserve `enabled`, `session_path`, diretório e arquivos de autenticação; não imprima os valores.
2. Feche somente as admissões UID999 no pai dos sockets com a ACL temporária já usada pelo updater. Instale regras **temporárias** de DROP nas duas direções de `DOCKER-USER`, limitadas à rede Gustavo `172.31.240.0/24`. Loopback do namespace continua acessível para health. Essas regras não devem ser salvas como firewall permanente. Elas impedem novas entregas/ACKs enquanto a fila existente é conferida. Se a fila ficar não vazia, abortar e restaurar rede/ACL; não consumir `GET /messages` nem ler mensagens para obter silêncio.
3. Com rede externa suspensa, confirme novamente zero runs e fila zero estável em pelo menos três observações. Confirme metadata estável do arquivo de credenciais próprio e nenhum writer ativo. Termine **somente o processo bridge identificado no namespace Gustavo**, com SIGTERM, depois de verificar UID, commandline e fingerprint de início. É o mesmo mecanismo de encerramento de transporte usado pelo adapter nativo. Não faça logout, não apague/renomeie sessão e não escreva `enabled:false`. Aguarde listener e processo desaparecerem; mantenha a rede suspensa para impedir reconnect prematuro.
4. O preflight pode então aceitar apenas `whatsapp=fatal/adapter_unavailable` junto de prova atual de **nenhum listener e nenhum processo bridge**, além dos demais guardas. Execute o updater com rollback de código/env e sem restauração de bancos. Assim que o novo container correspondente à imagem aprovada substituir o anterior, remova as duas regras temporárias para permitir reconexão pelo adapter corrigido usando a mesma sessão. Mantenha a ACL externa até confirmar health da API e do WhatsApp, vínculo da sessão e ausência de QR novo. Não envie mensagem de teste.
5. Se o adapter não reconectar dentro da janela, preserve os arquivos e reporte o estado real. Rollback não restaura SQLite ou credenciais antigas. Na imagem antiga, se necessário, uma operação privada de conectar pode reabrir o transporte **usando a sessão existente**, sem logout/envio. Exigência de QR/passkey será entregue à pessoa; não fazer pareamento automatizado para esconder a falha. Regras temporárias e ACL original precisam ser restauradas também em erro/cancelamento; verificar explicitamente que nenhuma trava permaneceu.

Este arquivo é um plano, não uma autorização nem evidência de manutenção executada. A etapa de suspensão/retomada precisa de um operador/orquestrador único, com cleanup garantido e monitoramento da substituição do container para retirar o bloqueio de rede no momento correto. Até essa aprovação, produção permanece conectada na imagem atual.

## Executor administrativo

`transport_update.py` implementa essa janela separada. Instale a cópia revisada em `/srv/doers/tenants/gustavo/ops/transport_update.py`, root-owned, sem escrita para o tenant, junto de `tenant_profile.py` e da pasta `profiles/` do catálogo público revisado. O modo padrão apenas consulta. A execução exige `--apply --transport-restart --source-release RELEASE --commit SHA`, manifesto aprovado e revisão do operador; não é acionada pelo painel.

O executor aceita `--tenant <slug>` com `gustavo` como padrão. Um slug
desconhecido é recusado antes da drenagem ou de qualquer alteração. Comando
para a janela descrita neste documento:

```sh
python3 /srv/doers/tenants/gustavo/ops/transport_update.py \
  --tenant gustavo --apply --transport-restart \
  --source-release RELEASE --commit SHA
```

O worker e o cleanup transitórios herdam o mesmo tenant selecionado pelo
executor, inclusive quando o executor é chamado sem a opção e usa `gustavo`.

Quando a imagem for reconstruída para o transporte, o build deve preservar o
usuário do perfil com `--build-arg TENANT_USER=doers-gustavo` (junto de
`TENANT_UID` e `TENANT_GID`).

O worker roda em serviço systemd transitório com limite de tempo e `ExecStopPost` para repetir a limpeza mesmo se ele for encerrado. Regras temporárias entram antes do RETURN do Docker e são removidas com verificação de ausência. A limpeza é idempotente e preserva trabalhos que surgirem depois da retomada da rede, reportando acompanhamento necessário em vez de interrompê-los. Não usa logout nem lê conteúdo das credenciais ou das mensagens.

Os testes `test_transport_update.py` simulam fila ocupada/desconhecida, identidade de processo, falhas de rede, limpeza repetida, encerramento do protocolo e troca rápida de container. O executor não precisa ser incorporado à imagem do agente: ele é uma ferramenta administrativa externa e sua cópia instalada deve corresponder ao hash revisado.

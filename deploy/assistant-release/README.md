# Release administrativa: conexões de assistentes

Este procedimento está preparado, não executado. Não instala nem altera publicadores,
não modifica a infraestrutura automaticamente e não comprova o estado atual do VPS.
A base aprovada é `8895a8001481171d326bc867465efd28c9ebe44c`.

## Evidência de isolamento e limitações

O código de `deploy/tenants` define UID 22001:GID 987, filesystem raiz somente
leitura, capabilities removidas, namespace de rede próprio, API Hermes em loopback
sem portas publicadas e sockets separados. O bootstrap registra `profile_management`
e `supervise.py` inicia o broker de controle; portanto o contrato suporta perfis.
O smoke histórico só observa `default`, não comprova perfis adicionais nem que a
imagem atualmente publicada contém a implementação. Perfis no mesmo tenant
compartilham o container; não alegar isolamento por perfil.

Antes de inscrever um binding, um administrador precisa comprovar, somente por
inspeção: container saudável, montagens, usuário, imagem, entrypoint/supervisor,
namespace e firewall; o socket exato deve estar montado naquele container e no
painel. Fazer leitura `profiles_list` e `snapshot` com a identidade do painel,
sem modificar agentes. Ausência ou dúvida mantém o binding fora da inscrição.
Não executar o `isolation_smoke.py` histórico sem revisão: ele pressupõe tenant
novo, ausência de auth/WhatsApp e provedor desconectado; pode falhar corretamente
num tenant já configurado. Não executar pairing, inferência ou mensagens.

## O que exige administrador

1. Aplicar a migration revisada pelo mecanismo de banco autorizado, após testes
   RLS/SQL no banco temporário. Não provisionar service-role para o painel.
2. Criar `/srv/doers/platform/assistants` como `999:987`, modo `0700`, fora do Git.
   O SQLite e os arquivos auxiliares ficam nesse único volume persistente. Não
   montar home, `.env` de agentes, chaves SSH ou Docker socket no painel.
3. Preparar a configuração privada aprovada e o Compose candidato. Não alterar
   regras de firewall, unidades, publicadores ou runtimes como parte desta release.
4. Verificar CI do SHA final e aprovar o manifesto, imagem e hashes privados.
   Executar `apply-approved` pelo procedimento administrativo específico, com os
   bytes do script previamente revisados, não concedendo sudo/Docker/SSH root ao agente.

Valores da configuração (sem tokens):

```text
DOERS_ASSISTANT_PUBLIC_ORIGIN=https://doers.srv1954243.hstgr.cloud
DOERS_ASSISTANT_DB=/var/lib/doers-assistants/connections.sqlite
DOERS_ASSISTANT_CONTAINER_BINDINGS=ORG_UUID/AGENT_UUID=/run/doers-gustavo/control/broker.sock
```

O último valor só inclui bindings comprovados; múltiplos pares são separados por
vírgula. Não preencher um UUID de exemplo nem incluir o host Steve por conveniência.
O Compose candidato, em `config/assistant-compose.approved.yml`, preserva o
Compose ativo, alterando somente a imagem, essas três variáveis e a montagem
`/srv/doers/platform/assistants:/var/lib/doers-assistants:rw`.
`platform.env` e bindings continuam privados. O script compara o Compose resolvido
com o ativo e recusa qualquer outra mudança, salvo o mount específico do piloto
quando incluído na aprovação abaixo. Não imprime os valores desses arquivos.

## Preparar e verificar sem publicar

Após finalizar e revisar o commit, usar Python 3.12:

```sh
python3 deploy/assistant-release/release.py prepare --commit SHA_COMPLETO --output /tmp/doers-assistants-SHA
python3 -m unittest discover -s deploy/assistant-release -p 'test_*.py' -v
```

`prepare` lê somente bytes do commit, exige descendência da base aprovada e allowlist
de delta, recusa deleções/symlinks e gera `manifest.json` mais `source/` com
`SOURCE_COMMIT` e `publication-manifest.json`. Mudanças em `backend/platform.py`
só passam quando são a adição do getter `control_socket`, comparada por AST;
os pontos de entrada e módulos dos brokers permanecem inalterados. O método
adicionado faz parte da revisão humana do commit. Novo delta exige nova revisão,
não ampliar allowlist automaticamente.

Executar todos os checks do CI existente (Node 24/Python 3.12), DOM/E2E desta
feature, SQL/RLS e os testes deste diretório. A pipeline atual valida; ela não
publica. Registrar URL/run ID e SHA final no dossiê de aprovação.

O administrador transfere o pacote por mecanismo aprovado para
`/srv/doers/platform/releases/assistants-PRIMEIROS_12_DO_SHA`, propriedade root,
sem permissões de escrita por terceiros. Não executar o `/tmp/.../stage.sh`
histórico: ele usa SSH root e é uma receita de outra autorização.
No host de build aprovado, construir e testar exatamente o pacote:

```sh
docker build --label org.opencontainers.image.revision=SHA_COMPLETO --tag doers-platform:assistants-PRIMEIROS_12_DO_SHA --file source/deploy/Dockerfile source
docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges:true --tmpfs /tmp:rw,nosuid,nodev,size=128m,mode=1777 doers-platform:assistants-PRIMEIROS_12_DO_SHA python -m unittest discover -s backend -t . -p 'test_*.py' -v
```

Esses comandos não são executados pelo preparador. Fixar o ID `sha256:` da imagem
real construída e seu label de commit. O `.dockerignore`/contexto não deve conter
configuração privada. Não copiar dados do servidor para o pacote.

## Aprovação e aplicação restrita

O arquivo root-owned modo `0600`
`/srv/doers/platform/config/assistant-release-approval.json` é escrito pelo
administrador após verificar os dados abaixo. Não há valores padrão para imagens,
base operacional ou hashes de publicadores. Não versionar esse arquivo.

```json
{
  "base_commit": "8895a8001481171d326bc867465efd28c9ebe44c",
  "commit": "SHA_COMPLETO_APROVADO",
  "manifest_sha256": "HASH_MANIFESTO",
  "ci_commit": "SHA_COMPLETO_APROVADO",
  "ci_conclusion": "success",
  "checks": {"sql": true, "e2e": true, "image": true, "isolation": true},
  "previous_release": "/srv/doers/platform/releases/BASE_ATUAL_COMPROVADA",
  "previous_image_id": "sha256:ID_ATUAL_COMPROVADO",
  "image_id": "sha256:ID_NOVO_COMPROVADO",
  "compose_sha256": "HASH_COMPOSE_ATIVO",
  "candidate_compose_sha256": "HASH_COMPOSE_CANDIDATO",
  "env_sha256": "HASH_PLATFORM_ENV_APROVADO",
  "bindings_sha256": "HASH_BINDINGS_APROVADO",
  "publisher_sha256": {"app": "HASH_WORKER_APP_INSTALADO", "panel": "HASH_WORKER_PANEL_INSTALADO"},
  "container_bindings": "ORG_UUID/AGENT_UUID=/run/doers-gustavo/control/broker.sock"
}
```

`publisher_sha256` contém exatamente os workers existentes entre
`/usr/local/libexec/doers-app-publisher.py` e `doers-panel-publisher.py`.
Não presumir que o snapshot do repo corresponde ao worker instalado. Conferir
status, hashes e pedidos pendentes com a identidade administrativa; nenhuma
consulta ao servidor foi realizada para produzir este documento.

Com aprovação específica e acesso administrativo existentes:

```sh
python3 /srv/doers/platform/releases/assistants-PRIMEIROS_12_DO_SHA/source/deploy/assistant-release/release.py apply-approved
```

O executor pega os locks existentes, recusa worker ativo/pedido pendente, confere
base/source, imagem e todos os hashes. Só recria `panel` com `--no-deps`; troca
`/app` para a fonte nova coerente, sem reiniciar brokers/gateway/tenants. O único
módulo compartilhado alterado tem getter aditivo; isso é um gate do preparador.
Confere container saudável, hashes públicos, metadata OAuth e 401 no MCP sem
credencial, além da continuidade de PID/restarts dos serviços protegidos.
Falha restaura `/app`, Compose e imagem anteriores; mantém SQLite e migration.

Há breve indisponibilidade HTTP ao recriar o painel. Blue/green requer um desenho
administrativo separado para rotas Traefik e SQLite concorrente; não está
implicitamente autorizado por este executor. Combinar janela que não interrompa
requisições do painel; não cancelar runs dos agentes nem parar tenants.

## Aceitação e rollback

Após os checks automáticos, verificar com a conta autorizada: criar conexão,
consentir seleção fixa e todos, inicializar cliente real, listar apenas seus
perfis, alteração pequena solicitada com revisão/idempotência, revogar e confirmar
negação imediata. A metadata/401 sozinhos não comprovam OAuth ou execução real.
Nunca enviar mensagem externa como smoke sem pedido explícito.

`PUBLISHED.json`, `source/SOURCE_COMMIT`, `source/publication-manifest.json`, o
symlink `/app`, o ID/label da imagem e a aprovação guardam a identidade da release.
A próxima publicação deve partir desse novo SHA e preservar volume/variáveis;
este executor é de uso único, fixado na base antiga, e não deve ser reutilizado.

Rollback automático só cobre a tentativa atual. Para rollback posterior, o
administrador confere que imagem/source ainda são os publicados, obtém os mesmos
locks, restaura o Compose de `release/rollback/compose.yml` e `/app` apontando para
`previous_release`, recria só o painel com a imagem anterior e verifica health e
PIDs. Não restaurar SQLite antigo: isso poderia ressuscitar tokens revogados.
Preservar a migration aditiva; sem a feature antiga ela não é chamada. Registrar
rollback e confirmar que a interface não anuncia a conexão como operacional.

## Publicadores anteriores

`deploy/restricted-panel` autoriza assets específicos antigos. O publicador
`app-source-only`, conforme observação fornecida, também mantém uma aprovação
anterior. Não substituí-los nem criar pedido de release nova para esses workers.
O `/tmp/doers-uniform-integration-cards/publish.py` fixa base `5819018d`, imagem e
um delta de dois assets; não aceita esta feature com backend, SQLite e migration.
O caminho disponível é nova aprovação administrativa específica, preservando os
workers e suas regras, como o procedimento documentado em `AUTO-ONLY.md`.


## Inclusão do novo agente piloto da organização Doers

A identidade aprovada foi comunicada separadamente pelo provisionador. Seus UUIDs
e a entrada real continuam no arquivo privado de aprovação, fora do Git. Aguardar
o OK operacional do provisionador; preparação local não comprova esse estado.

Para incluir o piloto no mesmo corte, o administrador prepara
`config/assistant-agent-bindings.approved.json` root-owned `0600`, contendo todas
as entradas atuais exatamente preservadas e **uma** entrada adicional ao final:

```json
{"organization_id":"UUID_ORG_APROVADA","agent_id":"UUID_NOVO_PILOTO","broker_socket":"/run/doers-assistant-pilot/control/broker.sock"}
```

Acrescentar à aprovação privada os campos `pilot_binding` (o objeto acima) e
`candidate_bindings_sha256` (hash do candidato). `bindings_sha256` continua sendo
o hash do arquivo ativo anterior. `container_bindings` inclui precisamente
`UUID_ORG_APROVADA/UUID_NOVO_PILOTO=/run/doers-assistant-pilot/control/broker.sock`.
A entrada não recebe home, credenciais, integração, provider ou socket legado.

O Compose candidato ganha exatamente mais um bind mount, além do volume SQLite:

```yaml
- type: bind
  source: /run/doers-assistant-pilot/control
  target: /run/doers-assistant-pilot/control
  read_only: true
```

O executor exige o socket existente, recusa identidade duplicada, alteração de
entradas antigas, inclusão de segunda entrada, campos adicionais ou mount gravável.
Salva o binding anterior em `release/rollback/agent-bindings.json`, preserva
owner/grupo/permissões na troca atômica e restaura esse arquivo no rollback antes
de recriar o painel antigo. Não cria container, volume, socket nem registro de
agente. O novo runtime permanece sob o procedimento próprio de provisionamento.
Rollback posterior também restaura esse backup, sem remover o runtime/registro
novo automaticamente. Os agentes legados não são reconfigurados.

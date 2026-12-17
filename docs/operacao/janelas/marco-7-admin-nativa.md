# Janela do marco 7: teste nativo da administração dos agentes, fase 1

Procedimento revisado para o titular aprovar e executar. Escrito em
17/12/2026. Nada aqui foi executado no servidor.

Esta janela não muda nada no servidor. Ela roda um teste com `sudo -u
steve-staging` num diretório descartável em `/tmp`, sem rede, sem gateway e sem
inferência, e apaga o diretório no fim. Pede OK só porque usa `sudo` e o
runtime de produção do Steve.

## O que já foi comprovado fora do servidor

`backend/native_admin_smoke.py` passa pelos mesmos verbos do broker que o
painel usa:
- memória: incluir, repetir com a mesma chave, recusar duplicata, remover e
  preservar a vizinha;
- rotina: criar com entrega local, reler, recusar revisão velha e processo
  desconhecido, excluir;
- processo: desligar, religar, recusar revisão velha e processo protegido;
- auditoria: sem conteúdo.

Em 17/12 o teste rodou contra o Hermes **v0.23.1** (código-fonte público, commit
`3b42157`, com as dependências travadas no `uv.lock` dele) e terminou em
`NATIVE_ADMIN_SMOKE_OK`. O mesmo teste agora roda no CI em todo PR.

**Falta provar o Hermes que o Steve usa de fato no servidor.** Ele mora em
`/srv/doers/steve-runtime/source`, legível só pelo `steve-staging`, com o
Python e o site-packages do runtime.

## Na janela

Comandos no `doers-vps`. Depois do marco 5, o código publicado fica em
`/srv/doers/platform/app`. Antes dele, use um checkout da `main` legível pelo
`steve-staging` (passo 2b).

### 1. Qual Hermes está no ar (só leitura)

```bash
sudo -u steve-staging git -C /srv/doers/steve-runtime/source rev-parse HEAD 2>/dev/null \
  || sudo -u steve-staging sh -c 'cd /srv/doers/steve-runtime/source && grep -m1 -n "version" pyproject.toml'
sudo -u steve-staging sh -c 'cd /srv/doers/steve-runtime/source && /usr/bin/python3 -c "from pathlib import Path; from pm.environments import project_python; print(project_python(Path.cwd()))"' | xargs -I{} sudo -u steve-staging {} -V
```

Anote o commit e a versão do Python.

### 2a. Rodar o teste com o código publicado (depois do marco 5)

```bash
sudo -u steve-staging sh /srv/doers/platform/app/deploy/run-native-admin-smoke.sh; echo "exit=$?"
```

### 2b. Ou com um checkout da `main` (antes do marco 5)

```bash
sudo install -d -o root -g steve-staging -m 0750 /srv/doers/smoke-main
sudo git -C ~/doers-platform archive origin/main backend deploy | sudo tar -x -C /srv/doers/smoke-main
sudo chgrp -R steve-staging /srv/doers/smoke-main && sudo chmod -R g+rX,o-rwx /srv/doers/smoke-main
sudo -u steve-staging env DOERS_APP=/srv/doers/smoke-main sh /srv/doers/smoke-main/deploy/run-native-admin-smoke.sh; echo "exit=$?"
sudo rm -rf /srv/doers/smoke-main
```

### 3. Ler o resultado

| Saída | Significado | Próximo passo |
| --- | --- | --- |
| `NATIVE_ADMIN_SMOKE_OK …` e `exit=0` | O Hermes do Steve aceita as escritas do painel | O agente registra a versão como homologada em `docs/decisoes/decisoes-plataforma.md` e marca o marco 7 como feito |
| `NATIVE_ADMIN_UNSUPPORTED …` e `exit=2` | Falta a função listada nessa versão. O painel já esconde a ação | Cole a linha no chat. O agente compara com o v0.23.1 e propõe adaptar o broker ou atualizar o Hermes |
| Traceback e `exit=1` | A função existe, mas o contrato mudou | Cole as últimas 30 linhas no chat. Elas trazem caminhos e nomes de funções, sem segredos nem conteúdo de agente |

A linha de alerta do SQLite sobre WAL é do próprio Hermes e não é falha.

Confira que nada ficou para trás:

```bash
ls -d /tmp/doers-admin-native-* 2>/dev/null || echo limpo
```

## O que esta janela não faz

- Não liga as escritas no painel para outros usuários. Elas já existem para
  owner e operator e continuam escondidas quando a capacidade falta.
- Não começa as fases 2 a 6 de `docs/operacao/hermes-agent-admin.md`. Elas
  dependem deste resultado e de decisões de produto, como editar a instrução
  de uma rotina.

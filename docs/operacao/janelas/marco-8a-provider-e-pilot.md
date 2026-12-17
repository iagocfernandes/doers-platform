# Janela do marco 8a: `doers-provider-joao` corrigido e `assistant-pilot` desligado

Procedimento revisado para o titular aprovar e executar. Escrito em
17/12/2026. Nada aqui foi executado no servidor.

**Pré-requisitos:**
- marco 4, com um backup verificado que inclua `/srv/doers/tenants/assistant-pilot`;
- marco 5, com a `main` publicada pelo deployer e `app` apontando para
  `releases/<COMMIT>`.

O Steve em container é a outra metade do marco 8 e tem procedimento próprio
(`marco-8b-steve-container.md`), depois das decisões do titular.

## Parte 1. `doers-provider-joao`

### O que foi visto (só leitura, 17/12)

- A unit roda o `backend.provider_service` como `doers-joao`, com o Python da
  instalação do agente da Fazenda. Ela entrega ao painel a conexão de provedor
  de IA da Fazenda (`/run/doers-provider-joao/provider.sock`).
- Desde 23/11 ela reinicia em loop: 118.932 reinícios em 17/12.
- **Causa.** O drop-in
  `/etc/systemd/system/doers-provider-joao.service.d/90-agent-models.conf`, de
  17/11, troca o `WorkingDirectory` para `/srv/doers/platform/app`. Hoje esse
  link aponta para `releases/google-actions-764e25dee062`, que tem modo `0710
  root:root`. O `doers-joao` não entra nele, e o `chdir` falha.
- O `PYTHONPATH` da unit ainda aponta para a release de 13/11
  (`20261113-providers`). Ou seja, mesmo funcionando, ela rodaria código de
  novembro, fora da `main`.
- Depois do marco 5, as releases do deployer têm modo `0755`. Então o loop pode
  parar sozinho, mas com o código velho. O passo abaixo põe a unit da `main`.

### Na janela

```bash
systemctl show doers-provider-joao -p ExecStart | grep -o 'path=[^ ;]*' | head -1   # Python atual do provider
```

```bash
py=$(systemctl show doers-provider-joao -p ExecStart | grep -o 'path=[^ ;]*' | head -1 | cut -d= -f2)
test -x "$py" && echo "$py"
sed "s#PROVIDER_PYTHON_REPLACE_AT_DEPLOY#$py#g" ~/doers-platform/deploy/doers-provider-joao.service > ~/doers-provider-joao.service
diff <(systemctl cat doers-provider-joao | grep -v '^#') ~/doers-provider-joao.service
```

O `diff` deve mostrar só três mudanças:
- `WorkingDirectory` e `PYTHONPATH` passam a apontar para `/srv/doers/platform/app`;
- o drop-in sai.

Qualquer outra diferença tem que ser explicada antes de seguir.

```bash
sudo -u doers-joao test -r /srv/doers/platform/app/backend/provider_service.py && echo legivel
sudo install -o root -g root -m 0644 ~/doers-provider-joao.service /etc/systemd/system/doers-provider-joao.service
sudo mv /etc/systemd/system/doers-provider-joao.service.d/90-agent-models.conf ~/90-agent-models.conf.bak
sudo rmdir /etc/systemd/system/doers-provider-joao.service.d
sudo systemctl daemon-reload
sudo systemctl reset-failed doers-provider-joao
sudo systemctl restart doers-provider-joao
sleep 10; systemctl show doers-provider-joao -p ActiveState -p NRestarts; journalctl -u doers-provider-joao -n 20 --no-pager -o cat
```

Espere `ActiveState=active` e o contador de reinícios parado. Depois, no
painel, abra o agente da Fazenda e confira o provedor dele. O alerta
`unit_active:doers-provider-joao.service` do monitor deve fechar na próxima
rodada.

**Para o deployer reiniciar o provider a cada publicação**, inclua-o em
`services`. Sem isso, ele seguiria com o código da release anterior:

```bash
sudo python3 - <<'EOF'
import json, os
p = '/etc/doers/deployer.json'
d = json.load(open(p))
if 'doers-provider-joao.service' not in d['services']:
    d['services'].append('doers-provider-joao.service')
tmp = p + '.tmp'
with open(tmp, 'w') as f: json.dump(d, f, indent=2); f.write('\n')
os.chmod(tmp, 0o600); os.replace(tmp, p)
EOF
```

Essa lista é a de `deploy/deployer/configs/doers-vps.json` no repositório.
A janela do marco 5 instalou a configuração sem o provider.

### Como desfazer

```bash
sudo install -d -o root -g root -m 0755 /etc/systemd/system/doers-provider-joao.service.d
sudo mv ~/90-agent-models.conf.bak /etc/systemd/system/doers-provider-joao.service.d/90-agent-models.conf
# reinstale a unit anterior, salva antes em: systemctl cat doers-provider-joao > ~/provider-antes.txt
sudo systemctl daemon-reload && sudo systemctl restart doers-provider-joao
```

Rode `systemctl cat doers-provider-joao > ~/provider-antes.txt` **antes** do
primeiro `install`.

## Parte 2. Desligar o `assistant-pilot`

O `assistant-pilot` é um piloto isolado de gestão por assistente. A unit é
`doers-assistant-pilot`, que roda o container `doers-assistant-pilot-runtime`
e está ativa desde 09/12. Decisão de 17/12: desligar depois do backup e
guardar os dados.

### Na janela

1. Confirme que o backup mais novo tem a pasta do piloto e passa na verificação:

   ```bash
   latest=$(ls -1d /var/lib/doers-backup/2*Z | tail -1); echo "$latest"
   sudo python3 -I /usr/local/lib/doers-backup/backup.py --verify "$latest"
   sudo python3 -c "import json,sys; m=json.load(open(sys.argv[1]+'/manifest.json')); print([i['name'] for i in m['items'] if i['name']=='assistant-pilot'])" "$latest"
   ```

   Pare se a lista sair vazia.
2. Confirme a cópia externa do mesmo dia: `journalctl -u doers-backup-offsite -n 5`.
3. Desligue sem apagar nada:

   ```bash
   sudo systemctl disable --now doers-assistant-pilot.service
   systemctl show doers-assistant-pilot -p ActiveState -p UnitFileState
   sudo docker ps -a --filter name=doers-assistant-pilot-runtime --format '{{.Names}} {{.Status}}'
   ```

O container fica parado, não removido. A pasta `/srv/doers/tenants/assistant-pilot`
fica no lugar. Remover container e pasta é da limpeza, que vem depois e tem
janela própria.

### Como desfazer

```bash
sudo systemctl enable --now doers-assistant-pilot.service
```

## Depois da janela

O agente atualiza o PLANO e o inventário com o resultado: o provider ativo e o
piloto desligado.

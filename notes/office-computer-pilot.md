# Computador do Steve

1. Confira no host Linux o Bot Screen em execução no perfil `default`, sob o mesmo usuário e namespace de rede do Office Provider. A ponte usa o X11 e o RFB Unix privados criados pelo launcher do Hermes. Compare as APIs com o [Hermes v0.23.1 homologado](https://github.com/NousResearch/hermes-agent/tree/3b421578588243f920886e6fe79a6faa87ea026e/tools/bot_desktop).
2. Mantenha `"computer_view_profile": "default"` apenas na linha do Steve, com os mesmos UUIDs de organização e agente nos bindings privados `agent-bindings.json` e `provider-office-bindings.json`. Nesta versão esse vínculo habilita a observação e a tomada explícita por owner/operator. A lista do Office distingue as capacidades `computer_view` e `computer_control`.
3. Publique painel e Office Provider pelo procedimento da plataforma. Antes de reiniciar o broker, drene as operações de provedor em andamento e devolva qualquer controle manual. Para retirar o piloto, devolva o controle, remova o campo dos dois bindings e recarregue os serviços.
4. Abra **Computador do Steve** com uma conta operacional, confira uma mudança visível, assuma, clique em um campo de teste e digite um caractere de teste. Confira a exclusão de uma segunda janela e a devolução ao fechar. Revise também o acesso de um viewer e de outro perfil com dados de teste.

## Observação

`GET /api/agents/{agent_id}/office/computer/frame?organization_id=…&profile_id=default` exige o cabeçalho do painel e sessão autenticada. Entrega JPEG de até 960 × 600 px com `Cache-Control: no-store`. A captura ocorre sob demanda em um subprocesso limitado a quatro segundos. O perfil precisa manter um Xvnc local ativo. Uma tela indisponível retorna HTTP 503. Owner/operator do mesmo vínculo podem observar o conteúdo exibido durante uma intervenção. Os quadros permanecem em memória durante o envio. [Captura nativa](https://github.com/NousResearch/hermes-agent/blob/3b421578588243f920886e6fe79a6faa87ea026e/tools/bot_desktop/thumbnail.py)

## Controle manual

As mutações usam POST JSON de mesma origem em `/api/agents/{agent_id}/office/computer/{ação}` com a mesma organização e perfil do frame. O broker privado verifica JWT, membership, papel, UUIDs e registro do perfil em cada chamada.

| Ação | Corpo | Resposta |
| --- | --- | --- |
| `acquire` | `{"request_id":"UUIDv4 novo"}` | `control_id` privado da janela e `expires_in` em segundos |
| `heartbeat` | `{"control_id":"…"}` | `expires_in` |
| `input` | `{"control_id":"…","seq":1,"event":{…}}` | `{"ok":true}` |
| `release` | `{"control_id":"…"}` | `{"ok":true}` |

O identificador da janela fica em memória. A sequência começa em 1 e avança uma unidade para cada evento. Envie um evento de cada vez. A perda de uma resposta de entrada exige devolver e assumir de novo para evitar repetir uma ação de resultado incerto. Um conflito de controle retorna HTTP 409. Dados de entrada e os quadros ficam fora dos logs e do histórico.

- **Clique** usa `{"type":"click","x":5000,"y":5000,"button":"left"}`. Coordenadas inteiras de 0 a 10000 cobrem a imagem de ponta a ponta. O botão pode ser `left`, `middle` ou `right`.
- **Rolagem** usa `{"type":"scroll","x":5000,"y":5000,"direction":"down"}`, um passo para `up` ou `down`.
- **Tecla** usa `{"type":"key","key":"a","modifiers":[]}`. Aceita um caractere imprimível ou uma tecla nomeada de navegação/edição, Escape e F1–F12. Os modificadores aceitos são Control, Alt, Shift e Meta. Cada evento contém a pressão e a liberação completas.

O broker gera os pacotes RFB, confere a identidade do Xvnc pelo PID e UID dos dois sockets e consulta a lease em disco sob o mesmo `flock` do Hermes antes de enviar o evento. O tamanho do display e o processo precisam coincidir com o início da sessão. A lease bloqueia as ferramentas `computer_use` e de navegador que atuam na tela compartilhada. Processos independentes executados sob o mesmo usuário do sistema têm acesso próprio ao X11. [Lease e limites nativos](https://github.com/NousResearch/hermes-agent/blob/3b421578588243f920886e6fe79a6faa87ea026e/tools/bot_desktop/lease.py)

O cliente renova enquanto a janela permanece visível e recebendo quadros. Uma desconexão abandona a sessão após 30 segundos desde a última renovação ou entrada. Quinze minutos exigem nova tomada explícita. O banco privado `computer-control.sqlite` no diretório de estado do Office Provider registra UUIDs de aquisição para impedir replay e a identidade nativa da concessão em curso para recuperação após uma queda. A liberação usa o titular e a geração da lease, inclusive quando outra interface Hermes já assumiu. Preserve esse arquivo em reinícios com sessão ativa.

## Smoke Linux

O CI inicia um Xvnc descartável com dados sintéticos e o Hermes fixado no commit acima. O teste verifica os pixels de dois JPEGs, a recusa nativa de acesso do agente durante a tomada, o clique e a tecla recebidos por um cliente X11 independente, a devolução e a recusa de captura após o encerramento do display. As imagens são descartadas em memória.

Para repetir em Linux, instale as dependências da etapa no [workflow](../.github/workflows/ci.yml) e execute `python -IB scripts/native-office-computer-smoke.py --hermes-source /caminho/para/a/fonte/hermes` a partir da raiz do checkout.

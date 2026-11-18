# Computador do Steve

1. Confirme que o Hermes instalado no host Linux dispõe de `tools.bot_desktop.thumbnail.thumbnail_data_url()` e que o Bot Screen do perfil `default` roda com o mesmo usuário e namespace de rede do broker Office Provider. A captura confere o processo Xvnc pelo socket Unix abstrato do X11. A função nativa foi conferida no [código do Hermes v0.23.1](https://github.com/NousResearch/hermes-agent/blob/v0.23.1/tools/bot_desktop/thumbnail.py) e no [código atual conferido](https://github.com/NousResearch/hermes-agent/blob/67e4d22d83b242ecfb2807ed39e9696ba1b1b0d5/tools/bot_desktop/thumbnail.py).
2. Adicione `"computer_view_profile": "default"` somente à linha do Steve, identificada pelos UUIDs da organização e do agente, nos bindings privados `agent-bindings.json` e `provider-office-bindings.json`. Publique versões correspondentes do painel e de `doers-provider-office.service` pelo procedimento normal.
3. Com a tela iniciada no Hermes, abra **Computador do Steve** com uma conta `owner` ou `operator`. Confira que uma mudança visível na tela aparece no próximo quadro. Repita a consulta com uma conta `viewer` e com outro perfil. Para remover o piloto, retire o campo dos dois bindings e recarregue os respectivos serviços.

O endpoint `GET /api/agents/{agent_id}/office/computer/frame?organization_id=…&profile_id=default` exige o cabeçalho do painel e a sessão autenticada. Entrega JPEG de até 960 × 600 px com `Cache-Control: no-store`. A captura só ocorre quando solicitada, tem limite de quatro segundos e usa o JPEG nativo do Hermes. Tela desligada ou incompatível retorna HTTP 503. A sessão do Bot Screen pode continuar seu ciclo normal de inatividade enquanto é observada. [Bot Screen no Hermes](https://hermes-agent.nousresearch.com/docs/user-guide/features/bot-screen)

O piloto cobre o Xvnc local do Steve. A ponte valida o vínculo e o perfil no servidor, confere a propriedade do display e valida o papel na própria chamada privada. A observação é somente leitura. Os quadros passam em memória durante o envio. Usuários autorizados veem o que estiver visível na tela do Steve, inclusive conteúdo de páginas autenticadas.

## Smoke Linux

A etapa `Smoke test native Hermes Bot Screen capture` do CI usa um Xvnc temporário e o Hermes v0.23.1 fixado em `3b421578588243f920886e6fe79a6faa87ea026e`. Ela verifica os pixels de dois quadros JPEG sucessivos com cores sintéticas diferentes e confirma que o worker fica indisponível após o encerramento do Xvnc. O smoke descarta as imagens em memória e registra o resultado textual.

Para repetir em um Linux descartável, instale as dependências da etapa no [workflow](../.github/workflows/ci.yml) e rode `python -IB scripts/native-office-computer-smoke.py --hermes-source /caminho/para/a/fonte/hermes` a partir da raiz do checkout.

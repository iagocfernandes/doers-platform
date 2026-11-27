# Integrações do painel no WhatsApp nativo do Chief

A hipótese executável cobre a propagação de leitura no mesmo privado do Steve original. A fixture usa a posição de chamada do Hermes instalado e uma autoridade em memória para as operações da frente C. A publicação depende do vínculo de identidade, do contexto de execução na frente C e de um relay com autenticação de processo.

## Pontos de entrada

1. Em `gateway/run_turn.py`, `_handle_message_with_agent` chama `self._run_agent` depois da admissão, do preparo do turno e da conferência de autoridade. O wrapper recebe o evento bruto admitido, a origem efetiva, o ID da sessão e o ID da mensagem. Ele exige WhatsApp, DM, mensagem recebida, identificadores do bridge iguais aos do evento e perfil servido. Um LID precisa de um par LID/PN vinculado explicitamente. Eventos internos, grupos, mensagens do próprio bridge e replays sem evento bruto seguem sem recursos do painel.
2. Em `gateway/run_turn_runner.py`, imediatamente após o hook Office condicionado a `api_execution` e antes de `_resolve_turn_agent`, o ramo nativo consulta o relay para a mensagem e sessão correntes. Ele retira apenas projeções antigas do namespace `doers_whatsapp_panel_` e acrescenta as ações efetivas retornadas. Skills, MCP nativos e toolsets do WhatsApp mantêm sua configuração. A consulta independe do texto da mensagem.
3. A execução reapresenta a testemunha da mensagem ao relay e faz a chamada de leitura na frente C. A autorização termina com o turno, inclusive em cópias de contexto feitas para workers. Um replay com mensagem diferente pede uma nova admissão.

## Contrato com a frente C

- O relay resolve `(perfil recebido, chat JID, remetente PN)` para `(organização, vínculo do agente, perfil Hermes, actor Supabase)` a partir da autoridade vigente no host. A identidade do actor vem desse vínculo. Nome, texto e parâmetros da ferramenta ficam fora dessa decisão. O perfil original do Steve usa `default`. Perfis nomeados exigem vínculo próprio.
- Reserve o contexto explícito `whatsapp_private`. Use `integration_action_tools({context}) → {tools, coverage}` para descoberta e `integration_action_read({context, tool_name, arguments})` para execução. O relay passa o actor e o perfil verificados nas duas chamadas. Reuse a política de capacidades e a checagem de consentimento da frente C. A revogação da conta ou do vínculo deve barrar execução já descoberta. Uma consulta com cobertura parcial só oferece as ações confirmadas.
- O socket do relay deve conferir `SO_PEERCRED` e cotejar PID, UID e início do processo com a instância atual da unit do gateway. A autenticação por UID isolado incluiria subprocessos de terminal. O relay deve manter o socket privilegiado de C fora do alcance do terminal e verificar a associação e a membresia vigentes a cada requisição. A fixture injeta os metadados de peer pelo transporte e prova a decisão diante de um filho com o mesmo UID e de PID reutilizado.
- Escritas ficam condicionadas a um recibo de aprovação nativo que a frente C consiga verificar e consumir para a ação, conta, actor e perfil exatos. O protótipo filtra descritores de escrita. O aceite de escrita exige confirmação de alto impacto, idempotência e nova validação após a aprovação.

## Reproduzir

```sh
python -B -m unittest deploy.test_chief_whatsapp_contract -v
DOERS_CHIEF_HERMES_SOURCE=/caminho/da/captura-local \
  python -B -m unittest deploy.test_chief_whatsapp_contract -v
```

A segunda execução usa cópias locais de `run_turn.py`, `run_turn_runner.py`, `session_execution.py` e `run_agent_cache.py`. O teste confere os SHA-256 do Steve original e compila em memória a chamada instalada, o hook de Office com as duas inserções propostas e a assinatura de cache do agente. Essa assinatura muda quando a lista de ferramentas muda na mesma sessão. O oráculo de capacidades e a chamada ao modelo são fixtures. A sequência cobre conexão na próxima mensagem, revogação entre descoberta e execução, ausência na mensagem seguinte, isolamento de perfil e preservação das ferramentas nativas.

O aceite real depende do relay autenticado, de um vínculo verificado do titular e do mesmo broker de capacidades no painel e no WhatsApp. Faça o ensaio coordenado no privado já aberto e confira descoberta, execução, revogação e o caminho de aprovação habilitado.

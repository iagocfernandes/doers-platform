# Frente F — identidade da memória por perfil

Base: `38d174d78258eb749279dfcaa0d7d93af861b967`. Ensaio local com Hermes oficial 0.23.1 (fonte `959ffffa9da8ca92250dd33bff4bca4642488a50`), exclusivamente em homes e diretório de trabalho temporários. Nenhuma conversa ou memória real foi acessada.

## Evidência reproduzível

```sh
PYTHONPATH="$PWD:/Users/iagoamorim/Projects/doers/.local/frente-b-whatsapp-permissoes/.local/hermes-v0.23.1:/private/tmp/doers-revisao-hermes.VZunKJ" \
  /private/tmp/doers-frente-f-venv/bin/python -m unittest backend.test_memory_native -v
```

O teste usa o broker Doers, edição no `MemoryStore` do Hermes sob seu lock nativo, `_init_memory` e a montagem `_memory_parts` da sessão Hermes — sem cliente de provedor, inferência ou rede. Steve e especialista têm identificadores e arquivos distintos. A leitura da Doers coincide com o conteúdo de `MEMORY.md` e `USER.md` do respectivo `MemoryStore`; ao editar um item de Steve e um item de USER do especialista, um novo carregamento por perfil traz somente a alteração correspondente e preserva os demais itens. Uma sessão já carregada mantém seu snapshot anterior. Flags desligadas e a substituição por placeholder de conteúdo sinalizado pelo filtro nativo são testadas. Duplicatas e formatação que o Hermes normalizaria são recusadas sem regravar o arquivo.

A prova cobre o caminho nativo de montagem dos blocos persistentes e sua inclusão no prompt, não uma conversa completa pelo gateway nem o comportamento de um modelo. Uma sessão existente pode manter o snapshot anterior até reconstrução/compactação. Um modo de sessão pode pular memória e um provedor externo pode acrescentar outras informações. O painel informa as flags e o resultado do filtro como elegibilidade, sem afirmar que toda conversa carregou o conteúdo.

## Falhas e preservação

Leitura de arquivo inacessível, link simbólico ou UTF-8 inválido não vira lista vazia confirmada. Se o runtime ou o escopo nativo não puderem ser confirmados, a leitura permanece disponível quando segura, mas a edição é desabilitada e a ativação fica desconhecida. A edição usa o lock do `MemoryStore` e rejeita entradas duplicadas, formatação não canônica, mudanças concorrentes e alterações acima do limite. Uma recusa conhecida é registrada como tal; uma falha de confirmação posterior à possível escrita permanece pendente e não é reaplicada automaticamente.

As respostas dos recursos individuais agora incluem `profile_id` somente após resolução e autorização pelo broker; o painel valida o perfil nas releituras. A prova na instalação publicada depende de confirmar versões coerentes de painel/broker/Hermes e realizar o ensaio humano no Steve e em especialista, coordenado pelo chat principal. A migração das agendas não faz parte desta entrega.

# 28 · Sala de trabalho do agente

29/12/2026 · **Desenho aprovado pelo titular para montar e testar fora do ar.** Ligar em um agente real depende de um ok à parte.

## O problema

O titular pediu ao Steve uma proposta e pediu que o Snoop fizesse a apresentação. O Steve passou a tarefa pelo painel e ela rodou, mas o Snoop entregou só o texto dos slides. Todo agente criado pelo painel recebe memória, Skills, tarefas, visão e web. Terminal e arquivos ficavam de fora porque os agentes de uma empresa dividem o usuário do sistema: com eles, um agente leria os arquivos, as conversas e as chaves dos outros. E o Steve não tinha como saber desse limite.

## A decisão

Cada agente que precisa criar arquivos ganha uma sala: um container pequeno, só dele. O terminal e os arquivos do agente ficam lá dentro. O agente continua sendo o mesmo Hermes, no mesmo gateway; muda apenas onde ele trabalha.

O Hermes já sabe trabalhar em outra máquina (`terminal.backend: ssh`), com configuração por perfil. Usamos esse recurso sem alterar o código dele.

**A sala exige o Hermes 1.0.8 ou mais novo** (decidido pelo titular em 29/12/2026). Na 0.23.1, ao fechar uma conexão parada ou desligar, o Hermes pode usar a casa do agente principal no lugar da do dono da sala, e os arquivos dos dois se misturam. A partir da 1.0.8 cada sincronização vale só para o dono. Como o número da versão não é confiável em uma instalação pelo código-fonte, `backend.agent_room` procura a própria correção e se recusa a ligar sem ela. Antes de voltar a uma versão anterior, desligue as salas.

| Opção | Por que não |
| --- | --- |
| Liberar terminal e arquivos no servidor | O agente alcança tudo o que é dos outros |
| O Hermes criar os containers (`terminal.backend: docker`) | Exige dar ao gateway o controle do Docker, que equivale ao do servidor inteiro, clientes incluídos |
| O agente principal gerar todos os arquivos | Continua possível, mas limita os outros agentes a texto |

## Como é a sala

- Sem rede. O Hermes entra por um socket, com uma chave que só serve naquela sala. A pesquisa na web continua pela ferramenta própria do agente, fora da sala.
- Sem privilégios, com o sistema só para leitura e um usuário que não existe no servidor.
- Limites: 1 GB de memória, um processador, 256 processos e 100 MB por arquivo.
- Grava no servidor só em um disco próprio de 2 GB, reservado ao criar a sala, que só acontece se o servidor continuar com 4 GB livres. Nele ficam a pasta das entregas, a única que o painel lê, e a do socket. Cheio, ele atrapalha apenas a própria sala. O resto é temporário e some quando ela reinicia.
- As pastas acima desse disco, as chaves e a configuração são só do root. O Hermes lê a chave dele pelo grupo.
- O que a sala escreve na cópia das Skills não volta ao servidor (`sync_back_max_bytes: 0`).
- O servidor corta a conexão depois de receber 256 MB da sala. Ao fechar, o Hermes baixa a pasta dele na sala inteira antes de conferir o tamanho, e isso poderia encher o disco. As entregas não passam por essa conexão. O limite é da conexão inteira, que serve a vários comandos: depois do corte, a ação em andamento dá erro e a seguinte abre outra.
- Traz LibreOffice, Python com bibliotecas de documentos e fontes, todos do Debian. A exceção é o `python-pptx`, do PyPI, com versão e conteúdo fixos.
- Comandos de script dentro da sala não pedem aprovação a cada uso (`command_allowlist` do agente). As aprovações das integrações continuam como estavam; por isso não usamos `approvals.mode: off`. A ferramenta de código do Hermes fica de fora, porque pediria aprovação sempre: o agente roda os scripts pelo terminal.
- Se a sala parar, as ferramentas dão erro. O agente nunca passa a rodar no servidor no lugar dela.

O painel só libera terminal e arquivos quando a configuração do Hermes aponta para a sala daquele mesmo agente. Nos demais agentes nada muda.

## Quem recebe a tarefa

Em cada conversa, o painel informa quais agentes entregam só texto. A instrução é não passar a eles a parte que precisa virar arquivo, avisar a pessoa e escrever na tarefa o conteúdo necessário, porque o outro agente não vê a conversa e pode não abrir um link.

## Limites conhecidos

- A sala não instala programas nem baixa imagens da internet. Imagens entram como anexo do pedido.
- Não há voz nem transcrição dentro dela.
- As conversas do mesmo agente dividem a mesma sala.
- Cópias de trabalho antigas ocupam o disco da sala até a conversa ser excluída; se ele encher, o agente recebe erro ao gravar, e um pedido novo termina com o aviso de que é preciso excluir conversas antigas. Ainda não há limpeza automática.
- Um JSON com mais de 1 MB só é conferido como texto, para não gastar memória do painel; ele pode chegar malformado.
- O painel apaga o que o agente entrega, mas não uma subpasta que o próprio agente feche só para si (permissão 700).
- Uma rotina de canal criada antes da sala guarda a pasta antiga; ela precisa ser salva de novo.
- O usuário do Hermes também consegue entrar na sala. Ela protege os outros agentes do agente, não o contrário.

## Operação

`deploy/ops/sala-do-agente.py` monta, confere, desmonta e apaga a sala, como root. O Office precisa da pasta das salas na configuração (`rooms_root: /srv/doers/salas`) e do arquivo de serviço atualizado. `python -m backend.agent_room` liga e desliga a sala no agente, com o usuário do Hermes e sem trabalho em andamento. A ordem para voltar é desligar o agente e depois desmontar; as entregas ficam guardadas no disco da sala até `apagar`.

A prova é o `scripts/native-agent-room-smoke.py`: com Hermes e Docker reais, um agente de teste tenta ler, gravar e alcançar a rede fora da sala com cada ferramenta, e depois entrega arquivos de verdade pelo Office. Ela roda no fluxo "Hermes Compat": inteira na 1.0.8; na 0.23.1, prova que a sala se recusa a ligar.

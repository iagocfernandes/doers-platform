# 24 · Agente da empresa primeiro

24/12/2026 · O recorte é decisão do titular. O desenho das entregas aguarda o ok dele antes de qualquer código. Fecha a pendência de privacidade da [decisão 23](23-aproveitar-o-hermes.md) e define o recorte da etapa 2B do [plano](../PLANO.md).

## Decisão

Todo agente da plataforma é, por enquanto, **agente da empresa**: a equipe usa, e o que ele aprende vale para a equipe. O **agente pessoal** fica como funcionalidade futura, sem data.

> "a gente pode focar nos agentes de empresa por enquanto. Os agentes pessoais podem ser algo, uma nova feature para a gente adicionar."

## O que isso promete a quem usa

| Assunto | Regra |
| --- | --- |
| Lista de conversas no painel | Cada pessoa vê só as suas. |
| O que o agente aprende em uma conversa | É da empresa. Pode aparecer na resposta a um colega. |
| Contas conectadas | Só quem conectou consulta pela Doers. O que o agente leu na resposta passa a valer como conversa: pode ser lembrado. |
| Assunto particular | Não é para esse agente. A tela avisa antes da primeira conversa. |

O aviso já aparece em conversas e reuniões novas do Escritório. Falta aparecer ao conectar uma conta pessoal.

A busca em conversas antigas continua desligada nos agentes novos e ligada no Steve do app, que já a usa.

## Por que o agente pessoal não é só mais um perfil

Conferido no código do Hermes instalado, por leitura: a busca em conversas aceita o nome de outro perfil do mesmo Hermes, e os perfis rodam com o mesmo usuário do sistema. Um agente com busca ou terminal alcança as conversas dos vizinhos. Isso corrige a decisão 23, que previa um perfil próprio.

Quando a funcionalidade entrar, cada agente pessoal precisa de um Hermes separado, como os clientes já têm, e de um dono registrado. Um Hermes ativo ocupa hoje perto de 1 GB de memória. É custo por pessoa, a decidir na época.

## O que a equipe ganha nesta etapa

Uma área **Conhecimento** no agente, com três partes:

1. **Regras oficiais.** O jeito aprovado de fazer algo. O agente segue e não altera.
2. **Aprendizados.** O que o agente mudou sozinho: quando, em qual Skill, o antes e o depois, com o botão **Desfazer**.
3. **Memória.** Os fatos que ele guarda. Já existe no painel.

De um aprendizado bom, o dono da empresa escolhe **Tornar regra oficial**.

| Papel | Ver | Desfazer aprendizado | Tornar oficial ou alterar regra |
| --- | --- | --- | --- |
| Dono | Sim | Sim | Sim |
| Operador | Sim | Sim | Sugere |
| Visualizador | Sim | Não | Não |

## O que é do Hermes e o que é da Doers

| Necessidade | Hermes, sem alterar o código | Doers |
| --- | --- | --- |
| Histórico do que mudou | `hermes curator ledger` | Mostrar em linguagem simples |
| Desfazer uma mudança | `hermes curator rollback` | Conferir papel, pedir confirmação e registrar quem desfez |
| Impedir o agente de mudar uma regra | `hermes curator lock` | Registrar versão, autor, aprovação e em quais agentes vale |
| Mesma regra em vários agentes | Não há | Instalar a mesma versão em cada um e acusar diferença |

**Desfazer.** O comando devolve os arquivos ao estado anterior àquela mudança. Se a Skill mudou de novo depois, as mudanças seguintes nos mesmos arquivos também se perdem. Por isso o botão aparece só na mudança mais recente de cada Skill; nas anteriores, a tela mostra o antes e o depois.

**Senhas.** O antes e o depois passam pelo mesmo filtro que já oculta informações de acesso nas Skills do painel.

A trava do Hermes é uma política, não uma barreira: um script do próprio agente pode escapar dela. Por isso a Doers compara o conteúdo com a versão aprovada e avisa se mudou. Não bloqueia o agente nem desliga o aprendizado das demais Skills.

## Entregas, nesta ordem

| Entrega | Pronta quando |
| --- | --- |
| **A · Ver e desfazer o que o agente aprendeu** (antecipa parte de 2C) | No Steve do app, a equipe abre os aprendizados, desfaz um, e uma conversa nova usa a versão anterior. Outro agente não muda. Visualizador não desfaz. |
| **B · Regra oficial em um agente** | O dono aprova uma Skill. O agente a segue em conversa nova, não consegue alterá-la quando pedido, e continua aprendendo nas demais. |
| **C · A mesma regra em mais de um agente** | A regra vale no Steve e no Snoop. Mudar a versão atualiza os dois; uma alteração por fora aparece como diferença. |
| **D · Saída de pessoa** | Remover o acesso de alguém mantém agente, regras e aprendizados. É a prova já marcada para [antes do primeiro cliente](../operacao/reconferencia-de-acesso.md#roteiro-da-prova-com-um-membro-real). |

Cada entrega sai em PR próprio, ensaiada em cópia antes do servidor. Começar por A porque o uso já existe: em 24/12/2026, o Steve do app tinha 350 mudanças de Skill registradas, e ninguém as vê no painel.

## Fora do recorte

Agente pessoal, equipes dentro da empresa, regra com validade, mapa em teia e segunda memória.

## Ainda não comprovado

- Desfazer pelo comando nativo com o agente em uso. Ensaiar em cópia na entrega A.
- Que o agente respeita a trava em conversa real. Provar na entrega B.
- Histórico para a memória. O registro nativo cobre Skills; memória segue com consulta, correção e remoção pelo painel.

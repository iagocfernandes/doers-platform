# Memória · consultar e corrigir sem abrir conversas privadas

Referência de experiência para [CON-07](../PRD.md#con-07), [CON-08](../PRD.md#con-08), [CON-09](../PRD.md#con-09) e [GOV-01](../PRD.md#gov-01). Cenário fictício; não descreve uma tela já publicada. A memória e as Skills são as do Hermes, sem segunda memória, e a teia descrita aqui fica para P2 ([decisão 23](../decisoes/23-aproveitar-o-hermes.md)).

> **Recorte atual (24/12/2026).** A primeira versão fica dentro do agente, na área Conhecimento, só com agente da empresa: sem equipes, filtro Pessoal nem separação entre pessoas no mesmo agente. Esta página descreve o alvo posterior; onde divergir, vale a [decisão 24](../decisoes/24-agente-da-empresa.md).

## Duas entradas, uma regra

**Organização → Conhecimento** administra regras oficiais, equipes e fontes. **Agente → Memória** mostra somente o que a pessoa pode ver no contexto do agente. Oferecer busca em linguagem natural e filtros Todas, Empresa, Agente, Equipe e Pessoal. Um filtro nunca amplia a autorização. Representar alcance com texto, não apenas cor.

| Lista / Teia | Ficha da seleção |
| --- | --- |
| Buscar: descontos · Empresa | Política de descontos · versão vigente |
| Política de descontos ↔ Revisão de propostas | Fonte: manual comercial · responsável e data |
| Só conexões · ampliar · centralizar | Alcance · histórico · sugerir correção |

Preservar a seleção ao alternar visões. Na teia local, explorar vizinhos sob demanda; distinguir relação de dependência comprovada. Sem vínculo, mostrar o item sozinho. Se a consulta for parcial, dizer que está incompleta. Não apresentar um mapa global, similaridade automática ou contagem de itens restritos. No celular e por teclado, permitir localizar, abrir, comparar versões e corrigir sem arrastar o mapa.

## Revisão humana

1. A ficha tem identidade estável entre versões, validade, autor ou origem desconhecida, alcance, confirmação e fontes acessíveis. Não expor trechos ou o título de uma DM. Vínculo não é prova de consulta.
2. Em Aprendizados, comparar antes/depois, destino e efeito esperado. Aprovar apenas a parte reutilizável. Se alguém alterar a versão durante a revisão, reler antes de aplicar. Rejeitar não muda a regra vigente. A particularidade do agente não pode enfraquecer uma política obrigatória.
3. Distinguir correção para novas sessões de revogação imediata: invalidar ou reconstruir com segurança o contexto afetado antes de outra execução, inclusive sem ferramenta. Se isso não for demonstrável, bloquear a retomada. Desativar não apaga. Remover não deixa conteúdo no histórico de auditoria. Não afirmar exclusão externa sem confirmação.
4. Testar duas pessoas no mesmo agente e outra empresa com perfil homônimo. Marcar preferência e conversa com sinais fictícios distintos. Conferir a entrada do modelo, busca, exportação, resumos, anexos, Skills, delegações e cache após revogar. Liberar resposta antiga atrasada: a memória não reaparece. Confirmar o controle positivo com outra pessoa autorizada. Repetir com fonte desconectada.

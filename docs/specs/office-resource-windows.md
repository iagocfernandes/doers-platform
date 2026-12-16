# Objetos do escritório · 16/11/2026

O quadro físico de atividades abre Tarefas e projetos. A estante da biblioteca abre Processos. O mesmo destino está disponível na vista superior e nos botões Tarefas/Processos, acessíveis por teclado e toque. Outros móveis continuam sem ações inventadas.

As janelas reutilizam `mountWork` e o renderizador de processos da página original. Fechar mantém a janela montada, incluindo rascunho, editor e visualização. Expandir Trabalho transfere o host existente para a página completa, sem serializar o documento nem salvar automaticamente. Expandir durante a leitura de perfis cancela a montagem antiga e inicia a página completa. Processos preserva busca, categoria e processo selecionado.

A janela impede interação com o cenário ao fundo, restaura o foco ao fechar e deixa o primeiro Escape com o controle/tarefa interna. Os popups ficam dentro do elemento raiz usado pelo modo de tela cheia. Quando um recurso está aberto, o contexto do assistente passa a ser o recurso visível. Fechar retorna ao contexto do escritório. Trocar organização, vínculo, perfil ou sessão descarta as janelas e invalida respostas pendentes.

O gestor usa as mesmas URLs, revisões, idempotência e permissões da página completa; a biblioteca consulta processos e rotinas do perfil selecionado no catálogo da plataforma. Não há nova API nem mudança de backend, dados ou permissões. `setVisible` suspende a consulta periódica do gestor fechado e remove o bloqueio global de rolagem; `setEmbedded` deixa a janela externa administrar o foco enquanto o editor está dentro dela.

Validação: `scripts/check-office-resource-popup.mjs` cobre ciclo de vida, rascunho, transferência, Escape, limpeza e botões 2D. `scripts/check-office-3d.mjs` consulta geometria real com passagem pelo vidro e bloqueio sólido. `tests/office-resources.browser.mjs` usa Chrome/WebGL e API autenticada simulada: clique físico, arrasto de câmera, quatro larguras (320–1470), editor Tiptap, retenção/expansão, leitor e expansão com perfis pendentes. Não escreve no escritório de produção nem inicia inferência.

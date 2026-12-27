# Roadmap

## 1. Interface

Concluída como shell responsiva com contratos TypeScript, equipe, tarefas, aprovações, orçamento persistido e linha do tempo.

## 2. Orquestrador e provedores

Implementados serviço HTTP Python local com biblioteca padrão, contratos validados, triagem TypeSafe/Jev, planejamento OpenRouter, fallbacks identificados, objetivos e resultados persistidos, e testes mockados. A shell consome os endpoints locais. A configuração real depende do `.env` local, das chaves do Giovani e de modelo System Two selecionado. Esta etapa não executa ferramentas.

## 3. Memória local e trilha

Implementados CRUD de memória em SQLite local, eventos de auditoria append-only, paginação da linha do tempo e persistência de objetivos, triagens e planos. A memória não é anexada às chamadas aos provedores. O banco fica fora do Git e não é criptografado.

## 4. Aprovações e orçamento

Implementados pedidos persistidos e auditados, limites editáveis por objetivo e dia UTC, estimativas antes do System Two, registro de custo real informado depois, reservas de execuções ativas e portão de aprovação para risco alto, limite excedido ou preço desconhecido. Os testes usam provedores mockados. A aprovação autoriza somente a geração de plano e não executa ferramentas.

## 5. Casca Tauri

Implementados o projeto Tauri 2 para Windows, ícones derivados da marca âmbar, CSP local, capacidade restrita e integração de ciclo do sidecar Python. O app conecta a um orquestrador saudável ou inicia o processo filho e o encerra ao fechar. O modo desktop usa `app_data_dir` para SQLite e `.env`, fora do bundle. Os comandos `npm run app:dev` e `npm run app:build` preparam sidecar e toolchain no pendrive. A verificação de compilação nativa ainda depende de Rust e Microsoft C++ Build Tools. Atualizações, assinatura, operação offline e teste em janela nativa seguem pendentes.

## 6. Linux e instalador

Fundação adicionada em `os/` para uma imagem live Debian 13 Trixie amd64, Cage/Tauri, sidecar, setup de chaves no primeiro boot, volume `DAIMON_DATA` e scripts de build/VM. O build e a prova visual continuam pendentes porque WSL e QEMU não estão acessíveis neste ambiente. Ainda falta medir o ISO, validar o hardware Kingston, implementar layout e atualização A/B com rollback, integrar Chromium como ferramenta e aprovar separadamente qualquer gravação física.

## 7. Skills e governança

Implementados manifestos declarativos validados, broker local, catálogo de comandos na shell, política de permissões com `read_files` concedida por padrão, aprovação transacional de uso único e eventos auditáveis. A primeira skill opera em pasta de trabalho local com leitura UTF-8 limitada a 64 KiB e escrita de 32 KiB sob aprovação. A navegação pública é GET sem login ou cookies, com IP público validado, limite de 1 MiB e resposta mockada nos testes. Navegação autenticada, computer use, MCP, processos e rollback seguem fora do escopo.

## 8. Caixa de entrada universal

Fundação local implementada com entrada manual, pasta monitorada, deduplicação SHA-256, triagem System One, confiança e escala humana, filtros, ações auditadas e transformação manual em objetivo. Não há contas conectadas nem envio de respostas. Integrações de email, chat e notificações de terceiros seguem pendentes de decisão explícita.

## 9. Execução de planos com skills

Implementados chamadas de skill tipadas em tarefas de plano, validação pelo manifesto e executor sequencial da shell via broker. A execução persiste status por tarefa, ator, evidência segura e referência da linha do tempo. Aprovações pausam e retomam uma única vez. Recusa, erro e execução incerta após reinício param a fila sem retry automático. Tarefas sem skill permanecem manuais. Limites padrão de quatro tarefas com skill por plano e oito chamadas por objetivo são configuráveis. O fluxo não inicia sem ação explícita na shell e não cria ciclo autônomo entre agentes.

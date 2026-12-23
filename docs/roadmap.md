# Roadmap

## 1. Interface

Concluída como shell responsiva com contratos TypeScript, equipe, tarefas, aprovações, orçamento demonstrativo e linha do tempo.

## 2. Orquestrador e provedores

Implementados serviço HTTP Python local com biblioteca padrão, contratos validados, triagem TypeSafe/Jev, planejamento OpenRouter, fallbacks identificados e testes mockados. A shell consome os endpoints locais. A configuração real depende do `.env` local, das chaves do Giovani e de modelo System Two selecionado. Esta etapa não executa ferramentas.

## 3. Tauri

Adicionar a casca nativa Tauri e validar permissões, empacotamento, atualizações e operação offline. Requer revisão própria da superfície de acesso local.

## 4. Linux e instalador

Construir a imagem Linux bootável, mínima e imutável, e um instalador genérico por papel que peça “API System One” e “API System Two”.

## 5. Skills, memória e governança

Adicionar skills, memória compartilhada, aprovações persistentes, auditoria, limites de acesso e mecanismos de rollback para ações que os suportem.

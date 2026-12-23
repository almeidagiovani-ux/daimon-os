# Roadmap

## 1. Interface

Concluída como shell responsiva com contratos TypeScript, equipe, tarefas, aprovações, orçamento demonstrativo e linha do tempo.

## 2. Orquestrador e provedores

Implementados serviço HTTP Python local com biblioteca padrão, contratos validados, triagem TypeSafe/Jev, planejamento OpenRouter, fallbacks identificados, objetivos e resultados persistidos, e testes mockados. A shell consome os endpoints locais. A configuração real depende do `.env` local, das chaves do Giovani e de modelo System Two selecionado. Esta etapa não executa ferramentas.

## 3. Memória local e trilha

Implementados CRUD de memória em SQLite local, eventos de auditoria append-only, paginação da linha do tempo e persistência de objetivos, triagens e planos. A memória não é anexada às chamadas aos provedores. O banco fica fora do Git e não é criptografado.

## 4. Tauri

Adicionar a casca nativa Tauri e validar permissões, empacotamento, atualizações e operação offline. Requer revisão própria da superfície de acesso local.

## 5. Linux e instalador

Construir a imagem Linux bootável, mínima e imutável, e um instalador genérico por papel que peça “API System One” e “API System Two”.

## 6. Skills e governança

Adicionar skills, memória compartilhada entre agentes, aprovações persistentes, limites de acesso e mecanismos de rollback para ações que os suportem.

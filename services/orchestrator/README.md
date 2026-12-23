# Orquestrador

Intenção para uma futura camada Python responsável por executar tarefas, coordenar agentes e aplicar políticas. Esta etapa não implementa servidor, API, acesso ao sistema de arquivos, provedores de modelos nem execução de ferramentas.

## Contratos iniciais

Os contratos visíveis à interface estão em `packages/protocol`. Uma evolução deverá definir mensagens versionadas para submissão de objetivo, estado de tarefa, eventos auditáveis, solicitações de aprovação e orçamento. MCP fica reservado à integração vertical com ferramentas e dados. A2A fica reservado à coordenação horizontal entre agentes.

## Limites

O protótipo não abre conexões com este serviço. Credenciais reais não devem ser colocadas no código da interface nem em mensagens para agentes. Operações sensíveis requerem política explícita, aprovação e registro auditável.

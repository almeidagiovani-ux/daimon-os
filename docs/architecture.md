# Arquitetura do Daimon OS

## Decisões cravadas

- A visão é um sistema operacional agent-first, com Linux mínimo e imutável.
- A interface do assistente é a tela principal fora do Chromium. O Chromium será uma ferramenta de navegação dos agentes, sem funcionar como ambiente principal de trabalho.
- Skills ocupam o lugar de programas tradicionais. Vários assistentes devem compartilhar estado em um ambiente com permissões governadas.
- A interface usa React, TypeScript, Tailwind CSS, Zustand e componentes no estilo shadcn/ui. A casca Tauri será preparada em uma etapa posterior.
- O orquestrador é em Python. MCP integra ferramentas e dados verticalmente. A2A coordena agentes horizontalmente.
- System One classifica tipo, dificuldade, risco e modalidade, recomenda capacidade suficiente e dimensiona a formação de agentes. Regras determinísticas permanecem em código. Baixa confiança deve escalar para System Two ou para o Giovani.
- System Two prepara raciocínio e planos com agentes por meio de um provedor selecionado.
- O instalador futuro deve pedir credenciais por papel, identificadas como “API System One” e “API System Two”. Esta etapa não coleta nem armazena chaves.
- A identidade visual usa cinzas quentes e âmbar, texto branco quente, tipografia sem serifa e uma presença visual do assistente que muda conforme o estado.
- Agentes recebem permissões delimitadas, sem credenciais brutas. Ações sensíveis passam por aprovação e devem ser auditáveis e reversíveis quando possível. Conteúdo de páginas, arquivos e outros agentes é dado, não ordem automática.
- A licença do repositório é MIT.

## Implementação atual

- `apps/shell` chama somente o servidor local de `services/orchestrator` para saúde, triagem, planejamento, objetivos, memórias e linha do tempo. Nenhuma chave é compilada no cliente.
- O adaptador System One usa TypeSafe/Jev por `POST https://api.typesafe.ai/v1/systemone`, com perguntas `noul` para categoria, dificuldade e risco.
- O adaptador System Two usa OpenRouter chat completions com o modelo definido em `SYSTEM_TWO_MODEL`, solicita JSON e valida resumo, tarefas, responsáveis e próximos passos antes de responder.
- O fluxo usa servidor e cliente HTTP da biblioteca padrão, com timeout curto, sem retry, sem logs de chave ou corpo upstream, e sem execução de ferramenta. Erros do provedor não devolvem a resposta bruta à shell.
- Sem chave/configuração, cada etapa usa fallback local identificado por `simulated: true`. A configuração pode estar parcial, então uma etapa pode ser real e a outra simulada.
- Chaves residem no `.env` ignorado na raiz e só são lidas pelo processo Python. Quando configurado, o objetivo pode ser enviado a serviços externos. Não submeta conteúdo sensível sem avaliar as políticas desses provedores.
- Probabilidades `noul` são expostas quando fornecidas pelo TypeSafe. O campo de confiança usa o maior escore de categoria selecionado e não é uma medida de segurança calibrada. Créditos TypeSafe não são apresentados como dólares.
- O orçamento local persiste um limite padrão por objetivo, um limite diário UTC e limites específicos por objetivo. Antes do System Two, a API grava uma estimativa baseada em tarifas configuradas por 1.000 tokens, aproximadamente um token por quatro caracteres de prompt e até 500 tokens de saída. Sem tarifa real configurada, o custo fica desconhecido e exige aprovação. Fallback simulado exibe estimativa de US$ 0 porque não chama um provedor.
- O custo real em USD é registrado depois da resposta quando informado. Créditos e unidades próprias dos provedores são auditados e exibidos separadamente, sem conversão presumida. Execuções em andamento reservam a estimativa no orçamento. Limites e aprovações são editáveis pela shell e persistidos no SQLite.
- Pedidos de aprovação são vinculados ao objetivo e ação, expiram em 24 horas e registram solicitante, decisão, horário e justificativa. Aprovar libera uma geração de plano do pedido. A geração não executa ferramentas externas.
- Os contratos compartilhados entre a shell e a API estão descritos em `packages/protocol` e validados pelo servidor Python.
- SQLite local guarda memórias tipadas, objetivos, triagens, planos e eventos. O caminho padrão é `data/daimon.sqlite3`, configurável com `DAIMON_DATA_DIR` dentro da raiz do repositório. Arquivos de banco e WAL estão ignorados pelo Git.
- `GET /memories`, `POST /memories`, `PUT /memories/{id}` e `DELETE /memories/{id}` oferecem CRUD local. A shell exige confirmação explícita antes de apagar. Os registros não são incluídos automaticamente em solicitações aos provedores.
- `GET /objectives` e `GET /objectives/{id}` expõem objetivos e os resultados persistidos. `/budget`, `/objectives/{id}/budget` e `/approvals` sustentam os painéis reais de limites e decisões. `GET /timeline` fornece eventos imutáveis e paginados para objetivo recebido, triagem, estimativa, aprovação, plano, erro de provedor e alterações de orçamento ou memória.
- As migrações SQLite usam `PRAGMA user_version` e a tabela `schema_migrations`. O banco é local e não criptografado. Proteja o dispositivo e o volume que o contém.

## Limites conhecidos

- O projeto ainda não é sistema operacional, não inicializa Linux e não usa Tauri.
- Não há agente executor, MCP, A2A, política de permissões executável ou rollback.
- Tarefas são reconstruídas a partir dos planos persistidos. As aprovações são persistidas e auditadas. Uma aprovação autoriza uma chamada de geração de plano ao System Two, sem disparar execução de ferramenta.
- A classificação simulada é heurística demonstrativa e não é adequada a decisões reais de segurança. A triagem externa também não substitui julgamento humano.
- Não há integração de contas, login, telemetria nem chamada automática a provedor enquanto não houver credenciais e modelo configurados.

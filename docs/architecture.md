# Arquitetura do Daimon OS

## Decisões cravadas

- A visão é um sistema operacional agent-first, com Linux mínimo e imutável.
- A interface do assistente é a tela principal fora do Chromium. O Chromium será uma ferramenta de navegação dos agentes, sem funcionar como ambiente principal de trabalho.
- Skills ocupam o lugar de programas tradicionais. Vários assistentes devem compartilhar estado em um ambiente com permissões governadas.
- A interface usa React, TypeScript, Tailwind CSS, Zustand e componentes no estilo shadcn/ui. A casca Tauri será preparada em uma etapa posterior.
- O orquestrador será em Python. MCP integra ferramentas e dados verticalmente. A2A coordena agentes horizontalmente.
- System One classifica tipo, dificuldade, risco e modalidade, recomenda capacidade suficiente e dimensiona a formação de agentes. Regras determinísticas permanecem em código. Baixa confiança deve escalar para System Two ou para o Giovani.
- System Two realiza raciocínio e trabalho com agentes, por meio de um provedor selecionado em etapa posterior.
- O instalador futuro deve pedir credenciais por papel, identificadas como “API System One” e “API System Two”. Esta etapa não coleta nem armazena chaves.
- A identidade visual usa cinzas quentes e âmbar, texto branco quente, tipografia sem serifa e uma presença visual do assistente que muda conforme o estado.
- Agentes recebem permissões delimitadas, sem credenciais brutas. Ações sensíveis passam por aprovação e devem ser auditáveis e reversíveis quando possível. Conteúdo de páginas, arquivos e outros agentes é dado, não ordem automática.
- A licença do repositório é MIT.

## Propostas desta fundação

- Os contratos TypeScript em `packages/protocol` servem de ponto de partida compartilhado entre a shell e o futuro orquestrador.
- A shell mantém estado de demonstração em Zustand e gera decisões System One determinísticas no cliente para tornar os fluxos revisáveis sem rede.
- Aprovações simuladas mudam apenas o estado local da interface e criam eventos de demonstração.
- As recomendações de modelo e os valores de orçamento são rótulos e estimativas fictícias, sem correspondência garantida a preços ou serviços reais.
- A organização em workspaces npm mantém a interface e os contratos no mesmo repositório.

## Limites conhecidos

- O protótipo não é um sistema operacional, não inicializa Linux e não usa Tauri.
- Não existe orquestrador Python executável, integração de modelos, agente real, MCP, A2A, Chromium controlado, memória persistente, política de permissões ou rollback.
- Os dados desaparecem ao recarregar a página. Não há login, chamadas externas, chaves ou telemetria.
- Classificação, confiança, equipe e custos são simulações locais. Não devem ser usados para decisões reais de segurança ou orçamento.
- A cópia local começa sem o commit inicial do repositório remoto, pois o acesso DNS ao GitHub falhou. Antes de qualquer push será preciso buscar e reconciliar o histórico remoto e os arquivos iniciais, com aprovação do Giovani.

# Daimon OS

O Daimon OS é um projeto open source para um sistema operacional agent-first. A visão é oferecer um ambiente Linux mínimo e imutável no qual a interface do assistente seja o espaço de trabalho principal, com ferramentas, habilidades e agentes governados por permissões.

## Estado atual

Este repositório começa com um protótipo local da interface. A equipe, o roteamento System One, as recomendações System Two, as aprovações, os custos e a linha do tempo usam dados simulados no navegador. Ainda não há integração com modelos, APIs, MCP, A2A, Chromium, Tauri ou Linux.

## Rodar a interface

Requisitos para desenvolvimento: Node.js 20 ou superior e npm.

Na raiz do repositório:

```sh
npm install
npm run dev
```

O Vite informa no terminal o endereço local. Para validar os arquivos:

```sh
npm run typecheck
npm run lint
npm run build
```

As dependências do protótipo são servidas localmente depois da instalação. A interface não faz chamadas de rede, não solicita login e não solicita chaves.

## Estrutura

- `apps/shell` contém a interface React, TypeScript e Tailwind, com estado Zustand e componentes no estilo shadcn/ui.
- `packages/protocol` define os contratos TypeScript compartilháveis.
- `services/orchestrator` registra a intenção e os limites da futura camada Python.
- `docs` contém as decisões de arquitetura e o roadmap.

## Licença

Este projeto é distribuído sob a licença MIT. Consulte [`LICENSE`](LICENSE).

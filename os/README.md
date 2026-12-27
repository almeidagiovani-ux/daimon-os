# Fundação da imagem Daimon OS

Esta pasta define a imagem live amd64 e seus passos de build. A base é Debian 13 Trixie, congelada no snapshot de 2026-12-23. `live-build` produz um ISO híbrido para BIOS e UEFI. O sistema raiz fica em SquashFS somente leitura e recebe overlay temporário em RAM durante o uso.

## Por que Debian Live

Debian Trixie oferece WebKitGTK 4.1, usado pela casca Tauri 2, e `live-build` para compor uma imagem a partir de listas e hooks versionados. Escolhi a base Debian netinst/live-build discutida inicialmente em vez de Arch porque o snapshot fixo reduz a variação de pacotes entre builds e o ciclo Debian estável é mais adequado a um sistema USB com rollback. O pacote é menor e mais previsível que uma área de trabalho completa. `cage` é o compositor Wayland de aplicação única. Não há gerenciador de janelas ou Chromium aberto na tela inicial. Rede usa NetworkManager e áudio usa PipeWire. Kernel, Mesa e firmware Debian dão suporte genérico, sujeito ao hardware real.

O conjunto inclui o kernel, cage, GTK/WebKitGTK, fontes, NetworkManager, PipeWire e firmware comum. A estimativa é de 1,2–2,0 GB para o ISO e 2,5–4,0 GB descompactado. Os números são estimativas antes de baixar e medir pacotes. Chromium é opt-in por `DAIMON_INCLUDE_CHROMIUM=1`, não inicia junto da shell e não recebe perfil ou conta.

## Build

O script deve rodar em Debian 13 amd64 dentro de um ambiente Linux cujo disco virtual esteja armazenado em `E:\daimon-os`. As ferramentas e os pacotes do host não devem ser instalados no SSD do PC. O script não instala pré-requisitos do sistema. Rustup, Cargo, npm, pip, PyInstaller, temporários, workspaces e artefatos apontam para o repositório no pendrive. O source do live-build fica em uma área ext4 no ambiente Linux para que `chroot`, links e permissões funcionem.

Pré-requisitos já disponíveis no ambiente de build incluem `live-build`, `debootstrap`, `squashfs-tools`, `xorriso`, `mtools`, `rsync`, `e2fsprogs`, Node 20+, npm, Python 3.11+, Rust 1.100.1 para `x86_64-unknown-linux-gnu`, `pkg-config`, compilador C, `libwebkit2gtk-4.1-dev`, `libgtk-3-dev`, `libayatana-appindicator3-dev`, `libssl-dev`, `librsvg2-dev` e `patchelf`.

Com a raiz do repo montada em `/mnt/e/daimon-os` e o disco virtual Debian em E:, execute:

```bash
cd /mnt/e/daimon-os && DAIMON_LINUX_BUILD_ROOT=/var/tmp/daimon-os-build bash os/scripts/build-image.sh
```

Se Rust Linux ainda não estiver em `.cache`, instale Rust 1.100.1 apontando os dois diretórios para o repo antes do build:

```bash
cd /mnt/e/daimon-os && mkdir -p .tmp .cache && export RUSTUP_HOME="$PWD/.cache/rustup-linux" CARGO_HOME="$PWD/.cache/cargo-linux" && curl --proto '=https' --tlsv1.2 -fsSL https://sh.rustup.rs -o .tmp/rustup-init.sh && sh .tmp/rustup-init.sh -y --default-host x86_64-unknown-linux-gnu --default-toolchain 1.100.1
```

O comando baixa dependências da época do snapshot e escreve `os/output/daimon-os-trixie-amd64.iso`, além de SHA-256 e tamanho. Chromium opcional:

```bash
cd /mnt/e/daimon-os && DAIMON_LINUX_BUILD_ROOT=/var/tmp/daimon-os-build DAIMON_INCLUDE_CHROMIUM=1 bash os/scripts/build-image.sh
```

O snapshot, `package-lock.json`, `Cargo.lock` e `requirements-sidecar.txt` fixam as entradas de versão. A arquitetura do pacote não torna timestamps e todos os scripts de terceiros bit-a-bit determinísticos. O build não chama System One nem System Two.

## Boot e dados

O primeiro login automático usa o usuário local `daimon` no tty1, executa o setup no terminal e então passa a sessão para Cage e Tauri. O setup solicita “API do System One” e “API do System Two” com entrada oculta. Se as chaves forem deixadas vazias, o sidecar começa em modo simulado. O identificador de modelo System Two é opcional no setup. A configuração atual ainda tem adaptadores existentes TypeSafe/Jev e OpenRouter. O rótulo do setup é por papel, mas chave de fornecedor arbitrário ainda não funciona.

O `.env` e o SQLite vivem em `/home/daimon/.local/share/com.daimon.os`, montado de um volume ext4 `LABEL=DAIMON_DATA`, separado do sistema. O setup grava `.env` com permissão 0600 e criação atômica. Se o volume não estiver montado ou não for gravável, o kiosk para e mostra o motivo. O sistema não cria dados em overlay efêmero por engano. Nenhuma chave ou banco é incluído no ISO.

O ISO não cria nem formata partições USB. O layout proposto para a etapa de gravação é registrado em [`layout/usb-layout.json`](layout/usb-layout.json). Ainda precisa ser revisto e aplicado em uma etapa autorizada por Giovani. Não use gravação bruta do ISO sobre o Kingston, pois isso pode apagar os slots e dados separados. Uma ferramenta de layout precisa reservar cada partição, verificar o alvo e fazer backup antes de qualquer escrita. O caminho de atualização desenhado usa dois slots de sistema. A versão nova entra no slot inativo, é testada, e só depois o boot passa a preferi-la. O slot anterior permanece para rollback. Os dados ficam fora dos slots e não são reformatados pela atualização.

A raiz SquashFS e o overlay em RAM protegem o sistema de alterações da sessão. Atualizações dentro da sessão não persistem. Um sistema removido enquanto o app está aberto pode interromper escritas do SQLite, perder alterações recentes ou danificar o banco. Feche a shell e desligue antes de remover o dispositivo. O volume não é criptografado nesta fundação.

## Prova em VM

O script inicia QEMU em janela e cria um disco de dados descartável dentro de `.tmp`. A VM fica sem placa de rede. Na pergunta inicial, deixe as duas chaves e o modelo vazios. Confirme visualmente que a interface exibe `ORQUESTRADOR · SIMULADO`, o que demonstra que o app recebeu `/health` do sidecar local sem possibilidade de chamar provedores.

```bash
cd /mnt/e/daimon-os && bash os/scripts/test-vm.sh
```

O teste depende de `qemu-system-x86_64`, `qemu-img`, `mkfs.ext4` e display GTK. Não grava nenhum disco físico. A ausência de QEMU/live-build no ambiente atual impede declarar prova até que esta linha seja executada em VM.

## Limites antes de gravar o pendrive

- Não há gravação, particionamento, instalação no PC ou alteração de boot nesta etapa.
- O volume `DAIMON_DATA` precisa existir e ser preparado em etapa futura. A sessão bloqueia o app se estiver ausente.
- Drivers genéricos não garantem suporte a cada Wi-Fi, GPU ou áudio. A prova em VM não substitui teste no Kingston.
- O banco SQLite não é cifrado. Controle físico do pendrive protege as chaves apenas enquanto o dispositivo estiver com Giovani.
- Chromium está opcional e ainda não está conectado a uma skill de browser. O executor atual usa a skill de navegação HTTP somente leitura.
- A rotina de atualização A/B e a gravação do layout são desenhos para a próxima fase, não executáveis neste build.


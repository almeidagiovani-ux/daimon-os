#!/usr/bin/env bash
set -Eeuo pipefail

fail() {
  printf 'Erro: %s\n' "$*" >&2
  exit 1
}

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
REPO_ROOT="$(cd -- "$SCRIPT_DIR/../.." && pwd -P)"
ISO="$REPO_ROOT/os/output/daimon-os-trixie-amd64.iso"
TEMP_ROOT="$REPO_ROOT/.tmp/os-vm"
QEMU="${DAIMON_QEMU:-qemu-system-x86_64}"

[[ -f "$ISO" ]] || fail "ISO ausente. Gere primeiro com bash os/scripts/build-image.sh."
command -v "$QEMU" >/dev/null 2>&1 || fail 'qemu-system-x86_64 não está instalado neste ambiente Linux.'
command -v mkfs.ext4 >/dev/null 2>&1 || fail 'mkfs.ext4 não está instalado neste ambiente Linux.'

mkdir -p -- "$TEMP_ROOT"
DATA_DISK="$(mktemp "$TEMP_ROOT/data.XXXXXX.raw")"
cleanup() {
  if [[ -n "${QEMU_PID:-}" ]] && kill -0 "$QEMU_PID" 2>/dev/null; then
    kill "$QEMU_PID" 2>/dev/null || true
    wait "$QEMU_PID" 2>/dev/null || true
  fi
  rm -f -- "$DATA_DISK"
}
trap cleanup EXIT HUP INT TERM
truncate -s 2G "$DATA_DISK"
mkfs.ext4 -q -F -L DAIMON_DATA "$DATA_DISK"

printf 'VM de revisão. Nas três perguntas de configuração, pressione Enter sem digitar chaves.\n'
printf 'A VM não tem placa de rede. Confirme na shell a etiqueta ORQUESTRADOR · SIMULADO.\n'
printf 'Não envie objetivos nem execute ferramentas durante esta prova.\n'
"$QEMU" \
  -name daimon-os-review \
  -accel tcg \
  -m 4096 \
  -smp 2 \
  -vga virtio \
  -display gtk \
  -boot order=d \
  -cdrom "$ISO" \
  -drive "file=$DATA_DISK,format=raw,if=virtio,snapshot=on" \
  -nic none \
  -no-reboot &
QEMU_PID=$!
printf 'Revise visualmente a janela Daimon OS no QEMU. Feche a VM para concluir o teste.\n'
wait "$QEMU_PID"
QEMU_PID=

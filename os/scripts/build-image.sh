#!/usr/bin/env bash
set -Eeuo pipefail

fail() {
  printf 'Erro: %s\n' "$*" >&2
  exit 1
}

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
REPO_ROOT="$(cd -- "$SCRIPT_DIR/../.." && pwd -P)"
OS_ROOT="$REPO_ROOT/os"
CACHE_ROOT="$REPO_ROOT/.cache/os-linux"
OUTPUT_ROOT="$OS_ROOT/output"
SNAPSHOT="20261223T000000Z"
RUST_VERSION="1.100.1"
DEBIAN_MIRROR="https://snapshot.debian.org/archive/debian/$SNAPSHOT/"
SECURITY_MIRROR="https://snapshot.debian.org/archive/debian-security/$SNAPSHOT/"
BUILD_ROOT="${DAIMON_LINUX_BUILD_ROOT:-}"
INCLUDE_CHROMIUM="${DAIMON_INCLUDE_CHROMIUM:-0}"

export RUSTUP_HOME="$REPO_ROOT/.cache/rustup-linux"
export CARGO_HOME="$REPO_ROOT/.cache/cargo-linux"
export PATH="$CARGO_HOME/bin:$PATH"

if [[ -z "$BUILD_ROOT" ]]; then
  fail 'Defina DAIMON_LINUX_BUILD_ROOT para uma pasta ext4 no disco virtual Linux localizado em E:. O build não usa NTFS/DrvFS para o chroot.'
fi
BUILD_ROOT="$(mkdir -p -- "$BUILD_ROOT" && cd -- "$BUILD_ROOT" && pwd -P)"
filesystem_type="$(stat -f -c %T -- "$BUILD_ROOT")"
[[ "$filesystem_type" == ext2/ext3 || "$filesystem_type" == ext4 ]] \
  || fail "DAIMON_LINUX_BUILD_ROOT precisa estar em ext4, encontrado '$filesystem_type'."
[[ "$BUILD_ROOT" != / && "$BUILD_ROOT" != "$HOME" && "$BUILD_ROOT" != /mnt ]] \
  || fail 'A raiz temporária Linux não pode ser /, HOME ou /mnt.'

for command_name in bash cargo rustc rustup node npm python3 pip3 pkg-config rsync lb sudo dpkg dpkg-deb sha256sum; do
  command -v "$command_name" >/dev/null 2>&1 || fail "Pré-requisito ausente no Debian de build: $command_name"
done
for command_name in xorriso mksquashfs debootstrap; do
  command -v "$command_name" >/dev/null 2>&1 || fail "Pré-requisito live-build ausente: $command_name"
done
[[ "$(dpkg --print-architecture 2>/dev/null || true)" == amd64 ]] || fail 'O build desta fundação requer Debian amd64.'
node_major="$(node -p 'Number(process.versions.node.split(".")[0])')"
(( node_major >= 20 )) || fail 'Use Node.js 20 ou superior suportado pelo projeto.'
[[ "$(rustc -vV | sed -n 's/^host: //p')" == x86_64-unknown-linux-gnu ]] || fail 'O Rust ativo precisa ser x86_64-unknown-linux-gnu.'
[[ "$(rustc --version | awk '{print $2}')" == "$RUST_VERSION" ]] || fail "Use Rust $RUST_VERSION para este snapshot de build."
[[ "$INCLUDE_CHROMIUM" == 0 || "$INCLUDE_CHROMIUM" == 1 ]] || fail 'DAIMON_INCLUDE_CHROMIUM aceita 0 ou 1.'

export CARGO_TARGET_DIR="$BUILD_ROOT/cargo-target"
export npm_config_cache="$CACHE_ROOT/npm"
export PIP_CACHE_DIR="$CACHE_ROOT/pip"
export PYINSTALLER_CONFIG_DIR="$CACHE_ROOT/pyinstaller"
export TMPDIR="$CACHE_ROOT/tmp"
mkdir -p -- "$CACHE_ROOT" "$npm_config_cache" "$PIP_CACHE_DIR" "$PYINSTALLER_CONFIG_DIR" "$TMPDIR" "$OUTPUT_ROOT"

active_toolchain="$(rustup show active-toolchain 2>/dev/null || true)"
[[ "$active_toolchain" == "$RUST_VERSION"* ]] || fail "Rust $RUST_VERSION não está ativo no RUSTUP_HOME do pendrive."

BUILD_WORK="$(mktemp -d "$BUILD_ROOT/daimon-os-build.XXXXXX")"
SOURCE_DIR="$BUILD_WORK/source"
LIVE_DIR="$BUILD_WORK/live-build"
mkdir -p -- "$SOURCE_DIR" "$LIVE_DIR"

# Copy project inputs only. Local keys, databases and host-generated build output stay out.
rsync -a --delete \
  --exclude='/.git/' \
  --exclude='/.env' \
  --exclude='/.env.*' \
  --exclude='/.cache/' \
  --exclude='/.npm-cache/' \
  --exclude='/.tmp/' \
  --exclude='/node_modules/' \
  --exclude='/data/' \
  --exclude='/.venv/' \
  --exclude='/**/.venv/' \
  --exclude='/**/node_modules/' \
  --exclude='/**/target/' \
  --exclude='/apps/shell/dist/' \
  --exclude='/apps/shell/.build-site/' \
  --exclude='/apps/shell/src-tauri/binaries/*.exe' \
  "$REPO_ROOT/" "$SOURCE_DIR/"

cd -- "$SOURCE_DIR"
npm ci --no-audit --no-fund --cache "$npm_config_cache"
npm run verify

python3 -m pip install --disable-pip-version-check --no-warn-script-location \
  --target "$SOURCE_DIR/apps/shell/.build-site-linux" \
  --cache-dir "$PIP_CACHE_DIR" \
  -r "$SOURCE_DIR/services/orchestrator/requirements-sidecar.txt"
export PYTHONPATH="$SOURCE_DIR/apps/shell/.build-site-linux${PYTHONPATH:+:$PYTHONPATH}"

TARGET_TRIPLE=x86_64-unknown-linux-gnu
BINARY_NAME="daimon-orchestrator-$TARGET_TRIPLE"
python3 -m PyInstaller --clean --noconfirm --onefile --name "$BINARY_NAME" \
  --distpath "$SOURCE_DIR/apps/shell/src-tauri/binaries" \
  --workpath "$BUILD_ROOT/pyinstaller/work" \
  --specpath "$BUILD_ROOT/pyinstaller/spec" \
  --add-data "$SOURCE_DIR/skills:skills" \
  "$SOURCE_DIR/services/orchestrator/server.py"

cd -- "$SOURCE_DIR/apps/shell"
"$SOURCE_DIR/node_modules/.bin/tauri" build --bundles deb
mapfile -t deb_files < <(find "$CARGO_TARGET_DIR/release/bundle/deb" -maxdepth 1 -type f -name 'Daimon OS_*_amd64.deb' -print)
[[ "${#deb_files[@]}" == 1 ]] || fail "Era esperado um único .deb Daimon OS, encontrados ${#deb_files[@]} em bundle/deb."
deb_file="${deb_files[0]}"

mkdir -p -- "$LIVE_DIR/config/packages.chroot" "$LIVE_DIR/config/package-lists"
cp -a -- "$OS_ROOT/live-build/config/." "$LIVE_DIR/config/"
cp -- "$deb_file" "$LIVE_DIR/config/packages.chroot/"
printf '%s\n' daimon-os > "$LIVE_DIR/config/package-lists/daimon-app.list.chroot"
if [[ "$INCLUDE_CHROMIUM" == 1 ]]; then
  cat -- "$OS_ROOT/live-build/optional/agent-tools.list" >> "$LIVE_DIR/config/package-lists/daimon.list.chroot"
fi
chmod 0755 "$LIVE_DIR/config/hooks/live/0100-configure-daimon.hook.chroot"
chmod 0755 "$LIVE_DIR/config/includes.chroot/usr/local/libexec/daimon-first-boot" \
  "$LIVE_DIR/config/includes.chroot/usr/local/libexec/daimon-session" \
  "$LIVE_DIR/config/includes.chroot/usr/local/libexec/daimon-kiosk"

cd -- "$LIVE_DIR"
sudo DEBIAN_FRONTEND=noninteractive lb config \
  --mode debian \
  --system live \
  --distribution trixie \
  --architectures amd64 \
  --binary-images iso-hybrid \
  --archive-areas 'main contrib non-free-firmware' \
  --firmware-binary true \
  --firmware-chroot true \
  --linux-packages linux-image \
  --linux-flavours amd64 \
  --chroot-filesystem squashfs \
  --debian-installer false \
  --bootappend-live 'boot=live components username=daimon hostname=daimon-os quiet splash' \
  --debconf-frontend noninteractive \
  --apt-recommends false \
  --apt-source-archives false \
  --apt-options '--yes -o Acquire::Check-Valid-Until=false' \
  --checksums sha256 \
  --mirror-bootstrap "$DEBIAN_MIRROR" \
  --mirror-chroot "$DEBIAN_MIRROR" \
  --mirror-chroot-security "$SECURITY_MIRROR" \
  --mirror-binary "$DEBIAN_MIRROR" \
  --mirror-binary-security "$SECURITY_MIRROR" \
  --iso-application 'Daimon OS' \
  --iso-publisher 'Daimon OS' \
  --iso-volume 'DAIMON_OS_01'
sudo DEBIAN_FRONTEND=noninteractive lb build

image_file="$LIVE_DIR/live-image-amd64.hybrid.iso"
[[ -f "$image_file" ]] || fail "O ISO híbrido não foi encontrado: $image_file"
output_file="$OUTPUT_ROOT/daimon-os-trixie-amd64.iso"
cp -- "$image_file" "$output_file"
chmod 0644 "$output_file"
sha256sum "$output_file" | tee "$output_file.sha256"
du -h -- "$output_file"
printf 'ISO gerado em %s\n' "$output_file"
printf 'Workspace temporário preservado em %s\n' "$BUILD_WORK"

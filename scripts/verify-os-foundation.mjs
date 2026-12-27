import assert from 'node:assert/strict'
import { readFileSync, existsSync } from 'node:fs'
import { resolve } from 'node:path'

const root = process.cwd()
const read = (path) => readFileSync(resolve(root, path), 'utf8')
const layout = JSON.parse(read('os/layout/usb-layout.json'))
const buildScript = read('os/scripts/build-image.sh')
const vmScript = read('os/scripts/test-vm.sh')
const packages = read('os/live-build/config/package-lists/daimon.list.chroot')
const optionalPackages = read('os/live-build/optional/agent-tools.list')
const firstBoot = read('os/live-build/config/includes.chroot/usr/local/libexec/daimon-first-boot')
const session = read('os/live-build/config/includes.chroot/usr/local/libexec/daimon-session')

assert.equal(layout.status, 'proposal-only-no-device-writes')
assert.equal(layout.approvalRequiredBeforeUse, true)
assert.equal(layout.partitions.at(-1).name, 'DAIMON_DATA')
assert.equal(layout.rollback.dataPartitionTouchedByUpdate, false)
assert.ok(packages.includes('libwebkit2gtk-4.1-0'))
assert.ok(packages.includes('cage'))
assert.ok(!packages.split(/\s+/).includes('chromium'))
assert.ok(optionalPackages.split(/\s+/).includes('chromium'))
assert.ok(buildScript.includes('20261223T000000Z'))
assert.ok(buildScript.includes('npm run verify'))
assert.ok(buildScript.includes("--exclude='/.env'"))
assert.ok(vmScript.includes('SIMULADO') && vmScript.includes('-nic none'))
assert.ok(firstBoot.includes('API do System One') && firstBoot.includes('API do System Two'))
assert.ok(firstBoot.includes('chmod 0600'))
assert.ok(session.includes('mountpoint -q "$data_dir"'))
assert.ok(session.includes('DAIMON_DESKTOP_DATA_DIR'))
for (const path of [
  'os/README.md',
  'os/live-build/config/hooks/live/0100-configure-daimon.hook.chroot',
  'os/live-build/config/includes.chroot/usr/local/libexec/daimon-kiosk',
]) assert.ok(existsSync(resolve(root, path)), `Arquivo OS ausente: ${path}`)

for (const file of ['os/scripts/build-image.sh', 'os/scripts/test-vm.sh']) {
  const contents = read(file)
  assert.ok(!/\b(dd|parted|sgdisk|wipefs)\b/.test(contents), `${file} não deve conter gravador ou particionador físico.`)
}

console.log('Fundação Linux, primeiro boot, dados separados e scripts de VM válidos.')

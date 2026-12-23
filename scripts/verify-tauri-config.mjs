import assert from 'node:assert/strict'
import { readFileSync, existsSync } from 'node:fs'
import { resolve } from 'node:path'

const root = process.cwd()
const tauriRoot = resolve(root, 'apps/shell/src-tauri')
const config = JSON.parse(readFileSync(resolve(tauriRoot, 'tauri.conf.json'), 'utf8'))
const capability = JSON.parse(readFileSync(resolve(tauriRoot, 'capabilities/default.json'), 'utf8'))

assert.equal(config.productName, 'Daimon OS')
assert.equal(config.identifier, 'com.daimon.os')
assert.equal(config.app.windows[0].label, 'main')
assert.equal(config.app.windows[0].width, 1360)
assert.equal(config.app.windows[0].height, 900)
assert.deepEqual(config.bundle.externalBin, ['binaries/daimon-orchestrator'])
assert.equal(config.bundle.resources, undefined, 'Credenciais e dados locais não podem ser recursos do instalador.')

const productionConnect = config.app.security.csp.match(/(?:^|;)\s*connect-src\s+([^;]+);/)
assert.ok(productionConnect, 'CSP de produção deve declarar connect-src.')
assert.deepEqual(productionConnect[1].trim().split(/\s+/), [
  'ipc:',
  'http://ipc.localhost',
  'http://127.0.0.1:8000',
])
assert.ok(!config.app.security.csp.includes('https://'), 'CSP de produção não deve liberar rede externa.')

const permissions = capability.permissions
assert.ok(permissions.includes('core:default'))
assert.equal(permissions.length, 2, 'A capacidade deve conter apenas o core e o sidecar restrito.')
const sidecarPermission = permissions.find((permission) => typeof permission === 'object')
assert.equal(sidecarPermission.identifier, 'shell:allow-spawn')
assert.deepEqual(sidecarPermission.allow, [{
  name: 'binaries/daimon-orchestrator',
  sidecar: true,
  args: [],
}])
assert.ok(!permissions.some((permission) => typeof permission === 'string' && /^(fs|http|shell):/.test(permission)))

for (const icon of config.bundle.icon) {
  const iconPath = resolve(tauriRoot, icon)
  assert.ok(existsSync(iconPath), `Ícone ausente: ${icon}`)
}
assert.equal(readFileSync(resolve(tauriRoot, 'icons/32x32.png')).subarray(0, 8).toString('hex'), '89504e470d0a1a0a')
assert.equal(readFileSync(resolve(tauriRoot, 'icons/icon.ico')).subarray(0, 4).toString('hex'), '00000100')

console.log('Configuração Tauri, CSP, permissões e ícones válidos.')

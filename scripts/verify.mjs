import { existsSync } from 'node:fs'
import { spawnSync } from 'node:child_process'

const root = process.cwd()
const windowsPython = `${root}/services/orchestrator/.venv/Scripts/python.exe`
const unixPython = `${root}/services/orchestrator/.venv/bin/python`
const python = process.platform === 'win32'
  ? (existsSync(windowsPython) ? windowsPython : 'python')
  : (existsSync(unixPython) ? unixPython : 'python3')
const npm = process.platform === 'win32' ? (process.env.ComSpec || 'cmd.exe') : 'npm'

function run(command, args, label) {
  process.stdout.write(`\n> ${label}\n`)
  const result = spawnSync(command, args, {
    cwd: root,
    stdio: 'inherit',
  })
  if (result.error) throw result.error
  if (result.status !== 0) process.exit(result.status ?? 1)
}

run(python, ['apps/shell/scripts/generate-tauri-icons.py'], 'Generate Tauri icons')
run(python, ['services/orchestrator/tests/test_api.py', '-q'], 'Run mocked orchestrator tests')
run('node', ['scripts/verify-tauri-config.mjs'], 'Validate Tauri configuration')
run('node', ['scripts/verify-os-foundation.mjs'], 'Validate Linux image foundation')
const npmArguments = (script) => process.platform === 'win32'
  ? ['/d', '/s', '/c', `npm run ${script}`]
  : ['run', script]

run(npm, npmArguments('typecheck'), 'TypeScript typecheck')
run(npm, npmArguments('lint'), 'ESLint')
run(npm, npmArguments('build'), 'Web production build')

// The opt-in local preview never starts a crawler or a refresh worker.
import { readFileSync, existsSync } from 'node:fs'
import { spawn, execFileSync } from 'node:child_process'
import { homedir } from 'node:os'
import { resolve } from 'node:path'

const python = resolve(
  process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python',
)
const vite = resolve('frontend/node_modules/vite/bin/vite.js')
if (!existsSync(python) || !existsSync(vite)) {
  throw new Error('Install backend requirements into .venv and run npm --prefix frontend ci first.')
}
const localKey = resolve(homedir(), '.bitewise', 'verify-key')
const key =
  process.env.VERIFY_PASSWORD ||
  (existsSync('.venv/verify-key') && readFileSync('.venv/verify-key', 'utf8').trim()) ||
  (existsSync(localKey) && readFileSync(localKey, 'utf8').trim())
if (!key) throw new Error('Set VERIFY_PASSWORD for the dedicated verification volume.')
const env = {
  ...process.env,
  VERIFY_PASSWORD: key,
  DATABASE_URL:
    'postgresql+psycopg://verification:' +
    encodeURIComponent(key) +
    '@127.0.0.1:55439/verification',
  BITEWISE_PREVIEW_LISTINGS: '1',
}
const opts = { env, stdio: 'inherit', windowsHide: true }
execFileSync('docker', ['compose', '-f', 'compose.verification.yaml', 'up', '-d', '--wait'], opts)
execFileSync(python, ['-m', 'alembic', 'upgrade', 'head'], { ...opts, cwd: 'backend' })
execFileSync(python, [
  'backend/scripts/preview_acquisition.py', 'backend/data/acquisition',
  '--approved', 'backend/data/reviewed_preview.json', '--preview', '--apply',
], opts)
const api = 'http://127.0.0.1:18091'
const workers = new Set()
let stopping = false
function stop(code = 0) {
  if (stopping) return
  stopping = true
  process.exitCode = code
  for (const worker of workers) worker.kill()
}
function start(binary, args, options) {
  const worker = spawn(binary, args, options)
  workers.add(worker)
  worker.on('error', (error) => {
    console.error(error.message)
    stop(1)
  })
  worker.on('exit', (code) => {
    workers.delete(worker)
    stop(code ?? 1)
  })
}
process.on('SIGINT', () => stop())
process.on('SIGTERM', () => stop())
start(
  python,
  [
    '-m',
    'uvicorn',
    'main:app',
    '--app-dir',
    'backend/app',
    '--host',
    '127.0.0.1',
    '--port',
    '18091',
    '--no-access-log',
  ],
  opts,
)
for (let n = 0; !stopping; n++) {
  try {
    const response = await fetch(api + '/homepage', { signal: AbortSignal.timeout(3000) })
    if (response.ok) {
      await response.json()
      break
    }
  } catch {
    /* API is booting */
  }
  if (n >= 60) {
    console.error('Local API did not start')
    stop(1)
    break
  }
  await new Promise((resolve) => setTimeout(resolve, 250))
}
if (!stopping) {
  console.log('Local preview only. Listed prices may exclude required extras.')
  start(process.execPath, [vite, '--host', '127.0.0.1', '--port', '15191', '--strictPort'], {
    cwd: 'frontend',
    windowsHide: true,
    stdio: 'inherit',
    env: { ...process.env, BITEWISE_API_TARGET: api },
  })
}

import { createHash } from 'node:crypto'
import { existsSync, lstatSync, mkdirSync, readFileSync, renameSync, writeFileSync } from 'node:fs'
import { spawnSync } from 'node:child_process'
import { basename, dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = fileURLToPath(new URL('../', import.meta.url))
const pluginsDir = join(root, 'dsh-plugins')
const output = resolve(process.argv[2] ?? join(root, 'build', 'builtin-plugins'))
const { plugins } = JSON.parse(readFileSync(join(pluginsDir, 'builtin-plugins.json'), 'utf8'))
const bundledNpm = join(dirname(process.execPath), 'node_modules', 'npm', 'bin', 'npm-cli.js')
const npm = process.env.npm_execpath ?? process.env.RGONE_NPM_CLI ?? (existsSync(bundledNpm) ? bundledNpm : undefined)

function runNpm(args, cwd, capture = false) {
  const result = spawnSync(npm ? process.execPath : 'npm', npm ? [npm, ...args] : args, {
    cwd, encoding: 'utf8', stdio: capture ? ['ignore', 'pipe', 'inherit'] : 'inherit',
  })
  if (result.error) throw result.error
  if (result.status !== 0) throw new Error(`npm ${args[0]} failed in ${cwd}`)
  return result.stdout
}

mkdirSync(output, { recursive: true })
const published = []
for (const { dir, enabled, ...metadata } of plugins) {
  if (enabled !== true) continue
  if (typeof dir !== 'string' || dir === '.' || dir === '..' || !/^[a-z0-9][a-z0-9_-]*$/.test(dir)) {
    throw new Error(`Invalid builtin plugin directory: ${dir}`)
  }
  const cwd = join(pluginsDir, dir)
  if (!existsSync(join(cwd, 'package.json'))) {
    console.warn(`Builtin plugin ${dir} has no package.json. Skipping.`)
    continue
  }
  if (lstatSync(cwd).isSymbolicLink()) throw new Error(`Symlinked builtin plugin directory: ${dir}`)
  const install = existsSync(join(cwd, 'package-lock.json')) ? ['ci'] : ['install', '--package-lock=false']
  runNpm([...install, '--include=dev', '--no-audit', '--no-fund', '--ignore-scripts'], cwd)
  runNpm(['run', 'build', '--ignore-scripts'], cwd)
  const [pack] = JSON.parse(runNpm(['pack', '--ignore-scripts', '--json', '--pack-destination', output], cwd, true))
  if (!pack || basename(pack.filename) !== pack.filename || !pack.filename.endsWith('.tgz')) {
    throw new Error(`Invalid npm pack output for ${dir}`)
  }
  const sha256 = createHash('sha256').update(readFileSync(join(output, pack.filename))).digest('hex')
  published.push({ ...metadata, file: pack.filename, name: pack.name, version: pack.version, sha256 })
}
const manifest = join(output, 'manifest.json')
const temporaryManifest = join(output, `manifest-${process.pid}.tmp`)
writeFileSync(temporaryManifest, JSON.stringify({ plugins: published }, null, 2) + '\n')
renameSync(temporaryManifest, manifest)

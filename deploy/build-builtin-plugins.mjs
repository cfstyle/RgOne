import { createHash } from 'node:crypto'
import { existsSync, lstatSync, mkdirSync, mkdtempSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs'
import { spawnSync } from 'node:child_process'
import { tmpdir } from 'node:os'
import { basename, dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { gunzipSync } from 'node:zlib'

const root = fileURLToPath(new URL('../', import.meta.url))
const pluginsDir = join(root, 'dsh-plugins')
const output = resolve(process.argv[2] ?? join(root, 'build', 'builtin-plugins'))
const depsOutput = join(output, 'deps')
const { plugins } = JSON.parse(readFileSync(join(pluginsDir, 'builtin-plugins.json'), 'utf8'))
const bundledNpm = join(dirname(process.execPath), 'node_modules', 'npm', 'bin', 'npm-cli.js')
const npm = process.env.npm_execpath ?? process.env.RGONE_NPM_CLI ?? (existsSync(bundledNpm) ? bundledNpm : undefined)

const BLOCKED_LIFECYCLE_SCRIPTS = new Set([
  'preinstall',
  'install',
  'postinstall',
  'preuninstall',
  'uninstall',
  'postuninstall',
])
const HOST_SHARED_PATTERNS = [/^@deepseek-ai\//, /^react$/, /^react-dom$/]

function isHostSharedPackage(pkgName) {
  return HOST_SHARED_PATTERNS.some((re) => re.test(pkgName))
}

function runNpm(args, cwd, capture = false) {
  const result = spawnSync(npm ? process.execPath : 'npm', npm ? [npm, ...args] : args, {
    cwd,
    encoding: 'utf8',
    stdio: capture ? ['ignore', 'pipe', 'inherit'] : 'inherit',
  })
  if (result.error) throw result.error
  if (result.status !== 0) throw new Error(`npm ${args[0]} failed in ${cwd}`)
  return result.stdout
}

/**
 * 从 .tgz Buffer 中读取 package/package.json，避免依赖外部 tar CLI 差异
 */
function readPackageJsonFromTgz(tgzBuffer) {
  const tar = gunzipSync(tgzBuffer)
  let offset = 0
  while (offset + 512 <= tar.length) {
    const header = tar.subarray(offset, offset + 512)
    if (header.every((b) => b === 0)) break
    const name = header.subarray(0, 100).toString('utf8').replace(/\0.*$/, '')
    const sizeOctal = header.subarray(124, 136).toString('utf8').replace(/\0.*$/, '').trim()
    const size = sizeOctal ? parseInt(sizeOctal, 8) : 0
    offset += 512
    const dataEnd = offset + size
    if (name === 'package/package.json' || name === './package/package.json') {
      return JSON.parse(tar.subarray(offset, dataEnd).toString('utf8'))
    }
    offset += Math.ceil(size / 512) * 512
  }
  throw new Error('Archive does not contain package/package.json')
}

function validatePluginScripts(pkgJson, allowLifecycleScripts) {
  const scripts = pkgJson?.scripts && typeof pkgJson.scripts === 'object' ? pkgJson.scripts : {}
  const keys = Object.keys(scripts).map((k) => k.trim().toLowerCase())
  const blocked = keys.filter((k) => BLOCKED_LIFECYCLE_SCRIPTS.has(k))
  if (blocked.length > 0) {
    throw new Error(`Plugin ${pkgJson.name}@${pkgJson.version} contains blocked lifecycle scripts: ${blocked.join(', ')}`)
  }
  if (keys.includes('prepare') && !allowLifecycleScripts) {
    throw new Error(`Plugin ${pkgJson.name}@${pkgJson.version} contains 'prepare' script without allow_lifecycle_scripts: true`)
  }
}

function resolveTransitiveDependencies(rootDeps) {
  const entries = Object.entries(rootDeps).filter(([name]) => !isHostSharedPackage(name))
  if (entries.length === 0) return []

  const workDir = mkdtempSync(join(tmpdir(), 'rgone-deps-'))
  try {
    writeFileSync(
      join(workDir, 'package.json'),
      JSON.stringify({ name: 'rgone-deps-resolver', private: true, dependencies: Object.fromEntries(entries) }, null, 2)
    )
    runNpm(['install', '--package-lock-only', '--omit=dev', '--omit=peer', '--ignore-scripts', '--no-audit', '--no-fund'], workDir)
    const lock = JSON.parse(readFileSync(join(workDir, 'package-lock.json'), 'utf8'))
    const resolved = new Map()
    for (const [pkgPath, meta] of Object.entries(lock.packages || {})) {
      if (!pkgPath || meta.dev || meta.peer) continue
      const marker = 'node_modules/'
      const idx = pkgPath.lastIndexOf(marker)
      if (idx === -1) continue
      const pkgName = pkgPath.slice(idx + marker.length)
      if (!pkgName || isHostSharedPackage(pkgName) || !meta.version) continue
      const key = `${pkgName}@${meta.version}`
      if (!resolved.has(key)) {
        resolved.set(key, { name: pkgName, version: meta.version })
      }
    }
    return Array.from(resolved.values())
  } finally {
    rmSync(workDir, { recursive: true, force: true })
  }
}

mkdirSync(output, { recursive: true })
mkdirSync(depsOutput, { recursive: true })

const published = []
const collectedRootDeps = {}
const pluginPackageNames = new Set()

for (const item of plugins) {
  const { dir, npm_package: npmPackage, version, enabled, allow_lifecycle_scripts: allowLifecycle = false, ...metadata } = item
  if (enabled !== true) continue

  let pack
  if (dir) {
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
    ;[pack] = JSON.parse(runNpm(['pack', '--ignore-scripts', '--json', '--pack-destination', output], cwd, true))
  } else if (npmPackage) {
    const spec = version ? `${npmPackage}@${version}` : npmPackage
    ;[pack] = JSON.parse(runNpm(['pack', spec, '--ignore-scripts', '--json', '--pack-destination', output], root, true))
  } else {
    throw new Error('Builtin plugin entry must specify either dir or npm_package')
  }

  if (!pack || basename(pack.filename) !== pack.filename || !pack.filename.endsWith('.tgz')) {
    throw new Error(`Invalid npm pack output for ${dir || npmPackage}`)
  }

  const tgzBytes = readFileSync(join(output, pack.filename))
  const pkgJson = readPackageJsonFromTgz(tgzBytes)
  validatePluginScripts(pkgJson, allowLifecycle === true)

  pluginPackageNames.add(pack.name)
  if (pkgJson.dependencies && typeof pkgJson.dependencies === 'object') {
    for (const [depName, depRange] of Object.entries(pkgJson.dependencies)) {
      if (!isHostSharedPackage(depName)) {
        collectedRootDeps[depName] = depRange
      }
    }
  }

  const sha256 = createHash('sha256').update(tgzBytes).digest('hex')
  published.push({
    ...metadata,
    allow_lifecycle_scripts: allowLifecycle === true,
    file: pack.filename,
    name: pack.name,
    version: pack.version,
    sha256,
  })
}

const dependencies = []
const transitiveDeps = resolveTransitiveDependencies(collectedRootDeps).filter(
  (dep) => !pluginPackageNames.has(dep.name)
)
for (const dep of transitiveDeps) {
  const [depPack] = JSON.parse(
    runNpm(['pack', `${dep.name}@${dep.version}`, '--ignore-scripts', '--json', '--pack-destination', depsOutput], root, true)
  )
  if (!depPack || basename(depPack.filename) !== depPack.filename || !depPack.filename.endsWith('.tgz')) {
    throw new Error(`Invalid npm pack output for dependency ${dep.name}@${dep.version}`)
  }
  const depBytes = readFileSync(join(depsOutput, depPack.filename))
  const sha256 = createHash('sha256').update(depBytes).digest('hex')
  dependencies.push({
    file: depPack.filename,
    name: depPack.name,
    version: depPack.version,
    sha256,
  })
}

const manifest = join(output, 'manifest.json')
const temporaryManifest = join(output, `manifest-${process.pid}.tmp`)
writeFileSync(temporaryManifest, JSON.stringify({ plugins: published, dependencies }, null, 2) + '\n')
renameSync(temporaryManifest, manifest)

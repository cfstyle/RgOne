import { spawnSync } from 'node:child_process'
import { copyFile, mkdir, readFile, writeFile } from 'node:fs/promises'
import { createRequire } from 'node:module'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = fileURLToPath(new URL('..', import.meta.url))
const frontendRequire = createRequire(new URL('../../../frontend/package.json', import.meta.url))
const { build } = frontendRequire('esbuild')
const echartsDir = dirname(frontendRequire.resolve('echarts/package.json'))
const zrenderDir = dirname(createRequire(join(echartsDir, 'package.json')).resolve('zrender/package.json'))
const manifest = JSON.parse(await readFile(join(root, 'package.json'), 'utf8'))
const dist = join(root, 'dist')

const result = await build({
  absWorkingDir: root,
  entryPoints: ['src/client.mjs'],
  bundle: true,
  format: 'cjs',
  platform: 'browser',
  target: 'chrome120',
  external: ['react'],
  nodePaths: [dirname(echartsDir)],
  minify: true,
  legalComments: 'eof',
  write: false,
  metafile: true,
})

const output = result.outputFiles[0]
const graph = Object.values(result.metafile.outputs)
if (result.outputFiles.length !== 1 || graph.some(file => file.imports.some(item => item.path !== 'react'))) {
  throw new Error('The client must be one offline bundle with only host React external.')
}

await mkdir(dist, { recursive: true })
const registration = `window.__ModuleLoader__.load({id:${JSON.stringify(manifest.name)},factory:require=>{\n`
await writeFile(join(dist, 'client.js'), registration +
  'const module = { exports: {} };\n' + output.text + '\nreturn module.exports;\n}});\n')
await writeFile(join(dist, 'index.js'), 'export function apply() {}\n')
await Promise.all([
  copyFile(join(echartsDir, 'LICENSE'), join(dist, 'LICENSE-echarts.txt')),
  copyFile(join(echartsDir, 'NOTICE'), join(dist, 'NOTICE-echarts.txt')),
  copyFile(join(zrenderDir, 'LICENSE'), join(dist, 'LICENSE-zrender.txt')),
])

if (process.argv.includes('--pack')) {
  const destination = join(root, '../../build/dsh-plugins')
  await mkdir(destination, { recursive: true })
  const result = spawnSync(process.execPath, [process.env.npm_execpath, 'pack', '--offline', '--ignore-scripts',
    '--pack-destination', destination], { cwd: root, stdio: 'inherit' })
  if (result.error) throw result.error
  process.exitCode = result.status ?? 1
}

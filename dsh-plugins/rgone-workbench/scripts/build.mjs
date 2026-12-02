import { mkdir, readFile, writeFile } from 'node:fs/promises'
import { createRequire } from 'node:module'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = fileURLToPath(new URL('../', import.meta.url))
const frontendRequire = createRequire(new URL('../../../frontend/package.json', import.meta.url))
const { build } = frontendRequire('esbuild')
const { name } = JSON.parse(await readFile(join(root, 'package.json'), 'utf8'))

const buildPortalOrigin = (() => {
  const raw = (process.env.RGONE_PUBLIC_URL || '').trim()
  if (!raw) return ''
  try {
    const url = new URL(raw)
    return ['http:', 'https:'].includes(url.protocol) && !url.username && !url.password ? url.origin : ''
  } catch {
    return ''
  }
})()

const result = await build({
  absWorkingDir: root,
  entryPoints: ['src/client.cjs'],
  bundle: true,
  format: 'cjs',
  platform: 'browser',
  target: 'chrome120',
  external: ['react'],
  define: {
    __RGONE_DEFAULT_PORTAL_URL__: JSON.stringify(buildPortalOrigin),
  },
  write: false,
  metafile: true,
})
const [client] = result.outputFiles
if (result.outputFiles.length !== 1 || Object.values(result.metafile.outputs).some(
  file => file.imports.some(item => item.path !== 'react'),
)) {
  throw new Error('The client bundle must use only host React.')
}

const dist = join(root, 'dist')
await mkdir(dist, { recursive: true })
await writeFile(join(dist, 'client.js'),
  `window.__ModuleLoader__.load({id:${JSON.stringify(name)},factory:require=>{\n` +
  'const module = { exports: {} };\nconst exports = module.exports;\n' +
  client.text + '\nreturn module.exports;\n}});\n')

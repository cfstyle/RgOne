const assert = require('node:assert/strict')
const { readFileSync } = require('node:fs')
const { join } = require('node:path')
const { test } = require('node:test')
const { runInNewContext } = require('node:vm')
const protocol = require('../src/protocol.cjs')

function loadClientModule() {
  const exports = {}
  const source = readFileSync(join(__dirname, '../src/client.cjs'), 'utf8')
  const reactStub = {
    createElement(type, props, ...children) {
      return { type, props: props ?? {}, children }
    },
  }
  runInNewContext(source, {
    exports,
    require: name => name === 'react' ? reactStub : protocol,
  })
  return exports
}

test('constructs an embed URL and rejects unsafe portal addresses', () => {
  assert.equal(protocol.workbenchUrl('http://127.0.0.1:5173/plugins?x=1#top', true).href,
    'http://127.0.0.1:5173/embed/workbench?theme=dark')
  assert.equal(protocol.workbenchUrl('http://127.0.0.1:5173/plugins', true, 'tiles').href,
    'http://127.0.0.1:5173/embed/workbench?mode=tiles&theme=dark')
  for (const url of ['javascript:alert(1)', 'file:///workbench', 'https://name:pw@portal.example']) {
    assert.equal(protocol.workbenchUrl(url), undefined)
  }
})

test('accepts a prompt only from the configured iframe and origin', () => {
  const frame = {}
  const origin = 'https://portal.example'
  const message = { source: frame, origin, data: { type: 'RGONE_INSERT_PROMPT', prompt: '总结文档' } }
  assert.equal(protocol.receivedPrompt(message, frame, origin), '总结文档')
  assert.equal(protocol.receivedPrompt({ ...message, source: {} }, frame, origin), undefined)
  assert.equal(protocol.receivedPrompt({ ...message, origin: 'https://other.example' }, frame, origin), undefined)
  assert.equal(protocol.receivedPrompt({ ...message, data: { ...message.data, prompt: 12 } }, frame, origin), undefined)
})

test('resolves the workbench portal from a configured DSH index and matching registry', async () => {
  const index = 'http://127.0.0.1:5173/market/index.json'
  const result = await protocol.portalFromMarket({
    async listIndexes() {
      return { ok: true, value: [{ url: index }, { url: 'https://unrelated.example/plugins.json' }] }
    },
    async search(url, query) {
      assert.equal(url, index)
      assert.equal(query.text, '@rgone/workbench')
      return { ok: true, value: { entries: [{
        name: '@rgone/workbench',
        versions: [{ source: { type: 'npm', registry: 'http://127.0.0.1:5173/npm/' } }],
      }] } }
    },
  })
  assert.equal(result, 'http://127.0.0.1:5173')
})

test('accepts unique /market/index.json origin even when registry port differs under local proxy', async () => {
  const index = 'http://127.0.0.1:5173/market/index.json'
  const result = await protocol.portalFromMarket({
    async listIndexes() {
      return { ok: true, value: [{ url: index }] }
    },
    async search() {
      return { ok: true, value: { entries: [{
        name: '@rgone/workbench',
        versions: [{ source: { type: 'npm', registry: 'http://127.0.0.1:8000/npm' } }],
      }] } }
    },
  })
  assert.equal(result, 'http://127.0.0.1:5173')
})

test('falls back to manual setup when two different matching portals are configured', async () => {
  const result = await protocol.portalFromMarket({
    async listIndexes() {
      return { ok: true, value: ['https://one.intra', 'https://two.intra'].map(origin => ({
        url: origin + '/market/index.json',
      })) }
    },
    async search(url) {
      return { ok: true, value: { entries: [{
        name: '@rgone/workbench',
        versions: [{ source: { type: 'npm', registry: new URL(url).origin + '/npm' } }],
      }] } }
    },
  })
  assert.equal(result, undefined)
})

function createStrictCtx(target, injectList) {
  const allowed = new Set([...injectList, 'get', 'inject', 'effect'])
  return new Proxy(target, {
    get(obj, prop, receiver) {
      if (typeof prop === 'string' && !allowed.has(prop)) {
        throw new Error(`cannot get property "${prop}" without inject`)
      }
      return Reflect.get(obj, prop, receiver)
    },
  })
}

function registerWithKeyedCheck(metadata, Component) {
  if ((metadata.name === 'main' || metadata.name === 'sidebar.right.pane.tab') && !metadata.key) {
    throw new Error(`keyed slot "${metadata.name}" requires options.key`)
  }
  return { metadata, Component }
}

test('registers sidebar.panellist and main slots in root scope and bridges prompts via uiWorkspace', async () => {
  const client = loadClientModule()
  assert.deepEqual(structuredClone(client.inject), ['slots'])

  const registrations = []
  let startSessionArgs
  let startSessionResult = true
  const services = {
    uiWorkspace: {
      startSession(sessionId, options) {
        startSessionArgs = { sessionId, options }
        return startSessionResult
      },
    },
  }

  const strictCtx = createStrictCtx({
    get: name => services[name],
    slots: {
      inject(slot, register) {
        registrations.push({ slot, entry: register() })
      },
      register: registerWithKeyedCheck,
    },
  }, client.inject)

  client.apply(strictCtx, { portalUrl: 'http://127.0.0.1:5173/plugins' })

  assert.equal(registrations.length, 4)
  const sidebar = registrations.find(item => item.slot === 'sidebar.panellist')
  const main = registrations.find(item => item.slot === 'main')
  const rightTab = registrations.find(item => item.slot === 'sidebar.right.pane.tab')
  const inputLeft = registrations.find(item => item.slot === 'conversation.input.left')
  assert.ok(sidebar)
  assert.ok(main)
  assert.ok(rightTab)
  assert.ok(inputLeft)

  assert.deepEqual(structuredClone(sidebar.entry.metadata), {
    name: 'sidebar.panellist',
    id: 'rgone-workbench',
    order: 20,
    label: '工作台',
  })
  const icon = sidebar.entry.Component()
  assert.equal(icon.type, 'svg')
  assert.equal(icon.props.width, 18)
  assert.equal(icon.props.height, 18)
  assert.equal(icon.props['aria-hidden'], 'true')

  assert.equal(main.entry.metadata.name, 'main')
  assert.equal(main.entry.metadata.key, 'rgone-workbench')
  assert.equal(rightTab.entry.metadata.name, 'sidebar.right.pane.tab')
  assert.equal(rightTab.entry.metadata.key, 'rgone-tiles')
  assert.equal(rightTab.entry.metadata.id, undefined)
  assert.equal(inputLeft.entry.metadata.id, 'rgone-tiles')

  const { appendPrompt, defaultOrigin, mode } = main.entry.metadata.inject()
  assert.equal(defaultOrigin, 'http://127.0.0.1:5173')
  assert.equal(mode, '')
  assert.equal(await appendPrompt('分析表格'), true)
  assert.equal(startSessionArgs.sessionId, undefined)
  assert.deepEqual(structuredClone(startSessionArgs.options), {
    prompt: '分析表格',
    whenDraftExists: 'append',
  })

  startSessionResult = false
  assert.equal(await appendPrompt('分析表格'), false)
})

test('opens right sidebar tiles tab or falls back to main panel and inserts prompt in-place', () => {
  const client = loadClientModule()
  const registrations = []
  let openedRightTab = null
  let openedMainPanel = null
  let draftOptions = null
  const input = {
    requestDraftInitialization(target, options) {
      assert.equal(target, binding)
      draftOptions = options
      return 'applied'
    },
  }
  const binding = { ctx: { get: name => name === 'conversation' ? { input } : undefined } }

  let useRightSidebar = true
  let registeredRightTab = null
  const strictCtx = createStrictCtx({
    get: name => {
      if (name === 'sidebarRight' && useRightSidebar) {
        return { openTab: id => { openedRightTab = id } }
      }
      if (name === 'uiWorkspace') {
        return { openPanel: id => { openedMainPanel = id } }
      }
      if (name === 'sessions') {
        return { binding: id => id === 'session-9' ? binding : undefined }
      }
      return undefined
    },
    inject(deps, cb) {
      assert.deepEqual(structuredClone(deps), ['sidebarRightTabs'])
      const subCtx = createStrictCtx({
        effect: fn => fn(),
        sidebarRightTabs: {
          register: opts => { registeredRightTab = opts },
        },
      }, deps)
      cb(subCtx)
    },
    slots: {
      inject(slot, register) {
        registrations.push({ slot, entry: register() })
      },
      register: registerWithKeyedCheck,
    },
  }, client.inject)

  client.apply(strictCtx)
  assert.ok(registeredRightTab)
  assert.equal(registeredRightTab.id, 'rgone-tiles')
  assert.equal(registeredRightTab.kind, 'rgone-tiles')
  assert.equal(registeredRightTab.title(), '业务磁贴')
  const inputLeft = registrations.find(item => item.slot === 'conversation.input.left')
  const rightTab = registrations.find(item => item.slot === 'sidebar.right.pane.tab')

  assert.equal(inputLeft.entry.metadata.inject().onOpenTiles(), true)
  assert.equal(openedRightTab, 'rgone-tiles')

  useRightSidebar = false
  assert.equal(inputLeft.entry.metadata.inject().onOpenTiles(), true)
  assert.equal(openedMainPanel, 'rgone-workbench')

  const { appendPrompt, mode } = rightTab.entry.metadata.inject('session-9')
  assert.equal(mode, 'tiles')
  assert.equal(appendPrompt('查询持仓'), true)
  assert.deepEqual(structuredClone(draftOptions), { prompt: '查询持仓', whenDraftExists: 'append' })
})

test('falls back to active session draft when uiWorkspace is unavailable', async () => {
  const client = loadClientModule()
  const registrations = []
  let draftOptions
  let draftResult = 'applied'
  const input = {
    requestDraftInitialization(target, options) {
      assert.equal(target, binding)
      draftOptions = options
      return draftResult
    },
  }
  const binding = { ctx: { get: name => name === 'conversation' ? { input } : undefined } }
  const services = {
    sessions: {
      activeId: 'session-1',
      binding: id => id === 'session-1' ? binding : undefined,
    },
  }

  client.apply({
    get: name => services[name],
    slots: {
      inject(slot, register) {
        registrations.push({ slot, entry: register() })
      },
      register: registerWithKeyedCheck,
    },
  })

  const main = registrations.find(item => item.slot === 'main')
  const { appendPrompt } = main.entry.metadata.inject()
  assert.equal(await appendPrompt('生成周报'), true)
  assert.deepEqual(structuredClone(draftOptions), { prompt: '生成周报', whenDraftExists: 'append' })

  draftResult = 'blocked'
  assert.equal(await appendPrompt('生成周报'), false)
})

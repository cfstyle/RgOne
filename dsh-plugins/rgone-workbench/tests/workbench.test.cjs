const assert = require('node:assert/strict')
const { readFileSync } = require('node:fs')
const { join } = require('node:path')
const { test } = require('node:test')
const { runInNewContext } = require('node:vm')
const protocol = require('../src/protocol.cjs')

function makeReactStub() {
  return {
    createElement(type, props, ...children) {
      if (typeof type === 'function') return type(props ?? {})
      return { type, props: props ?? {}, children }
    },
    useRef(initial) {
      return { current: initial }
    },
    useEffect(fn) {
      if (typeof fn === 'function') fn()
    },
  }
}

function makeClientRequire(reactStub) {
  const shareCollector = require('../src/shareCollector.cjs')
  const shareTrigger = loadShareTriggerModule(reactStub)
  return name => {
    if (name === 'react') return reactStub
    if (name === './shareCollector.cjs') return shareCollector
    if (name === './shareTrigger.cjs') return shareTrigger
    return protocol
  }
}

function loadShareTriggerModule(reactStub = makeReactStub(), extraGlobals = {}) {
  const exports = {}
  const module = { exports }
  const source = readFileSync(join(__dirname, '../src/shareTrigger.cjs'), 'utf8')
  const shareCollector = require('../src/shareCollector.cjs')
  runInNewContext(source, {
    exports,
    module,
    setTimeout,
    clearTimeout,
    ...extraGlobals,
    require: name => {
      if (name === 'react') return reactStub
      if (name === './protocol.cjs') return protocol
      if (name === './shareCollector.cjs') return shareCollector
      throw new Error(`Unexpected require in shareTrigger: ${name}`)
    },
  })
  return module.exports
}

function loadClientModule() {
  const exports = {}
  const source = readFileSync(join(__dirname, '../src/client.cjs'), 'utf8')
  runInNewContext(source, {
    exports,
    require: makeClientRequire(makeReactStub()),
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

test('falls back to first /market/index.json origin when multiple matching portals or timeout occur', async () => {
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
  assert.equal(result, 'https://one.intra')

  const timeoutFallback = await protocol.portalFromMarket({
    async listIndexes() {
      return { ok: true, value: [{ url: 'https://slow-market.intra/market/index.json' }] }
    },
    search() {
      return new Promise(() => {})
    },
  }, { searchTimeoutMs: 15 })
  assert.equal(timeoutFallback, 'https://slow-market.intra')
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

  assert.equal(registrations.length, 5)
  const sidebar = registrations.find(item => item.slot === 'sidebar.panellist')
  const main = registrations.find(item => item.slot === 'main')
  const rightTab = registrations.find(item => item.slot === 'sidebar.right.pane.tab')
  const inputLeft = registrations.find(item => item.slot === 'conversation.input.left')
  const assistantActions = registrations.find(item => item.slot === 'conversation.chat.assistant-actions')
  assert.ok(sidebar)
  assert.ok(main)
  assert.ok(rightTab)
  assert.ok(inputLeft)
  assert.ok(assistantActions)
  assert.equal(assistantActions.entry.metadata.label, '分享成果')

  assert.deepEqual(structuredClone(sidebar.entry.metadata), {
    name: 'sidebar.panellist',
    id: 'rgone-workbench',
    order: 20,
    label: 'One工作台',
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

test('keeps iframe mounted in fixed body overlay without moving DOM nodes across unmount and remount', () => {
  const source = readFileSync(join(__dirname, '../src/client.cjs'), 'utf8')
  const createdElements = []
  let appendCount = 0
  let rect = { top: 48, left: 260, width: 920, height: 640 }

  function makeEl(tagName) {
    const listeners = new Map()
    const attrs = new Map()
    const el = {
      tagName: tagName.toUpperCase(),
      style: {},
      children: [],
      parentNode: null,
      contentWindow: { postMessage() {} },
      get isConnected() {
        let cur = this
        while (cur.parentNode) cur = cur.parentNode
        return cur === body || cur === docEl
      },
      setAttribute(k, v) { attrs.set(k, String(v)) },
      getAttribute(k) { return attrs.get(k) ?? null },
      hasAttribute(k) { return attrs.has(k) },
      appendChild(child) {
        if (child.tagName === 'IFRAME' || child.getAttribute?.('data-rgone-wb-frame-key')) {
          appendCount += 1
        }
        if (child.parentNode) {
          const idx = child.parentNode.children.indexOf(child)
          if (idx >= 0) child.parentNode.children.splice(idx, 1)
        }
        child.parentNode = this
        this.children.push(child)
        return child
      },
      remove() {
        if (this.parentNode) {
          const idx = this.parentNode.children.indexOf(this)
          if (idx >= 0) this.parentNode.children.splice(idx, 1)
          this.parentNode = null
        }
      },
      addEventListener(type, fn) {
        if (!listeners.has(type)) listeners.set(type, new Set())
        listeners.get(type).add(fn)
      },
      removeEventListener(type, fn) {
        listeners.get(type)?.delete(fn)
      },
      dispatchEvent(type) {
        for (const fn of listeners.get(type) ?? []) fn({ type })
      },
      getBoundingClientRect() {
        return rect
      },
    }
    createdElements.push(el)
    return el
  }

  const docEl = makeEl('html')
  const body = makeEl('body')
  body.parentNode = docEl
  const fullscreenShell = makeEl('div')
  fullscreenShell.style.zIndex = '100'
  fullscreenShell.parentNode = body
  const hostEl = makeEl('div')
  hostEl.parentNode = fullscreenShell
  hostEl.parentElement = fullscreenShell

  const windowListeners = new Map()
  const resizeObservers = []
  const globals = {
    exports: {},
    Symbol,
    Set,
    Map,
    URL,
    URLSearchParams,
    document: {
      documentElement: docEl,
      body,
      createElement: tag => makeEl(tag),
    },
    window: {
      localStorage: { getItem: () => null, setItem() {} },
      addEventListener(type, fn) {
        if (!windowListeners.has(type)) windowListeners.set(type, new Set())
        windowListeners.get(type).add(fn)
      },
      removeEventListener(type, fn) {
        windowListeners.get(type)?.delete(fn)
      },
      setTimeout: () => 1,
      clearTimeout() {},
      requestAnimationFrame: fn => { fn(); return 1 },
      cancelAnimationFrame() {},
      getComputedStyle: el => el?.style ?? { visibility: 'visible', zIndex: 'auto' },
    },
    MutationObserver: class {
      observe() {}
      disconnect() {}
    },
    ResizeObserver: class {
      constructor(cb) { this.cb = cb; this.observed = []; resizeObservers.push(this) }
      observe(target) { this.observed.push(target) }
      disconnect() { this.disconnected = true }
    },
  }

  let states = []
  let stateIdx = 0
  let effects = []
  let refObj = null
  const reactStub = {
    createElement(type, props, ...children) {
      if (typeof type === 'function') return type(props ?? {})
      if (props?.ref && props.className === 'rgone-wb-frame-host') {
        props.ref.current = hostEl
      }
      return { type, props: props ?? {}, children }
    },
    useState(init) {
      const idx = stateIdx++
      if (states[idx] === undefined) states[idx] = typeof init === 'function' ? init() : init
      const setter = val => {
        states[idx] = typeof val === 'function' ? val(states[idx]) : val
      }
      return [states[idx], setter]
    },
    useRef(init) {
      if (!refObj) refObj = { current: init }
      return refObj
    },
    useEffect(fn, deps) {
      effects.push({ fn, deps })
    },
  }
  globals.require = makeClientRequire(reactStub)

  runInNewContext(source, globals)
  const registrations = []
  globals.exports.apply({
    get: () => undefined,
    slots: {
      inject(slot, register) { registrations.push({ slot, entry: register() }) },
      register: registerWithKeyedCheck,
    },
  }, { portalUrl: 'http://127.0.0.1:5173' })

  const Panel = registrations.find(item => item.slot === 'main').entry.Component
  const panelProps = registrations.find(item => item.slot === 'main').entry.metadata.inject()

  function mountPanel() {
    stateIdx = 0
    effects = []
    refObj = null
    const cleanups = []
    // Render twice for ref attachment
    Panel(panelProps)
    stateIdx = 0
    effects = []
    Panel(panelProps)
    for (const eff of effects) {
      const cleanup = eff.fn()
      if (typeof cleanup === 'function') cleanups.push(cleanup)
    }
    return () => cleanups.forEach(fn => fn())
  }

  const unmount1 = mountPanel()
  const overlayRoot = body.children.find(el => el.getAttribute('data-rgone-wb-keepalive') === 'true')
  assert.ok(overlayRoot)
  assert.equal(overlayRoot.style.position, 'fixed')
  assert.equal(overlayRoot.children.length, 1)
  const frameWrapper = overlayRoot.children[0]
  assert.equal(frameWrapper.style.position, 'fixed')
  assert.equal(frameWrapper.children.length, 1)
  const iframe = frameWrapper.children[0]
  assert.equal(iframe.tagName, 'IFRAME')
  assert.ok(iframe.sandbox.includes('allow-downloads'))
  assert.equal(iframe.allow, 'clipboard-write; clipboard-read')
  // 1 append for iframe->wrapper, 1 append for wrapper->overlayRoot
  assert.equal(appendCount, 2)
  // Before load completes, wrapper remains hidden so loading indicator shows
  assert.equal(frameWrapper.style.visibility, 'hidden')

  // Simulate iframe load completing
  iframe.dispatchEvent('load')
  assert.equal(frameWrapper.style.visibility, 'visible')
  assert.equal(frameWrapper.style.pointerEvents, 'auto')
  assert.equal(frameWrapper.style.zIndex, '101')
  assert.equal(overlayRoot.style.zIndex, '101')
  assert.equal(frameWrapper.style.top, '48px')
  assert.equal(frameWrapper.style.left, '260px')
  assert.equal(frameWrapper.style.width, '920px')
  assert.equal(frameWrapper.style.height, '640px')

  // ResizeObserver updates position and recalculates zIndex
  fullscreenShell.style.zIndex = '240'
  rect = { top: 56, left: 80, width: 1100, height: 700 }
  resizeObservers.at(-1).cb()
  assert.equal(frameWrapper.style.top, '56px')
  assert.equal(frameWrapper.style.left, '80px')
  assert.equal(frameWrapper.style.width, '1100px')
  assert.equal(frameWrapper.style.zIndex, '241')
  assert.equal(overlayRoot.style.zIndex, '241')

  // Unmount hides overlay and restores default zIndex without moving DOM nodes
  unmount1()
  assert.equal(frameWrapper.style.visibility, 'hidden')
  assert.equal(frameWrapper.style.pointerEvents, 'none')
  assert.equal(frameWrapper.style.zIndex, '20')
  assert.equal(overlayRoot.style.zIndex, '20')
  assert.equal(iframe.parentNode, frameWrapper)
  assert.equal(frameWrapper.parentNode, overlayRoot)
  assert.equal(appendCount, 2)

  // Remount reuses the exact same iframe & wrapper immediately with 0ms visibility
  states = []
  const unmount2 = mountPanel()
  assert.equal(overlayRoot.children.length, 1)
  assert.equal(frameWrapper.children[0], iframe)
  assert.equal(frameWrapper.style.visibility, 'visible')
  assert.equal(frameWrapper.style.pointerEvents, 'auto')
  assert.equal(appendCount, 2)
  unmount2()
})

test('persists resolved portal origin to localStorage and never auto-opens address input on failure', async () => {
  const source = readFileSync(join(__dirname, '../src/client.cjs'), 'utf8')
  const storage = new Map()
  let states = []
  let stateIdx = 0
  let effects = []
  const reactStub = {
    createElement(type, props, ...children) {
      if (typeof type === 'function') return type(props ?? {})
      return { type, props: props ?? {}, children }
    },
    useState(init) {
      const idx = stateIdx++
      if (states[idx] === undefined) states[idx] = typeof init === 'function' ? init() : init
      return [states[idx], val => { states[idx] = typeof val === 'function' ? val(states[idx]) : val }]
    },
    useRef(init) {
      return { current: init }
    },
    useEffect(fn, deps) {
      effects.push({ fn, deps })
    },
  }
  const globals = {
    exports: {},
    Symbol,
    Set,
    Map,
    URL,
    URLSearchParams,
    document: {
      documentElement: { hasAttribute: () => false },
      body: { hasAttribute: () => false },
    },
    window: {
      localStorage: {
        getItem: key => storage.get(key) ?? null,
        setItem: (key, value) => { storage.set(key, value) },
      },
      addEventListener() {},
      removeEventListener() {},
      setTimeout: () => 1,
      clearTimeout() {},
    },
    require: makeClientRequire(reactStub),
  }
  runInNewContext(source, globals)
  const registrations = []
  globals.exports.apply({
    get: () => undefined,
    slots: {
      inject(slot, register) { registrations.push({ slot, entry: register() }) },
      register: registerWithKeyedCheck,
    },
  })
  const Panel = registrations.find(item => item.slot === 'main').entry.Component

  function findByType(node, type) {
    if (!node || typeof node !== 'object') return []
    const hits = node.type === type ? [node] : []
    for (const child of node.children ?? []) {
      hits.push(...findByType(child, type))
    }
    return hits
  }

  // Case 1: resolvePortal succeeds -> saved to localStorage
  states = []
  stateIdx = 0
  effects = []
  Panel({ resolvePortal: async () => 'https://portal.intra', defaultOrigin: '', mode: '' })
  for (const eff of effects) eff.fn()
  await new Promise(resolve => setTimeout(resolve, 0))
  assert.equal(storage.get('rgone-workbench.portal'), 'https://portal.intra')

  // Case 2: resolvePortal fails -> never auto-opens <form>, shows retry + manual setup button
  storage.clear()
  states = []
  stateIdx = 0
  effects = []
  Panel({ resolvePortal: async () => undefined, defaultOrigin: '', mode: '' })
  for (const eff of effects) eff.fn()
  await new Promise(resolve => setTimeout(resolve, 0))
  stateIdx = 0
  const tree = Panel({ resolvePortal: async () => undefined, defaultOrigin: '', mode: '' })
  assert.equal(findByType(tree, 'form').length, 0)
  const buttons = findByType(tree, 'button').map(btn => btn.children.join(''))
  assert.ok(buttons.includes('重试'))
  assert.ok(buttons.includes('手动设置地址'))
})

test('notifies embedded workbench iframe with WORKBENCH_ACTIVATED_EVENT on activation', () => {
  const sent = []
  const fakeWindow = {
    postMessage(payload, targetOrigin) {
      sent.push({ payload, targetOrigin })
    },
  }
  assert.equal(protocol.WORKBENCH_ACTIVATED_EVENT, 'rgone:workbench:activated')
  assert.equal(protocol.notifyWorkbenchActivated(fakeWindow, 'https://portal.example'), true)
  assert.deepEqual(sent, [{ payload: { type: 'rgone:workbench:activated' }, targetOrigin: 'https://portal.example' }])
  assert.equal(protocol.notifyWorkbenchActivated(null, 'https://portal.example'), false)
  assert.equal(protocol.notifyWorkbenchActivated(fakeWindow, ''), false)
})

test('shows loading while initial rect is 0x0, aligns on transitionend, and restores drifted embed route', () => {
  const source = readFileSync(join(__dirname, '../src/client.cjs'), 'utf8')
  let rect = { top: 0, left: 0, width: 0, height: 0 }
  const docListeners = new Map()
  const replacedUrls = []

  function makeEl(tagName) {
    const listeners = new Map()
    const attrs = new Map()
    return {
      tagName: tagName.toUpperCase(),
      style: {},
      children: [],
      parentNode: null,
      contentWindow: {
        postMessage() {},
        location: {
          pathname: '/capabilities',
          replace(href) { replacedUrls.push(href) },
        },
      },
      get isConnected() { return Boolean(this.parentNode) },
      setAttribute(k, v) { attrs.set(k, String(v)) },
      getAttribute(k) { return attrs.get(k) ?? null },
      hasAttribute() { return false },
      appendChild(child) {
        child.parentNode = this
        this.children.push(child)
        return child
      },
      remove() { this.parentNode = null },
      addEventListener(type, fn) {
        if (!listeners.has(type)) listeners.set(type, new Set())
        listeners.get(type).add(fn)
      },
      removeEventListener(type, fn) { listeners.get(type)?.delete(fn) },
      dispatchEvent(type) { for (const fn of listeners.get(type) ?? []) fn({ type }) },
      getBoundingClientRect() { return rect },
    }
  }

  const body = makeEl('body')
  const docEl = makeEl('html')
  docEl.appendChild(body)
  const docStub = {
    body,
    documentElement: docEl,
    createElement: makeEl,
    addEventListener(type, fn) {
      if (!docListeners.has(type)) docListeners.set(type, new Set())
      docListeners.get(type).add(fn)
    },
    removeEventListener(type, fn) { docListeners.get(type)?.delete(fn) },
  }
  const winStub = {
    localStorage: { getItem: () => null, setItem() {} },
    addEventListener() {},
    removeEventListener() {},
    getComputedStyle: () => ({ zIndex: '10', visibility: 'visible' }),
    setTimeout: () => 1,
    clearTimeout() {},
  }

  let states = []
  let stateIdx = 0
  let effects = []
  let refObj = null
  const hostEl = makeEl('div')
  const reactStub = {
    createElement(type, props, ...children) {
      if (typeof type === 'function') return type(props ?? {})
      if (props?.ref && typeof props.ref === 'object') props.ref.current = hostEl
      return { type, props: props ?? {}, children }
    },
    useState(initial) {
      const idx = stateIdx++
      if (!(idx in states)) states[idx] = typeof initial === 'function' ? initial() : initial
      return [states[idx], v => { states[idx] = typeof v === 'function' ? v(states[idx]) : v }]
    },
    useRef(initial) { return refObj ?? (refObj = { current: initial }) },
    useEffect(fn) { effects.push({ fn }) },
  }

  const globals = {
    exports: {},
    require: makeClientRequire(reactStub),
    window: winStub,
    document: docStub,
    URL,
    URLSearchParams,
    Set,
    Map,
    Symbol,
  }
  runInNewContext(source, globals)
  const registrations = []
  globals.exports.apply({
    get: () => undefined,
    slots: {
      inject(slot, register) { registrations.push({ slot, entry: register() }) },
      register: registerWithKeyedCheck,
    },
  }, { portalUrl: 'http://127.0.0.1:5173' })

  const Panel = registrations.find(item => item.slot === 'main').entry.Component
  const panelProps = registrations.find(item => item.slot === 'main').entry.metadata.inject()

  const renderPanel = () => {
    stateIdx = 0
    effects = []
    return Panel(panelProps)
  }

  renderPanel()
  const treeBeforeLayout = renderPanel()
  for (const eff of effects) eff.fn()

  const overlayRoot = body.children.find(el => el.getAttribute('data-rgone-wb-keepalive') === 'true')
  const frameWrapper = overlayRoot.children[0]
  const iframe = frameWrapper.children[0]

  // Even after iframe loads, 0x0 rect keeps wrapper hidden and loading indicator visible
  iframe.dispatchEvent('load')
  assert.equal(frameWrapper.style.visibility, 'hidden')
  const loadingNodesBefore = JSON.stringify(renderPanel())
  assert.ok(loadingNodesBefore.includes('正在加载工作台…'))

  // Layout settles and transitionend fires -> wrapper aligns & becomes visible, loading hides, drifted route restored
  rect = { top: 48, left: 820, width: 380, height: 640 }
  for (const fn of docListeners.get('transitionend') ?? []) fn({ type: 'transitionend' })
  assert.equal(frameWrapper.style.visibility, 'visible')
  assert.equal(frameWrapper.style.left, '820px')
  assert.equal(frameWrapper.style.width, '380px')
  const treeAfterLayout = JSON.stringify(renderPanel())
  assert.ok(!treeAfterLayout.includes('正在加载工作台…'))
  assert.deepEqual(replacedUrls, ['http://127.0.0.1:5173/embed/workbench?theme=light'])
})

test('locks rightSidebarTabSlot to mode=tiles even when host passes empty or custom mode and keeps separate frameCache key', () => {
  const source = readFileSync(join(__dirname, '../src/client.cjs'), 'utf8')
  const replacedUrls = []
  const postedMessages = []
  const rect = { top: 48, left: 820, width: 380, height: 640 }

  function makeEl(tagName) {
    const listeners = new Map()
    const attrs = new Map()
    return {
      tagName: tagName.toUpperCase(),
      style: {},
      children: [],
      parentNode: null,
      contentWindow: {
        postMessage(msg, targetOrigin) { postedMessages.push({ msg, targetOrigin }) },
        location: {
          pathname: '/embed/workbench',
          search: '?theme=light',
          replace(href) { replacedUrls.push(href) },
        },
      },
      get isConnected() { return Boolean(this.parentNode) },
      setAttribute(k, v) { attrs.set(k, String(v)) },
      getAttribute(k) { return attrs.get(k) ?? null },
      hasAttribute() { return false },
      appendChild(child) {
        child.parentNode = this
        this.children.push(child)
        return child
      },
      remove() { this.parentNode = null },
      addEventListener(type, fn) {
        if (!listeners.has(type)) listeners.set(type, new Set())
        listeners.get(type).add(fn)
      },
      removeEventListener(type, fn) { listeners.get(type)?.delete(fn) },
      dispatchEvent(type) { for (const fn of listeners.get(type) ?? []) fn({ type }) },
      getBoundingClientRect() { return rect },
    }
  }

  const body = makeEl('body')
  const docEl = makeEl('html')
  docEl.appendChild(body)
  const docStub = {
    body,
    documentElement: docEl,
    createElement: makeEl,
    addEventListener() {},
    removeEventListener() {},
  }
  const winStub = {
    localStorage: { getItem: () => null, setItem() {} },
    addEventListener() {},
    removeEventListener() {},
    getComputedStyle: () => ({ zIndex: '10', visibility: 'visible' }),
    setTimeout: () => 1,
    clearTimeout() {},
  }

  const makeInstance = () => ({
    states: [],
    stateIdx: 0,
    effects: [],
    refObj: null,
    hostEl: makeEl('div'),
  })
  const tilesCtx = makeInstance()
  const mainCtx = makeInstance()
  let active = tilesCtx
  const reactStub = {
    createElement(type, props, ...children) {
      if (typeof type === 'function') return type(props ?? {})
      if (props?.ref && typeof props.ref === 'object') props.ref.current = active.hostEl
      return { type, props: props ?? {}, children }
    },
    useState(initial) {
      const idx = active.stateIdx++
      if (!(idx in active.states)) active.states[idx] = typeof initial === 'function' ? initial() : initial
      return [active.states[idx], v => { active.states[idx] = typeof v === 'function' ? v(active.states[idx]) : v }]
    },
    useRef(initial) { return active.refObj ?? (active.refObj = { current: initial }) },
    useEffect(fn) { active.effects.push({ fn }) },
  }
  const globals = {
    exports: {},
    require: makeClientRequire(reactStub),
    window: winStub,
    document: docStub,
    URL,
    URLSearchParams,
    Set,
    Map,
    Symbol,
  }
  runInNewContext(source, globals)
  const registrations = []
  globals.exports.apply({
    get: () => undefined,
    slots: {
      inject(slot, register) { registrations.push({ slot, entry: register() }) },
      register: registerWithKeyedCheck,
    },
  }, { portalUrl: 'http://127.0.0.1:5173' })

  const tilesReg = registrations.find(item => item.slot === 'sidebar.right.pane.tab')
  const mainReg = registrations.find(item => item.slot === 'main')

  // Host overrides mode on rightSidebarTabSlot with empty / custom mode -> still forced to tiles
  active = tilesCtx
  active.stateIdx = 0
  active.effects = []
  tilesReg.entry.Component({ ...tilesReg.entry.metadata.inject('s1'), mode: '' })
  for (const eff of active.effects) eff.fn()

  // Host overrides mode on mainSlot with 'tiles' -> still forced to full ('')
  active = mainCtx
  active.stateIdx = 0
  active.effects = []
  mainReg.entry.Component({ ...mainReg.entry.metadata.inject(), mode: 'tiles' })
  for (const eff of active.effects) eff.fn()

  const overlayRoot = body.children.find(el => el.getAttribute('data-rgone-wb-keepalive') === 'true')
  assert.equal(overlayRoot.children.length, 2)

  const tilesWrapper = overlayRoot.children.find(el => el.getAttribute('data-rgone-wb-frame-key').includes('|tiles|'))
  const fullWrapper = overlayRoot.children.find(el => el.getAttribute('data-rgone-wb-frame-key').includes('|full|'))
  assert.ok(tilesWrapper)
  assert.ok(fullWrapper)
  assert.notEqual(tilesWrapper.getAttribute('data-rgone-wb-frame-key'), fullWrapper.getAttribute('data-rgone-wb-frame-key'))

  const tilesUrl = new URL(tilesWrapper.children[0].src)
  const fullUrl = new URL(fullWrapper.children[0].src)
  assert.equal(tilesUrl.searchParams.get('mode'), 'tiles')
  assert.equal(fullUrl.searchParams.get('mode'), null)

  // When tiles iframe loads with missing ?mode=tiles in location.search, ensureEmbedRoute restores it & notifies mode='tiles'
  tilesWrapper.children[0].dispatchEvent('load')
  assert.deepEqual(replacedUrls, ['http://127.0.0.1:5173/embed/workbench?mode=tiles&theme=light'])
  assert.deepEqual(postedMessages[0], {
    msg: { type: protocol.WORKBENCH_ACTIVATED_EVENT, mode: 'tiles' },
    targetOrigin: 'http://127.0.0.1:5173',
  })
})

test('accepts RGONE_MCP_TOOLS_CHANGED only from configured iframe and origin', () => {
  const { receivedMcpToolsChanged, MCP_TOOLS_CHANGED_EVENT } = require('../src/protocol.cjs')
  const frame = {}
  assert.deepEqual(
    receivedMcpToolsChanged(
      { source: frame, origin: 'https://rgone.internal', data: { type: MCP_TOOLS_CHANGED_EVENT, serverName: 'rgone-hub', serviceId: 'fanwei-oa-mcp' } },
      frame,
      'https://rgone.internal',
    ),
    { serverName: 'rgone-hub', serviceId: 'fanwei-oa-mcp' },
  )
  assert.equal(
    receivedMcpToolsChanged(
      { source: frame, origin: 'https://evil.example', data: { type: MCP_TOOLS_CHANGED_EVENT } },
      frame,
      'https://rgone.internal',
    ),
    undefined,
  )
})

test('refreshMcpServer invokes remote.mcpManager.restart and degrades gracefully when absent', async () => {
  const clientMod = loadClientModule()
  const restarted = []
  let injectedMain = null
  const mockCtx = {
    get(key) {
      if (key === 'remote.mcpManager') {
        return { restart: async name => { restarted.push(name) } }
      }
      return undefined
    },
    slots: {
      inject(_slot, fn) { fn() },
      register(meta) {
        if (meta.name === 'main' && typeof meta.inject === 'function') {
          injectedMain = meta.inject()
        }
      },
    },
  }
  clientMod.apply(mockCtx, {})
  assert.equal(typeof injectedMain?.refreshMcpServer, 'function')
  const okRes = await injectedMain.refreshMcpServer('rgone-hub')
  assert.equal(okRes.ok, true)
  assert.equal(okRes.serverName, 'rgone-hub')
  assert.deepEqual(restarted, ['rgone-hub'])

  // 降级：无 remote.mcpManager 时返回 manager_unavailable
  let injectedFallback = null
  const fallbackCtx = {
    get() { return undefined },
    slots: {
      inject(_slot, fn) { fn() },
      register(meta) {
        if (meta.name === 'main' && typeof meta.inject === 'function') {
          injectedFallback = meta.inject()
        }
      },
    },
  }
  clientMod.apply(fallbackCtx, {})
  const failRes = await injectedFallback.refreshMcpServer('rgone-hub')
  assert.equal(failRes.ok, false)
  assert.equal(failRes.reason, 'manager_unavailable')
})

test('shareCollector extracts question, strips chart fences, keeps ordinary json, and extracts MCP services', () => {
  const { collectTurnFromProps } = require('../src/shareCollector.cjs')

  const convState = {
    messages: [
      { id: 'msg-1', role: 'user', content: '请查询支行存款余额并画柱状图' },
      {
        id: 'msg-2',
        role: 'assistant',
        content: [
          '### 支行存款分析',
          '查询完成，分布如下。',
          '```echarts',
          '{"xAxis":{"type":"category","data":["A","B"]},"series":[{"type":"line","data":[10,20]}]}',
          '```',
          '普通 JSON 配置示例：',
          '```json',
          '{"status":"ok","rows":2}',
          '```',
        ].join('\n'),
        toolCalls: [
          {
            name: 'mcp__rgone-hub__db-query_execute_query',
            result: { rows: 2 },
          },
          {
            name: 'mcp__rgone-hub__echarts-viz_build_echarts_chart',
            result: {
              structuredContent: {
                artifact_type: 'rgone.echarts.v1',
                title: '存款柱状图',
                echarts_option: {
                  xAxis: { type: 'category', data: ['一月', '二月'] },
                  series: [{ type: 'bar', data: [100, 150] }],
                },
                summary: { total: 250 },
              },
            },
          },
        ],
      },
    ],
  }

  const draft = collectTurnFromProps({ messageId: 'msg-2' }, { convState })

  assert.equal(draft.question, '请查询支行存款余额并画柱状图')
  assert.equal(draft.suggested_title, '存款柱状图')
  assert.match(draft.markdown, /支行存款分析/)
  assert.ok(!draft.markdown.includes('```echarts'), 'extracted echarts fence should be stripped')
  assert.ok(draft.markdown.includes('[[RGONE_CHART:chart-2]]'), 'inline chart placeholder should match deduped chart-2')
  assert.ok(draft.markdown.includes('"status":"ok"'), 'ordinary json fence should stay in markdown')
  assert.equal(draft.charts.length, 2)
  assert.equal(draft.charts[0].title, '存款柱状图')
  assert.equal(draft.charts[1].option.series[0].type, 'line')
  assert.deepEqual(
    draft.used_services.map(s => s.id),
    ['db-query', 'echarts-viz'],
  )
})

test('ShareActionButton invokes selector hooks only during render and injects style once into document.head', () => {
  const appendedStyles = []
  const docStub = {
    head: {
      appendChild(el) { appendedStyles.push(el) },
    },
    getElementById(id) {
      return appendedStyles.find(el => el.id === id) || null
    },
    createElement(tag) {
      return { tagName: tag, id: '', textContent: '' }
    },
  }

  let renderPhase = false
  let convHookCalls = 0
  let chatHookCalls = 0
  const receivedSelectors = []

  const convSnapshot = {
    messages: [
      { id: 'u1', role: 'user', content: '分析本月指标' },
      { id: 'a1', role: 'assistant', content: '### 本月结论\n增长 10%' },
    ],
  }
  const chatSnapshot = { nodes: [] }

  const useConversation = selector => {
    assert.equal(renderPhase, true, 'useConversation must only be called during render')
    convHookCalls += 1
    receivedSelectors.push(selector)
    return selector(convSnapshot)
  }
  const useChat = selector => {
    assert.equal(renderPhase, true, 'useChat must only be called during render')
    chatHookCalls += 1
    receivedSelectors.push(selector)
    return selector(chatSnapshot)
  }

  const refs = []
  const reactWithHooks = {
    createElement(type, props, ...children) {
      if (typeof type === 'function') return type(props ?? {})
      return { type, props: props ?? {}, children }
    },
    useRef(initial) {
      const ref = { current: initial }
      refs.push(ref)
      return ref
    },
    useEffect(fn) {
      if (typeof fn === 'function') fn()
    },
  }

  const { ShareActionButton, STYLE_ELEMENT_ID } = loadShareTriggerModule(reactWithHooks, { document: docStub })
  const sharedDrafts = []

  renderPhase = true
  const tree1 = ShareActionButton({
    messageId: 'a1',
    useConversation,
    useChat,
    onShareDraft: draft => sharedDrafts.push(draft),
  })
  const tree2 = ShareActionButton({
    messageId: 'a1',
    useConversation,
    useChat,
    onShareDraft: draft => sharedDrafts.push(draft),
  })
  renderPhase = false

  assert.equal(convHookCalls, 2)
  assert.equal(chatHookCalls, 2)
  assert.equal(receivedSelectors.every(fn => typeof fn === 'function'), true)
  assert.equal(appendedStyles.length, 1)
  assert.equal(appendedStyles[0].id, STYLE_ELEMENT_ID)
  assert.equal(tree1.children.some(child => child?.type === 'style'), false)

  const buttonEl = tree1.children.find(child => child?.type === 'button')
  assert.ok(buttonEl)
  buttonEl.props.onClick()
  assert.equal(convHookCalls, 2, 'onClick must not invoke useConversation hook')
  assert.equal(chatHookCalls, 2, 'onClick must not invoke useChat hook')
  assert.equal(sharedDrafts.length, 1)
  assert.equal(sharedDrafts[0].question, '分析本月指标')
  assert.equal(sharedDrafts[0].suggested_title, '本月结论')
  assert.ok(tree2)
})

test('RGONE_SHARE_DRAFT protocol and assistant-actions slot bridge work across cold-start handshake', () => {
  const { receivedWorkbenchReady, sendShareDraft, SHARE_DRAFT_EVENT, WORKBENCH_READY_EVENT } = protocol
  const { createShareBridge, ShareActionButton } = loadShareTriggerModule()

  const frame = {}
  assert.equal(
    receivedWorkbenchReady({ source: frame, origin: 'https://rgone.internal', data: { type: WORKBENCH_READY_EVENT } }, frame, 'https://rgone.internal'),
    true,
  )
  assert.equal(
    receivedWorkbenchReady({ source: {}, origin: 'https://rgone.internal', data: { type: WORKBENCH_READY_EVENT } }, frame, 'https://rgone.internal'),
    false,
  )

  const posted = []
  const openedPanels = []
  const bridge = createShareBridge({
    get(key) {
      if (key === 'uiWorkspace') {
        return { openPanel: id => openedPanels.push(id) }
      }
      return undefined
    },
  })

  const sampleDraft = { question: 'Q', markdown: 'A', charts: [], used_services: [] }
  bridge.queueDraft(sampleDraft)
  assert.deepEqual(openedPanels, ['rgone-workbench'])
  assert.deepEqual(bridge.getPending(), sampleDraft)

  const mockFrameWin = { postMessage: (msg, target) => posted.push({ msg, target }) }
  bridge.bindFrame(mockFrameWin, 'https://rgone.internal', false)
  assert.equal(posted.length, 0)

  assert.equal(bridge.markReady(), true)
  assert.equal(bridge.getPending(), null)
  assert.deepEqual(posted, [
    { msg: { type: SHARE_DRAFT_EVENT, draft: sampleDraft }, target: 'https://rgone.internal' },
  ])

  assert.equal(sendShareDraft(null, 'https://rgone.internal', sampleDraft), false)
  const btnEl = ShareActionButton({ messageId: 'm1', text: '结论', onShareDraft: () => {} })
  assert.ok(btnEl)
})

test('shareCollector supports DSH Map+order ChatSnapshot, kind/key/seq, wrapper layers, and empty diagnostic warn', () => {
  const { collectTurnFromProps } = require('../src/shareCollector.cjs')

  const nodes = new Map([
    ['u1', { key: 'u1', seq: 1, kind: 'user', data: { text: '请分析零售存款变化并出图' } }],
    ['t1', {
      key: 't1',
      seq: 2,
      kind: 'tool',
      data: {
        toolName: 'mcp__rgone-hub__echarts-viz_build_echarts_chart',
        result: {
          structuredContent: {
            artifact_type: 'rgone.echarts.v1',
            title: '零售存款季度趋势',
            echarts_option: {
              xAxis: { type: 'category', data: ['Q1', 'Q2'] },
              series: [{ type: 'bar', data: [120, 180] }],
            },
          },
        },
      },
    }],
    ['a1', {
      key: 'a1',
      seq: 3,
      kind: 'assistant',
      message: {
        blocks: [{ type: 'markdown', text: '### 零售存款分析\n二季度环比增长 50%。' }],
      },
    }],
  ])
  const chatState = { order: ['u1', 't1', 'a1'], nodes }

  const draft = collectTurnFromProps({ messageId: 'a1' }, { chatState })
  assert.equal(draft.question, '请分析零售存款变化并出图')
  assert.equal(draft.suggested_title, '零售存款季度趋势')
  assert.match(draft.markdown, /二季度环比增长 50%/)
  assert.equal(draft.charts.length, 1)
  assert.equal(draft.charts[0].title, '零售存款季度趋势')
  assert.deepEqual(draft.used_services.map(s => s.id), ['echarts-viz'])

  // number/string seq match & convState.views.get('chat').legacy fallback
  const convStateWithViews = {
    views: new Map([['chat', {
      legacy: {
        order: ['u1', 't1', 'a1'],
        nodes,
      },
    }]]),
  }
  const bySeqDraft = collectTurnFromProps({ messageId: '3' }, { convState: convStateWithViews, chatState: { nodes: new Map() } })
  assert.equal(bySeqDraft.question, '请分析零售存款变化并出图')
  assert.equal(bySeqDraft.charts.length, 1)

  // turn-process + entries/steps wrapper + empty diagnostic warning (keys only, no content)
  const processNodes = new Map([
    ['u9', { key: 'u9', kind: 'user', body: '汇总指标' }],
    ['p9', {
      key: 'p9',
      kind: 'turn-process',
      steps: [
        {
          type: 'tool_call',
          toolName: 'mcp__rgone-hub__db-query_run',
          payload: { rows: 5 },
        },
      ],
      entries: [{ type: 'markdown', text: '共查询 5 条记录。' }],
    }],
  ])
  const procDraft = collectTurnFromProps({}, { chatState: { order: ['u9', 'p9'], nodes: processNodes } })
  assert.equal(procDraft.question, '汇总指标')
  assert.equal(procDraft.markdown, '共查询 5 条记录。')
  assert.deepEqual(procDraft.used_services.map(s => s.id), ['db-query'])

  const warned = []
  const origWarn = console.warn
  console.warn = (...args) => warned.push(args)
  try {
    const emptyDraft = collectTurnFromProps(
      { messageId: 'missing', secretText: 'do-not-log' },
      { convState: { convSecret: 'do-not-log' }, chatState: { nodes: new Map([['n1', { key: 'n1', kind: 'user', text: 'secret-question' }]]) } },
    )
    assert.equal(emptyDraft.markdown, '')
    assert.equal(emptyDraft.charts.length, 0)
  } finally {
    console.warn = origWarn
  }
  assert.equal(warned.length, 1)
  assert.equal(warned[0][0], '[rgone-share] empty draft')
  assert.deepEqual(warned[0][1], {
    propKeys: ['messageId', 'secretText'],
    convKeys: ['convSecret'],
    chatKeys: ['nodes'],
    sampleNodeKeys: ['key', 'kind', 'text'],
  })
  assert.equal(JSON.stringify(warned).includes('do-not-log'), false)
  assert.equal(JSON.stringify(warned).includes('secret-question'), false)
})

test('openMainWorkbench prefers layout.selectPanel and preserves service this-binding across fallbacks', () => {
  const { openMainWorkbench, createShareBridge } = loadShareTriggerModule()

  const selected = []
  const layoutService = {
    selectPanel(id) {
      assert.equal(this, layoutService)
      selected.push(id)
    },
  }
  const bridge = createShareBridge({
    get(key) {
      if (key === 'layout') return layoutService
      if (key === 'uiWorkspace') return { openPanel() { throw new Error('uiWorkspace should not run before layout.selectPanel') } }
      return undefined
    },
  })
  bridge.queueDraft({ question: 'Q', markdown: 'A', charts: [], used_services: [] })
  assert.deepEqual(selected, ['rgone-workbench'])

  // When uiWorkspace exists without openPanel/selectPanel, sidebar.select must receive sidebar as `this`
  const sidebarSelected = []
  const sidebarService = {
    select(id) {
      assert.equal(this, sidebarService)
      sidebarSelected.push(id)
    },
  }
  const ok = openMainWorkbench({
    get(key) {
      if (key === 'uiWorkspace') return {}
      if (key === 'sidebar') return sidebarService
      return undefined
    },
  })
  assert.equal(ok, true)
  assert.deepEqual(sidebarSelected, ['rgone-workbench'])
})

test('shareCollector handles real DSH assistant-step, tool-call, data.messageId, location.turn, and skips hidden placeholders', () => {
  const { collectTurnFromProps } = require('../src/shareCollector.cjs')

  const nodes = new Map([
    ['node-u1', {
      key: 'node-u1',
      id: 'node-u1',
      kind: 'user',
      location: { turn: 1 },
      visibility: 'visible',
      data: { messageId: 'msg-u1', text: '请查询对公存款并生成趋势图' },
    }],
    ['node-tc1', {
      key: 'node-tc1',
      id: 'node-tc1',
      kind: 'tool-call',
      location: { turn: 1 },
      visibility: 'visible',
      data: {
        toolName: 'mcp__rgone-hub__db-query_execute',
        result: { rows: 12 },
      },
    }],
    ['node-a1', {
      key: 'node-a1',
      id: 'node-a1',
      kind: 'assistant-step',
      location: { turn: 1 },
      visibility: 'visible',
      data: {
        messageId: 'msg-a1',
        blocks: [
          {
            type: 'tool-call',
            toolName: 'mcp__rgone-hub__echarts-viz_build_echarts_chart',
            result: {
              structuredContent: {
                artifact_type: 'rgone.echarts.v1',
                title: '对公存款趋势',
                echarts_option: {
                  xAxis: { type: 'category', data: ['1月', '2月'] },
                  series: [{ type: 'line', data: [500, 620] }],
                },
              },
            },
          },
          {
            type: 'text',
            text: '### 对公存款月度分析\n2月余额较1月增长 24%。',
          },
        ],
      },
    }],
    ['node-hidden', {
      key: 'node-hidden',
      id: 'node-hidden',
      kind: 'assistant-step',
      location: { turn: 2 },
      visibility: 'hidden',
      data: { messageId: 'msg-hidden', text: '隐藏占位' },
    }],
  ])

  const draft = collectTurnFromProps(
    { messageId: 'msg-a1' },
    { chatState: { order: ['node-u1', 'node-tc1', 'node-a1', 'node-hidden'], nodes } },
  )
  assert.equal(draft.question, '请查询对公存款并生成趋势图')
  assert.equal(draft.suggested_title, '对公存款趋势')
  assert.match(draft.markdown, /2月余额较1月增长 24%/)
  assert.equal(draft.charts.length, 1)
  assert.equal(draft.charts[0].title, '对公存款趋势')
  assert.deepEqual(draft.used_services.map(s => s.id), ['db-query', 'echarts-viz'])

  // Without messageId, fallback skips visibility === 'hidden' placeholder and selects node-a1 (turn 1)
  const fallbackDraft = collectTurnFromProps(
    {},
    { chatState: { order: ['node-u1', 'node-tc1', 'node-a1', 'node-hidden'], nodes } },
  )
  assert.equal(fallbackDraft.question, '请查询对公存款并生成趋势图')
  assert.equal(fallbackDraft.charts.length, 1)
  assert.ok(!fallbackDraft.markdown.includes('隐藏占位'))
})

test('shareCollector strips context/thinking/reasoning/hidden text and prioritizes non-generic chart title', () => {
  const { collectTurnFromProps } = require('../src/shareCollector.cjs')

  const nodes = new Map([
    ['u1', {
      key: 'u1',
      kind: 'user',
      location: { turn: 1 },
      visibility: 'visible',
      data: { messageId: 'msg-u1', text: '查询本周资金流入' },
    }],
    ['ctx1', {
      key: 'ctx1',
      kind: 'context',
      location: { turn: 1 },
      visibility: 'visible',
      data: { text: 'Time sampled: 2026-12-14 19:00:00\nSystem reminder: internal prompt' },
    }],
    ['sys1', {
      key: 'sys1',
      kind: 'system',
      location: { turn: 1 },
      data: { text: 'SYSTEM_INSTRUCTION_DO_NOT_LEAK' },
    }],
    ['think1', {
      key: 'think1',
      kind: 'thinking',
      location: { turn: 1 },
      data: { text: '独立思考节点内容，不应泄露' },
    }],
    ['a1', {
      key: 'a1',
      kind: 'assistant-step',
      location: { turn: 1 },
      visibility: 'visible',
      data: {
        messageId: 'msg-a1',
        blocks: [
          { kind: 'thinking', text: '让我先调用数据库工具排查一下...' },
          { type: 'reasoning', text: '推理过程也不应该导出' },
          { type: 'text', text: 'hidden-block-text', visibility: 'hidden' },
          {
            type: 'tool-call',
            toolName: 'mcp__rgone-hub__echarts-viz_build_echarts_chart',
            result: {
              structuredContent: {
                artifact_type: 'rgone.echarts.v1',
                title: '交互式图表',
                echarts_option: {
                  xAxis: { type: 'category', data: ['周一', '周二'] },
                  series: [{ type: 'bar', data: [10, 20] }],
                },
              },
            },
          },
          { type: 'markdown', text: '### 本周资金流入结论\n周二较周一翻倍。' },
        ],
      },
    }],
  ])

  const draft = collectTurnFromProps(
    { messageId: 'msg-a1' },
    { chatState: { order: ['u1', 'ctx1', 'sys1', 'think1', 'a1'], nodes } },
  )
  assert.equal(draft.question, '查询本周资金流入')
  assert.equal(draft.markdown, '### 本周资金流入结论\n周二较周一翻倍。')
  assert.equal(draft.markdown.includes('Time sampled'), false)
  assert.equal(draft.markdown.includes('SYSTEM_INSTRUCTION'), false)
  assert.equal(draft.markdown.includes('独立思考'), false)
  assert.equal(draft.markdown.includes('让我先调用'), false)
  assert.equal(draft.markdown.includes('推理过程'), false)
  assert.equal(draft.markdown.includes('hidden-block-text'), false)
  // Generic chart title ('交互式图表') falls back to Markdown heading
  assert.equal(draft.suggested_title, '本周资金流入结论')
  assert.equal(draft.charts.length, 1)
  assert.deepEqual(draft.used_services.map(s => s.id), ['echarts-viz'])
})

test('shareCollector replaces embedded markdown charts with RGONE_CHART placeholders and reuses tool chart IDs on dedupe', () => {
  const { collectTurnFromProps, extractAndStripChartsFromMarkdown } = require('../src/shareCollector.cjs')

  const toolOption = {
    xAxis: { type: 'category', data: ['1月', '2月'] },
    series: [{ type: 'bar', data: [100, 120] }],
  }
  const inlineOption = {
    xAxis: { type: 'category', data: ['A', 'B'] },
    series: [{ type: 'line', data: [30, 50] }],
  }

  const standalone = extractAndStripChartsFromMarkdown([
    '第一段分析',
    '```echarts',
    JSON.stringify(inlineOption),
    '```',
    '第二段分析',
  ].join('\n'))
  assert.equal(standalone.charts.length, 1)
  assert.equal(standalone.charts[0].id, 'chart-1')
  assert.equal(standalone.cleanedMarkdown, '第一段分析\n\n[[RGONE_CHART:chart-1]]\n\n第二段分析')

  const nodes = new Map([
    ['u1', { key: 'u1', kind: 'user', location: { turn: 1 }, data: { text: '贷款结构分析' } }],
    ['t1', {
      key: 't1',
      kind: 'tool-call',
      location: { turn: 1 },
      data: {
        toolName: 'mcp__rgone-hub__echarts-viz_build_echarts_chart',
        result: {
          structuredContent: {
            artifact_type: 'rgone.echarts.v1',
            title: '月度投放趋势',
            echarts_option: toolOption,
          },
        },
      },
    }],
    ['a1', {
      key: 'a1',
      kind: 'assistant-step',
      location: { turn: 1 },
      visibility: 'visible',
      data: {
        messageId: 'msg-1',
        blocks: [{
          type: 'markdown',
          text: [
            '## 贷款投放概况',
            '```echarts',
            JSON.stringify(toolOption),
            '```',
            '## 风险分布',
            '```json',
            JSON.stringify(inlineOption),
            '```',
            '总结完成。',
          ].join('\n'),
        }],
      },
    }],
  ])

  const draft = collectTurnFromProps({ messageId: 'msg-1' }, { chatState: { order: ['u1', 't1', 'a1'], nodes } })
  assert.equal(draft.charts.length, 2)
  assert.equal(draft.charts[0].id, 'chart-1')
  assert.equal(draft.charts[1].id, 'chart-2')
  assert.equal(
    draft.markdown,
    '## 贷款投放概况\n\n[[RGONE_CHART:chart-1]]\n\n## 风险分布\n\n[[RGONE_CHART:chart-2]]\n\n总结完成。',
  )
})

function buildThreeTurnChatState() {
  const mkOption = (title, value) => ({
    title: { text: title },
    xAxis: { type: 'category', data: ['Q1'] },
    yAxis: { type: 'value' },
    series: [{ type: 'bar', data: [value] }],
  })
  const nodes = new Map([
    ['u1', { key: 'u1', kind: 'user', location: { turn: 1 }, data: { text: '第1轮提问：对公存款' } }],
    ['t1', {
      key: 't1',
      kind: 'tool-call',
      location: { turn: 1 },
      data: {
        toolName: 'mcp__rgone-hub__echarts-viz_build_echarts_chart',
        result: {
          structuredContent: {
            artifact_type: 'rgone.echarts.v1',
            title: '第1轮图表',
            echarts_option: mkOption('第1轮图表', 100),
          },
        },
      },
    }],
    ['a1', { key: 'a1', kind: 'assistant-step', location: { turn: 1 }, visibility: 'visible', data: { text: '第1轮回答：存款稳步增长' } }],
    ['u2', { key: 'u2', kind: 'user', location: { turn: 2 }, data: { text: '第2轮提问：不良率趋势' } }],
    ['a2', { key: 'a2', kind: 'assistant-step', location: { turn: 2 }, visibility: 'visible', data: { text: '第2轮回答：不良率持续下行' } }],
    ['u3', { key: 'u3', kind: 'user', location: { turn: 3 }, data: { text: '第3轮提问：拨备覆盖率' } }],
    ['t3', {
      key: 't3',
      kind: 'tool-call',
      location: { turn: 3 },
      data: {
        toolName: 'mcp__rgone-hub__echarts-viz_build_echarts_chart',
        result: {
          structuredContent: {
            artifact_type: 'rgone.echarts.v1',
            title: '第3轮图表',
            echarts_option: mkOption('第3轮图表', 300),
          },
        },
      },
    }],
    ['a3', { key: 'a3', kind: 'assistant-step', location: { turn: 3 }, visibility: 'visible', data: { text: '第3轮回答：拨备充足' } }],
  ])
  return { order: ['u1', 't1', 'a1', 'u2', 'a2', 'u3', 't3', 'a3'], nodes }
}

test('multi-turn: clicking turn 1 via props.turn or props.node.id extracts turn 1 without bleeding to turn 3', () => {
  const { collectTurnFromProps } = require('../src/shareCollector.cjs')
  const chatState = buildThreeTurnChatState()

  const byTurn = collectTurnFromProps({ turn: 1 }, { chatState })
  assert.equal(byTurn.question, '第1轮提问：对公存款')
  assert.equal(byTurn.markdown, '第1轮回答：存款稳步增长')
  assert.equal(byTurn.charts.length, 1)
  assert.equal(byTurn.charts[0].title, '第1轮图表')

  const byNodeId = collectTurnFromProps({ node: { id: 'a1' } }, { chatState })
  assert.equal(byNodeId.question, '第1轮提问：对公存款')
  assert.equal(byNodeId.markdown, '第1轮回答：存款稳步增长')
  assert.equal(byNodeId.charts.length, 1)
  assert.equal(byNodeId.charts[0].title, '第1轮图表')
})

test('multi-turn: without any ID, props.text anchor matches turn 2 accurately', () => {
  const { collectTurnFromProps } = require('../src/shareCollector.cjs')
  const chatState = buildThreeTurnChatState()

  const draft = collectTurnFromProps({ text: '第2轮回答：不良率持续下行' }, { chatState })
  assert.equal(draft.question, '第2轮提问：不良率趋势')
  assert.equal(draft.markdown, '第2轮回答：不良率持续下行')
  assert.equal(draft.charts.length, 0)
})

test('multi-turn: without ID or text, buttonIndex/buttonCount aligns to turn 1', () => {
  const { collectTurnFromProps } = require('../src/shareCollector.cjs')
  const chatState = buildThreeTurnChatState()

  const draft = collectTurnFromProps({}, { chatState, buttonIndex: 0, buttonCount: 3 })
  assert.equal(draft.question, '第1轮提问：对公存款')
  assert.equal(draft.markdown, '第1轮回答：存款稳步增长')
  assert.equal(draft.charts.length, 1)
  assert.equal(draft.charts[0].title, '第1轮图表')
})

test('single-turn without location.turn collects all trailing assistant-steps and tool_calls when matching first step', () => {
  const { collectTurnFromProps } = require('../src/shareCollector.cjs')
  const chartOption = {
    title: { text: '完整步骤图表' },
    xAxis: { type: 'category', data: ['1月'] },
    yAxis: { type: 'value' },
    series: [{ type: 'line', data: [42] }],
  }
  const chatState = {
    messages: [
      { id: 'u1', role: 'user', content: '分析多步骤结果' },
      { id: 'step-1', kind: 'assistant-step', visibility: 'visible', text: '第一步：开始检索数据' },
      {
        id: 'tc-1',
        kind: 'tool_call',
        toolName: 'mcp__rgone-hub__echarts-viz_build_echarts_chart',
        result: {
          structuredContent: {
            artifact_type: 'rgone.echarts.v1',
            title: '完整步骤图表',
            echarts_option: chartOption,
          },
        },
      },
      { id: 'step-2', kind: 'assistant-step', visibility: 'visible', text: '第二步：汇总最终结论' },
    ],
  }

  const draft = collectTurnFromProps({ messageId: 'step-1' }, { chatState })
  assert.equal(draft.question, '分析多步骤结果')
  assert.equal(draft.markdown, '第一步：开始检索数据\n\n第二步：汇总最终结论')
  assert.equal(draft.charts.length, 1)
  assert.equal(draft.charts[0].title, '完整步骤图表')
})

test('chart dedupe: tool-call chart with summary & extra fields deduplicates with inline echarts block by title/series signature', () => {
  const { collectTurnFromProps } = require('../src/shareCollector.cjs')
  const toolOption = {
    title: { text: '对公存款月度趋势（TOP3）' },
    tooltip: { trigger: 'axis' },
    grid: { left: 40, right: 20 },
    xAxis: { type: 'category', data: ['1月', '2月', '3月'] },
    yAxis: { type: 'value' },
    series: [{ type: 'bar', name: '余额', data: [{ value: 120 }, { value: 150 }, { value: 180 }] }],
  }
  const inlineOption = {
    xAxis: { type: 'category', data: ['1月', '2月', '3月'] },
    series: [{ data: [120, 150, 180], type: 'bar' }],
    yAxis: { type: 'value' },
    title: { text: '对公存款月度趋势 TOP3' },
  }
  const nodes = new Map([
    ['u1', { key: 'u1', kind: 'user', location: { turn: 1 }, data: { text: '查询对公存款月度趋势' } }],
    ['t1', {
      key: 't1',
      kind: 'tool-call',
      location: { turn: 1 },
      data: {
        toolName: 'mcp__rgone-hub__echarts-viz_build_echarts_chart',
        result: {
          structuredContent: {
            artifact_type: 'rgone.echarts.v1',
            title: '对公存款月度趋势（TOP3）',
            echarts_option: toolOption,
            summary: { peak: '180亿', mom: '+20%' },
          },
        },
      },
    }],
    ['a1', {
      key: 'a1',
      kind: 'assistant-step',
      location: { turn: 1 },
      visibility: 'visible',
      data: {
        messageId: 'msg-dedupe',
        blocks: [{
          type: 'markdown',
          text: [
            '## 对公存款分析',
            '```echarts',
            JSON.stringify(inlineOption),
            '```',
            '以上为详细趋势。',
          ].join('\n'),
        }],
      },
    }],
  ])

  const draft = collectTurnFromProps({ messageId: 'msg-dedupe' }, { chatState: { order: ['u1', 't1', 'a1'], nodes } })
  assert.equal(draft.charts.length, 1)
  assert.equal(draft.charts[0].id, 'chart-1')
  assert.deepEqual(draft.charts[0].summary, { peak: '180亿', mom: '+20%' })
  assert.equal(draft.charts[0].option.tooltip.trigger, 'axis')
  assert.equal(draft.markdown, '## 对公存款分析\n\n[[RGONE_CHART:chart-1]]\n\n以上为详细趋势。')
})

const assert = require('node:assert/strict')
const { readFileSync } = require('node:fs')
const { join } = require('node:path')
const { test } = require('node:test')
const { runInNewContext } = require('node:vm')
const protocol = require('../src/protocol.cjs')

test('constructs an embed URL and rejects unsafe portal addresses', () => {
  assert.equal(protocol.workbenchUrl('http://127.0.0.1:5173/plugins?x=1#top', true).href,
    'http://127.0.0.1:5173/embed/workbench?theme=dark')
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

test('contributes a conversation control and appends to the retained session draft', () => {
  const exports = {}
  const source = readFileSync(join(__dirname, '../src/client.cjs'), 'utf8')
  runInNewContext(source, { exports, require: name => name === 'react' ? {} : protocol })
  let metadata
  let draftOptions
  let result = 'applied'
  const input = {
    requestDraftInitialization(target, options) {
      assert.equal(target, binding)
      draftOptions = options
      return result
    },
  }
  const binding = { ctx: { get: name => name === 'conversation' ? { input } : undefined } }
  exports.apply({
    slots: {
      inject(slot, register) {
        assert.equal(slot, 'conversation.input.left')
        register()
      },
      register(entry) { metadata = entry },
    },
    sessions: { binding: id => id === 'session-1' ? binding : undefined },
  })
  assert.equal(metadata.id, 'rgone-workbench')
  const { appendPrompt } = metadata.inject('session-1')
  assert.equal(appendPrompt('分析表格'), true)
  assert.equal(draftOptions.prompt, '分析表格')
  assert.equal(draftOptions.whenDraftExists, 'append')
  result = 'blocked'
  assert.equal(appendPrompt('分析表格'), false)
  assert.equal(metadata.inject('missing').appendPrompt('分析表格'), false)
})

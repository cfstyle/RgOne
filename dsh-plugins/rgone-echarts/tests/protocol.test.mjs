import assert from 'node:assert/strict'
import test from 'node:test'
import { ARTIFACT_TYPE, parseMarkdownChart, parseToolArtifact, sanitizeOption, toolText } from '../src/protocol.mjs'

const option = { series: [{ type: 'bar', data: [3, 5] }] }
const payload = {
  artifact_type: ARTIFACT_TYPE, title: '笔数', chart_type_label: '柱状图', echarts_option: option,
  summary: { rows: 2, stats: { mean: 4 } },
}
const text = content => ({ type: 'text', text: content })

test('takes a chart artifact directly from MCP text and preserves title, label and summary', () => {
  const result = parseToolArtifact({ content: [text('辅助说明'), text(JSON.stringify(payload))] })
  assert.deepEqual(result, { option, title: '笔数', label: '柱状图', summary: payload.summary })
  assert.notEqual(result.option, option)
})

test('reads multiline and multi-block MCP claims without matching unrelated tool outputs', () => {
  const segments = JSON.stringify(payload, null, 2).split('\n').map(text)
  assert.deepEqual(parseToolArtifact({ content: segments }).option, option)
  assert.equal(parseToolArtifact({ content: [text(JSON.stringify(option))] }), undefined)
  const block = { content: [text('非 JSON 内容'), { type: 'image' }] }
  assert.equal(parseToolArtifact(block), undefined)
  assert.equal(toolText(block), '非 JSON 内容')
})

test('handles a raw option or full artifact in a Markdown fence and declines incomplete input', () => {
  assert.deepEqual(parseMarkdownChart(JSON.stringify(option)).option, option)
  assert.equal(parseMarkdownChart(JSON.stringify(payload)).title, '笔数')
  for (const invalid of ['{', 'null', '[]', '5', '{series: []}', '{"artifact_type":"another"}']) {
    assert.equal(parseMarkdownChart(invalid), undefined)
  }
  assert.equal(parseMarkdownChart(JSON.stringify(payload), true), undefined)
  for (const echarts_option of [null, [], 'text']) {
    assert.equal(parseMarkdownChart(JSON.stringify({ ...payload, echarts_option })), undefined)
  }
})

test('strips prototype keys, image sources, links and data-view HTML surfaces recursively', () => {
  const result = parseMarkdownChart(`{
    "constructor":{"prototype":{"corrupted":true}},
    "series":[{"type":"scatter","symbol":"image://https://example.invalid/chart.png",
      "data":[{"value":[1,2],"__proto__":{"corrupted":true},"prototype":{}}]}],
    "title":{"text":"chart","link":"javascript:ignored","sublink":"https://example.invalid"},
    "tooltip":{"backgroundColor":{"image":"https://example.invalid/background.png"}},
    "toolbox":{"feature":{"dataView":{"show":true}}}
  }`)
  assert.deepEqual(result.option, {
    series: [{ type: 'scatter', data: [{ value: [1, 2] }] }],
    title: { text: 'chart' },
    tooltip: { backgroundColor: {} },
    toolbox: { feature: {} },
  })
  assert.equal(Object.prototype.corrupted, undefined)
})

test('drops functions and getters without executing them and keeps array positions stable', () => {
  let called = false
  const source = {
    tooltip: { formatter() { called = true } },
    get dangerous() { called = true; return 'unexpected' },
    series: [{ data: [1, undefined, () => { called = true }, Infinity] }],
  }
  assert.deepEqual(sanitizeOption(source), { tooltip: {}, series: [{ data: [1, null, null, null] }] })
  assert.equal(called, false)
  source.circular = source
  assert.equal(sanitizeOption(source), undefined)
})

import assert from 'node:assert/strict'
import test from 'node:test'
import {
  ARTIFACT_TYPE,
  displayOption,
  isEchartsToolName,
  parseJsonFenceChart,
  parseMarkdownChart,
  parseToolArtifact,
  sanitizeOption,
  toolText,
} from '../src/protocol.mjs'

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

test('extracts echarts_option from real mcp__rgone-hub__echarts-viz_build_echarts_chart payloads', () => {
  const realPayload = {
    success: true,
    artifact_type: ARTIFACT_TYPE,
    chart_type: 'bar',
    chart_type_label: '柱状图',
    title: '部门业务笔数分布',
    summary: { rows: 3, stats: { total: 42 } },
    echarts_option: {
      title: { text: '部门业务笔数分布' },
      xAxis: { type: 'category', data: ['金融市场部', '风险管理部', '科技部'] },
      yAxis: { type: 'value' },
      series: [{ type: 'bar', data: [18, 14, 10] }],
    },
  }

  assert.equal(isEchartsToolName('mcp__rgone-hub__echarts-viz_build_echarts_chart'), true)
  assert.equal(isEchartsToolName('echarts-viz__build_histogram'), true)

  // 1. 纯 JSON 字符串载荷
  const fromJsonString = parseToolArtifact(JSON.stringify(realPayload))
  assert.deepEqual(fromJsonString?.option, realPayload.echarts_option)
  assert.equal(fromJsonString?.title, '部门业务笔数分布')

  // 2. MCP content 数组包装格式
  const fromContentArray = parseToolArtifact({ content: [{ type: 'text', text: JSON.stringify(realPayload) }] })
  assert.deepEqual(fromContentArray?.option, realPayload.echarts_option)

  // 3. structuredContent 包装格式
  const fromStructured = parseToolArtifact({ structuredContent: realPayload })
  assert.deepEqual(fromStructured?.option, realPayload.echarts_option)

  // 4. 已解析对象直接传入
  const fromDirectObject = parseToolArtifact(realPayload)
  assert.deepEqual(fromDirectObject?.option, realPayload.echarts_option)
})

test('parseJsonFenceChart renders ECharts options in ```json fences and ignores ordinary JSON', () => {
  const echartsJson = JSON.stringify({
    title: { text: '月度营收' },
    xAxis: { type: 'category', data: ['1月', '2月'] },
    yAxis: { type: 'value' },
    series: [{ type: 'line', data: [100, 120] }],
  })
  const parsed = parseJsonFenceChart(echartsJson)
  assert.equal(parsed?.title, '月度营收')
  assert.deepEqual(parsed?.option.series, [{ type: 'line', data: [100, 120] }])

  assert.equal(parseJsonFenceChart(JSON.stringify(payload))?.title, '笔数')
  assert.equal(parseJsonFenceChart(echartsJson, true), undefined)

  for (const ordinary of [
    '{"a": 1}',
    '{"name": "test", "items": [1, 2, 3]}',
    '{"series": []}',
    '{"series": [{"data": [1, 2]}]}',
    '{"series": [{"type": "not_a_chart", "data": [1, 2]}]}',
    '{"artifact_type": "other.v1", "series": [{"type": "bar", "data": [1]}]}',
    '[1, 2, 3]',
    'not json',
  ]) {
    assert.equal(parseJsonFenceChart(ordinary), undefined)
  }
})

test('displayOption enforces cartesian grid guardrails, strips saveAsImage, and adapts pie borderColor to theme', () => {
  const darkColors = { foreground: '#f0f1f4', grid: '#565963', background: '#1c1e23' }
  const cartesian = displayOption({
    title: { text: '主标题', subtext: '副标题' },
    toolbox: { feature: { saveAsImage: { show: true } } },
    grid: { top: 40, containLabel: false },
    xAxis: { type: 'category', data: ['A', 'B'] },
    yAxis: { type: 'value', name: '金额(万元)' },
    series: [{ type: 'bar', data: [10, 20] }],
  }, darkColors)
  assert.equal(cartesian.grid.top, 104)
  assert.equal(cartesian.grid.containLabel, true)
  assert.equal(cartesian.toolbox, undefined)

  const titleOnly = displayOption({
    title: { text: '主标题' },
    xAxis: { type: 'category', data: ['A'] },
    yAxis: { type: 'value', name: '户数' },
    series: [{ type: 'line', data: [5] }],
  }, darkColors)
  assert.equal(titleOnly.grid.top, 78)
  assert.equal(titleOnly.grid.containLabel, true)

  const pie = displayOption({
    title: { text: '结构' },
    series: [{ type: 'pie', itemStyle: { borderColor: '#ffffff', borderWidth: 2 }, data: [{ name: 'A', value: 1 }] }],
  }, darkColors)
  assert.equal(pie.series[0].itemStyle.borderColor, '#1c1e23')
})

test('parseMarkdownChart and parseJsonFenceChart preserve graph and tree structures', () => {
  const graphOption = {
    title: { text: '企业关联图谱' },
    series: [{
      type: 'graph',
      layout: 'force',
      categories: [{ name: '母公司' }, { name: '子公司' }],
      nodes: [
        { id: '1', name: '集团总部', category: 0 },
        { id: '2', name: '科技子公司', category: 1 },
      ],
      links: [{ source: '1', target: '2', value: '控股100%' }],
      edges: [{ source: '1', target: '2' }],
    }],
  }
  const treeOption = {
    title: { text: '股权穿透树' },
    series: [{
      type: 'tree',
      data: [{
        name: '母公司',
        children: [
          { name: '子公司A', children: [{ name: '孙公司A1' }] },
          { name: '子公司B' },
        ],
      }],
    }],
  }

  for (const [label, opt] of [['graph', graphOption], ['tree', treeOption]]) {
    const raw = JSON.stringify(opt)
    const fromMd = parseMarkdownChart(raw)
    const fromFence = parseJsonFenceChart(raw)
    assert.deepEqual(fromMd?.option, opt, `${label} markdown parse mismatch`)
    assert.deepEqual(fromFence?.option, opt, `${label} json fence parse mismatch`)
  }
})

test('displayOption applies dark-mode label/edgeLabel and roam defaults to graph/tree/sankey without injecting grid', () => {
  const darkColors = { foreground: '#f0f1f4', grid: '#565963', background: '#1c1e23' }
  const graph = displayOption({
    title: { text: '企业图谱' },
    series: [
      {
        type: 'graph',
        nodes: [{ name: 'A' }, { name: 'B' }],
        links: [{ source: 'A', target: 'B' }],
      },
      {
        type: 'tree',
        roam: false,
        label: { show: true, color: '#00ff00' },
        data: [{ name: 'Root', children: [{ name: 'Child' }] }],
      },
      {
        type: 'sankey',
        data: [{ name: 'X' }, { name: 'Y' }],
        links: [{ source: 'X', target: 'Y', value: 10 }],
      },
    ],
  }, darkColors)

  assert.equal(graph.grid, undefined)

  // graph: auto label.color, edgeLabel.color, roam: true
  assert.equal(graph.series[0].label.color, '#f0f1f4')
  assert.equal(graph.series[0].edgeLabel.color, '#f0f1f4')
  assert.equal(graph.series[0].roam, true)

  // tree: respects explicit roam: false and custom label.color
  assert.equal(graph.series[1].roam, false)
  assert.equal(graph.series[1].label.color, '#00ff00')
  assert.equal(graph.series[1].label.show, true)

  // sankey: auto label.color
  assert.equal(graph.series[2].label.color, '#f0f1f4')
})

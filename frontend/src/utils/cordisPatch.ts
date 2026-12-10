/**
 * cordis.patch.yml 分块提取与增量 YAML 片段生成工具
 */

export function extractPatchSection(patchText: string, sectionNumber: 1 | 2 | 3 | 4): string {
  if (!patchText) return ''
  const marker = `# --- [${sectionNumber}]`
  const startIdx = patchText.indexOf(marker)
  if (startIdx === -1) return ''

  const afterStart = patchText.slice(startIdx)
  const nextMatch = afterStart.slice(marker.length).search(/\n# --- \[\d+\]/)
  if (nextMatch === -1) {
    return afterStart.trim()
  }
  return afterStart.slice(0, marker.length + nextMatch).trim()
}

export function buildMarketPatchSnippet(marketIndexUrl: string, npmRegistryUrl: string): string {
  return [
    '# --- [3] 行内插件市场与更新源配置 ---',
    '- id: plugin-market',
    '  name: "@deepseek-ai/dsh-plugin-market"',
    '  config:',
    '    indexes:',
    `      - ${marketIndexUrl}`,
    '- id: plugin-manager',
    '  name: "@deepseek-ai/dsh-plugin-manager"',
    '  config:',
    '    fallbackRegistries:',
    '      - https://registry.npmmirror.com/',
    `      - ${npmRegistryUrl}`,
  ].join('\n')
}

export function buildMcpPatchSnippet(mcpUrl: string, token: string): string {
  return [
    '# --- [4] 行内 MCP 业务能力网关配置（含个人专属凭证，请勿外传） ---',
    '- id: mcp-manager',
    '  name: "@deepseek-ai/dsh-mcp-manager"',
    '  config:',
    '    servers:',
    '      rgone-hub:',
    '        enabled: true',
    '        transport: streamable-http',
    `        url: ${mcpUrl}`,
    '        headers:',
    `          Authorization: Bearer ${token}`,
  ].join('\n')
}

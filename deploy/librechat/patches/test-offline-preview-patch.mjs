#!/usr/bin/env node
/**
 * apply-offline-preview-patch.mjs 本地单元测试
 * 覆盖：
 *   1. 模拟 v0.8.9 SandboxArtifactTabs.D4v8P1iW.js 完整打补丁与 .js/.gz/.br 产物校验
 *   2. 安全边界断言：包含 sandbox:"allow-scripts allow-forms allow-downloads"，不含 allow-same-origin
 *   3. 非 static 模板（react-ts）仍保留原有 SandpackProvider 分支
 *   4. __rewriteOfflineStaticHtml 全部重写规则（DOCX / CSP / xlsx / Tailwind / SVG / 已含 Tailwind CDN / ECharts / Chart.js / Lucide）
 *   5. code-editor.ClzAgLGF.js Monaco CDN 路径重写与 .js/.gz/.br 产物校验
 *   6. inVarList 边界测试（var g=... 与 var m=...,g=...）
 *   7. Fail-fast 断言：重复打补丁、SandboxArtifactTabs 锚点失效、code-editor 锚点失效均以非 0 退出
 */

import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import vm from "node:vm";
import zlib from "node:zlib";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const patchScript = path.join(__dirname, "apply-offline-preview-patch.mjs");

// 贴近 v0.8.9 真实 SandboxArtifactTabs.D4v8P1iW.js 压缩结构的测试样本（位于逗号连接的 var 声明列表中）
const sampleSource = [
  'import{r as m,j as h}from"./vendor.js";',
  'import{SandpackProvider as P,SandpackPreview as V}from"./sandpack.js";',
  'var f=function(x){return x},',
  'g=(0,m.memo)(function({files:t,fileKey:e,template:n,sharedProps:r,previewRef:a,currentCode:o,startupConfig:s}){',
  'const i=(0,m.useMemo)(()=>({...t}),[t]);',
  'const c={};const u={autorun:!0};',
  'return Object.keys(i).length===0?null:(0,h.jsx)(P,{files:{...i,...c},options:u,...r,template:n,children:(0,h.jsx)(V,{showOpenInCodeSandbox:!1,showRefreshButton:!1,tabIndex:0,ref:a})})});',
  'export{g as default};',
].join("");

const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "lc-offline-preview-test-"));
const assetsDir = path.join(tmpRoot, "assets");
const outDir = path.join(tmpRoot, "out");
fs.mkdirSync(assetsDir, { recursive: true });
const sampleFile = "SandboxArtifactTabs.D4v8P1iW.js";
fs.writeFileSync(path.join(assetsDir, sampleFile), sampleSource, "utf8");

try {
  // 1. 正常打补丁
  const res = spawnSync(
    process.execPath,
    [patchScript, "--assets-dir", assetsDir, "--out-dir", outDir],
    { encoding: "utf8" },
  );
  assert.equal(res.status, 0, `预期退出码 0，实际 ${res.status}\nstderr: ${res.stderr}`);

  const outJs = path.join(outDir, sampleFile);
  const outGz = outJs + ".gz";
  const outBr = outJs + ".br";
  assert.ok(fs.existsSync(outJs), "缺少 .js 输出");
  assert.ok(fs.existsSync(outGz), "缺少 .js.gz 输出");
  assert.ok(fs.existsSync(outBr), "缺少 .js.br 输出");

  const jsBuf = fs.readFileSync(outJs);
  const jsText = jsBuf.toString("utf8");
  assert.deepEqual(zlib.gunzipSync(fs.readFileSync(outGz)), jsBuf, ".gz 解压结果与 .js 不一致");
  assert.deepEqual(zlib.brotliDecompressSync(fs.readFileSync(outBr)), jsBuf, ".br 解压结果与 .js 不一致");

  // 2. 安全隔离与模板短路断言
  assert.ok(jsText.includes("__OfflineStaticPreview"), "缺少 __OfflineStaticPreview 组件");
  assert.ok(
    jsText.includes('sandbox:"allow-scripts allow-forms allow-downloads"'),
    "缺少预期的受限 sandbox 属性",
  );
  assert.ok(!jsText.includes("allow-same-origin"), "严禁包含 allow-same-origin");
  assert.ok(jsText.includes('n==="static"?(0,h.jsx)(__OfflineStaticPreview,'), "缺少 static 模板短路分支");
  assert.ok(
    jsText.includes(":(0,h.jsx)(P,{files:{...i,...c},options:u,...r,template:n,children:(0,h.jsx)(V,"),
    "非 static 模板（如 react-ts）未保留原有 SandpackProvider 分支",
  );

  // 3. 验证 __rewriteOfflineStaticHtml 行为
  const fnStart = jsText.indexOf("__rewriteOfflineStaticHtml=function(raw){");
  const fnEnd = jsText.indexOf(",__OfflineStaticPreview=", fnStart);
  assert.ok(fnStart >= 0 && fnEnd > fnStart, "无法定位 __rewriteOfflineStaticHtml 函数体");
  const fnExpr = jsText.slice(fnStart + "__rewriteOfflineStaticHtml=".length, fnEnd);

  const origin = "http://32.13.26.153:3080";
  const rewrite = vm.runInNewContext(`(${fnExpr})`, {
    window: { location: { origin } },
  });

  // 3a. DOCX HTML：替换 jszip / docx-preview 并剥离 crossorigin/integrity，替换 CSP 中的 jsDelivr
  const docxHtml =
    '<!doctype html><html><head>' +
    '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; script-src \'unsafe-inline\' https://cdn.jsdelivr.net">' +
    '<script src="https://cdn.jsdelivr.net/npm/jszip@3.10.1/dist/jszip.min.js" crossorigin="anonymous" integrity="sha384-aaa"></script>' +
    '<script src="https://cdn.jsdelivr.net/npm/docx-preview@0.3.7/dist/docx-preview.min.js" crossorigin="anonymous" integrity="sha384-bbb"></script>' +
    '</head><body><div id="lc-render" class="lc-docx"></div></body></html>';
  const docxOut = rewrite(docxHtml);
  assert.ok(docxOut.includes(`<script src="${origin}/assets/offline-preview/jszip.min.js"></script>`), "jszip 未重写");
  assert.ok(
    docxOut.includes(`<script src="${origin}/assets/offline-preview/docx-preview.min.js"></script>`),
    "docx-preview 未重写",
  );
  assert.ok(!docxOut.includes("crossorigin"), "未剥离 crossorigin");
  assert.ok(!docxOut.includes("integrity="), "未剥离 integrity");
  assert.ok(!docxOut.includes("cdn.jsdelivr.net"), "CSP 或脚本中仍残留 cdn.jsdelivr.net");
  assert.ok(docxOut.includes(`script-src 'unsafe-inline' ${origin}`), "CSP 未重写为同源 origin");
  assert.ok(!docxOut.includes("tailwindcss.min.js"), "DOCX Office 页面不应注入 Tailwind");

  // 3b. .xlsx（含 lc-sheet）：不注入 Tailwind
  const xlsxHtml =
    '<!doctype html><html><head><style>.lc-sheet table{border-collapse:collapse}</style></head>' +
    '<body><div class="lc-sheet"><table><tr><td>A1</td></tr></table></div></body></html>';
  const xlsxOut = rewrite(xlsxHtml);
  assert.ok(!xlsxOut.includes("tailwindcss.min.js"), ".xlsx (lc-sheet) 不应重复注入 Tailwind");

  // 3c. 普通 HTML Artifact：在 </head> 前注入 tailwindcss.min.js
  const plainHtml = '<!doctype html><html><head><title>Demo</title></head><body><div class="p-4">Hi</div></body></html>';
  const plainOut = rewrite(plainHtml);
  assert.ok(
    plainOut.includes(`<script src="${origin}/assets/offline-preview/tailwindcss.min.js"></script></head>`),
    "普通 HTML 未在 </head> 前注入 Tailwind",
  );

  // 3d. 已有 Tailwind CDN：重写为同源且不重复注入
  const twHtml =
    '<!doctype html><html><head><script src="https://cdn.tailwindcss.com/3.4.17"></script></head><body></body></html>';
  const twOut = rewrite(twHtml);
  assert.ok(!twOut.includes("cdn.tailwindcss.com"), "仍残留 cdn.tailwindcss.com");
  const twMatches = twOut.match(/tailwindcss\.min\.js/g) || [];
  assert.equal(twMatches.length, 1, `Tailwind 应仅出现 1 次，实际 ${twMatches.length}`);

  // 3e. 裸 <svg>...</svg>：包裹为居中 HTML
  const svgOut = rewrite('<svg viewBox="0 0 100 100"><circle cx="50" cy="50" r="40"/></svg>');
  assert.ok(svgOut.startsWith("<!doctype html>"), "裸 SVG 未包裹 HTML");
  assert.ok(svgOut.includes("align-items:center;justify-content:center"), "SVG 缺少居中样式");
  assert.ok(svgOut.includes("<circle cx=\"50\" cy=\"50\" r=\"40\"/>"), "SVG 原内容丢失");

  // 3e-2. Fix 7: 根相对路径 /assets/offline-preview/* 补全为 ${origin}/assets/offline-preview/* 且不重复拼接
  const rootRelHtml = [
    "<!doctype html><html><head>",
    '<script src="/assets/offline-preview/echarts.min.js"></script>',
    "<script src='/assets/offline-preview/chart.umd.min.js'></script>",
    `<script src="${origin}/assets/offline-preview/lucide.min.js"></script>`,
    '<link rel="stylesheet" href="/assets/offline-preview/monaco/vs/editor/editor.main.css">',
    "</head><body></body></html>",
  ].join("");
  const rootRelOut = rewrite(rootRelHtml);
  assert.ok(
    rootRelOut.includes(`<script src="${origin}/assets/offline-preview/echarts.min.js"></script>`),
    "双引号根相对 echarts 路径未补全",
  );
  assert.ok(
    rootRelOut.includes(`<script src='${origin}/assets/offline-preview/chart.umd.min.js'></script>`),
    "单引号根相对 chart.js 路径未补全",
  );
  assert.ok(
    rootRelOut.includes(`<link rel="stylesheet" href="${origin}/assets/offline-preview/monaco/vs/editor/editor.main.css">`),
    "href 根相对路径未补全",
  );
  assert.ok(
    !rootRelOut.includes(`${origin}${origin}`),
    "已含 origin 的绝对 URL 不应重复拼接 origin",
  );
  assert.ok(
    rootRelOut.includes(`<script src="${origin}/assets/offline-preview/lucide.min.js"></script>`),
    "已含 origin 的 lucide URL 被意外破坏",
  );

  // 3f. ECharts / Chart.js / Lucide 多公网 CDN 重写并剥离 crossorigin / integrity
  const cdnHtml = [
    "<!doctype html><html><head>",
    '<script src="https://cdn.jsdelivr.net/npm/echarts@5.6.0/dist/echarts.min.js" crossorigin="anonymous" integrity="sha384-1"></script>',
    '<script src="https://unpkg.com/echarts@5.5.0/dist/echarts.js"></script>',
    '<script src="https://cdnjs.cloudflare.com/ajax/libs/echarts/5.6.0/echarts.min.js"></script>',
    '<script src="https://cdn.bootcdn.net/ajax/libs/echarts/5.5.1/echarts.min.js"></script>',
    '<script src="https://cdn.staticfile.org/echarts/5.4.3/echarts.min.js"></script>',
    '<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.8/dist/chart.umd.min.js" crossorigin="anonymous" integrity="sha384-2"></script>',
    '<script src="https://unpkg.com/chart.js@4.4.0/dist/chart.umd.js"></script>',
    '<script src="https://cdn.bootcdn.net/ajax/libs/Chart.js/4.4.1/chart.umd.min.js"></script>',
    '<script src="https://cdn.jsdelivr.net/npm/lucide@0.475.0/dist/umd/lucide.min.js" crossorigin="anonymous" integrity="sha384-3"></script>',
    '<script src="https://unpkg.com/lucide@latest/dist/umd/lucide.min.js"></script>',
    '<script src="https://cdnjs.cloudflare.com/ajax/libs/lucide/0.460.0/lucide.min.js"></script>',
    '<script src="https://cdn.staticfile.org/lucide/0.450.0/lucide.min.js"></script>',
    "</head><body></body></html>",
  ].join("");
  const cdnOut = rewrite(cdnHtml);
  for (const host of ["cdn.jsdelivr.net", "unpkg.com", "cdnjs.cloudflare.com", "cdn.bootcdn.net", "cdn.staticfile.org"]) {
    assert.ok(!cdnOut.includes(host), `仍残留公网 CDN 域名: ${host}`);
  }
  assert.ok(!cdnOut.includes("crossorigin"), "CDN 脚本未剥离 crossorigin");
  assert.ok(!cdnOut.includes("integrity="), "CDN 脚本未剥离 integrity");
  assert.equal((cdnOut.match(/\/assets\/offline-preview\/echarts\.min\.js/g) || []).length, 5, "echarts 重写数量不符");
  assert.equal((cdnOut.match(/\/assets\/offline-preview\/chart\.umd\.min\.js/g) || []).length, 3, "chart.js 重写数量不符");
  assert.equal((cdnOut.match(/\/assets\/offline-preview\/lucide\.min\.js/g) || []).length, 4, "lucide 重写数量不符");

  // 4. code-editor.ClzAgLGF.js Monaco CDN 路径重写与产物校验
  const editorFile = "code-editor.ClzAgLGF.js";
  const editorAssetsDir = path.join(tmpRoot, "editor-assets");
  const editorOutDir = path.join(tmpRoot, "editor-out");
  fs.mkdirSync(editorAssetsDir, { recursive: true });
  fs.writeFileSync(path.join(editorAssetsDir, sampleFile), sampleSource, "utf8");
  fs.writeFileSync(
    path.join(editorAssetsDir, editorFile),
    'import{loader as l}from"./monaco-loader.js";const v="0.55.1";l.config({paths:{vs:`https://cdn.jsdelivr.net/npm/monaco-editor@${v}/min/vs`}});export{l};',
    "utf8",
  );
  const resEd = spawnSync(
    process.execPath,
    [patchScript, "--assets-dir", editorAssetsDir, "--out-dir", editorOutDir],
    { encoding: "utf8" },
  );
  assert.equal(resEd.status, 0, `code-editor 补丁退出码异常: ${resEd.status}\nstderr: ${resEd.stderr}`);
  const edJs = path.join(editorOutDir, editorFile);
  const edBuf = fs.readFileSync(edJs);
  const edText = edBuf.toString("utf8");
  assert.ok(fs.existsSync(edJs + ".gz") && fs.existsSync(edJs + ".br"), "缺少 code-editor .gz/.br");
  assert.deepEqual(zlib.gunzipSync(fs.readFileSync(edJs + ".gz")), edBuf, "code-editor .gz 解压不一致");
  assert.deepEqual(zlib.brotliDecompressSync(fs.readFileSync(edJs + ".br")), edBuf, "code-editor .br 解压不一致");
  assert.ok(edText.includes("/assets/offline-preview/monaco/vs"), "未替换为本地 Monaco 路径");
  assert.ok(!edText.includes("cdn.jsdelivr.net"), "code-editor 仍残留 cdn.jsdelivr.net");

  // 5. inVarList 边界测试：var g=... 与 var m=...,g=... 均须通过 node --check
  for (const [label, prefix] of [
    ["direct-var", "var "],
    ["comma-var", "var m=1,"],
  ]) {
    const dir = path.join(tmpRoot, `var-${label}`);
    const out = path.join(tmpRoot, `var-${label}-out`);
    fs.mkdirSync(dir, { recursive: true });
    const src = [
      'import{r as r0,j as h}from"./vendor.js";',
      'import{SandpackProvider as P,SandpackPreview as V}from"./sandpack.js";',
      `${prefix}g=(0,r0.memo)(function({files:t,fileKey:e,template:n,sharedProps:r,previewRef:a,currentCode:o,startupConfig:s}){`,
      "const i={...t},c={},u={};",
      "return Object.keys(i).length===0?null:(0,h.jsx)(P,{files:{...i,...c},options:u,...r,template:n,children:(0,h.jsx)(V,{showOpenInCodeSandbox:!1,showRefreshButton:!1,tabIndex:0,ref:a})})});",
      "export{g as default};",
    ].join("");
    fs.writeFileSync(path.join(dir, sampleFile), src, "utf8");
    const rv = spawnSync(process.execPath, [patchScript, "--assets-dir", dir, "--out-dir", out], { encoding: "utf8" });
    assert.equal(rv.status, 0, `inVarList(${label}) 失败: ${rv.stderr}`);
  }

  // 6. 重复打补丁 fail-fast
  const patchedAssetsDir = path.join(tmpRoot, "patched-assets");
  fs.mkdirSync(patchedAssetsDir, { recursive: true });
  fs.copyFileSync(outJs, path.join(patchedAssetsDir, sampleFile));
  const resDup = spawnSync(
    process.execPath,
    [patchScript, "--assets-dir", patchedAssetsDir, "--out-dir", path.join(tmpRoot, "out-dup")],
    { encoding: "utf8" },
  );
  assert.notEqual(resDup.status, 0, "重复打补丁应 fail-fast 报错");

  // 7. SandboxArtifactTabs 锚点变更 fail-fast
  const brokenAssetsDir = path.join(tmpRoot, "broken-assets");
  fs.mkdirSync(brokenAssetsDir, { recursive: true });
  fs.writeFileSync(path.join(brokenAssetsDir, sampleFile), "export default function X(){return null}", "utf8");
  const resBroken = spawnSync(
    process.execPath,
    [patchScript, "--assets-dir", brokenAssetsDir, "--out-dir", path.join(tmpRoot, "out-broken")],
    { encoding: "utf8" },
  );
  assert.notEqual(resBroken.status, 0, "SandboxArtifactTabs 锚点不匹配应 fail-fast 报错");

  // 8. code-editor 锚点变更 fail-fast
  const brokenEdDir = path.join(tmpRoot, "broken-editor");
  fs.mkdirSync(brokenEdDir, { recursive: true });
  fs.writeFileSync(path.join(brokenEdDir, sampleFile), sampleSource, "utf8");
  fs.writeFileSync(path.join(brokenEdDir, editorFile), "export const x = 1;", "utf8");
  const resBrokenEd = spawnSync(
    process.execPath,
    [patchScript, "--assets-dir", brokenEdDir, "--out-dir", path.join(tmpRoot, "out-broken-editor")],
    { encoding: "utf8" },
  );
  assert.notEqual(resBrokenEd.status, 0, "code-editor 锚点不匹配应 fail-fast 报错");

  console.log("ALL OFFLINE PREVIEW V2 PATCH TESTS PASSED (12/12 assertion groups)");
} finally {
  fs.rmSync(tmpRoot, { recursive: true, force: true });
}

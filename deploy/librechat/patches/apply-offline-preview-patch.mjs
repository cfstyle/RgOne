#!/usr/bin/env node
/**
 * OneChat (LibreChat v0.8.9) 纯 HTTP 内网离线预览 + 离线代码编辑器补丁生成脚本 (v2)
 *
 * 作用：
 *   1. 补丁 SandboxArtifactTabs.<hash>.js（~1.6 KB）：
 *      - 仅对 template === "static"（.xlsx / .csv / .pptx / .docx / HTML / SVG / Markdown / 代码）
 *        短路 SandpackProvider，改用浏览器原生 <iframe sandbox="allow-scripts allow-forms allow-downloads" srcDoc={...} />
 *        （严格不加 allow-same-origin，保持 null 源隔离）；
 *      - 在写入 srcDoc 前自动将 DOCX 的 jsDelivr（jszip / docx-preview）、<meta> CSP、Tailwind CDN
 *        以及模型生成 HTML 中常见的公网图表/图标 CDN（ECharts / Chart.js / Lucide，覆盖 jsdelivr/unpkg/cdnjs/bootcdn/staticfile）
 *        全部重写为同源内网静态路径 ${window.location.origin}/assets/offline-preview/*；
 *      - 保留 React 等非 static 模板原有 SandpackProvider 路径，并兼容右上角刷新按钮 previewRef；
 *   2. 补丁 code-editor.<hash>.js（~14 KB）：
 *      - 将 Monaco Editor 默认外网 CDN 路径（cdn.jsdelivr.net/npm/monaco-editor@.../min/vs）
 *        重写为同源本地静态路径 /assets/offline-preview/monaco/vs，彻底解决断网点击「代码」切换失败；
 *   3. 同步生成两套文件的 .gz 与 .br 预压缩副本并用 `node --check` 校验语法。
 *
 * 在 rwpt 上运行方式（使用容器自带 Node，零外部依赖）:
 *   docker run --rm --user "$(id -u):$(id -g)" \
 *     -v /home/projects/librechat/patches:/work \
 *     --entrypoint node \
 *     ghcr.io/librechat-ai/librechat:v0.8.9 \
 *     /work/apply-offline-preview-patch.mjs \
 *     --out-dir /work/offline-preview
 */

import fs from "fs";
import path from "path";
import zlib from "zlib";
import { execFileSync } from "child_process";

function parseArgs(argv) {
  const args = {
    assetsDir: "/app/client/dist/assets",
    outDir: "/work/offline-preview",
  };
  for (let i = 2; i < argv.length; i++) {
    if (argv[i] === "--assets-dir") args.assetsDir = argv[++i];
    else if (argv[i] === "--out-dir") args.outDir = argv[++i];
  }
  return args;
}

/**
 * 匹配 SandboxArtifactTabs.<hash>.js 中的预览 memo 组件，
 * 动态捕获压缩后的标识符；若结构发生破坏性变化则 fail-fast。
 */
function patchSandboxArtifactTabs(src) {
  if (src.includes("__OfflineStaticPreview")) {
    throw new Error("SandboxArtifactTabs 似乎已打过离线预览补丁，请始终从原始镜像提取源文件");
  }

  const componentRe =
    /([A-Za-z_$][A-Za-z0-9_$]*)=\(0,([A-Za-z_$][A-Za-z0-9_$]*)\.memo\)\(function\(\{files:([A-Za-z_$][A-Za-z0-9_$]*),fileKey:([A-Za-z_$][A-Za-z0-9_$]*),template:([A-Za-z_$][A-Za-z0-9_$]*),sharedProps:([A-Za-z_$][A-Za-z0-9_$]*),previewRef:([A-Za-z_$][A-Za-z0-9_$]*),currentCode:([A-Za-z_$][A-Za-z0-9_$]*),startupConfig:([A-Za-z_$][A-Za-z0-9_$]*)\}\)\{([\s\S]*?)return Object\.keys\(([A-Za-z_$][A-Za-z0-9_$]*)\)\.length===0\?null:\(0,([A-Za-z_$][A-Za-z0-9_$]*)\.jsx\)\(([A-Za-z_$][A-Za-z0-9_$]*),\{files:\{\.\.\.\11,\.\.\.([A-Za-z_$][A-Za-z0-9_$]*)\},options:([A-Za-z_$][A-Za-z0-9_$]*),\.\.\.\6,template:\5,children:\(0,\12\.jsx\)\(([A-Za-z_$][A-Za-z0-9_$]*),\{showOpenInCodeSandbox:!1,showRefreshButton:!1,tabIndex:0,ref:\7\}\)\}\)\}\);/;

  const m = src.match(componentRe);
  if (!m) {
    throw new Error(
      "无法匹配 SandboxArtifactTabs 预览组件锚点（上游 LibreChat 版本可能已重构该组件），已中止以防损坏前端资源。",
    );
  }

  const [
    fullMatch,
    compVar,
    reactVar,
    filesVar,
    fileKeyVar,
    tplVar,
    sharedPropsVar,
    previewRefVar,
    currentCodeVar,
    startupConfigVar,
    memoBody,
    mergedFilesVar,
    jsxVar,
    providerVar,
    extraFilesVar,
    optionsVar,
    previewCompVar,
  ] = m;

  const helperDecls = `
__rewriteOfflineStaticHtml=function(raw){
  if(!raw)return"";
  var trimmed=raw.trim();
  if(/^<svg[\\s>]/i.test(trimmed)){
    raw="<!doctype html><html><head><meta charset=\\"utf-8\\"><style>html,body{margin:0;height:100%;display:flex;align-items:center;justify-content:center;background:#fff}svg{max-width:100%;max-height:100%}</style></head><body>"+raw+"</body></html>";
  }
  var origin=(typeof window!=="undefined"&&window.location&&window.location.origin)?window.location.origin:"";
  var base=origin+"/assets/offline-preview";
  var html=raw;
  html=html.replace(/<script\\b[^>]*src=["']https:\\/\\/cdn\\.jsdelivr\\.net\\/npm\\/jszip@[^"']+["'][^>]*><\\/script>/gi,'<script src="'+base+'/jszip.min.js"></'+'script>');
  html=html.replace(/<script\\b[^>]*src=["']https:\\/\\/cdn\\.jsdelivr\\.net\\/npm\\/docx-preview@[^"']+["'][^>]*><\\/script>/gi,'<script src="'+base+'/docx-preview.min.js"></'+'script>');
  html=html.replace(/<script\\b[^>]*src=["']https?:\\/\\/(?:cdn\\.jsdelivr\\.net|fastly\\.jsdelivr\\.net|unpkg\\.com|cdnjs\\.cloudflare\\.com|cdn\\.bootcdn\\.net|cdn\\.staticfile\\.org|lib\\.baomitu\\.com)\\/[^"']*echarts(?:\\.min)?\\.js(?:\\?[^"']*)?["'][^>]*><\\/script>/gi,'<script src="'+base+'/echarts.min.js"></'+'script>');
  html=html.replace(/<script\\b[^>]*src=["']https?:\\/\\/(?:cdn\\.jsdelivr\\.net|fastly\\.jsdelivr\\.net|unpkg\\.com|cdnjs\\.cloudflare\\.com|cdn\\.bootcdn\\.net|cdn\\.staticfile\\.org|lib\\.baomitu\\.com)\\/[^"']*(?:chart(?:\\.umd)?(?:\\.min)?\\.js|chart\\.js(?:@[^"'/]*)?)(?:\\?[^"']*)?["'][^>]*><\\/script>/gi,'<script src="'+base+'/chart.umd.min.js"></'+'script>');
  html=html.replace(/<script\\b[^>]*src=["']https?:\\/\\/(?:cdn\\.jsdelivr\\.net|fastly\\.jsdelivr\\.net|unpkg\\.com|cdnjs\\.cloudflare\\.com|cdn\\.bootcdn\\.net|cdn\\.staticfile\\.org|lib\\.baomitu\\.com)\\/[^"']*lucide(?:\\.min)?\\.js(?:\\?[^"']*)?["'][^>]*><\\/script>/gi,'<script src="'+base+'/lucide.min.js"></'+'script>');
  if(origin){
    html=html.replace(/https:\\/\\/cdn\\.jsdelivr\\.net/gi,origin);
    html=html.replace(/(src|href)=(["'])\\/assets\\/offline-preview\\//gi,'$1=$2'+base+'/');
  }
  html=html.replace(/https:\\/\\/cdn\\.tailwindcss\\.com(?:\\/[^\\s"'<>]*)?/gi,base+"/tailwindcss.min.js");
  var isOffice=/id=["']lc-render["']|class=["'][^"']*lc-(?:docx|sheet|pptx|office)/i.test(html);
  var hasTw=/tailwindcss/i.test(html);
  if(!isOffice&&!hasTw&&origin){
    var twTag='<script src="'+base+'/tailwindcss.min.js"></'+'script>';
    html=/<\\/head>/i.test(html)?html.replace(/<\\/head>/i,twTag+"</head>"):(twTag+html);
  }
  return html;
},
__OfflineStaticPreview=(0,${reactVar}.memo)(function({files:__f,fileKey:__fk,previewRef:__pr}){
  var __st=(0,${reactVar}.useState)(0),__rk=__st[0],__setRk=__st[1];
  (0,${reactVar}.useImperativeHandle)(__pr,function(){
    return{getClient:function(){return{dispatch:function(msg){if(msg&&msg.type==="refresh")__setRk(function(v){return v+1;});}};}};
  },[]);
  var __html=(0,${reactVar}.useMemo)(function(){
    var entry=__f["/index.html"]??__f["index.html"]??__f[__fk]??Object.values(__f)[0];
    var raw=typeof entry==="string"?entry:(entry&&typeof entry.code==="string"?entry.code:"");
    return __rewriteOfflineStaticHtml(raw);
  },[__f,__fk]);
  return(0,${jsxVar}.jsx)("iframe",{key:__rk,sandbox:"allow-scripts allow-forms allow-downloads",srcDoc:__html,className:"h-full w-full border-0 bg-white",title:"Artifact Preview"});
})
`.replace(/\n\s*/g, "");

  const idx = src.indexOf(fullMatch);
  const before = src.slice(Math.max(0, idx - 8), idx);
  const inVarList = before.endsWith(",") || /\bvar\s+$/.test(before);
  const helperCode = inVarList ? `${helperDecls},` : `var ${helperDecls};`;

  const patchedComp =
    `${helperCode}` +
    `${compVar}=(0,${reactVar}.memo)(function({files:${filesVar},fileKey:${fileKeyVar},template:${tplVar},sharedProps:${sharedPropsVar},previewRef:${previewRefVar},currentCode:${currentCodeVar},startupConfig:${startupConfigVar}}){` +
    `${memoBody}` +
    `return Object.keys(${mergedFilesVar}).length===0?null:` +
    `${tplVar}==="static"?(0,${jsxVar}.jsx)(__OfflineStaticPreview,{files:${mergedFilesVar},fileKey:${fileKeyVar},previewRef:${previewRefVar}}):` +
    `(0,${jsxVar}.jsx)(${providerVar},{files:{...${mergedFilesVar},...${extraFilesVar}},options:${optionsVar},...${sharedPropsVar},template:${tplVar},children:(0,${jsxVar}.jsx)(${previewCompVar},{showOpenInCodeSandbox:!1,showRefreshButton:!1,tabIndex:0,ref:${previewRefVar}})})});`;

  return src.slice(0, idx) + patchedComp + src.slice(idx + fullMatch.length);
}

/**
 * 补丁 code-editor.<hash>.js：将 Monaco Editor 的 jsDelivr CDN 路径替换为同源内网路径
 */
function patchCodeEditor(src) {
  const monacoCdnRe = /https:\/\/cdn\.jsdelivr\.net\/npm\/monaco-editor@[^"'`]+\/min\/vs/g;
  if (!monacoCdnRe.test(src)) {
    throw new Error(
      "无法在 code-editor 中匹配 Monaco CDN 路径（上游版本可能已变更），已中止以防损坏代码编辑器。",
    );
  }
  const patched = src.replace(monacoCdnRe, "/assets/offline-preview/monaco/vs");
  if (/cdn\.jsdelivr\.net[^\s"'`]*monaco-editor/i.test(patched)) {
    throw new Error(
      "code-editor 补丁后仍残留 monaco-editor 公网 CDN 引用，已中止以防线上白屏。",
    );
  }
  return patched;
}

function writeCheckedBundle(outDir, targetFile, outSrc, label) {
  fs.mkdirSync(outDir, { recursive: true });
  const outJs = path.join(outDir, targetFile);
  const outGz = outJs + ".gz";
  const outBr = outJs + ".br";

  const buf = Buffer.from(outSrc, "utf8");
  fs.writeFileSync(outJs, buf);

  const checkTmp = outJs + ".check.mjs";
  fs.writeFileSync(checkTmp, buf);
  try {
    execFileSync(process.execPath, ["--check", checkTmp], { stdio: "pipe" });
  } catch (err) {
    fs.rmSync(checkTmp, { force: true });
    fs.rmSync(outJs, { force: true });
    console.error(`${label} 语法校验失败:`, err.stderr?.toString() || err.message);
    process.exit(1);
  }
  fs.rmSync(checkTmp, { force: true });

  fs.writeFileSync(outGz, zlib.gzipSync(buf, { level: 9 }));
  fs.writeFileSync(
    outBr,
    zlib.brotliCompressSync(buf, {
      params: { [zlib.constants.BROTLI_PARAM_QUALITY]: 11 },
    }),
  );

  console.log(`已生成 ${label}（已通过 node --check 语法校验）:`);
  console.log(`  - ${outJs} (${(buf.length / 1024).toFixed(2)} KB)`);
  console.log(`  - ${outGz} (${(fs.statSync(outGz).size / 1024).toFixed(2)} KB)`);
  console.log(`  - ${outBr} (${(fs.statSync(outBr).size / 1024).toFixed(2)} KB)`);
}

function main() {
  const args = parseArgs(process.argv);
  const allAssets = fs.readdirSync(args.assetsDir);

  // 1. SandboxArtifactTabs.<hash>.js
  const tabFiles = allAssets.filter((f) => /^SandboxArtifactTabs\.[^.]+\.js$/.test(f));
  if (tabFiles.length !== 1) {
    console.error(`在 ${args.assetsDir} 找到 ${tabFiles.length} 个 SandboxArtifactTabs.*.js 文件:`, tabFiles);
    process.exit(1);
  }
  const tabFile = tabFiles[0];
  const tabOrig = fs.readFileSync(path.join(args.assetsDir, tabFile), "utf8");
  writeCheckedBundle(args.outDir, tabFile, patchSandboxArtifactTabs(tabOrig), "离线静态/Office 预览补丁");

  // 2. code-editor.<hash>.js（若目录存在则同步打补丁）
  const editorFiles = allAssets.filter((f) => /^code-editor\.[^.]+\.js$/.test(f));
  if (editorFiles.length === 1) {
    const editorFile = editorFiles[0];
    const editorOrig = fs.readFileSync(path.join(args.assetsDir, editorFile), "utf8");
    writeCheckedBundle(args.outDir, editorFile, patchCodeEditor(editorOrig), "Monaco 离线代码编辑器补丁");
  } else if (editorFiles.length > 1) {
    console.error(`在 ${args.assetsDir} 找到多个 code-editor.*.js 文件:`, editorFiles);
    process.exit(1);
  } else {
    console.log(`[INFO] 未在 ${args.assetsDir} 发现 code-editor.*.js，跳过 Monaco 补丁`);
  }
}

main();

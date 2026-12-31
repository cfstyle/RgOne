#!/usr/bin/env node
/**
 * OneChat (LibreChat v0.8.9) 纯 HTTP 内网离线静态/Office 预览补丁生成脚本
 *
 * 作用：
 *   1. 从 LibreChat 镜像 /app/client/dist/assets/ 中定位 SandboxArtifactTabs.<hash>.js（仅 ~1.6 KB）；
 *   2. 仅对 template === "static"（覆盖 .xlsx / .csv / .pptx / .docx / HTML / SVG / Markdown / 代码）
 *      短路 SandpackProvider（避免访问外网 sandpack-static-server.codesandbox.io 与强制 HTTPS Service Worker），
 *      改用浏览器原生 <iframe sandbox="allow-scripts allow-forms allow-downloads" srcDoc={...} />（严格不加 allow-same-origin，保持 null 源隔离）；
 *   3. 在写入 srcDoc 前，自动把 DOCX 预览的 jsDelivr（jszip / docx-preview）、<meta> CSP 与 Tailwind CDN
 *      重写为同源内网静态路径 ${window.location.origin}/assets/offline-preview/*；
 *   4. 保留 React 等非 static 模板原有 SandpackProvider 路径不变，并兼容右上角刷新按钮 previewRef；
 *   5. 同步生成 .gz 与 .br 预压缩文件并用 `node --check` 校验语法，供 compose.librechat.yaml 只读挂载覆盖。
 *
 * 在 rwpt 上运行方式（使用容器自带 Node，零外部依赖）:
 *   docker run --rm \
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
 * 匹配 SandboxArtifactTabs.<hash>.js 中的预览 memo 组件 `g`，
 * 动态捕获压缩后的单字母标识符，避免小版本升级时变量名微调导致失效；
 * 若结构发生破坏性变化则立即报错（fail-fast）。
 */
function patchSandboxArtifactTabs(src) {
  if (src.includes("__OfflineStaticPreview")) {
    throw new Error("目标文件似乎已打过离线预览补丁，请始终从原始镜像提取源文件");
  }

  // 捕获 React 变量名（如 `m`）与 jsx-runtime 变量名（如 `h`）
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

  // 注入完全隔离、零外部依赖的静态预览子组件（strict opaque origin，不加 allow-same-origin）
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
  if(origin){
    html=html.replace(/https:\\/\\/cdn\\.jsdelivr\\.net/gi,origin);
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
  const inVarList = idx > 0 && src[idx - 1] === ",";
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

function main() {
  const args = parseArgs(process.argv);

  const files = fs
    .readdirSync(args.assetsDir)
    .filter((f) => /^SandboxArtifactTabs\.[^.]+\.js$/.test(f));
  if (files.length !== 1) {
    console.error(`在 ${args.assetsDir} 找到 ${files.length} 个 SandboxArtifactTabs.*.js 文件:`, files);
    process.exit(1);
  }
  const targetFile = files[0];
  const origPath = path.join(args.assetsDir, targetFile);
  const origSrc = fs.readFileSync(origPath, "utf8");

  const outSrc = patchSandboxArtifactTabs(origSrc);

  fs.mkdirSync(args.outDir, { recursive: true });
  const outJs = path.join(args.outDir, targetFile);
  const outGz = outJs + ".gz";
  const outBr = outJs + ".br";

  const buf = Buffer.from(outSrc, "utf8");
  fs.writeFileSync(outJs, buf);

  // 语法自检（作为 ESM 校验）
  const checkTmp = outJs + ".check.mjs";
  fs.writeFileSync(checkTmp, buf);
  try {
    execFileSync(process.execPath, ["--check", checkTmp], { stdio: "pipe" });
  } catch (err) {
    fs.rmSync(checkTmp, { force: true });
    fs.rmSync(outJs, { force: true });
    console.error("生成的补丁 JS 语法校验失败:", err.stderr?.toString() || err.message);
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

  console.log(`已生成 OneChat 离线静态/Office 预览补丁（已通过 node --check 语法校验）:`);
  console.log(`  - ${outJs} (${(buf.length / 1024).toFixed(2)} KB)`);
  console.log(`  - ${outGz} (${(fs.statSync(outGz).size / 1024).toFixed(2)} KB)`);
  console.log(`  - ${outBr} (${(fs.statSync(outBr).size / 1024).toFixed(2)} KB)`);
  console.log("\n在 compose.librechat.yaml 的 librechat.volumes 中追加以下挂载即可生效:");
  console.log(`      - ./patches/offline-preview/${targetFile}:/app/client/dist/assets/${targetFile}:ro`);
  console.log(`      - ./patches/offline-preview/${targetFile}.gz:/app/client/dist/assets/${targetFile}.gz:ro`);
  console.log(`      - ./patches/offline-preview/${targetFile}.br:/app/client/dist/assets/${targetFile}.br:ro`);
  console.log(`      - ./assets/offline-preview:/app/client/dist/assets/offline-preview:ro`);
}

main();

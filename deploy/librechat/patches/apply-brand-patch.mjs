#!/usr/bin/env node
/**
 * OneChat (LibreChat v0.8.9) index.html 轻量品牌注入脚本
 *
 * 作用：
 *   1. 从 LibreChat 镜像 /app/client/dist/index.html 提取原文件；
 *   2. 将 <title> 与 <meta> 中的独立品牌词 LibreChat 替换为 OneChat（避免首屏闪现旧标题，保留 URL/路径标识符）；
 *   3. 在 </head> 前幂等注入 /assets/onechat-brand.css 与 /assets/onechat-brand.js；
 *   4. 输出 index.html、index.html.gz、index.html.br 到 --out-dir。
 *
 * 用法（保持 --user "$(id -u):$(id -g)" 防止宿主目录权限被 root 锁定）:
 *   docker run --rm --user "$(id -u):$(id -g)" \
 *     -v /home/projects/librechat/patches:/work \
 *     --entrypoint node \
 *     ghcr.io/librechat-ai/librechat:v0.8.9 \
 *     /work/apply-brand-patch.mjs \
 *     --out-dir /work/brand
 */

import fs from "fs";
import path from "path";
import zlib from "zlib";

const BRAND_RE = /(?<![a-zA-Z0-9._/-])LibreChat(?![a-zA-Z0-9._/-])/g;
const INJECT_CSS = '<link rel="stylesheet" href="/assets/onechat-brand.css">';
const INJECT_JS = '<script defer src="/assets/onechat-brand.js"></script>';

function parseArgs(argv) {
  const args = {
    distDir: "/app/client/dist",
    outDir: "/work/brand",
  };
  for (let i = 2; i < argv.length; i++) {
    if (argv[i] === "--dist-dir") args.distDir = argv[++i];
    else if (argv[i] === "--out-dir") args.outDir = argv[++i];
  }
  return args;
}

export function patchIndexHtml(rawHtml) {
  if (!/<\/head>/i.test(rawHtml)) {
    throw new Error("无法在 index.html 中找到 </head> 锚点，已中止。");
  }

  // 1. 仅清洗 <title>...</title> 与 <meta ...> 中的独立 LibreChat 品牌词
  let html = rawHtml.replace(/<title\b[^>]*>([\s\S]*?)<\/title>/gi, (m, inner) => {
    return m.replace(inner, inner.replace(BRAND_RE, "OneChat"));
  });
  html = html.replace(/<meta\b[^>]*>/gi, (tag) => {
    return tag.replace(/\bcontent=(["'])([\s\S]*?)\1/gi, (_cm, q, val) => {
      return `content=${q}${val.replace(BRAND_RE, "OneChat")}${q}`;
    });
  });

  // 2. 在 </head> 前幂等注入品牌 CSS / JS
  const snippets = [];
  if (!html.includes("/assets/onechat-brand.css")) snippets.push(INJECT_CSS);
  if (!html.includes("/assets/onechat-brand.js")) snippets.push(INJECT_JS);
  if (snippets.length > 0) {
    html = html.replace(/<\/head>/i, `${snippets.join("")}</head>`);
  }

  return html;
}

function main() {
  const args = parseArgs(process.argv);
  const srcPath = path.join(args.distDir, "index.html");
  if (!fs.existsSync(srcPath)) {
    console.error(`找不到源 index.html: ${srcPath}`);
    process.exit(1);
  }
  const origHtml = fs.readFileSync(srcPath, "utf8");
  const patchedHtml = patchIndexHtml(origHtml);

  fs.mkdirSync(args.outDir, { recursive: true });
  const outHtml = path.join(args.outDir, "index.html");
  const outGz = outHtml + ".gz";
  const outBr = outHtml + ".br";

  const buf = Buffer.from(patchedHtml, "utf8");
  fs.writeFileSync(outHtml, buf);
  fs.writeFileSync(outGz, zlib.gzipSync(buf, { level: 9 }));
  fs.writeFileSync(
    outBr,
    zlib.brotliCompressSync(buf, {
      params: { [zlib.constants.BROTLI_PARAM_QUALITY]: 11 },
    }),
  );

  console.log("已生成 OneChat index.html 品牌注入三件套:");
  console.log(`  - ${outHtml} (${(buf.length / 1024).toFixed(2)} KB)`);
  console.log(`  - ${outGz} (${(fs.statSync(outGz).size / 1024).toFixed(2)} KB)`);
  console.log(`  - ${outBr} (${(fs.statSync(outBr).size / 1024).toFixed(2)} KB)`);
}

if (process.argv[1] && path.resolve(process.argv[1]) === path.resolve(new URL(import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, "$1"))) {
  main();
}

#!/usr/bin/env node
/**
 * 将 zh-Hans-overrides.json 合并进 LibreChat 容器原生 locale-zh-Hans.<hash>.js，
 * 并同步生成 .gz 与 .br 预压缩文件，供 compose.librechat.yaml 只读挂载覆盖。
 *
 * 在 rwpt 上运行方式（使用容器自带 Node，零外部依赖）:
 *   docker run --rm \
 *     -v /home/projects/librechat/patches:/work \
 *     --entrypoint node \
 *     ghcr.io/librechat-ai/librechat:v0.8.9 \
 *     /work/apply-zh-locale-patch.mjs \
 *     --overrides /work/zh-Hans-overrides.json \
 *     --out-dir /work/locale
 */

import fs from "fs";
import path from "path";
import zlib from "zlib";
import { pathToFileURL } from "url";

function parseArgs(argv) {
  const args = {
    assetsDir: "/app/client/dist/assets",
    overrides: "",
    outDir: "/work/locale",
  };
  for (let i = 2; i < argv.length; i++) {
    if (argv[i] === "--assets-dir") args.assetsDir = argv[++i];
    else if (argv[i] === "--overrides") args.overrides = argv[++i];
    else if (argv[i] === "--out-dir") args.outDir = argv[++i];
  }
  if (!args.overrides) {
    console.error("缺少 --overrides <zh-Hans-overrides.json> 参数");
    process.exit(1);
  }
  return args;
}

async function main() {
  const args = parseArgs(process.argv);

  const localeFiles = fs
    .readdirSync(args.assetsDir)
    .filter((f) => /^locale-zh-Hans\.[^.]+\.js$/.test(f));
  if (localeFiles.length !== 1) {
    console.error(`在 ${args.assetsDir} 找到 ${localeFiles.length} 个 locale-zh-Hans.*.js 文件:`, localeFiles);
    process.exit(1);
  }
  const localeFile = localeFiles[0];
  const origPath = path.join(args.assetsDir, localeFile);
  const origSrc = fs.readFileSync(origPath, "utf8");

  // 保留原文件的 rolldown-runtime import 路径（随 LibreChat 版本自动适配）
  const importMatch = origSrc.match(/^import\{r as ([A-Za-z0-9_$]+)\}from"(\.\/rolldown-runtime\.[^"]+\.js)";/);
  if (!importMatch) {
    console.error("无法识别原 locale 文件的 rolldown-runtime 导入头:", origSrc.slice(0, 160));
    process.exit(1);
  }
  const helperVar = importMatch[1];
  const runtimePath = importMatch[2];

  const zhMod = await import(pathToFileURL(origPath).href);
  const baseObj = Object.assign({}, zhMod.t?.default || zhMod.t || {});
  const overrides = JSON.parse(fs.readFileSync(args.overrides, "utf8"));

  // 合并：原生已有翻译保留，缺失 key 用 overrides 补全（不覆盖「运行代码」等原生已有项）
  let added = 0;
  for (const [k, v] of Object.entries(overrides)) {
    if (typeof v === "string" && v.trim() && !(k in baseObj)) {
      baseObj[k] = v;
      added++;
    }
  }

  // 全局品牌脱敏：将原生与补全词条中的独立 LibreChat 统一替换为 OneChat（保留 URL/路径/命令行标识）
  const brandRe = /(?<![a-zA-Z0-9._/-])LibreChat(?![a-zA-Z0-9._/-])/g;
  let brandReplaced = 0;
  for (const [k, v] of Object.entries(baseObj)) {
    if (typeof v === "string" && v.includes("LibreChat")) {
      const next = v.replace(brandRe, "OneChat");
      if (next !== v) {
        baseObj[k] = next;
        brandReplaced++;
      }
    }
  }
  console.log(`品牌脱敏: 已将 ${brandReplaced} 条词条中的独立 LibreChat 替换为 OneChat`);

  // 生成与 Rolldown 100% 兼容的 ES 模块
  const dataJson = JSON.stringify(baseObj);
  const outSrc =
    `import{r as ${helperVar}}from"${runtimePath}";` +
    `const __d=${dataJson};` +
    `const __e={};for(const __k of Object.keys(__d)){__e[__k]=()=>__d[__k];}` +
    `__e.default=()=>__d;` +
    `var te=${helperVar}(__e);export{te as t};\n`;

  fs.mkdirSync(args.outDir, { recursive: true });
  const outJs = path.join(args.outDir, localeFile);
  const outGz = outJs + ".gz";
  const outBr = outJs + ".br";

  const buf = Buffer.from(outSrc, "utf8");
  fs.writeFileSync(outJs, buf);
  fs.writeFileSync(outGz, zlib.gzipSync(buf, { level: 9 }));
  fs.writeFileSync(
    outBr,
    zlib.brotliCompressSync(buf, {
      params: { [zlib.constants.BROTLI_PARAM_QUALITY]: 11 },
    }),
  );

  console.log(`已生成汉化补丁（原生 ${Object.keys(baseObj).length - added} 条 + 补全 ${added} 条 = ${Object.keys(baseObj).length} 条）:`);
  console.log(`  - ${outJs} (${(buf.length / 1024).toFixed(1)} KB)`);
  console.log(`  - ${outGz} (${(fs.statSync(outGz).size / 1024).toFixed(1)} KB)`);
  console.log(`  - ${outBr} (${(fs.statSync(outBr).size / 1024).toFixed(1)} KB)`);
  console.log("\n在 compose.librechat.yaml 的 librechat.volumes 中追加以下 3 行即可生效:");
  console.log(`      - ./patches/locale/${localeFile}:/app/client/dist/assets/${localeFile}:ro`);
  console.log(`      - ./patches/locale/${localeFile}.gz:/app/client/dist/assets/${localeFile}.gz:ro`);
  console.log(`      - ./patches/locale/${localeFile}.br:/app/client/dist/assets/${localeFile}.br:ro`);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});

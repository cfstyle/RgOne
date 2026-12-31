#!/usr/bin/env node
/**
 * apply-brand-patch.mjs 与品牌正则脱敏最小单元测试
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
const brandScript = path.join(__dirname, "apply-brand-patch.mjs");
const localeScript = path.join(__dirname, "apply-zh-locale-patch.mjs");

const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), "lc-brand-test-"));
const distDir = path.join(tmpRoot, "dist");
const outDir = path.join(tmpRoot, "brand");
fs.mkdirSync(distDir, { recursive: true });

try {
  // 1. index.html 品牌替换 + 幂等注入 + .gz/.br 解压一致
  const sampleHtml = [
    "<!doctype html><html><head>",
    '<meta charset="utf-8">',
    "<title>LibreChat</title>",
    '<meta name="description" content="LibreChat - AI Chat Platform">',
    '<meta property="og:url" content="https://librechat.ai/docs">',
    '<meta name="app-ref" content="LibreChat/config.yaml">',
    "</head><body><div id=\"root\"></div></body></html>",
  ].join("\n");
  fs.writeFileSync(path.join(distDir, "index.html"), sampleHtml, "utf8");

  const r1 = spawnSync(
    process.execPath,
    [brandScript, "--dist-dir", distDir, "--out-dir", outDir],
    { encoding: "utf8" },
  );
  assert.equal(r1.status, 0, `apply-brand-patch 失败: ${r1.stderr}`);

  const outHtml = path.join(outDir, "index.html");
  const buf = fs.readFileSync(outHtml);
  const text = buf.toString("utf8");
  assert.ok(text.includes("<title>OneChat</title>"), "<title> 未替换");
  assert.ok(text.includes('content="OneChat - AI Chat Platform"'), "<meta description> 未替换");
  assert.ok(text.includes("https://librechat.ai/docs"), "误替换了 URL 域名");
  assert.ok(text.includes("LibreChat/config.yaml"), "误替换了路径标识符");
  assert.equal((text.match(/onechat-brand\.css/g) || []).length, 1, "CSS 未注入或重复注入");
  assert.equal((text.match(/onechat-brand\.js/g) || []).length, 1, "JS 未注入或重复注入");
  assert.deepEqual(zlib.gunzipSync(fs.readFileSync(outHtml + ".gz")), buf, ".gz 解压不一致");
  assert.deepEqual(zlib.brotliDecompressSync(fs.readFileSync(outHtml + ".br")), buf, ".br 解压不一致");

  // 2. 再次执行幂等（不重复插入 link/script）
  const dist2 = path.join(tmpRoot, "dist2");
  const out2 = path.join(tmpRoot, "brand2");
  fs.mkdirSync(dist2, { recursive: true });
  fs.writeFileSync(path.join(dist2, "index.html"), text, "utf8");
  const r2 = spawnSync(process.execPath, [brandScript, "--dist-dir", dist2, "--out-dir", out2], { encoding: "utf8" });
  assert.equal(r2.status, 0, `幂等执行失败: ${r2.stderr}`);
  const text2 = fs.readFileSync(path.join(out2, "index.html"), "utf8");
  assert.equal((text2.match(/onechat-brand\.css/g) || []).length, 1, "幂等执行重复注入 CSS");
  assert.equal((text2.match(/onechat-brand\.js/g) || []).length, 1, "幂等执行重复注入 JS");

  // 3. apply-zh-locale-patch.mjs 全局品牌脱敏断言（包括原生键）
  const assetsDir = path.join(tmpRoot, "assets");
  const localeOut = path.join(tmpRoot, "locale");
  fs.mkdirSync(assetsDir, { recursive: true });
  const mockLocale =
    'import{r as t}from"./rolldown-runtime.abc.js";' +
    'const __d={native_mcp_warn:"自定义连接器未经 LibreChat 验证",native_url:"详情见 https://docs.librechat.ai/start",native_path:"请检查 LibreChat/librechat.yaml",native_run:"运行代码"};' +
    'const __e={};for(const __k of Object.keys(__d)){__e[__k]=()=>__d[__k];}__e.default=()=>__d;' +
    "var te=t(__e);export{te as t};\n";
  fs.writeFileSync(path.join(assetsDir, "rolldown-runtime.abc.js"), "export function r(m){return {default:Object.fromEntries(Object.entries(m).filter(([k])=>k!=='default').map(([k,fn])=>[k,fn()]))};}\n", "utf8");
  fs.writeFileSync(path.join(assetsDir, "locale-zh-Hans.CCnQkXVm.js"), mockLocale, "utf8");
  const overridesPath = path.join(tmpRoot, "overrides.json");
  fs.writeFileSync(overridesPath, JSON.stringify({ added_key: "欢迎使用 LibreChat 助手", native_run: "不应覆盖运行代码" }), "utf8");

  const rl = spawnSync(
    process.execPath,
    [localeScript, "--assets-dir", assetsDir, "--overrides", overridesPath, "--out-dir", localeOut],
    { encoding: "utf8" },
  );
  assert.equal(rl.status, 0, `apply-zh-locale-patch 失败: ${rl.stderr}`);
  const mergedText = fs.readFileSync(path.join(localeOut, "locale-zh-Hans.CCnQkXVm.js"), "utf8");
  assert.ok(mergedText.includes("自定义连接器未经 OneChat 验证"), "原生键 LibreChat 未脱敏");
  assert.ok(mergedText.includes("欢迎使用 OneChat 助手"), "补全键 LibreChat 未脱敏");
  assert.ok(mergedText.includes("https://docs.librechat.ai/start"), "误替换了 URL 中的 librechat");
  assert.ok(mergedText.includes("LibreChat/librechat.yaml"), "误替换了路径中的 LibreChat");
  assert.ok(mergedText.includes('"native_run":"运行代码"'), "原生「运行代码」被意外覆盖");

  // 4. 缺少 </head> 应 fail-fast
  const badDist = path.join(tmpRoot, "bad-dist");
  fs.mkdirSync(badDist, { recursive: true });
  fs.writeFileSync(path.join(badDist, "index.html"), "<html><body>broken</body></html>", "utf8");
  const rBad = spawnSync(process.execPath, [brandScript, "--dist-dir", badDist, "--out-dir", path.join(tmpRoot, "bad-out")], { encoding: "utf8" });
  assert.notEqual(rBad.status, 0, "缺少 </head> 应 fail-fast");

  // 5. v3 四季 + 全套传统节日 + 12·8 行庆 + ?theme= 覆盖开关引擎断言
  const brandJsPath = path.join(__dirname, "..", "assets", "onechat-brand.js");
  const brandJsCode = fs.readFileSync(brandJsPath, "utf8");
  const sandbox = {};
  vm.runInNewContext(brandJsCode, sandbox);
  const { resolveTheme, getAvatarUrl } = sandbox.__OneChatThemeEngine;
  assert.equal(typeof resolveTheme, "function", "缺少 __OneChatThemeEngine.resolveTheme");

  const at = (y, m, d, q = "") => resolveTheme(new Date(y, m - 1, d, 12, 0, 0), q);

  // 四季兜底
  assert.equal(at(2026, 4, 20).id, "spring");
  assert.equal(at(2026, 7, 15).id, "summer");
  assert.equal(at(2026, 11, 15).id, "autumn");
  assert.equal(at(2026, 1, 20).id, "winter");

  // T-7 提前预热 & T+4 节后延续：2026 春节 2/17（除夕 2/16，前7天 2/9）
  assert.equal(at(2026, 2, 8).id, "winter", "春节 T-8 之前应仍为冬");
  assert.equal(at(2026, 2, 9).id, "cny", "春节除夕前7天应进入 cny");
  assert.equal(at(2026, 2, 26).id, "cny", "正月初十应仍为 cny");
  assert.equal(at(2026, 2, 27).id, "lantern", "正月十一应衔接 lantern");
  assert.equal(at(2026, 3, 6).id, "lantern", "正月十八应仍为 lantern");
  assert.equal(at(2026, 3, 7).id, "spring", "正月十九应回到春");

  // 端午 T-7 / T+4：2026 端午 6/19
  assert.equal(at(2026, 6, 12).id, "dragonboat");
  assert.equal(at(2026, 6, 23).id, "dragonboat");
  assert.equal(at(2026, 6, 24).id, "summer");

  // 圣诞 / 元旦重叠规则：12/24-12/26 归圣诞，12/27-1/5 归元旦
  assert.equal(at(2026, 12, 18).id, "christmas");
  assert.equal(at(2026, 12, 24).id, "christmas");
  assert.equal(at(2026, 12, 26).id, "christmas");
  assert.equal(at(2026, 12, 27).id, "newyear");
  assert.equal(at(2027, 1, 5).id, "newyear");
  assert.equal(at(2027, 1, 6).id, "winter");

  // 中秋 / 国庆重叠按离正日子更近者优先（2028 中秋 10/3 vs 国庆 10/1）
  assert.equal(at(2028, 10, 1).id, "national");
  assert.equal(at(2028, 10, 3).id, "midautumn");
  assert.equal(at(2028, 10, 8).id, "national");

  // 12·8 如皋农商银行改制行庆动态周年计算 + 12·13 国家公祭日变灰（严格仅当天）
  const ann2026 = at(2026, 12, 8);
  assert.equal(ann2026.id, "anniversary");
  assert.ok(ann2026.subtitle.includes("改制成立 16 周年"), `2026 周年文案不符: ${ann2026.subtitle}`);
  assert.ok(at(2027, 12, 1).subtitle.includes("改制成立 17 周年"), "2027 行庆预热周年不符");
  assert.equal(at(2026, 12, 12).id, "anniversary");
  const mem2026 = at(2026, 12, 13);
  assert.equal(mem2026.id, "memorial");
  assert.equal(mem2026.wave, "none");
  assert.equal(mem2026.ornament, "");
  assert.equal(mem2026.particle, "none");
  assert.equal(mem2026.subtitle, "国家公祭日 · 铭记历史，珍爱和平");
  assert.equal(at(2026, 12, 14).id, "winter");

  // Step 4: 元旦复用红灯笼
  assert.equal(at(2027, 1, 1).ornament, "cny", "元旦应复用红灯笼 ornaments/cny.png");

  // Step 4: 12 生肖春节与元宵自动轮换（2026 马 / 2027 羊 / 2028 猴）
  const cny2026 = at(2026, 2, 17);
  assert.equal(cny2026.zodiac, "horse");
  assert.equal(cny2026.pack, "cny/horse");
  assert.equal(cny2026.ornament, "zodiac/horse");
  assert.equal(getAvatarUrl(cny2026, "fast"), "/assets/themes/avatars/cny/horse/fast.png");

  const cny2027Pre = at(2027, 1, 30); // 2027 春节 2/6，除夕 2/5，前 7 天 1/29
  assert.equal(cny2027Pre.id, "cny");
  assert.equal(cny2027Pre.zodiac, "goat");
  assert.equal(getAvatarUrl(cny2027Pre, "think"), "/assets/themes/avatars/cny/goat/think.png");
  assert.equal(cny2027Pre.ornament, "zodiac/goat");

  const lantern2027 = at(2027, 2, 17); // 正月十二
  assert.equal(lantern2027.id, "lantern");
  assert.equal(lantern2027.pack, "cny/goat");
  assert.equal(lantern2027.ornament, "cny", "元宵挂件应为红灯笼");

  const cny2028 = at(2028, 1, 26);
  assert.equal(cny2028.zodiac, "monkey");
  assert.equal(cny2028.pack, "cny/monkey");
  assert.equal(cny2028.ornament, "zodiac/monkey");

  // ?theme= / ?zodiac= 覆盖与 off / memorial 关闭
  const forcedDragon = at(2026, 7, 15, "?theme=cny&zodiac=dragon");
  assert.equal(forcedDragon.id, "cny");
  assert.equal(forcedDragon.zodiac, "dragon");
  assert.equal(forcedDragon.pack, "cny/dragon");
  assert.equal(forcedDragon.ornament, "zodiac/dragon");
  assert.equal(getAvatarUrl(forcedDragon, "think"), "/assets/themes/avatars/cny/dragon/think.png");
  assert.equal(at(2026, 7, 15, "?theme=memorial").id, "memorial");
  const offTheme = at(2026, 12, 8, "?theme=off");
  assert.equal(offTheme.id, "off");
  assert.equal(getAvatarUrl(offTheme, "fast"), "/assets/onechat-fast.png");

  // Fix 3 回归：React Router 重定向抹掉 location.search 后，锁定预览参数仍稳定生效，且支持 hash 兜底
  const { hasPreviewParam, extractPreviewSearch } = sandbox.__OneChatThemeEngine;
  assert.equal(hasPreviewParam("?theme=cny&zodiac=goat"), true);
  assert.equal(hasPreviewParam("?foo=bar"), false);
  assert.equal(extractPreviewSearch({ search: "", hash: "#theme=cny&zodiac=goat" }), "?theme=cny&zodiac=goat");
  const initialLocked = extractPreviewSearch({ search: "?theme=cny&zodiac=goat", hash: "" });
  assert.equal(initialLocked, "?theme=cny&zodiac=goat");
  // 模拟下一帧 Router navigate('/c/new', { replace: true }) 抹掉 search
  const afterRedirect = extractPreviewSearch({ search: "", hash: "" }) || initialLocked;
  assert.equal(resolveTheme(new Date(2026, 11, 31, 12, 0, 0), afterRedirect).id, "cny");
  assert.equal(resolveTheme(new Date(2026, 11, 31, 12, 0, 0), afterRedirect).zodiac, "goat");

  // Fix 1 & Fix 2 & Fix 4 & Fix 5 关键代码契约断言
  assert.ok(brandJsCode.includes("img.dataset.ocFallback = \"\""), "Fix 1: 缺少原始 src 切换解除 fallback 锁逻辑");
  assert.ok(brandJsCode.includes("isExcludedModeContainer"), "Fix 1: 缺少排除侧边栏/弹层守卫");
  assert.ok(brandJsCode.includes("characterData: true"), "Fix 1: MutationObserver 缺少 characterData 监听");
  assert.ok(brandJsCode.includes("borderTopLeftRadius"), "Fix 2: 缺少 computed border-radius 识别输入框");
  assert.ok(brandJsCode.includes("oc-native-welcome-hidden"), "Fix 4: 缺少原生欢迎语隐藏逻辑");
  const brandCss = fs.readFileSync(path.join(__dirname, "..", "assets", "onechat-brand.css"), "utf8");
  assert.ok(brandCss.includes("height: 48px;"), "Fix 5: 缺少 48px 顶栏对齐高度");
  assert.ok(brandCss.includes("z-index: 15;"), "Fix 2: 挂件 z-index 未提升");

  console.log("ALL BRAND, LOCALE WASH, V3 THEME & HOTFIX 1-5 TESTS PASSED (7/7 assertion groups)");
} finally {
  fs.rmSync(tmpRoot, { recursive: true, force: true });
}

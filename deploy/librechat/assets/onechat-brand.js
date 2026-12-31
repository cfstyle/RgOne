(function (root) {
  "use strict";

  // 2026–2030 精确公历节日基准表（零外部农历库依赖）
  // 字段：cny=春节初一, qingming=清明, dragonboat=端午, qixi=七夕, midautumn=中秋, chongyang=重阳
  var LUNAR_TABLE = {
    2026: { cny: "02-17", qingming: "04-04", dragonboat: "06-19", qixi: "08-19", midautumn: "09-25", chongyang: "10-18" },
    2027: { cny: "02-06", qingming: "04-04", dragonboat: "06-09", qixi: "08-08", midautumn: "09-15", chongyang: "11-06" },
    2028: { cny: "01-26", qingming: "04-04", dragonboat: "05-28", qixi: "08-26", midautumn: "10-03", chongyang: "10-26" },
    2029: { cny: "02-13", qingming: "04-04", dragonboat: "06-16", qixi: "08-16", midautumn: "09-22", chongyang: "10-16" },
    2030: { cny: "02-03", qingming: "04-05", dragonboat: "06-05", qixi: "08-05", midautumn: "09-12", chongyang: "10-25" },
  };

  var DAY_MS = 86400000;
  var ZODIAC_LIST = ["rat", "ox", "tiger", "rabbit", "dragon", "snake", "horse", "goat", "monkey", "rooster", "dog", "pig"];

  function zodiacForLunarYear(lunarYear) {
    return ZODIAC_LIST[(((lunarYear - 4) % 12) + 12) % 12];
  }

  function toUtcDay(year, month, day) {
    return Date.UTC(year, month - 1, day);
  }

  function parseMmDd(year, mmdd) {
    var parts = mmdd.split("-");
    return toUtcDay(year, parseInt(parts[0], 10), parseInt(parts[1], 10));
  }

  function diffDays(aUtc, bUtc) {
    return Math.round((aUtc - bUtc) / DAY_MS);
  }

  var THEME_META = {
    spring: {
      id: "spring", label: "春日", pack: "spring", ornament: "spring",
      wave: "spring", particle: "petal",
      greeting: "春风十里，愿你今天工作顺意",
      greetings: [
        "春风十里，愿你今天工作顺意",
        "春和景明，手头事务顺心顺手",
        "草长莺飞，愿今天收获满满",
        "春光正好，一起轻快推进工作",
      ],
      subtitle: "春光正好 · 如意与如心陪你轻快办公",
    },
    summer: {
      id: "summer", label: "清夏", pack: "summer", ornament: "summer",
      wave: "summer", particle: "none",
      greeting: "晴夏安好，高效处理每一项工作",
      greetings: [
        "晴夏安好，高效处理每一项工作",
        "清风拂暑，愿你今天思路清朗",
        "盛夏向阳，复杂任务交给我来分担",
        "夏日清宁，工作顺遂好心情",
      ],
      subtitle: "清风微凉 · 有问题随时问 OneChat",
    },
    autumn: {
      id: "autumn", label: "金秋", pack: "autumn", ornament: "autumn",
      wave: "autumn", particle: "leaf",
      greeting: "金秋硕果，祝你诸事顺遂",
      greetings: [
        "金秋硕果，祝你诸事顺遂",
        "秋高气爽，今天也稳步推进每一项工作",
        "丹桂飘香，愿灵感与效率常伴",
        "金风玉露，愿手头事务圆满收官",
      ],
      subtitle: "天高气爽 · 沉淀收获与灵感",
    },
    winter: {
      id: "winter", label: "暖冬", pack: "winter", ornament: "winter",
      wave: "winter", particle: "snow",
      greeting: "寒冬添暖，愿你平安顺遂",
      greetings: [
        "寒冬添暖，愿你平安顺遂",
        "冬日暖阳，今天也顺顺利利",
        "岁寒暖意，手头工作稳步推进",
        "天冷添衣，繁杂事务交给我来分担",
      ],
      subtitle: "冬日暖伴 · 如意与如心常在左右",
    },
    newyear: {
      id: "newyear", label: "元旦", pack: "winter", ornament: "cny",
      wave: "winter", particle: "spark",
      greeting: "元旦快乐，新年万事胜意",
      greetings: [
        "元旦快乐，新年万事胜意",
        "新年快乐，愿新岁平安喜乐、顺遂常伴",
        "一元复始，祝新的一年步履生风",
      ],
      preGreetings: [
        "岁末辞旧，距离元旦还有 {d} 天",
        "岁序更替，喜迎新年",
        "年终收官顺遂，静候新岁启封",
      ],
      eveGreeting: "辞旧迎新，明天就是元旦啦",
      subtitle: "一元复始 · 新岁启封，共赴新程",
      preSubtitle: "岁末辞旧 · 喜迎新年，静候新岁启封",
    },
    cny: {
      id: "cny", label: "春节", pack: "cny", ornament: "cny",
      wave: "gold", particle: "spark",
      greeting: "新春大吉，阖家安康，万事如意",
      greetings: [
        "新春大吉，阖家安康，万事如意",
        "春节快乐，愿新年福暖四季、顺遂安康",
        "祥瑞迎春，祝新岁诸事顺心、大展宏图",
      ],
      preGreetings: [
        "年味渐浓，距离春节还有 {d} 天",
        "岁末迎祥，喜迎新春",
        "归心向暖，岁末工作顺遂收官",
      ],
      eveGreeting: "明天就是大年初一，岁末诸事顺遂",
      subtitle: "祥瑞迎春 · 愿新年福暖四季、顺遂安康",
      preSubtitle: "年味渐浓 · 辞旧迎新，共盼团圆",
    },
    lantern: {
      id: "lantern", label: "元宵", pack: "cny", ornament: "cny",
      wave: "gold", particle: "spark",
      greeting: "元宵喜乐，月圆人圆事事圆",
      greetings: [
        "元宵喜乐，月圆人圆事事圆",
        "上元安康，愿灯火可亲、岁岁团圆",
      ],
      preGreetings: [
        "花灯初上，距离元宵还有 {d} 天",
        "新春余韵浓，喜迎上元佳节",
      ],
      eveGreeting: "花灯已亮，明天就是元宵节啦",
      subtitle: "灯火可亲 · 岁岁团圆，喜乐安宁",
      preSubtitle: "花灯初上 · 喜迎元宵，岁岁安宁",
    },
    qingming: {
      id: "qingming", label: "清明", pack: "spring", ornament: "spring",
      wave: "spring", particle: "petal",
      greeting: "清明时节，芳华向暖，顺颂春祺",
      greetings: [
        "清明时节，芳华向暖，顺颂春祺",
        "春和景明，愿心境清朗、诸事安好",
      ],
      preGreetings: [
        "仲春向暖，清明将至，顺颂春祺",
        "春雨润物，愿今天平和顺遂",
      ],
      eveGreeting: "春风微拂，明天就是清明节气",
      subtitle: "草长莺飞 · 细雨润春，平和致远",
    },
    dragonboat: {
      id: "dragonboat", label: "端午", pack: "summer", ornament: "dragonboat",
      wave: "summer", particle: "none",
      greeting: "端午安康，岁岁平安顺意",
      greetings: [
        "端午安康，岁岁平安顺意",
        "粽香传情，祝你顺风顺水、安康常伴",
      ],
      preGreetings: [
        "粽叶飘香，距离端午还有 {d} 天",
        "仲夏将至，喜迎端午佳节",
      ],
      eveGreeting: "粽香渐浓，明天就是端午啦",
      subtitle: "粽香悠长 · 愿你顺风顺水、安康常伴",
      preSubtitle: "艾草清香 · 喜迎端午，岁岁安康",
    },
    qixi: {
      id: "qixi", label: "七夕", pack: "summer", ornament: "qixi",
      wave: "summer", particle: "spark",
      greeting: "七夕喜乐，星河顺遂",
      greetings: [
        "七夕喜乐，星河顺遂",
        "清风星河，愿生活温柔明亮",
      ],
      preGreetings: [
        "秋风微凉，距离七夕还有 {d} 天",
        "星河渐明，愿日常温柔顺遂",
      ],
      eveGreeting: "清风朗月，明天就是七夕啦",
      subtitle: "清风星河 · 愿生活温柔明亮",
    },
    midautumn: {
      id: "midautumn", label: "中秋", pack: "autumn", ornament: "midautumn",
      wave: "autumn", particle: "leaf",
      greeting: "中秋快乐，花好月圆人团圆",
      greetings: [
        "中秋快乐，花好月圆人团圆",
        "月满金秋，祝阖家团圆、顺心如意",
      ],
      preGreetings: [
        "丹桂飘香，距离中秋还有 {d} 天",
        "秋意渐浓，喜迎中秋佳节",
      ],
      eveGreeting: "明月渐圆，明天就是中秋啦",
      subtitle: "皓月千里 · 愿团圆与美满常相伴",
      preSubtitle: "秋风送爽 · 桂香渐浓，共盼团圆",
    },
    national: {
      id: "national", label: "国庆", pack: "autumn", ornament: "national",
      wave: "gold", particle: "spark",
      greeting: "国庆快乐，山河锦绣，家国安泰",
      greetings: [
        "国庆快乐，山河锦绣，家国安泰",
        "盛世华章，祝祖国繁荣昌盛、假期愉快",
      ],
      preGreetings: [
        "金秋迎华诞，距离国庆还有 {d} 天",
        "盛世金秋，喜迎国庆佳节",
      ],
      eveGreeting: "金秋欢歌，明天就是国庆节啦",
      subtitle: "盛世华章 · 同贺佳节，向光而行",
      preSubtitle: "金秋送爽 · 喜迎华诞，向光而行",
    },
    chongyang: {
      id: "chongyang", label: "重阳", pack: "autumn", ornament: "autumn",
      wave: "autumn", particle: "leaf",
      greeting: "重阳安康，岁岁秋安",
      greetings: [
        "重阳安康，岁岁秋安",
        "金秋登高，敬颂秋祺、福寿绵长",
      ],
      preGreetings: [
        "秋意正浓，距离重阳还有 {d} 天",
        "金秋登高时节将至，敬颂秋祺",
      ],
      eveGreeting: "菊香满秋，明天就是重阳节啦",
      subtitle: "金秋登高 · 敬颂秋祺，福寿绵长",
    },
    anniversary: {
      id: "anniversary", label: "行庆", pack: "anniversary", ornament: "anniversary",
      wave: "anniversary", particle: "spark",
      greeting: "热烈庆祝如皋农商银行改制行庆",
      subtitle: "改制成立 16 周年 · 初心如磐，向新而行",
    },
    christmas: {
      id: "christmas", label: "圣诞", pack: "winter", ornament: "christmas",
      wave: "winter", particle: "snow",
      greeting: "圣诞快乐，冬日喜乐平安",
      greetings: [
        "圣诞快乐，冬日喜乐平安",
        "星光铃响，愿温暖与好运如约而至",
      ],
      preGreetings: [
        "冬日暖灯亮起，距离圣诞还有 {d} 天",
        "岁末暖冬，愿工作与生活皆顺意",
      ],
      eveGreeting: "平安夜安好，愿温暖与好运常伴",
      subtitle: "星光铃响 · 愿温暖与好运如约而至",
      preSubtitle: "冬日暖意 · 星光渐亮，顺遂常伴",
    },
    memorial: {
      id: "memorial", label: "公祭日", pack: "winter", ornament: "",
      wave: "none", particle: "none",
      greeting: "国家公祭日",
      subtitle: "国家公祭日 · 铭记历史，珍爱和平",
    },
    off: {
      id: "off", label: "关闭", pack: "default", ornament: "",
      wave: "none", particle: "none",
      greeting: "", subtitle: "",
    },
  };

  function getSeasonId(month) {
    if (month >= 3 && month <= 5) return "spring";
    if (month >= 6 && month <= 8) return "summer";
    if (month >= 9 && month <= 11) return "autumn";
    return "winter";
  }

  function getSalutation(hour) {
    if (hour >= 5 && hour < 11) return "早上好";
    if (hour >= 11 && hour < 14) return "中午好";
    if (hour >= 14 && hour < 18) return "下午好";
    if (hour >= 18 && hour < 23) return "晚上好";
    return "夜深了";
  }

  function buildThemeResult(id, year, forcedZodiac, matchedLunarYear, daysUntil) {
    var base = THEME_META[id] || THEME_META.winter;
    var du = typeof daysUntil === "number" && daysUntil > 0 ? daysUntil : 0;
    var isPre = du > 0;
    var pool = [];
    if (isPre) {
      if (du === 1 && base.eveGreeting) {
        pool = [base.eveGreeting];
      } else if (base.preGreetings && base.preGreetings.length > 0) {
        for (var p = 0; p < base.preGreetings.length; p++) {
          pool.push(base.preGreetings[p].replace(/\{d\}/g, String(du)));
        }
      }
    }
    if (pool.length === 0) {
      pool = base.greetings && base.greetings.length > 0 ? base.greetings.slice() : [base.greeting];
    }
    var res = {
      id: base.id,
      label: base.label,
      pack: base.pack,
      ornament: base.ornament,
      wave: base.wave,
      particle: base.particle,
      greeting: pool[0] || base.greeting,
      greetings: pool,
      subtitle: (isPre && base.preSubtitle) ? base.preSubtitle : base.subtitle,
      zodiac: "",
      isPreHoliday: isPre,
      daysUntil: du,
    };
    if (id === "cny" || id === "lantern") {
      var lYear = typeof matchedLunarYear === "number" ? matchedLunarYear : year;
      var z = forcedZodiac && ZODIAC_LIST.indexOf(forcedZodiac) !== -1
        ? forcedZodiac
        : zodiacForLunarYear(lYear);
      res.zodiac = z;
      res.pack = "cny/" + z;
      res.ornament = id === "cny" ? "zodiac/" + z : "cny";
    }
    if (id === "anniversary") {
      var n = Math.max(1, year - 2010);
      if (isPre) {
        res.greetings = [
          du === 1 ? "明天就是如皋农商银行改制 " + n + " 周年行庆" : "距离如皋农商银行改制 " + n + " 周年行庆还有 " + du + " 天",
          "行庆将至，感恩同行",
        ];
        res.greeting = res.greetings[0];
        res.subtitle = "改制成立 " + n + " 周年将至 · 初心如磐，向新而行";
      } else {
        res.greetings = [
          "热烈庆祝如皋农商银行改制成立 " + n + " 周年",
          "初心如磐 " + n + " 载，共贺如皋农商银行改制行庆",
        ];
        res.greeting = res.greetings[0];
        res.subtitle = "改制成立 " + n + " 周年 · 初心如磐，向新而行";
      }
    }
    return res;
  }

  /**
   * 计算指定日期与可选 ?theme= / ?zodiac= 参数对应的 OneChat 主题
   * @param {Date} dateObj
   * @param {string} searchStr e.g. "?theme=cny&zodiac=dragon"
   */
  function resolveTheme(dateObj, searchStr) {
    var effDate = dateObj;
    var forcedZodiac = "";

    // 1. 解析可选 ?date=YYYY-MM-DD、?zodiac=<name> 与 ?theme=<id> 预览覆盖开关
    if (searchStr) {
      var dm = String(searchStr).match(/[?&]date=(\d{4})-(\d{1,2})-(\d{1,2})/);
      if (dm) {
        effDate = new Date(parseInt(dm[1], 10), parseInt(dm[2], 10) - 1, parseInt(dm[3], 10), 12, 0, 0);
      }
      var zm = String(searchStr).match(/[?&]zodiac=([a-zA-Z]+)/);
      if (zm && zm[1]) {
        var zCand = zm[1].toLowerCase();
        if (ZODIAC_LIST.indexOf(zCand) !== -1) forcedZodiac = zCand;
      }
      var m = String(searchStr).match(/[?&]theme=([a-zA-Z0-9_-]+)/);
      if (m && m[1]) {
        var forced = m[1].toLowerCase();
        if (THEME_META[forced]) {
          return buildThemeResult(forced, effDate.getFullYear(), forcedZodiac, effDate.getFullYear(), 0);
        }
      }
    }

    var year = effDate.getFullYear();
    var month = effDate.getMonth() + 1;
    var day = effDate.getDate();

    // 2. 12·13 国家公祭日：严格仅当天，最高优先级，无 T-7 预热/延后
    if (month === 12 && day === 13) {
      return buildThemeResult("memorial", year, forcedZodiac, year, 0);
    }

    var today = toUtcDay(year, month, day);
    var candidates = [];

    function pushCand(id, startUtc, endUtc, anchorUtc, priority, lunarYear) {
      if (today >= startUtc && today <= endUtc) {
        candidates.push({
          id: id,
          dist: Math.abs(diffDays(today, anchorUtc)),
          daysUntil: Math.max(0, diffDays(anchorUtc, today)),
          priority: priority,
          lunarYear: lunarYear,
        });
      }
    }

    // 跨年元旦与圣诞：明确 12/24-12/26 归圣诞（正日 12/25），12/27-1/5 归元旦（正日 1/1）
    if (month === 12 && day >= 24 && day <= 26) {
      return buildThemeResult("christmas", year, forcedZodiac, year, Math.max(0, 25 - day));
    }
    if (month === 12 && day >= 27) {
      return buildThemeResult("newyear", year, forcedZodiac, year, Math.max(0, diffDays(toUtcDay(year + 1, 1, 1), today)));
    }
    if (month === 1 && day <= 5) {
      return buildThemeResult("newyear", year, forcedZodiac, year, 0);
    }
    if (month === 12 && day >= 18 && day <= 23) {
      return buildThemeResult("christmas", year, forcedZodiac, year, Math.max(0, 25 - day));
    }

    // 12·8 如皋农商银行改制行庆（12/1–12/12）
    pushCand("anniversary", toUtcDay(year, 12, 1), toUtcDay(year, 12, 12), toUtcDay(year, 12, 8), 100);

    // 国庆（9/24–10/11，正日子 10/1）
    pushCand("national", toUtcDay(year, 9, 24), toUtcDay(year, 10, 11), toUtcDay(year, 10, 1), 80);

    // 农历/节气传统节日表（兼容跨年边界）
    var yearsToCheck = [year - 1, year, year + 1];
    for (var i = 0; i < yearsToCheck.length; i++) {
      var y = yearsToCheck[i];
      var row = LUNAR_TABLE[y];
      if (!row) continue;
      var cnyUtc = parseMmDd(y, row.cny);
      // 春节：除夕前 7 天（初一 -8）至正月初十（初一 +9），所属农历年为 y
      pushCand("cny", cnyUtc - 8 * DAY_MS, cnyUtc + 9 * DAY_MS, cnyUtc, 95, y);
      // 元宵：正月十一（初一 +10）至正月十八（初一 +17），延续农历年 y
      pushCand("lantern", cnyUtc + 10 * DAY_MS, cnyUtc + 17 * DAY_MS, cnyUtc + 14 * DAY_MS, 92, y);

      var qmUtc = parseMmDd(y, row.qingming);
      pushCand("qingming", qmUtc - 5 * DAY_MS, qmUtc + 3 * DAY_MS, qmUtc, 70);

      var dbUtc = parseMmDd(y, row.dragonboat);
      pushCand("dragonboat", dbUtc - 7 * DAY_MS, dbUtc + 4 * DAY_MS, dbUtc, 85);

      var qxUtc = parseMmDd(y, row.qixi);
      pushCand("qixi", qxUtc - 5 * DAY_MS, qxUtc + 3 * DAY_MS, qxUtc, 75);

      var maUtc = parseMmDd(y, row.midautumn);
      pushCand("midautumn", maUtc - 7 * DAY_MS, maUtc + 4 * DAY_MS, maUtc, 86);

      var cyUtc = parseMmDd(y, row.chongyang);
      pushCand("chongyang", cyUtc - 5 * DAY_MS, cyUtc + 3 * DAY_MS, cyUtc, 70);
    }

    if (candidates.length > 0) {
      // 若中秋与国庆等节日重叠，优先选择离正日子更近者；距离相同时取 priority 高者
      candidates.sort(function (a, b) {
        if (a.dist !== b.dist) return a.dist - b.dist;
        return b.priority - a.priority;
      });
      return buildThemeResult(candidates[0].id, year, forcedZodiac, candidates[0].lunarYear, candidates[0].daysUntil);
    }

    return buildThemeResult(getSeasonId(month), year, forcedZodiac, year, 0);
  }

  function getAvatarUrl(theme, role) {
    if (!theme || theme.pack === "default") {
      return "/assets/onechat-" + role + ".png";
    }
    return "/assets/themes/avatars/" + theme.pack + "/" + role + ".png";
  }

  function buildWaveSvg(waveKind) {
    if (waveKind === "winter") {
      return '<svg viewBox="0 0 600 12" preserveAspectRatio="none" xmlns="http://www.w3.org/2000/svg">' +
        '<defs><linearGradient id="oc-snow-g" x1="0" x2="1" y1="0" y2="0">' +
        '<stop offset="0%" stop-color="#DBEAFE" stop-opacity="0"/>' +
        '<stop offset="14%" stop-color="#E0F2FE" stop-opacity="0.92"/>' +
        '<stop offset="50%" stop-color="#F8FAFC" stop-opacity="0.96"/>' +
        '<stop offset="86%" stop-color="#E0F2FE" stop-opacity="0.92"/>' +
        '<stop offset="100%" stop-color="#DBEAFE" stop-opacity="0"/>' +
        '</linearGradient></defs>' +
        '<path d="M0,10 C32,2 64,9 102,4 C146,0 184,10 230,4 C272,0 322,9 368,3 C412,0 460,10 508,4 C544,1 574,7 600,10 L600,12 L0,12 Z" fill="url(#oc-snow-g)"/>' +
        '</svg>';
    }
    if (waveKind === "gold" || waveKind === "anniversary") {
      var c1 = waveKind === "anniversary" ? "#F59E0B" : "#EA580C";
      var c2 = waveKind === "anniversary" ? "#FDE68A" : "#FCD34D";
      return '<svg viewBox="0 0 600 12" preserveAspectRatio="none" xmlns="http://www.w3.org/2000/svg">' +
        '<defs><linearGradient id="oc-gold-g" x1="0" x2="1" y1="0" y2="0">' +
        '<stop offset="0%" stop-color="' + c2 + '" stop-opacity="0"/>' +
        '<stop offset="20%" stop-color="' + c2 + '" stop-opacity="0.65"/>' +
        '<stop offset="50%" stop-color="' + c1 + '" stop-opacity="0.55"/>' +
        '<stop offset="80%" stop-color="' + c2 + '" stop-opacity="0.65"/>' +
        '<stop offset="100%" stop-color="' + c2 + '" stop-opacity="0"/>' +
        '</linearGradient></defs>' +
        '<path d="M0,10 C55,3 115,9 175,5 C235,1 295,9 355,4 C420,1 485,8 545,4 C570,3 585,6 600,10 L600,12 L0,12 Z" fill="url(#oc-gold-g)"/>' +
        '</svg>';
    }
    var palette = {
      spring: ["#86EFAC", "#BBF7D0"],
      summer: ["#7DD3FC", "#BAE6FD"],
      autumn: ["#FCD34D", "#FDBA74"],
    }[waveKind] || ["#CBD5E1", "#E2E8F0"];
    return '<svg viewBox="0 0 600 12" preserveAspectRatio="none" xmlns="http://www.w3.org/2000/svg">' +
      '<defs><linearGradient id="oc-soft-g" x1="0" x2="1" y1="0" y2="0">' +
      '<stop offset="0%" stop-color="' + palette[1] + '" stop-opacity="0"/>' +
      '<stop offset="22%" stop-color="' + palette[0] + '" stop-opacity="0.48"/>' +
      '<stop offset="50%" stop-color="' + palette[1] + '" stop-opacity="0.62"/>' +
      '<stop offset="78%" stop-color="' + palette[0] + '" stop-opacity="0.48"/>' +
      '<stop offset="100%" stop-color="' + palette[1] + '" stop-opacity="0"/>' +
      '</linearGradient></defs>' +
      '<path d="M0,10 C60,4 120,10 180,5 C240,2 300,10 360,5 C420,2 480,10 540,5 C570,4 585,7 600,10 L600,12 L0,12 Z" fill="url(#oc-soft-g)"/>' +
      '</svg>';
  }

  function hasPreviewParam(searchStr) {
    if (!searchStr) return false;
    var s = String(searchStr);
    if (s.charAt(0) === "#" || s.charAt(0) === "?") s = s.slice(1);
    try {
      var params = new URLSearchParams(s);
      return params.has("theme") || params.has("zodiac") || params.has("date");
    } catch (_) {
      return /(?:^|[?&])(?:theme|zodiac|date)=/i.test(searchStr);
    }
  }

  function extractPreviewSearch(loc) {
    if (!loc) return "";
    if (hasPreviewParam(loc.search)) return loc.search;
    if (loc.hash && hasPreviewParam(loc.hash)) {
      var h = String(loc.hash);
      var qIdx = h.indexOf("?");
      return qIdx >= 0 ? h.slice(qIdx) : "?" + h.replace(/^#/, "");
    }
    return "";
  }

  // 暴露引擎供测试脚本校验
  root.__OneChatThemeEngine = {
    LUNAR_TABLE: LUNAR_TABLE,
    THEME_META: THEME_META,
    ZODIAC_LIST: ZODIAC_LIST,
    zodiacForLunarYear: zodiacForLunarYear,
    hasPreviewParam: hasPreviewParam,
    extractPreviewSearch: extractPreviewSearch,
    resolveTheme: resolveTheme,
    getAvatarUrl: getAvatarUrl,
  };

  if (typeof document === "undefined" || typeof window === "undefined") {
    return;
  }

  // F12 控制台克制品牌签名（页面可见 UI 不展示个人姓名或工号）
  try {
    console.log(
      "%c OneChat %c 如皋农商银行信息科技部 · chenfei (06700956) ",
      "background:#1F1F1F;color:#fff;border-radius:4px 0 0 4px;padding:2px 6px;font-weight:600;",
      "background:#EEF2FF;color:#4338CA;border-radius:0 4px 4px 0;padding:2px 6px;"
    );
  } catch (_) {}

  var SIDEBAR_TOGGLE_RE = /open sidebar|close sidebar|toggle sidebar|打开侧边栏|关闭侧边栏|收起侧边栏|展开侧边栏|切换侧边栏/i;
  var SEARCH_PLACEHOLDER_RE = /search messages|搜索消息|搜索对话/i;
  var TEMP_CHAT_RE = /temporary|临时对话/i;
  var PARTICLE_PREF_KEY = "onechat_particles_enabled";

  function loadParticlesPref() {
    try {
      var v = window.localStorage.getItem(PARTICLE_PREF_KEY);
      if (v === "0" || v === "false") return false;
      return true;
    } catch (_) {
      return true;
    }
  }

  function saveParticlesPref(enabled) {
    try {
      window.localStorage.setItem(PARTICLE_PREF_KEY, enabled ? "1" : "0");
    } catch (_) {}
  }

  // Fix 3: 在脚本加载第一时间锁存 ?theme= / ?zodiac= / ?date= 预览参数，避免被 React Router / -> /c/new 重定向抹掉
  var lockedPreviewSearch = extractPreviewSearch(window.location);
  var particlesEnabled = loadParticlesPref();
  var activeTheme = resolveTheme(new Date(), lockedPreviewSearch);

  function applyThemeAttrs() {
    var html = document.documentElement;
    html.setAttribute("data-onechat-theme", activeTheme.id);
    html.setAttribute("data-onechat-particles", particlesEnabled && activeTheme.particle !== "none" ? "on" : "off");
  }

  function isVisible(el) {
    if (!el || el.nodeType !== 1) return false;
    var rect = el.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0;
  }

  // 1. 最左窄图标栏顶部常驻 1✦ 图标（展开 / 收起均常驻）
  function ensureRailBrand() {
    var existing = document.querySelector(".oc-rail-brand-wrap");
    if (existing && existing.isConnected) return;

    var candidates = document.querySelectorAll("button[aria-label], button[title]");
    var toggleBtn = null;
    for (var i = 0; i < candidates.length; i++) {
      var btn = candidates[i];
      if (!isVisible(btn)) continue;
      var rect = btn.getBoundingClientRect();
      if (rect.left > 120 || rect.top > 120) continue;
      var label = (btn.getAttribute("aria-label") || "") + " " + (btn.getAttribute("title") || "");
      if (SIDEBAR_TOGGLE_RE.test(label)) {
        toggleBtn = btn;
        break;
      }
    }
    if (!toggleBtn) return;

    var anchor = toggleBtn;
    var rail = toggleBtn.parentElement;
    while (rail && rail !== document.body) {
      var rRect = rail.getBoundingClientRect();
      var cs = window.getComputedStyle(rail);
      var isCol = cs.display.indexOf("flex") !== -1 && cs.flexDirection.indexOf("column") === 0;
      if (isCol && rRect.left <= 24 && rRect.width >= 36 && rRect.width <= 96 && rRect.height >= 200) {
        break;
      }
      anchor = rail;
      rail = rail.parentElement;
    }
    if (!rail || rail === document.body) return;
    if (rail.querySelector(".oc-rail-brand-wrap")) return;

    var wrap = document.createElement("div");
    wrap.className = "oc-rail-brand-wrap";
    var link = document.createElement("a");
    link.className = "oc-rail-brand";
    link.href = "/";
    link.title = "OneChat · 如皋农商银行";
    link.setAttribute("aria-label", "OneChat · 如皋农商银行（新对话）");
    var img = document.createElement("img");
    img.src = "/assets/logo.svg";
    img.alt = "OneChat";
    link.appendChild(img);
    wrap.appendChild(link);
    rail.insertBefore(wrap, anchor.parentElement === rail ? anchor : rail.firstChild);
  }

  // 2. 次级侧边栏展开态顶部品牌头（OneChat + 如皋农商银行）
  function ensureDrawerBrand() {
    var existing = document.querySelector(".oc-drawer-brand");
    if (existing && existing.isConnected) return;

    var inputs = document.querySelectorAll("input[placeholder], input[aria-label]");
    var searchInput = null;
    for (var i = 0; i < inputs.length; i++) {
      var inp = inputs[i];
      if (!isVisible(inp)) continue;
      var rect = inp.getBoundingClientRect();
      if (rect.left > 360 || rect.top > 180) continue;
      var txt = (inp.getAttribute("placeholder") || "") + " " + (inp.getAttribute("aria-label") || "");
      if (SEARCH_PLACEHOLDER_RE.test(txt)) {
        searchInput = inp;
        break;
      }
    }
    if (!searchInput) return;

    var row = searchInput;
    var parent = searchInput.parentElement;
    while (parent && parent !== document.body) {
      var pRect = parent.getBoundingClientRect();
      if (pRect.height > 76 || pRect.width > 420) break;
      row = parent;
      parent = parent.parentElement;
    }
    var drawerContainer = row.parentElement;
    // Fix 5: 沿搜索栏向上找到整个次级侧边栏纵向容器，作为首个子节点插入，不挤压搜索框
    var scan = searchInput.parentElement;
    while (scan && scan !== document.body) {
      var sRect = scan.getBoundingClientRect();
      var scs = window.getComputedStyle(scan);
      if (
        scs.display.indexOf("flex") !== -1 &&
        scs.flexDirection.indexOf("column") === 0 &&
        sRect.height >= 240 &&
        sRect.width >= 160 &&
        sRect.width <= 420
      ) {
        drawerContainer = scan;
        break;
      }
      scan = scan.parentElement;
    }
    if (!drawerContainer || drawerContainer === document.body) return;
    if (drawerContainer.querySelector(".oc-drawer-brand")) return;

    var header = document.createElement("div");
    header.className = "oc-drawer-brand";
    var a = document.createElement("a");
    a.className = "oc-drawer-brand-link";
    a.href = "/";
    a.title = "OneChat · 如皋农商银行";
    var name = document.createElement("span");
    name.className = "oc-drawer-brand-name";
    name.textContent = "OneChat";
    var tag = document.createElement("span");
    tag.className = "oc-drawer-brand-tag";
    tag.textContent = "如皋农商银行";
    a.appendChild(name);
    a.appendChild(tag);
    header.appendChild(a);
    drawerContainer.insertBefore(header, drawerContainer.firstChild);
  }

  // 3. 全页面 100% 头像同步替换（Fix 1: 每次扫描先检查原始 onechat-(fast|think).png，解除 React 复用 img 导致的锁死）
  function syncThemeAvatars() {
    var imgs = document.querySelectorAll("img");
    for (var i = 0; i < imgs.length; i++) {
      var img = imgs[i];
      var src = img.getAttribute("src") || "";
      var origMatch = src.match(/onechat-(fast|think)\.png/i);
      var role = "";

      if (origMatch) {
        // React 更新回了基础路径（例如快速 <-> 思考切换复用同一 <img> 节点）：立即更新角色并解除 fallback 锁
        role = origMatch[1].toLowerCase();
        img.dataset.ocAvatarRole = role;
        img.dataset.ocFallback = "";
      } else {
        var themeMatch = src.match(/\/assets\/themes\/avatars\/.+\/(fast|think)\.png/i);
        if (themeMatch) {
          role = img.dataset.ocAvatarRole || themeMatch[1].toLowerCase();
          img.dataset.ocAvatarRole = role;
        }
      }

      if (!role) continue;
      if (!img.dataset.ocErrBound) {
        img.dataset.ocErrBound = "1";
        img.addEventListener("error", function onErr() {
          if (this.dataset.ocFallback === "1") return;
          this.dataset.ocFallback = "1";
          this.src = "/assets/onechat-" + (this.dataset.ocAvatarRole || "fast") + ".png";
        });
      }
      if (img.dataset.ocFallback === "1") continue;
      var target = getAvatarUrl(activeTheme, role);
      if (src !== target) {
        img.setAttribute("src", target);
      }
    }
  }

  // 4. 检测「如意 · 快速 / 如心 · 思考」模式（Fix 1: 排除侧边栏与弹层，优先可见文本 -> 头像 -> placeholder）
  function isExcludedModeContainer(el) {
    if (!el || !el.closest) return true;
    return !!el.closest('nav, aside, [role="listbox"], [role="menu"], [role="dialog"], [data-radix-popper-content-wrapper]');
  }

  function detectModeFromText(text) {
    if (!text) return null;
    if (text.indexOf("如心") !== -1 || text.indexOf("思考") !== -1) return "think";
    if (text.indexOf("如意") !== -1 || text.indexOf("快速") !== -1) return "fast";
    return null;
  }

  function syncModeIndicator() {
    var mode = null;
    var thinkPill = null;
    var i;

    var buttons = document.querySelectorAll('button, [role="button"]');
    // Priority 1: 主内容区顶部模型胶囊可见文本
    for (i = 0; i < buttons.length; i++) {
      var b = buttons[i];
      if (!isVisible(b) || isExcludedModeContainer(b)) continue;
      var rect = b.getBoundingClientRect();
      if (rect.top > 96 || rect.left > 720) continue;
      var text = (b.textContent || "").trim();
      if (!text || text.length > 24) continue;
      var mText = detectModeFromText(text);
      if (mText) {
        mode = mText;
        if (mText === "think") thinkPill = b;
        break;
      }
    }

    // Priority 2: 顶部模型胶囊内头像角色
    if (!mode) {
      var pillImgs = document.querySelectorAll(
        'img[data-oc-avatar-role="think"], img[data-oc-avatar-role="fast"], img[src*="onechat-think.png"], img[src*="onechat-fast.png"], img[src*="/assets/themes/avatars/"]'
      );
      for (i = 0; i < pillImgs.length; i++) {
        var btn = pillImgs[i].closest('button, [role="button"]');
        if (!btn || !isVisible(btn) || isExcludedModeContainer(btn)) continue;
        var br = btn.getBoundingClientRect();
        if (br.top > 96 || br.left > 720) continue;
        var pSrc = pillImgs[i].getAttribute("src") || "";
        var pRole = pillImgs[i].dataset.ocAvatarRole || (/think\.png/i.test(pSrc) ? "think" : (/fast\.png/i.test(pSrc) ? "fast" : ""));
        if (pRole) {
          mode = pRole;
          if (pRole === "think") thinkPill = btn;
          break;
        }
      }
    }

    // Priority 3: 输入框 placeholder 兜底（如「发送消息给 如心 · 思考」）
    if (!mode) {
      var promptEl =
        document.getElementById("prompt-textarea") ||
        document.querySelector('form textarea[placeholder]');
      if (promptEl) {
        mode = detectModeFromText(promptEl.getAttribute("placeholder") || "");
      }
    }

    var html = document.documentElement;
    if (mode && html.getAttribute("data-onechat-mode") !== mode) {
      html.setAttribute("data-onechat-mode", mode);
    }

    var oldDots = document.querySelectorAll(".oc-think-dot");
    for (i = 0; i < oldDots.length; i++) {
      if (!thinkPill || !thinkPill.contains(oldDots[i])) {
        oldDots[i].remove();
      }
    }
    if (thinkPill && !thinkPill.querySelector(".oc-think-dot")) {
      var dot = document.createElement("span");
      dot.className = "oc-think-dot";
      dot.setAttribute("aria-hidden", "true");
      var pillImg = thinkPill.querySelector("img");
      if (pillImg && pillImg.parentElement) {
        if (pillImg.nextSibling) {
          pillImg.parentElement.insertBefore(dot, pillImg.nextSibling);
        } else {
          pillImg.parentElement.appendChild(dot);
        }
      } else {
        thinkPill.insertBefore(dot, thinkPill.firstChild);
      }
    }
    return mode || html.getAttribute("data-onechat-mode") || "fast";
  }

  // 5. 临时对话优先（避免覆盖原生淡紫风格）
  function syncTempChatState() {
    var isTemp = false;
    try {
      if (/temporary=true/i.test(window.location.search)) isTemp = true;
    } catch (_) {}

    if (!isTemp) {
      var btns = document.querySelectorAll("button[aria-label], button[title]");
      for (var i = 0; i < btns.length; i++) {
        var b = btns[i];
        if (!isVisible(b)) continue;
        var label = (b.getAttribute("aria-label") || "") + " " + (b.getAttribute("title") || "");
        if (!TEMP_CHAT_RE.test(label)) continue;
        var pressed = b.getAttribute("aria-pressed");
        var state = b.getAttribute("data-state");
        var cls = b.className || "";
        if (
          pressed === "true" ||
          state === "active" ||
          state === "checked" ||
          (typeof cls === "string" && /(?:purple|violet)/i.test(cls))
        ) {
          isTemp = true;
          break;
        }
      }
    }

    var surface = document.querySelector(".oc-composer-surface");
    if (surface && !isTemp) {
      var sCls = surface.className || "";
      if (typeof sCls === "string" && /(?:border-violet|border-purple|bg-violet|bg-purple)/i.test(sCls)) {
        isTemp = true;
      }
    }

    var next = isTemp ? "true" : "false";
    if (document.documentElement.getAttribute("data-onechat-temp") !== next) {
      document.documentElement.setAttribute("data-onechat-temp", next);
    }
  }

  // 6. 检测是否处于新对话空白首页（进对话自动隐藏欢迎区与背景微粒子）
  function syncHomeState() {
    var p = window.location.pathname || "/";
    var isHomePath = p === "/" || p === "/c/new" || /^\/c\/new\/?$/.test(p);
    var hasMessages = !!document.querySelector(
      '[data-testid="message-content"], .message-render, [data-message-id], [data-testid^="message-"]'
    );
    var isHome = isHomePath && !hasMessages;
    var val = isHome ? "true" : "false";
    if (document.documentElement.getAttribute("data-onechat-home") !== val) {
      document.documentElement.setAttribute("data-onechat-home", val);
    }
    return isHome;
  }

  // 7. 标记输入框外层容器并挂上顶部微装饰边与左上角 34×34 可交互挂件
  function tagComposerAndDecorate() {
    var promptEl =
      document.getElementById("prompt-textarea") ||
      document.querySelector('form textarea[data-id], form textarea, form [contenteditable="true"]');
    if (!promptEl) return null;

    var form = promptEl.closest("form");
    if (!form) return null;

    // Fix 2: 按 computed border-radius 识别真实圆角白框（含 form 本身），未命中直接回退到 form 自身
    var node = promptEl;
    var surface = null;
    while (node && node !== document.body) {
      var rect = node.getBoundingClientRect();
      var cs = window.getComputedStyle(node);
      var radius = parseFloat(cs.borderTopLeftRadius) || 0;
      if (radius >= 12 && rect.height >= 44 && rect.width >= 240) {
        surface = node;
      }
      if (node === form) break;
      node = node.parentElement;
    }
    if (!surface) surface = form;
    if (!surface.classList.contains("oc-composer-surface")) {
      var prev = document.querySelectorAll(".oc-composer-surface");
      for (var i = 0; i < prev.length; i++) prev[i].classList.remove("oc-composer-surface");
      surface.classList.add("oc-composer-surface");
    }

    var sendBtn =
      form.querySelector('button[data-testid="send-button"]') ||
      form.querySelector('button[type="submit"]');
    if (sendBtn && !sendBtn.classList.contains("oc-send-btn")) {
      var prevBtns = document.querySelectorAll(".oc-send-btn");
      for (var j = 0; j < prevBtns.length; j++) prevBtns[j].classList.remove("oc-send-btn");
      sendBtn.classList.add("oc-send-btn");
    }

    if (!surface || activeTheme.id === "off" || activeTheme.id === "memorial") {
      var staleAll = document.querySelectorAll(".oc-composer-wave, .oc-ornament-btn");
      for (var s0 = 0; s0 < staleAll.length; s0++) staleAll[s0].remove();
      return form;
    }
    var host = surface.parentElement || form;
    var prevHosts = document.querySelectorAll(".oc-composer-host");
    for (var h0 = 0; h0 < prevHosts.length; h0++) {
      if (prevHosts[h0] !== host) prevHosts[h0].classList.remove("oc-composer-host");
    }
    if (!host.classList.contains("oc-composer-host")) {
      host.classList.add("oc-composer-host");
    }

    // 全局去重：防止布局切换（surface 由 form 切到内层圆角框）在旧 host 残留双份波浪/挂件
    var allWaves = document.querySelectorAll(".oc-composer-wave");
    var wave = null;
    for (var w0 = 0; w0 < allWaves.length; w0++) {
      if (allWaves[w0].parentElement === host && !wave) {
        wave = allWaves[w0];
      } else {
        allWaves[w0].remove();
      }
    }
    if (activeTheme.wave && activeTheme.wave !== "none") {
      if (!wave) {
        wave = document.createElement("div");
        wave.className = "oc-composer-wave";
        wave.setAttribute("aria-hidden", "true");
        host.insertBefore(wave, surface);
      }
      if (wave.dataset.ocWave !== activeTheme.wave) {
        wave.dataset.ocWave = activeTheme.wave;
        wave.innerHTML = buildWaveSvg(activeTheme.wave);
      }
    } else if (wave) {
      wave.remove();
    }

    // 左上角 34×34 挂件（悬停摇晃 + 点击开关微粒子，全局唯一去重）
    var allOrns = document.querySelectorAll(".oc-ornament-btn");
    var ornBtn = null;
    for (var o0 = 0; o0 < allOrns.length; o0++) {
      if (allOrns[o0].parentElement === host && !ornBtn) {
        ornBtn = allOrns[o0];
      } else {
        allOrns[o0].remove();
      }
    }
    if (activeTheme.ornament) {
      if (!ornBtn) {
        ornBtn = document.createElement("button");
        ornBtn.type = "button";
        ornBtn.className = "oc-ornament-btn";
        var ornImg = document.createElement("img");
        ornImg.alt = "";
        ornImg.addEventListener("error", function () {
          if (ornBtn) ornBtn.style.display = "none";
        }, { once: true });
        ornBtn.appendChild(ornImg);
        ornBtn.addEventListener("click", function (ev) {
          ev.preventDefault();
          ev.stopPropagation();
          particlesEnabled = !particlesEnabled;
          saveParticlesPref(particlesEnabled);
          applyThemeAttrs();
          ornBtn.setAttribute("data-particles", particlesEnabled ? "on" : "off");
        });
        host.insertBefore(ornBtn, surface);
      }
      var targetOrn = "/assets/themes/ornaments/" + activeTheme.ornament + ".png";
      var imgEl = ornBtn.querySelector("img");
      if (imgEl && imgEl.getAttribute("src") !== targetOrn) {
        imgEl.setAttribute("src", targetOrn);
        ornBtn.style.display = "";
      }
      var tip = activeTheme.greeting + (activeTheme.particle !== "none" ? "（点击切换飘落特效）" : "");
      if (ornBtn.getAttribute("title") !== tip) {
        ornBtn.setAttribute("title", tip);
        ornBtn.setAttribute("aria-label", tip);
      }
      ornBtn.setAttribute("data-particles", particlesEnabled ? "on" : "off");
    } else if (ornBtn) {
      ornBtn.remove();
    }

    return form;
  }

  // 8. 新对话空白首页欢迎区（Fix 4: 隐藏原生重复欢迎语，提取称呼合并成一套居中欢迎区）
  function hideNativeWelcomeAndExtractName(isHome, form) {
    var hiddenEls = document.querySelectorAll(".oc-native-welcome-hidden");
    if (!isHome || activeTheme.id === "off" || !form) {
      for (var r = 0; r < hiddenEls.length; r++) {
        hiddenEls[r].classList.remove("oc-native-welcome-hidden");
      }
      return "";
    }
    // 硬守卫：绝不允许任何包含 form / 输入框 / 欢迎区的父容器处于隐藏状态
    for (var g = 0; g < hiddenEls.length; g++) {
      if (hiddenEls[g].contains(form) || hiddenEls[g].querySelector("form, textarea, #prompt-textarea, .oc-welcome-hero")) {
        hiddenEls[g].classList.remove("oc-native-welcome-hidden");
      }
    }
    var userName = "";
    var candidates = document.querySelectorAll("h1, h2, h3, p, div, span");
    for (var i = 0; i < candidates.length; i++) {
      var el = candidates[i];
      if (el.closest(".oc-welcome-hero, nav, aside, form")) continue;
      if (el.children.length > 3) continue;
      var txt = (el.textContent || "").trim();
      if (!txt || txt.length > 80 || txt.indexOf("欢迎使用 OneChat") === -1) continue;
      var nm = txt.match(/你好[，,]\s*([^！!\s<]{1,24})\s*[！!]/);
      if (nm && nm[1]) userName = nm[1];
      // 最多向上爬 2 层，严格避开 form.parentElement 及任何包含 form/输入框的容器
      var row = el;
      var parent = el.parentElement;
      var hops = 0;
      while (
        parent &&
        parent !== document.body &&
        parent !== form.parentElement &&
        hops < 2 &&
        !parent.contains(form) &&
        !parent.querySelector("form, textarea, #prompt-textarea, .oc-welcome-hero")
      ) {
        if ((parent.textContent || "").trim().length <= 100 && parent.getBoundingClientRect().height <= 140) {
          row = parent;
          parent = parent.parentElement;
          hops++;
        } else {
          break;
        }
      }
      if (!row.contains(form) && !row.querySelector("form, textarea, #prompt-textarea, .oc-welcome-hero")) {
        if (!row.classList.contains("oc-native-welcome-hidden")) {
          row.classList.add("oc-native-welcome-hidden");
        }
      }
      break;
    }
    return userName;
  }

  var welcomePickSeed = Math.floor(Math.random() * 1000);
  var lastWasHome = false;

  function pickThemeGreeting(theme) {
    if (!theme) return "";
    if (theme.id === "memorial") return theme.greeting;
    var list = theme.greetings && theme.greetings.length > 0 ? theme.greetings : [theme.greeting];
    return list[welcomePickSeed % list.length] || theme.greeting;
  }

  function ensureWelcomeHero(form, currentMode, isHome) {
    if (isHome && !lastWasHome) {
      welcomePickSeed++;
    }
    lastWasHome = !!isHome;
    var userName = hideNativeWelcomeAndExtractName(isHome, form);
    var existing = document.querySelector(".oc-welcome-hero");
    if (!form || activeTheme.id === "off") {
      if (existing) existing.remove();
      return;
    }
    var hero = existing;
    if (!hero) {
      hero = document.createElement("div");
      hero.className = "oc-welcome-hero";
      var av = document.createElement("img");
      av.className = "oc-welcome-avatar";
      av.alt = "OneChat";
      var title = document.createElement("div");
      title.className = "oc-welcome-title";
      var sub = document.createElement("p");
      sub.className = "oc-welcome-sub";
      hero.appendChild(av);
      hero.appendChild(title);
      hero.appendChild(sub);
    }
    var role = currentMode === "think" ? "think" : "fast";
    var avEl = hero.querySelector(".oc-welcome-avatar");
    if (avEl) {
      var prevKey = avEl.dataset.ocThemeKey || "";
      var nextKey = activeTheme.id + ":" + activeTheme.pack + ":" + role;
      avEl.dataset.ocAvatarRole = role;
      var targetAv = getAvatarUrl(activeTheme, role);
      if (prevKey !== nextKey) {
        avEl.dataset.ocThemeKey = nextKey;
        avEl.dataset.ocFallback = "";
        avEl.setAttribute("src", targetAv);
      } else if (avEl.dataset.ocFallback !== "1" && avEl.getAttribute("src") !== targetAv) {
        avEl.setAttribute("src", targetAv);
      }
    }
    var baseGreeting = pickThemeGreeting(activeTheme);
    var greetingText = baseGreeting;
    if (userName && activeTheme.id !== "memorial") {
      var salutation = activeTheme.id === "anniversary" && !activeTheme.isPreHoliday
        ? "你好"
        : getSalutation(new Date().getHours());
      greetingText = salutation + "，" + userName + "！" + baseGreeting;
    }
    var tEl = hero.querySelector(".oc-welcome-title");
    if (tEl && tEl.textContent !== greetingText) {
      tEl.textContent = greetingText;
    }
    var sEl = hero.querySelector(".oc-welcome-sub");
    if (sEl && sEl.textContent !== activeTheme.subtitle) {
      sEl.textContent = activeTheme.subtitle;
    }
    if (hero.parentElement !== form.parentElement || hero.nextSibling !== form) {
      if (form.parentElement) {
        form.parentElement.insertBefore(hero, form);
      }
    }
  }

  // 9. 低密度纯 CSS 飘落微粒子层（顶部/两侧，零性能负担）
  function ensureParticlesLayer() {
    var layer = document.querySelector(".oc-particles-layer");
    if (activeTheme.id === "off" || activeTheme.id === "memorial" || activeTheme.particle === "none") {
      if (layer) layer.remove();
      return;
    }
    if (!layer) {
      layer = document.createElement("div");
      layer.className = "oc-particles-layer";
      layer.setAttribute("aria-hidden", "true");
      document.body.appendChild(layer);
    }
    if (layer.dataset.ocParticle === activeTheme.particle) return;
    layer.dataset.ocParticle = activeTheme.particle;
    layer.innerHTML = "";

    // 10 颗低密度粒子，避开正文中心聚焦在两侧
    var lanes = [4, 9, 15, 22, 76, 82, 88, 93, 12, 85];
    for (var i = 0; i < lanes.length; i++) {
      var p = document.createElement("span");
      p.className = "oc-particle oc-particle--" + activeTheme.particle;
      p.style.setProperty("--oc-p-left", lanes[i] + "%");
      p.style.setProperty("--oc-p-size", (6 + (i % 4) * 2.5) + "px");
      p.style.setProperty("--oc-p-dur", (11 + (i % 5) * 3.2) + "s");
      p.style.setProperty("--oc-p-delay", (-(i * 2.3)) + "s");
      p.style.setProperty("--oc-p-sway", ((i % 2 === 0 ? 1 : -1) * (16 + (i % 3) * 14)) + "px");
      p.style.setProperty("--oc-p-rot", ((i % 2 === 0 ? 1 : -1) * (160 + i * 24)) + "deg");
      p.style.setProperty("--oc-p-op", (0.28 + (i % 3) * 0.14).toFixed(2));
      layer.appendChild(p);
    }
  }

  var rafPending = false;
  function runAll() {
    rafPending = false;
    var curPreview = extractPreviewSearch(window.location);
    if (curPreview) {
      lockedPreviewSearch = curPreview;
    }
    var nextTheme = resolveTheme(new Date(), lockedPreviewSearch);
    if (nextTheme.id !== activeTheme.id || nextTheme.pack !== activeTheme.pack || nextTheme.ornament !== activeTheme.ornament) {
      activeTheme = nextTheme;
    }
    applyThemeAttrs();
    ensureRailBrand();
    ensureDrawerBrand();
    var form = tagComposerAndDecorate();
    var currentMode = syncModeIndicator();
    syncTempChatState();
    var isHome = syncHomeState();
    ensureWelcomeHero(form, currentMode, isHome);
    ensureParticlesLayer();
    syncThemeAvatars();
  }

  function scheduleRun() {
    if (rafPending) return;
    rafPending = true;
    if (typeof window.requestAnimationFrame === "function") {
      window.requestAnimationFrame(runAll);
    } else {
      setTimeout(runAll, 16);
    }
  }

  function init() {
    runAll();
    var observer = new MutationObserver(scheduleRun);
    observer.observe(document.body || document.documentElement, {
      childList: true,
      subtree: true,
      characterData: true,
      attributes: true,
      attributeFilter: ["aria-pressed", "data-state", "class", "src", "placeholder"],
    });
    window.addEventListener("resize", scheduleRun, { passive: true });
    window.addEventListener("popstate", scheduleRun, { passive: true });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init, { once: true });
  } else {
    init();
  }
})(typeof window !== "undefined" ? window : globalThis);

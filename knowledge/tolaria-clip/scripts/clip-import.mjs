// 由 scripts/clip-import 通过 stdin 注入 `const JOB = {...};` 后交给 `ego-browser nodejs` 执行。
// JOB: { url, vault, status, dryRun, topics: [] }
//
// 全流程在同一个 Page 内完成：抓正文用 DOM，下载图片用 page.fetch（带页面 Cookie 与 Referer，
// 微信公众号 mmbiz 防盗链不会 403）。产物：vault 根的 Clip 笔记 + attachments/clips/<目录>/NN.<ext>。

const fs = await import("node:fs/promises");
const nodePath = await import("node:path");
const crypto = await import("node:crypto");
const { execFileSync } = await import("node:child_process");

const MAX_IMAGE_BYTES = 2 * 1024 * 1024;
const MAX_IMAGE_EDGE = 1600;

const pad = (n) => String(n).padStart(2, "0");
const now = new Date();
const captured = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;

const platform = (() => {
  const host = new URL(JOB.url).hostname.replace(/^www\./, "");
  if (host === "x.com" || host === "twitter.com") return "x";
  if (host === "mp.weixin.qq.com") return "wechat";
  return "web";
})();

const hash8 = crypto.createHash("sha256").update(JOB.url).digest("hex").slice(0, 8);
const dirName = `${captured}-${platform}-${hash8}`;

// 页面内提取：返回 markdown（图片写成 __IMG_N__ 占位）+ 图片 URL 列表 + 元信息
function extractInPage(platform) {
  const SKIP = new Set([
    "SCRIPT", "STYLE", "NOSCRIPT", "IFRAME", "VIDEO", "AUDIO", "SVG", "CANVAS",
    "BUTTON", "FORM", "INPUT", "SELECT", "TEXTAREA", "NAV", "FOOTER", "USE", "PATH",
  ]);
  const images = [];

  // 公众号给每张图都塞 alt="图片"，落进正文就是满屏噪声，这类占位 alt 一律清空
  const PLACEHOLDER_ALT = new Set(["图片", "图像", "image", "Image", "IMG", "img"]);

  const imgSrc = (img) =>
    [
      img.getAttribute("data-src"),
      img.getAttribute("data-original"),
      img.getAttribute("data-actualsrc"),
      img.currentSrc,
      img.getAttribute("src"),
    ].find((u) => u && /^https?:/.test(u)) || null;

  // 公众号用 &nbsp; 做代码缩进与词间留白，原样保留会让复制出来的代码带 NBSP，这里统一还原成普通空格
  const render = (node) => {
    if (node.nodeType === Node.TEXT_NODE) return node.nodeValue.replace(/\u00a0/g, " ").replace(/\s+/g, " ");
    if (node.nodeType !== Node.ELEMENT_NODE) return "";
    // 公众号数学公式用 <span data-formula="..."><svg>...</svg></span> 渲染，直接取 LaTeX 源码；
    // SVG/MathML 节点的 tagName 在 HTML 文档里是小写，必须转大写才能命中 SKIP
    const formula = node.getAttribute("data-formula")?.trim();
    if (formula) return formula.startsWith("$") ? formula : `$${formula}$`;
    const tag = node.tagName.toUpperCase();
    if (SKIP.has(tag)) return "";
    const inner = () => [...node.childNodes].map(render).join("");

    if (tag === "IMG") {
      const url = imgSrc(node);
      if (!url) return "";
      const index = images.push(url) - 1;
      const rawAlt = (node.getAttribute("alt") || "").trim();
      const alt = PLACEHOLDER_ALT.has(rawAlt) ? "" : rawAlt;
      return `\n\n![${alt}](__IMG_${index}__)\n\n`;
    }
    if (tag === "BR") return "\n";
    if (tag === "HR") return "\n\n---\n\n";
    if (/^H[1-6]$/.test(tag)) return `\n\n${"#".repeat(Number(tag[1]))} ${inner().trim()}\n\n`;
    // X Article 的代码块外层带语言标签和复制按钮，只取 pre，避免把标签文字带进正文
    if (node.classList && node.classList.contains("x-article-code")) {
      const pre = node.querySelector("pre");
      const code = (pre ? pre.innerText : node.innerText).replace(/\u00a0/g, " ").replace(/\n+$/, "");
      return code ? `\n\n\`\`\`\n${code}\n\`\`\`\n\n` : "";
    }
    if (tag === "PRE") {
      const code = node.innerText.replace(/\u00a0/g, " ").replace(/\n+$/, "");
      return code ? `\n\n\`\`\`\n${code}\n\`\`\`\n\n` : "";
    }
    if (tag === "BLOCKQUOTE") {
      const text = inner().trim();
      return text ? `\n\n${text.split("\n").map((line) => `> ${line.trim()}`).join("\n")}\n\n` : "";
    }
    if (tag === "UL" || tag === "OL") {
      const items = [...node.children]
        .filter((child) => child.tagName === "LI")
        .map((child, i) => {
          const text = render(child).trim().replace(/\n+/g, " ");
          return tag === "OL" ? `${i + 1}. ${text}` : `- ${text}`;
        })
        .filter((line) => line.length > 2);
      return items.length ? `\n\n${items.join("\n")}\n\n` : "";
    }
    if (tag === "TABLE") {
      const rows = [...node.querySelectorAll("tr")].map((tr) =>
        [...tr.children].map((cell) => render(cell).replace(/\n+/g, " ").trim()),
      );
      if (!rows.length) return "";
      const line = (cells) => `| ${cells.join(" | ")} |`;
      const head = rows[0];
      const body = rows.slice(1).map(line);
      return `\n\n${[line(head), `| ${head.map(() => "---").join(" | ")} |`, ...body].join("\n")}\n\n`;
    }
    // 强调与链接要保留首尾空白：X 把词间空格放在 <b><strong> </strong></b> 里，trim 掉会把两句话粘在一起
    const wrap = (marker, href) => {
      const family = { B: "strong", STRONG: "strong", I: "em", EM: "em" };
      const kids = [...node.children];
      const nested = family[tag] && kids.length === 1 && family[kids[0].tagName] === family[tag] ? kids[0] : null;
      const raw = nested ? [...nested.childNodes].map(render).join("") : inner();
      const parts = /^(\s*)([\s\S]*?)(\s*)$/.exec(raw);
      if (!parts[2]) return raw;
      if (href) return `${parts[1]}[${parts[2]}](${href})${parts[3]}`;
      return `${parts[1]}${marker}${parts[2]}${marker}${parts[3]}`;
    };

    if (tag === "A") {
      const href = node.getAttribute("href");
      return href && /^https?:/.test(href) ? wrap("", href) : inner();
    }
    if (tag === "STRONG" || tag === "B") return wrap("**");
    if (tag === "EM" || tag === "I") return wrap("*");
    if (tag === "CODE") {
      const raw = node.textContent;
      return raw.trim() ? `\`${raw.trim()}\`` : raw;
    }
    const text = inner();
    return tag === "SPAN" || tag === "A" ? text : `\n\n${text}\n\n`;
  };

  const clean = (markdown) =>
    markdown
      .replace(/[ \t]+\n/g, "\n")
      .replace(/\n{3,}/g, "\n\n")
      .replace(/\n\s*\n(\|)/g, "\n$1")
      .trim();

  const meta = (selector, attr) => {
    const node = document.querySelector(selector);
    if (!node) return "";
    return (attr ? node.getAttribute(attr) : node.textContent || "").trim();
  };

  if (platform === "wechat") {
    const root = document.querySelector("#js_content");
    if (!root) return { error: "未找到 #js_content，文章可能被删除、需登录或被风控页拦截" };
    return {
      title: meta("#activity-name") || document.title.trim(),
      author: meta("#js_name") || meta("#meta_content .rich_media_meta_text") || meta('meta[name="author"]', "content"),
      published: meta("#publish_time") || meta('meta[property="article:published_time"]', "content"),
      markdown: clean(render(root)),
      images,
    };
  }

  if (platform === "x") {
    // 新版 X 去掉了 data-testid，只能按结构取：推文容器是第一个 article，标题在 h1。
    // X Article 正文必须取 .x-article-body 整体：它常被切成多个顶层子块（段落段 + 代码块 + 段落段），
    // 取「首个 <p> 的最近 div」（class 形如 "contents [&>p]:mb-4"）只会拿到第一个段落段，长文会被截断。
    // 普通推文没有 <p>，正文在 class 含 whitespace-pre-wrap 的节点里。
    const scope = document.querySelector("article") || document.body;
    const titleNode = scope.querySelector("h1");
    const firstParagraph = scope.querySelector("p");
    const articleBody = document.querySelector(".x-article-body");
    const bodyRoot = articleBody || (firstParagraph ? firstParagraph.closest("div") : null);

    const pathParts = location.pathname.split("/").filter(Boolean);
    const handle = ["i", "home", "explore", "search", "notifications"].includes(pathParts[0]) ? "" : pathParts[0] || "";
    const nameText = handle
      ? [...scope.querySelectorAll(`a[href="/${handle}"]`)].map((n) => n.innerText.trim()).find(Boolean)
      : "";
    const author = [nameText, handle ? `@${handle}` : ""].filter(Boolean).join(" ");

    let markdown;
    if (bodyRoot) {
      markdown = clean(render(bodyRoot));
    } else {
      const blocks = [...scope.querySelectorAll('[class*="whitespace-pre-wrap"]')]
        .map((node) => node.innerText.trim())
        .filter(Boolean);
      const media = [...scope.querySelectorAll("img")]
        .map(imgSrc)
        .filter((url) => url && url.includes("twimg.com/media/"));
      markdown = clean(
        blocks.join("\n\n") +
          media.map((url) => `\n\n![](__IMG_${images.push(url) - 1}__)\n\n`).join(""),
      );
    }

    const timeNode = scope.querySelector("time[datetime]") || document.querySelector("time[datetime]");
    return {
      title: (titleNode ? titleNode.innerText : markdown.split("\n")[0]).slice(0, 60).trim(),
      author,
      published: timeNode ? timeNode.getAttribute("datetime") : "",
      markdown,
      images,
    };
  }

  const root = document.querySelector("article") || document.querySelector("main") || document.body;
  return {
    title: meta('meta[property="og:title"]', "content") || document.title.trim(),
    author: meta('meta[name="author"]', "content"),
    published:
      meta('meta[property="article:published_time"]', "content") ||
      meta("time[datetime]", "datetime"),
    markdown: clean(render(root)),
    images,
  };
}

const toDate = (raw) => {
  if (!raw) return "";
  const iso = /(\d{4})-(\d{2})-(\d{2})/.exec(raw);
  if (iso) return `${iso[1]}-${iso[2]}-${iso[3]}`;
  const cn = /(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日/.exec(raw);
  if (cn) return `${cn[1]}-${pad(cn[2])}-${pad(cn[3])}`;
  const parsed = new Date(raw);
  return Number.isNaN(parsed.getTime()) ? "" : parsed.toISOString().slice(0, 10);
};

// pbs.twimg.com 按 name 参数出图，orig 偶有 404，依次降级；路径自带扩展名时不能再塞 format，否则会 404
const imageCandidates = (raw) => {
  const url = new URL(raw);
  const list = [];
  if (url.hostname === "pbs.twimg.com") {
    const hasExt = /\.[a-z0-9]{3,4}$/i.test(url.pathname);
    for (const name of ["orig", "large", "medium"]) {
      const next = new URL(url);
      if (!hasExt && !next.searchParams.get("format")) next.searchParams.set("format", "jpg");
      next.searchParams.set("name", name);
      list.push(next.toString());
    }
  }
  list.push(raw);
  return [...new Set(list)];
};

const EXT_BY_TYPE = {
  "image/jpeg": ".jpg",
  "image/jpg": ".jpg",
  "image/png": ".png",
  "image/gif": ".gif",
  "image/webp": ".webp",
  "image/bmp": ".bmp",
};

// 只在拿不到响应 Content-Type 时才猜：公众号图片地址常是 /sz_mmbiz_png/<hash>/640 这种没有扩展名的形式
const extOf = (raw) => {
  const url = new URL(raw);
  const fmt = url.searchParams.get("wx_fmt") || url.searchParams.get("format");
  const mmbiz = /\/(?:sz_)?mmbiz_([a-z]+)\//.exec(url.pathname);
  const pathExt = /\.([a-z0-9]{3,4})$/i.exec(url.pathname);
  const candidate = (fmt || (mmbiz && mmbiz[1]) || (pathExt && pathExt[1]) || "jpg").toLowerCase();
  return EXT_BY_TYPE[`image/${candidate}`] || ".jpg";
};

const extOfResponse = (headers) => {
  const type = (headers?.["content-type"] || headers?.["Content-Type"] || "").split(";")[0].trim().toLowerCase();
  return EXT_BY_TYPE[type] || "";
};

// X 页面常不渲染 <time>，用 status id（snowflake）兜底推算发布日期
const publishedOf = (raw) => {
  const fromDom = toDate(raw);
  if (fromDom) return fromDom;
  const statusId = /\/status\/(\d+)/.exec(JOB.url)?.[1];
  if (platform !== "x" || !statusId) return "";
  return new Date(Number((BigInt(statusId) >> 22n) + 1288834974657n)).toISOString().slice(0, 10);
};

const yaml = (value) => `"${String(value).replace(/\\/g, "\\\\").replace(/"/g, '\\"')}"`;

const READY = {
  x: "article",
  wechat: "#js_content",
  web: "body",
};
// X 正文异步渲染，等内容节点出现；纯媒体推文没有这些节点，超时后照常提取
const X_CONTENT = 'article p, article [class*="whitespace-pre-wrap"]';

const task = await taskSpace(`clip import ${platform}`);
// 必须无条件新建页面：task.pages()[0] 在 ego-browser 下会拿到扩展接管的 chrome://newtab，
// 对它做 CDP 操作会被拒，page.goto 直接失败
const page = await task.newPage();

await page.goto(JOB.url, { timeout: 60000, waitUntil: "domcontentloaded" });
await page.waitForSelector(READY[platform], { timeout: 20000, state: "attached" });
if (platform === "x") {
  try {
    await page.waitForSelector(X_CONTENT, { timeout: 8000, state: "attached" });
  } catch {
    console.log("[note] 未等到 X 正文节点，按纯媒体推文处理");
  }
}

const data = await page.evaluate(extractInPage, platform);
if (data.error) throw new Error(data.error);
if (!data.markdown.trim()) throw new Error("正文为空，未写入任何文件");

const dirAbs = nodePath.join(JOB.vault, "attachments", "clips", dirName);
const dirRel = `attachments/clips/${dirName}`;
// 无图文章不建目录，否则 vault 会留下一批空壳目录
if (!JOB.dryRun && data.images.length) await fs.mkdir(dirAbs, { recursive: true });

const replacements = new Map();
for (const [index, raw] of data.images.entries()) {
  const placeholder = `__IMG_${index}__`;
  let name = `${pad(index + 1)}${extOf(raw)}`;
  let abs = nodePath.join(dirAbs, name);
  if (JOB.dryRun) {
    replacements.set(placeholder, raw);
    continue;
  }

  let failure = "";
  let saved = false;
  for (const candidate of imageCandidates(raw)) {
    try {
      const response = await page.fetch(candidate, { saveAs: abs, timeout: 30000 });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const { size } = await fs.stat(abs);
      if (size === 0) throw new Error("空文件");
      // 以响应真实类型为准校正扩展名：按 URL 猜会把 sz_mmbiz_png 存成 .jpg
      const actual = extOfResponse(response.headers);
      if (actual && actual !== nodePath.extname(name)) {
        const nextName = `${pad(index + 1)}${actual}`;
        const nextAbs = nodePath.join(dirAbs, nextName);
        await fs.rename(abs, nextAbs);
        name = nextName;
        abs = nextAbs;
      }
      if (size > MAX_IMAGE_BYTES) {
        try {
          execFileSync("/usr/bin/sips", ["-Z", String(MAX_IMAGE_EDGE), abs], { stdio: "ignore" });
          console.log(`[sips] ${name} 超过 2MB，已缩放到 ${MAX_IMAGE_EDGE}px`);
        } catch (error) {
          console.log(`[warn] sips 缩放失败，保留原图 ${name}：${error.message}`);
        }
      }
      saved = true;
      break;
    } catch (error) {
      failure = `${candidate}（${error.message}）`;
      await fs.rm(abs, { force: true });
    }
  }

  if (saved) replacements.set(placeholder, `${dirRel}/${name}`);
  else {
    console.log(`[warn] 图片下载失败，正文保留远程链接：${failure}`);
    replacements.set(placeholder, raw);
  }
}

let body = data.markdown;
for (const [placeholder, target] of replacements) body = body.split(placeholder).join(target);

const title = data.title || `clip-${hash8}`;
const frontmatter = [
  "---",
  "type: Clip",
  `source_url: ${yaml(JOB.url)}`,
  `platform: ${platform}`,
  `author: ${yaml(data.author)}`,
  `published: ${publishedOf(data.published)}`,
  `captured: ${captured}`,
  `status: ${JOB.status}`,
  ...(JOB.topics.length ? ["topics:", ...JOB.topics.map((topic) => `  - ${yaml(topic)}`)] : []),
  "---",
];

const noteText = `${frontmatter.join("\n")}\n\n# ${title}\n\n${body}\n`;
const baseName = title.replace(/[/\\:*?"<>|,]/g, " ").replace(/\s+/g, "-").replace(/^-+|-+$/g, "").slice(0, 80) || `clip-${hash8}`;
const notePath = nodePath.join(JOB.vault, `${baseName}.md`);

if (JOB.dryRun) {
  console.log(noteText);
  console.log(JSON.stringify({ dryRun: true, platform, note: notePath, images: data.images.length }, null, 2));
} else {
  const exists = await fs.stat(notePath).then(() => true, () => false);
  const finalPath = exists ? nodePath.join(JOB.vault, `${baseName}-${hash8}.md`) : notePath;
  await fs.writeFile(finalPath, noteText, "utf8");
  console.log(JSON.stringify({ note: finalPath, platform, images: data.images.length, dir: dirRel }, null, 2));
}

await task.finish({ keep: [] });

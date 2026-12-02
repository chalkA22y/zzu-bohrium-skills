import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import os from "node:os";
import { spawn } from "node:child_process";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = __dirname;
const WORK = path.join(ROOT, "runs");
const PORT = Number(process.env.DEMO_PORT || 58902);
const HOST = "127.0.0.1";

// 用哪个 Python：优先环境变量，其次本机常见位置，最后回退到 PATH 上的 python。
// 以前这里把作者本机的绝对路径写死，换一台电脑就必然起不来——"给别人看"时
// 这是第一个会踩的坑。
function resolvePython() {
  const cands = [
    process.env.DEMO_PYTHON,
    "C:\\Users\\ASUS\\.dsh\\dsh-runtimes\\dsh-primary-runtime\\dependencies\\python\\python.exe",
    process.env.LOCALAPPDATA ? path.join(process.env.LOCALAPPDATA, "Programs", "Python") : null,
  ].filter(Boolean);
  for (const c of cands) {
    try { if (c.toLowerCase().endsWith(".exe") && fs.existsSync(c)) return c; } catch { /* ignore */ }
    try { if (fs.existsSync(path.join(c, "python.exe"))) return path.join(c, "python.exe"); } catch { /* ignore */ }
  }
  return process.platform === "win32" ? "python" : "python3";
}
const PY = resolvePython();

// fitz(PyMuPDF) 的搜索路径：优先环境变量，否则用包内自带的 pylibs（若有）
const PYLIB = process.env.DEMO_PYLIB ||
  [path.join(ROOT, "pylibs"), "E:\\workspace\\bohr\\pylibs"]
    .find(p => { try { return fs.existsSync(p); } catch { return false; } }) || "";
const SCRIPT = path.join(ROOT, "run_demo.py");
const RENDER = path.join(ROOT, "render_page.py");
const IMG = path.join(ROOT, "runs", "img");

fs.mkdirSync(WORK, { recursive: true });
fs.mkdirSync(IMG, { recursive: true });

// 示例论文去哪找：先看 demo/papers/，再看相邻目录，最后看环境变量。
// 以前这里写死了作者本机的绝对路径，包被别人拿走时两张英文卡会点了没反应，
// 看起来就像坏了。找不到就如实从列表里剔除，不做假卡片。
const PAPER_DIRS = [
  path.join(ROOT, "papers"),
  path.join(ROOT, "..", "papers"),
  process.env.DEMO_PAPERS || "",
].filter(Boolean);

function findPaper(name) {
  for (const dir of PAPER_DIRS) {
    const p = path.join(dir, name);
    try { if (fs.existsSync(p)) return p; } catch { /* ignore */ }
  }
  return null;
}

const SAMPLES = {
  cn: {
    id: "cn",
    name: "中文双栏样本（自制，非真实发表论文）",
    desc: "3 页 · 中文 · 4 列作者名网格 + 通栏摘要 + 双栏正文 + 表格 + 中文参考文献",
    file: path.join(ROOT, "cn-sample.pdf"),
  },
  bert: {
    id: "bert",
    name: "BERT: Pre-training of Deep Bidirectional Transformers",
    desc: "arXiv 1810.04805v2 · 双栏 · 16 页 · 英文 · 含 6 处表格候选与 78 条参考文献条目识别",
    file: findPaper("bert.pdf"),
  },
  roberta: {
    id: "roberta",
    name: "RoBERTa: A Robustly Optimized BERT Pretraining Approach",
    desc: "arXiv 1907.11692 · 双栏 · 13 页 · 英文 · 首页有 4 列作者名网格（读序压力测试）",
    file: findPaper("roberta.pdf"),
  },
};

const MIME = { ".html": "text/html; charset=utf-8", ".json": "application/json; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".pdf": "application/pdf" };

const sendJson = (res, code, obj) => {
  const b = Buffer.from(JSON.stringify(obj), "utf8");
  res.writeHead(code, { "Content-Type": "application/json; charset=utf-8", "Content-Length": b.length, "Cache-Control": "no-store" });
  res.end(b);
};

function runPython(pdfPath, outPath) {
  return new Promise(resolve => {
    // 沙箱下不能用管道捕获子进程输出（EPERM），结果一律走文件
    const child = spawn(PY, [SCRIPT, "--pdf", pdfPath, "--out", outPath], {
      cwd: ROOT,
      stdio: "ignore",
      env: { ...process.env, PYTHONIOENCODING: "utf-8", PYTHONPATH: PYLIB, PYTHONDONTWRITEBYTECODE: "1" },
    });
    const started = Date.now();
    const timer = setTimeout(() => { try { child.kill(); } catch {} resolve({ ok: false, error: "解析超时（120 秒）" }); }, 120_000);
    child.on("error", e => { clearTimeout(timer); resolve({ ok: false, error: "无法启动 Python: " + e.message }); });
    child.on("exit", code => {
      clearTimeout(timer);
      if (code !== 0) return resolve({ ok: false, error: `解析进程退出码 ${code}；该文件可能不是有效 PDF 或已加密` });
      try {
        const raw = fs.readFileSync(outPath, "utf8");
        resolve({ ok: true, data: JSON.parse(raw), wall_ms: Date.now() - started });
      } catch (e) {
        resolve({ ok: false, error: "读取结果失败: " + e.message });
      }
    });
  });
}

function readBody(req, limit = 60 * 1024 * 1024) {
  return new Promise((resolve, reject) => {
    const chunks = []; let size = 0;
    req.on("data", d => { size += d.length; if (size > limit) { reject(new Error("文件太大（上限 60MB）")); req.destroy(); } else chunks.push(d); });
    req.on("end", () => resolve(Buffer.concat(chunks)));
    req.on("error", reject);
  });
}

function renderPageImage(pdfPath, pageNo, dpi) {
  return new Promise(resolve => {
    const key = path.basename(pdfPath).replace(/[^\w.\-]+/g, "_");
    const outPath = path.join(IMG, `${key}-p${pageNo}-${dpi}.jpg`);
    if (fs.existsSync(outPath)) return resolve({ ok: true, path: outPath, cached: true });
    const child = spawn(PY, [RENDER, "--pdf", pdfPath, "--page", String(pageNo),
                             "--dpi", String(dpi), "--out", outPath], {
      cwd: ROOT,
      stdio: "ignore",
      env: { ...process.env, PYTHONIOENCODING: "utf-8", PYTHONPATH: PYLIB, PYTHONDONTWRITEBYTECODE: "1" },
    });
    const timer = setTimeout(() => { try { child.kill(); } catch {} resolve({ ok: false, error: "渲染超时" }); }, 60_000);
    child.on("error", e => { clearTimeout(timer); resolve({ ok: false, error: "无法启动 Python: " + e.message }); });
    child.on("exit", code => {
      clearTimeout(timer);
      if (code !== 0 || !fs.existsSync(outPath)) return resolve({ ok: false, error: `页面渲染失败（退出码 ${code}）` });
      resolve({ ok: true, path: outPath, cached: false });
    });
  });
}

const server = http.createServer(async (req, res) => {
  const u = new URL(req.url, `http://${HOST}:${PORT}`);
  const p = decodeURIComponent(u.pathname);

  try {
    if (p === "/api/samples") {
      // 只列出文件真在位的示例：宁可少一张卡，也不要给一张点了报错的卡
      const avail = Object.values(SAMPLES)
        .filter(s => { try { return fs.existsSync(s.file); } catch { return false; } })
        .map(s => ({ id: s.id, name: s.name, desc: s.desc }));
      return sendJson(res, 200, { samples: avail });
    }

    if (p === "/api/analyze" && req.method === "POST") {
      const stamp = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
      let pdfPath, label;
      if (u.searchParams.get("sample")) {
        const s = SAMPLES[u.searchParams.get("sample")];
        if (!s) return sendJson(res, 404, { ok: false, error: "没有这个示例" });
        if (!fs.existsSync(s.file)) {
          return sendJson(res, 500, {
            ok: false,
            error: `这个示例需要本机有 ${path.basename(s.file)}；把它放进 demo/papers/ 就能用，`
                 + `或者直接把自己的 PDF 拖进页面。`,
          });
        }
        pdfPath = s.file; label = s.name;
      } else {
        const body = await readBody(req);
        const rawName = u.searchParams.get("name") || "upload.pdf";
        const safe = String(rawName).replace(/[^\w.\-\u4e00-\u9fa5]+/g, "_").slice(-80) || "upload.pdf";
        pdfPath = path.join(WORK, `${stamp}-${safe.endsWith(".pdf") ? safe : safe + ".pdf"}`);
        fs.writeFileSync(pdfPath, body);
        label = rawName;
      }
      const outPath = path.join(WORK, `${stamp}.json`);
      const r = await runPython(pdfPath, outPath);
      if (!r.ok) return sendJson(res, 500, { ok: false, error: r.error });
      r.data.label = label;
      r.data.wall_ms = r.wall_ms;
      // 供 /api/page-image 定位同一份 PDF：示例用 sample id，上传件用 WORK 里的文件名
      r.data.pdfId = u.searchParams.get("sample") || path.basename(pdfPath);
      if (!u.searchParams.get("sample")) r.data.file.uploaded_as = label;
      return sendJson(res, 200, { ok: true, data: r.data });
    }

    if (p === "/api/page-image") {
      const pdfId = u.searchParams.get("pdf") || u.searchParams.get("sample") || "";
      const pageNo = Math.max(1, Number(u.searchParams.get("page") || 1));
      const dpi = Math.min(220, Math.max(40, Number(u.searchParams.get("dpi") || 80)));
      let pdfPath;
      if (SAMPLES[pdfId]) pdfPath = SAMPLES[pdfId].file;
      else {
        const cand = path.join(WORK, path.basename(pdfId));
        if (!cand.startsWith(WORK) || !fs.existsSync(cand)) {
          return sendJson(res, 404, { ok: false, error: "找不到这个 PDF" });
        }
        pdfPath = cand;
      }
      const r = await renderPageImage(pdfPath, pageNo, dpi);
      if (!r.ok) return sendJson(res, 500, { ok: false, error: r.error });
      const buf = fs.readFileSync(r.path);
      res.writeHead(200, { "Content-Type": "image/jpeg", "Content-Length": buf.length,
                           "Cache-Control": "public, max-age=3600" });
      return res.end(buf);
    }

    if (p === "/api/feedback" && req.method === "POST") {
      const body = JSON.parse((await readBody(req, 2 * 1024 * 1024)).toString("utf8"));
      body.receivedAt = new Date().toISOString();
      fs.writeFileSync(path.join(ROOT, "feedback.json"), JSON.stringify(body, null, 2), "utf8");
      const hist = path.join(ROOT, "feedback-history");
      fs.mkdirSync(hist, { recursive: true });
      fs.writeFileSync(path.join(hist, `fb-${Date.now()}.json`), JSON.stringify(body, null, 2), "utf8");
      return sendJson(res, 200, { ok: true, path: path.join(ROOT, "feedback.json") });
    }

    // 静态文件
    let rel = p === "/" ? "/index.html" : p;
    const abs = path.join(ROOT, rel);
    if (!abs.startsWith(ROOT)) return sendJson(res, 403, { ok: false, error: "forbidden" });
    fs.readFile(abs, (err, buf) => {
      if (err) { res.writeHead(404, { "Content-Type": "text/plain; charset=utf-8" }); res.end("404 " + rel); return; }
      res.writeHead(200, { "Content-Type": MIME[path.extname(abs).toLowerCase()] || "application/octet-stream", "Content-Length": buf.length, "Cache-Control": "no-store" });
      res.end(buf);
    });
  } catch (e) {
    sendJson(res, 500, { ok: false, error: String(e && e.message || e) });
  }
});

server.listen(PORT, HOST, () => {
  console.log(`一键体验已启动: http://${HOST}:${PORT}/`);
  console.log(`Python: ${PY}`);
  console.log(`工作目录: ${WORK}`);
});
server.on("error", e => { console.error("启动失败:", e.message); process.exit(1); });

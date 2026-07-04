'use strict';
/**
 * Web-Dev Agent — лёгкий дашборд обработчика файлов.
 *
 * Без внешних зависимостей (только стандартная библиотека Node).
 * Показывает содержимое общей папки, отчёты *.result.json и позволяет
 * открыть/скачать любой файл (в т.ч. сконвертированный Markdown).
 *
 * Порт задаётся переменной окружения PORT (по умолчанию 5183).
 */

const http = require('http');
const fs = require('fs');
const path = require('path');

const WORKSPACE = process.env.WORKSPACE || '/app/workspace';
const PORT = parseInt(process.env.PORT || '5183', 10);

const CT = {
  '.md': 'text/markdown; charset=utf-8',
  '.txt': 'text/plain; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.pdf': 'application/pdf',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.html': 'text/html; charset=utf-8',
};

function esc(s) {
  return String(s).replace(/[&<>"]/g, (c) =>
    ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
}

function listFiles() {
  try {
    return fs.readdirSync(WORKSPACE)
      .filter((f) => fs.statSync(path.join(WORKSPACE, f)).isFile())
      .sort();
  } catch (e) {
    return [];
  }
}

function readResults() {
  return listFiles()
    .filter((f) => f.endsWith('.result.json'))
    .map((f) => {
      try { return JSON.parse(fs.readFileSync(path.join(WORKSPACE, f), 'utf8')); }
      catch (e) { return null; }
    })
    .filter(Boolean);
}

function renderDashboard() {
  const files = listFiles();
  const results = readResults();

  const rows = files.map((f) => {
    const size = fs.statSync(path.join(WORKSPACE, f)).size;
    return `<tr><td><a href="/file/${encodeURIComponent(f)}">${esc(f)}</a></td>` +
           `<td class="num">${size}</td></tr>`;
  }).join('');

  const cards = results.map((r) => {
    const ok = r.ok ? 'ok' : 'err';
    const outs = (r.outputs || []).map((o) => esc(path.basename(o))).join(', ');
    return `<div class="card ${ok}">
      <b>${esc(r.operation || r.job || '?')}</b>
      <span class="badge ${ok}">${r.ok ? 'OK' : 'ОШИБКА'}</span>
      <div class="muted">${esc(outs || r.error || '')}</div>
    </div>`;
  }).join('');

  return `<!doctype html><html lang="ru"><head><meta charset="utf-8">
  <meta http-equiv="refresh" content="10">
  <title>File Processor — дашборд</title>
  <style>
    body{font-family:system-ui,sans-serif;margin:2rem;background:#0f1115;color:#e6e6e6}
    h1{font-size:1.3rem} h2{font-size:1rem;color:#9aa}
    table{border-collapse:collapse;width:100%;max-width:640px}
    td{padding:.35rem .6rem;border-bottom:1px solid #222}
    a{color:#6cf;text-decoration:none} .num{color:#889;text-align:right}
    .card{display:inline-block;margin:.3rem;padding:.5rem .8rem;border-radius:8px;
      background:#171a21;border:1px solid #262b36;min-width:180px}
    .card.err{border-color:#5c2b2b} .badge{font-size:.7rem;padding:.1rem .4rem;border-radius:6px}
    .badge.ok{background:#1f5c2b} .badge.err{background:#5c2b2b}
    .muted{color:#889;font-size:.8rem;margin-top:.3rem}
  </style></head><body>
  <h1>🗂️ Многофункциональный обработчик файлов</h1>
  <p class="muted">Общая папка: ${esc(WORKSPACE)} · автообновление 10с</p>
  <h2>Результаты (${results.length})</h2>
  <div>${cards || '<span class="muted">пока пусто</span>'}</div>
  <h2>Файлы (${files.length})</h2>
  <table>${rows || '<tr><td class="muted">пусто</td></tr>'}</table>
  </body></html>`;
}

const server = http.createServer((req, res) => {
  if (req.url === '/' || req.url === '/index.html') {
    const html = renderDashboard();
    res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
    res.end(html);
    return;
  }
  if (req.url.startsWith('/file/')) {
    const name = decodeURIComponent(req.url.slice('/file/'.length));
    const full = path.join(WORKSPACE, path.basename(name)); // защита от traversal
    if (!fs.existsSync(full)) { res.writeHead(404); res.end('not found'); return; }
    const ct = CT[path.extname(full).toLowerCase()] || 'application/octet-stream';
    res.writeHead(200, { 'Content-Type': ct });
    fs.createReadStream(full).pipe(res);
    return;
  }
  res.writeHead(404); res.end('not found');
});

server.listen(PORT, '0.0.0.0', () => {
  console.log(`Web-Dev Agent (дашборд) слушает :${PORT}, workspace=${WORKSPACE}`);
});

'use strict';
// ── Хелперы ──────────────────────────────────────────────────────────────
const $ = (s, r = document) => r.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
async function api(method, path, body) {
  const opt = { method, headers: {} };
  if (body !== undefined) { opt.headers['Content-Type'] = 'application/json'; opt.body = JSON.stringify(body); }
  const r = await fetch(path, opt);
  return r.json();
}
const fmtSize = n => n > 1e6 ? (n/1e6).toFixed(1)+' MB' : n > 1e3 ? (n/1e3).toFixed(1)+' KB' : n+' B';

// ── Навигация по вкладкам ────────────────────────────────────────────────
let current = 'overview';
const renderers = {};
document.querySelectorAll('#nav button').forEach(b => b.onclick = () => {
  document.querySelectorAll('#nav button').forEach(x => x.classList.remove('active'));
  b.classList.add('active');
  document.querySelectorAll('main > section').forEach(s => s.classList.add('hidden'));
  $('#tab-' + b.dataset.tab).classList.remove('hidden');
  current = b.dataset.tab;
  (renderers[current] || (()=>{}))();
});

// ── Пилюли статуса сервисов (в шапке, обновляются постоянно) ──────────────
async function refreshPills() {
  try {
    const s = await api('GET', '/api/system');
    $('#pills').innerHTML = Object.entries(s.services).map(([name, v]) =>
      `<span class="pill"><span class="dot ${v.up?'up':'down'}"></span>${esc(name)}${v.ms!=null?` <span class="muted">${v.ms}ms</span>`:''}</span>`
    ).join('');
    window._sys = s;
    if (current === 'overview') renderers.overview(s);
  } catch(e) { $('#pills').innerHTML = '<span class="pill err">API недоступен</span>'; }
}

// ── Мониторинг ───────────────────────────────────────────────────────────
renderers.overview = (s) => {
  s = s || window._sys; if (!s) return;
  const svc = Object.entries(s.services).map(([n,v]) =>
    `<tr><td><span class="dot ${v.up?'up':'down'}"></span> ${esc(n)}</td>
     <td class="${v.up?'ok':'err'}">${v.up?'UP':'DOWN'}</td>
     <td class="muted">${v.ms!=null?v.ms+' ms':(v.error?esc(v.error):'—')}</td></tr>`).join('');
  const tiers = Object.entries(s.llm).map(([tier, list]) =>
    `<tr><td>${esc(tier)}</td><td>${list.map(p=>`<span class="tag ${p.available?'':'muted'}">${esc(p.provider)}:${esc(p.model)}${p.available?'':' ✗'}</span>`).join('')}</td></tr>`).join('');
  $('#tab-overview').innerHTML = `
    <h2 class="section">Состояние системы</h2>
    <div class="grid">
      <div class="card"><h3>Скилы</h3><div class="big">${s.skills_count}</div></div>
      <div class="card"><h3>Файлы в workspace</h3><div class="big">${s.workspace_files}</div></div>
      <div class="card"><h3>Коллекции БД</h3><div class="big">${s.collections.length}</div>
        <div class="muted">${s.collections.map(c=>esc(c.name)+' ('+c.points+')').join(', ')||'нет'}</div></div>
      <div class="card"><h3>Модели Ollama</h3><div class="big">${s.ollama_models.length}</div>
        <div class="muted">${s.ollama_models.map(esc).join(', ')||'недоступно'}</div></div>
    </div>
    <div class="grid" style="margin-top:1rem">
      <div class="card" style="grid-column:1/-1"><h3>Сервисы</h3><table><tbody>${svc}</tbody></table></div>
      <div class="card" style="grid-column:1/-1"><h3>LLM-маршрутизация (тиры)</h3><table><tbody>${tiers}</tbody></table></div>
    </div>`;
};

// ── Файлы ────────────────────────────────────────────────────────────────
renderers.files = async () => {
  const files = await api('GET', '/api/files');
  $('#tab-files').innerHTML = `
    <h2 class="section">Файлы рабочей папки</h2>
    <div class="card" style="margin-bottom:1rem">
      <input type="file" id="upl" multiple>
      <div class="muted" style="margin-top:.4rem;font-size:.8rem">Загрузите документы — их можно конвертировать, обрабатывать и добавлять в БД.</div>
    </div>
    <div class="card"><table><thead><tr><th>Имя</th><th>Тип</th><th>Размер</th><th></th></tr></thead>
    <tbody>${files.map(f=>`<tr>
      <td><a href="/api/files/${encodeURIComponent(f.name)}" target="_blank">${esc(f.name)}</a></td>
      <td><span class="badge">${esc(f.ext||'—')}</span></td><td class="muted">${fmtSize(f.size)}</td>
      <td><button class="act danger" data-del="${esc(f.name)}">✕</button></td></tr>`).join('')||'<tr><td class="muted">пусто</td></tr>'}</tbody></table></div>`;
  $('#upl').onchange = async e => {
    for (const file of e.target.files) {
      const fd = new FormData(); fd.append('file', file);
      await fetch('/api/files', { method:'POST', body: fd });
    }
    renderers.files();
  };
  $('#tab-files').querySelectorAll('[data-del]').forEach(b => b.onclick = async () => {
    await api('DELETE', '/api/files/' + encodeURIComponent(b.dataset.del)); renderers.files();
  });
};

// ── Скилы ────────────────────────────────────────────────────────────────
renderers.skills = async () => {
  const list = await api('GET', '/api/skills');
  const byCat = {}; list.forEach(s => (byCat[s.category] ||= []).push(s));
  $('#tab-skills').innerHTML = `
    <h2 class="section">Скилы (${list.length})</h2>
    <div class="grid" style="grid-template-columns:1fr 1.3fr">
      <div>${Object.entries(byCat).map(([cat, arr]) => `<div class="card" style="margin-bottom:.8rem">
        <h3>${esc(cat)}</h3>${arr.map(s=>`<div class="skill" data-skill='${esc(JSON.stringify(s))}'>
          <div class="flex"><b>${esc(s.name)}</b>${s.tier?`<span class="badge llm">${esc(s.tier)}</span>`:''}</div>
          <div class="t">${esc(s.description)}</div></div>`).join('')}</div>`).join('')}</div>
      <div class="card" id="skill-run"><h3>Запуск скила</h3><div class="muted">Выберите скил слева.</div></div>
    </div>`;
  $('#tab-skills').querySelectorAll('[data-skill]').forEach(el => el.onclick = () => {
    const s = JSON.parse(el.dataset.skill);
    const params = Object.entries(s.params||{}).map(([k,v])=>`${k}: ${v}`).join('\n');
    $('#skill-run').innerHTML = `<h3>${esc(s.name)}</h3><div class="muted" style="margin-bottom:.6rem">${esc(s.description)}</div>
      <label>Параметры (JSON)</label><textarea id="sk-args">{}</textarea>
      <div class="muted" style="font-size:.75rem;margin:.3rem 0">${esc(params)}</div>
      <div class="flex" style="margin-top:.5rem"><button class="act" id="sk-run">Выполнить</button>
      <label class="flex" style="margin:0"><input type="checkbox" id="sk-bg" style="width:auto"> фоном</label></div>
      <div class="out hidden" id="sk-out"></div>`;
    $('#sk-run').onclick = async () => {
      let args; try { args = JSON.parse($('#sk-args').value||'{}'); } catch(e){ alert('Некорректный JSON'); return; }
      const out = $('#sk-out'); out.classList.remove('hidden'); out.textContent = '⏳ выполняется...';
      const bg = $('#sk-bg').checked;
      const r = await api('POST', `/api/skills/${encodeURIComponent(s.name)}/run`, { args, background: bg });
      if (r.task_id) { pollTask(r.task_id, t => out.textContent = fmtTask(t)); }
      else out.textContent = JSON.stringify(r, null, 2);
    };
  });
};

// ── RAG / БД ─────────────────────────────────────────────────────────────
renderers.rag = async () => {
  const cols = await api('GET', '/api/rag/collections');
  $('#tab-rag').innerHTML = `
    <h2 class="section">Векторная база (Qdrant)</h2>
    <div class="card" style="margin-bottom:1rem"><h3>Коллекции</h3>
      <table><thead><tr><th>Коллекция</th><th>Точек</th><th>Источники</th><th></th></tr></thead><tbody>
      ${cols.map(c=>`<tr><td><b>${esc(c.name)}</b></td><td>${c.points??'—'}</td>
        <td class="muted">${(c.sources||[]).map(esc).join(', ')||'—'}</td>
        <td><button class="act danger" data-drop="${esc(c.name)}">удалить</button></td></tr>`).join('')||'<tr><td class="muted">пусто</td></tr>'}
      </tbody></table></div>
    <div class="grid" style="grid-template-columns:1fr 1fr">
      <div class="card"><h3>Ингестия файла</h3>
        <label>Имя файла (из workspace)</label><input id="ig-path" placeholder="lecture.pdf">
        <label style="margin-top:.5rem">Коллекция</label><input id="ig-col" value="default">
        <button class="act" id="ig-run" style="margin-top:.6rem">Добавить в БД</button><div class="out hidden" id="ig-out"></div></div>
      <div class="card"><h3>Поиск / RAG-ответ</h3>
        <label>Запрос</label><input id="q-text" placeholder="ваш вопрос...">
        <div class="row" style="margin-top:.5rem"><div><label>Коллекция</label><input id="q-col" value="default"></div>
          <div><label>top_k</label><input id="q-k" type="number" value="5"></div></div>
        <div class="flex"><button class="act" id="q-search">Поиск</button><button class="act ghost" id="q-answer">RAG-ответ</button></div>
        <div class="out hidden" id="q-out"></div></div>
    </div>`;
  $('#tab-rag').querySelectorAll('[data-drop]').forEach(b=>b.onclick=async()=>{
    if(confirm('Удалить коллекцию '+b.dataset.drop+'?')){ await api('DELETE','/api/rag/collections/'+encodeURIComponent(b.dataset.drop)); renderers.rag(); }});
  $('#ig-run').onclick = async () => {
    const out=$('#ig-out'); out.classList.remove('hidden'); out.textContent='⏳...';
    const r = await api('POST','/api/rag/ingest',{path:$('#ig-path').value,collection:$('#ig-col').value});
    pollTask(r.task_id, t => { out.textContent = fmtTask(t); if(t.status==='done') renderers.rag(); });
  };
  $('#q-search').onclick = async () => {
    const out=$('#q-out'); out.classList.remove('hidden'); out.textContent='⏳...';
    const r = await api('POST','/api/rag/search',{query:$('#q-text').value,collection:$('#q-col').value,top_k:+$('#q-k').value});
    out.textContent = r.ok ? r.hits.map(h=>`[${h.score.toFixed(3)}] ${h.source}#${h.chunk}\n${h.text.slice(0,200)}...`).join('\n\n') : ('Ошибка: '+r.error);
  };
  $('#q-answer').onclick = async () => {
    const out=$('#q-out'); out.classList.remove('hidden'); out.textContent='⏳ генерация ответа...';
    const r = await api('POST','/api/rag/query',{query:$('#q-text').value,collection:$('#q-col').value,top_k:+$('#q-k').value});
    pollTask(r.task_id, t => out.textContent = t.status==='done' ? (t.result.answer+'\n\nИсточники: '+JSON.stringify(t.result.sources)) : fmtTask(t));
  };
};

// ── Академические работы ─────────────────────────────────────────────────
renderers.academic = () => {
  $('#tab-academic').innerHTML = `
    <h2 class="section">Академические работы (українською)</h2>
    <div class="grid" style="grid-template-columns:1fr 1fr">
      <div class="card"><h3>Параметры работы</h3>
        <label>Тема</label><input id="ac-topic" placeholder="Багатоагентні системи та RAG">
        <div class="row" style="margin-top:.5rem">
          <div><label>Тип</label><select id="ac-type"><option>реферат</option><option selected>курсова</option><option>дипломна</option><option>самостійна</option></select></div>
          <div><label>Источники (папка/файл в workspace)</label><input id="ac-src" placeholder="sources"></div>
        </div>
        <div class="row"><div><label>Коллекция БД</label><input id="ac-col" value="coursework"></div>
          <div><label>Форматы</label><input id="ac-fmt" value="md,docx,pdf"></div></div>
        <h3 style="margin-top:.6rem">Титульный лист</h3>
        <div class="row"><div><label>ВНЗ</label><input id="m-uni" placeholder="Львівська політехніка"></div>
          <div><label>Кафедра</label><input id="m-dep"></div></div>
        <div class="row"><div><label>Дисциплина</label><input id="m-dis"></div>
          <div><label>Автор</label><input id="m-author" placeholder="ст. гр. КН-41 ..."></div></div>
        <div class="row"><div><label>Керівник</label><input id="m-sup"></div>
          <div><label>Місто / Рік</label><input id="m-city" placeholder="Львів"> </div>
          <div><input id="m-year" placeholder="2026"></div></div>
        <button class="act" id="ac-run" style="margin-top:.6rem">Написать работу</button>
      </div>
      <div class="card"><h3>Результат</h3><div class="out" id="ac-out">Заполните параметры и нажмите «Написать работу».
Использует локальную модель (для украинского — Lapa LLM).</div></div>
    </div>`;
  $('#ac-run').onclick = async () => {
    const out = $('#ac-out'); out.textContent = '⏳ пишем работу (может занять минуты на локальной модели)...';
    const meta = { university:$('#m-uni').value, department:$('#m-dep').value, discipline:$('#m-dis').value,
      author:$('#m-author').value, supervisor:$('#m-sup').value, city:$('#m-city').value, year:$('#m-year').value };
    const r = await api('POST','/api/academic/write',{
      topic:$('#ac-topic').value, work_type:$('#ac-type').value, sources:$('#ac-src').value||null,
      collection:$('#ac-col').value, meta, formats:$('#ac-fmt').value.split(',').map(s=>s.trim()) });
    pollTask(r.task_id, t => {
      if (t.status==='done') {
        const res = t.result;
        out.innerHTML = `<b>Готово!</b>\nТип: ${esc(res.work_type)}\n\nПлан:\n` +
          res.outline.map(s=>`  ${s.number} ${esc(s.title)}` + (s.subsections.length?'\n    '+s.subsections.map(esc).join('\n    '):'')).join('\n') +
          `\n\nФайлы:\n` + res.files.map(f=>{const n=f.split(/[\\/]/).pop();return `  <a href="/api/files/${encodeURIComponent(n)}" target="_blank">⬇ ${esc(n)}</a>`;}).join('\n');
      } else out.textContent = fmtTask(t);
    });
  };
};

// ── Задачи ───────────────────────────────────────────────────────────────
renderers.tasks = async () => {
  const [tasks, jobs] = await Promise.all([api('GET','/api/tasks'), api('GET','/api/jobs')]);
  $('#tab-tasks').innerHTML = `
    <h2 class="section">Задачи и очередь</h2>
    <div class="card" style="margin-bottom:1rem"><h3>Фоновые задачи (${tasks.length})</h3>
      <table><thead><tr><th>Скил</th><th>Метка</th><th>Статус</th></tr></thead><tbody>
      ${tasks.map(t=>`<tr><td>${esc(t.kind)}</td><td class="muted">${esc((t.label||'').slice(0,40))}</td>
        <td class="status-${t.status}">${esc(t.status)}</td></tr>`).join('')||'<tr><td class="muted">нет</td></tr>'}</tbody></table></div>
    <div class="grid" style="grid-template-columns:1fr 1fr">
      <div class="card"><h3>Очередь (${jobs.pending.length}) / выполнено (${jobs.done.length})</h3>
        <div class="muted" style="font-size:.8rem">${jobs.pending.map(esc).join('<br>')||'очередь пуста'}</div></div>
      <div class="card"><h3>Результаты (${jobs.results.length})</h3>
        ${jobs.results.slice(-10).reverse().map(r=>`<div class="skill"><b class="${r.ok?'ok':'err'}">${r.ok?'OK':'ОШИБКА'}</b>
          ${esc(r.operation||r.skill||r.job||'')}</div>`).join('')||'<div class="muted">нет</div>'}</div>
    </div>`;
};

// ── Поллинг задач ────────────────────────────────────────────────────────
function fmtTask(t){ return t.status==='done' ? JSON.stringify(t.result,null,2)
  : t.status==='error' ? ('Ошибка: '+t.error) : '⏳ '+t.status+'...'; }
function pollTask(id, cb){
  const tick = async () => {
    const t = await api('GET','/api/tasks/'+id); cb(t);
    if (t.status==='running') setTimeout(tick, 1500);
  };
  tick();
}

// ── Старт ────────────────────────────────────────────────────────────────
refreshPills();
setInterval(refreshPills, 5000);
renderers.overview();

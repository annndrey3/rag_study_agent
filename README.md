# 🗂️ Многофункциональный обработчик файлов

Мультиагентная система обработки документов на топовых open-source библиотеках.
«Мозг» планирует операции, воркер их исполняет, дашборд показывает результат —
всё связано через общую папку `shared_workspace`.

## Возможности

Единый движок [`processor`](agents/study/processor/) поверх проверенных библиотек:

| Библиотека | Назначение |
|---|---|
| **MarkItDown** (Microsoft) | любой документ → Markdown/текст |
| **PyMuPDF** (fitz) | merge/split/rotate, извлечение текста/картинок, рендер, сжатие, водяной знак |
| **pikepdf** (qpdf) | шифрование/дешифрование, ремонт, линеаризация |
| **Pillow + img2pdf** | конвертация/ресайз/сжатие изображений, картинки → PDF |
| **OCRmyPDF + Tesseract** | текстовый слой в сканах, OCR изображений |

### 20 операций движка

```
convert              любой файл -> Markdown
pdf.merge            склеить несколько PDF
pdf.split            разбить на страницы/диапазоны
pdf.delete_pages     удалить страницы
pdf.rotate           повернуть страницы
pdf.extract_text     извлечь текст
pdf.extract_images   извлечь встроенные изображения
pdf.to_images        отрендерить страницы в PNG
pdf.compress         сжать
pdf.watermark        диагональный водяной знак
pdf.encrypt          зашифровать (AES-256)
pdf.decrypt          снять пароль
pdf.repair           починить/линеаризовать
pdf.info             метаданные и статистика
ocr.pdf              добавить текстовый слой в скан
ocr.image            распознать текст на картинке
image.convert        сменить формат
image.resize         изменить размер
image.compress       пересжать
image.to_pdf         изображения -> PDF
```

## Архитектура

```
                 shared_workspace/  (общий том, обмен файлами и задачами)
                        ▲   ▲   ▲   ▲
   ┌────────────────┐   │   │   │   │   ┌──────────────────┐
   │ orchestrator   │───┘   │   │   └───│ web-agent        │
   │ «мозг» :5182   │       │   │       │ дашборд :5183    │
   │ планирует      │       │   │       │ показывает файлы │
   │ *.job.json     │       │   │       └──────────────────┘
   └────────────────┘       │   │
   ┌────────────────┐       │   │       ┌──────────────────┐
   │ study-agent    │───────┘   └───────│ markitdown-mcp   │
   │ воркер  :5181  │                   │ «глаза»  :5180   │
   │ исполняет      │  (опц. USE_MCP)   │ convert_to_md    │
   │ операции       │──────────────────▶│                  │
   └────────────────┘                   └──────────────────┘
```

| Сервис | Порт | Роль |
|---|---|---|
| `markitdown-mcp` | **5180** | MCP-сервер MarkItDown («глаза»), инструмент `convert_to_markdown` |
| `study-agent` | **5181** | воркер: исполняет **любые скилы** (core+processor); JSON-статус на `/` |
| `orchestrator` | **5182** | «мозг» на `core.Router`: цель → план из скилов → job-файлы |
| `web-agent` | **5183** | простой дашборд: список файлов, просмотр Markdown |
| `ollama` | **5184** | локальные модели (**опционально**, профиль `local-ollama`) |
| `qdrant` | **5185** | векторная база для RAG (том `qdrant_data`) |
| `webui` | **5186** | **панель управления** (FastAPI): мониторинг, БД, скилы, академика |

> Оркестратор и воркер работают на едином образе `pdf-platform` (содержит
> пакеты `core` + `processor`), различаясь командой запуска.

## Запуск

```bash
cp .env.example .env      # настрой модели/ключи (см. .env.example)
docker compose up --build
```

Затем открой **панель управления** — http://localhost:5186

Панель ([`webui/`](webui/), FastAPI + SPA) даёт всё через браузер:
- **Мониторинг** — живой статус всех сервисов (пинг), LLM-тиры, модели Ollama, коллекции БД;
- **Файлы** — загрузка/скачивание/удаление в workspace;
- **Скилы** — запуск любого из 29 скилов с параметрами (синхронно/фоном);
- **RAG / БД** — коллекции Qdrant (точки, источники, удаление), ингестия, поиск, RAG-ответ;
- **Академические** — форма (тема, тип работы, титульный лист, источники) → генерация → скачивание DOCX/PDF;
- **Задачи** — фоновые задачи и очередь с результатами.

Прочие эндпоинты: простой дашборд http://localhost:5183, Qdrant UI
http://localhost:5185/dashboard, статусы агентов на 5181/5182.

Положи файлы в `shared_workspace/` — система подхватит их автоматически.
Поставь цель (`GOAL=...` или `shared_workspace/goal.txt`) — оркестратор
спланирует её в скилы, воркер исполнит, дашборд покажет результат.

### Модели: локальная Ollama

По умолчанию сервисы используют **нативную Ollama на хосте** (сохраняя GPU
и уже скачанные модели) через `host.docker.internal`. Ничего поднимать не надо —
достаточно, чтобы `ollama serve` работал на хосте.

Полностью самодостаточный вариант (контейнерная Ollama на 5184):

```bash
docker compose --profile local-ollama up --build
# затем один раз загрузить модели в контейнер:
docker compose exec ollama ollama pull gemma2:2b
docker compose exec ollama ollama pull nomic-embed-text
```

### Ручные задачи и планы

Задачу можно положить как `<имя>.job.json` в `shared_workspace/`, в двух формах:

```json
{ "skill": "academic.write", "args": {"topic": "...", "work_type": "курсова"} }
```
```json
{ "operation": "pdf.merge", "inputs": ["a.pdf", "b.pdf"], "output": "merged.pdf" }
```

Воркер выполнит и создаст `<имя>.result.json`, переименовав задачу в `.job.done`.

## Как ставить задачи вручную

Положи `<имя>.job.json` в `shared_workspace/`:

```json
{
  "operation": "pdf.merge",
  "inputs": ["a.pdf", "b.pdf"],
  "output": "merged.pdf",
  "params": {}
}
```

Воркер выполнит операцию, создаст `<имя>.result.json` и переименует задачу в `.job.done`.

Пакетный план из нескольких задач — файл `shared_workspace/plan.json`:

```json
{ "jobs": [
  { "name": "step1", "operation": "pdf.compress", "inputs": ["big.pdf"] },
  { "name": "step2", "operation": "pdf.watermark", "inputs": ["big.pdf"], "params": {"text": "DRAFT"} }
]}
```

## CLI (без Docker)

Движок можно вызывать напрямую:

```bash
cd agents/study
pip install -r requirements.txt

python -m processor ops                                   # список операций
python -m processor convert doc.pdf -o doc.md
python -m processor pdf.merge a.pdf b.pdf -o merged.pdf
python -m processor pdf.split report.pdf --param ranges='["1-3","4-8"]'
python -m processor pdf.to_images scan.pdf --param dpi=200
python -m processor image.resize photo.png --param scale=0.5
python -m processor pdf.encrypt secret.pdf --param password=1234
```

Разовый прогон воркера (обработать всё, что лежит в папке, и выйти):

```bash
WORKSPACE=./shared_workspace python agent.py once
```

## 🧠 Платформа: сеть скилов (`core/`)

Поверх файлового движка построен платформенный слой — основа масштабируемой
«сети скилов» с поддержкой локальных моделей (Ollama) и OpenAI.

| Модуль | Роль |
|---|---|
| [`core/policy.py`](core/policy.py) | маршрутизация **по типу задачи**: тир → провайдер/модель |
| [`core/llm.py`](core/llm.py) | единый LLM-шлюз (OpenAI-совместимый) с fallback |
| [`core/skills.py`](core/skills.py) | реестр скилов: `Skill`, `SkillRegistry`, `@skill` |
| [`core/registry.py`](core/registry.py) | 28 скилов: processor + LLM + RAG в едином реестре |
| [`core/orchestrator.py`](core/orchestrator.py) | роутер: цель → план из скилов → исполнение |
| [`core/rag/`](core/rag/) | RAG: ингестия в Qdrant + семантический поиск + ответ с цитатами |

### Маршрутизация по типу задачи

Каждый скил объявляет **тир**, политика переводит его в провайдера:

| Тир | Назначение | Приоритет |
|---|---|---|
| `fast` | черновое/объёмное | Ollama → OpenAI |
| `quality` | сложное/финал | OpenAI → Ollama |
| `long` | большой контекст | OpenAI → Ollama |
| `embed` | эмбеддинги (мультиязычные) | Ollama `bge-m3` → OpenAI |

Всё переопределяется env: `OLLAMA_BASE_URL`, `OPENAI_API_KEY`,
`LLM_FAST_MODEL`, `LLM_QUALITY_MODEL`, `LLM_EMBED_MODEL`.

### CLI платформы

```bash
pip install -r core/requirements.txt          # openai SDK + qdrant-client

python -m core skills                          # 28 скилов по категориям
python -m core health                          # статус тиров/провайдеров
python -m core run pdf.info --arg inputs='["a.pdf"]'
python -m core run text.summarize --arg text="..." --arg tier=fast
python -m core goal "конвертируй все pdf в markdown" --workspace ./ws
```

`goal` планирует шаги LLM-планировщиком (тир `quality`); если LLM недоступен —
автоматический откат на детерминированную эвристику.

### Пример: локальная модель через Ollama

```bash
ollama pull qwen2.5:3b
LLM_FAST_MODEL=qwen2.5:3b python -m core run text.summarize --arg text="..."
```

### 🇺🇦 Украинский язык: Lapa LLM

Для работ на украинском используется **[Lapa LLM](https://huggingface.co/lapa-llm)**
(Gemma-3-12B, адаптирована под украинский командой УКУ/КПІ/Львівська політехніка).
Токенайзер оптимизирован под UA (×1.5 меньше токенов), одна из лучших моделей для
Q&A/Summarization — то есть для RAG и академписьма.

```bash
ollama pull hf.co/lapa-llm/lapa-v0.1.2-instruct-GGUF:Q4_K_M
```

Подбор кванта под видеокарту:

| Квант | Размер | GTX 1060 6GB | RTX 2060 12GB |
|---|---|---|---|
| Q4_K_S | 6.94 GB | ⚠️ частичный CPU-offload | ✅ |
| Q4_K_M | 7.3 GB | ⚠️ медленно | ✅ рекомендуется |
| Q5_K_S | 8.23 GB | ❌ | ✅ лучшее качество |

Готовые пресеты под обе видеокарты — в [`.env.example`](.env.example).
Стратегия: `fast` = быстрая модель на GPU (черновики), `quality` = Lapa
(план, важные разделы, финал). На 2060 — Lapa и как `fast`, и как `quality`.

## 🔎 RAG: поиск по своим материалам

Ядро для курсовых/дипломных: загрузи источники в векторную базу и задавай
вопросы — ответ строится **только по найденным фрагментам** и цитирует их.

Конвейер: файл → Markdown (MarkItDown) → чанки с перекрытием → эмбеддинги
(тир `embed`, мультиязычная `nomic-embed-text`/`bge-m3`) → **Qdrant**.

```bash
ollama pull nomic-embed-text        # мультиязычные эмбеддинги (RU/UA)

# Персистентная локальная база (без сервера) — через QDRANT_PATH
export QDRANT_PATH=./qdrant_db LLM_EMBED_MODEL=nomic-embed-text

python -m core run rag.ingest --arg path=lecture.pdf --arg collection=kb --workspace ./ws
python -m core run rag.search --arg query="второй закон Ньютона" --arg collection=kb
python -m core run rag.query  --arg query="Когда была Куликовская битва?" --arg collection=kb
```

Режим хранилища выбирается автоматически: `QDRANT_URL` (сервер) →
`QDRANT_PATH` (локальный файл) → в памяти (тесты). RAG-скилы: `rag.ingest`,
`rag.ingest_folder`, `rag.search`, `rag.query`.

## 🎓 Академічні роботи (українською)

Скил `academic.write` збирає роботу цілком за українськими вимогами:
**титульний аркуш → Зміст → Вступ (актуальність, мета, завдання, об'єкт,
предмет) → нумеровані розділи з підрозділами (grounded у RAG) → Висновки →
Список використаних джерел (ДСТУ 8302:2015)** → експорт у DOCX / PDF / MD.

Типи робіт (структура підбирається автоматично): `реферат`, `курсова`,
`дипломна`, `самостійна` — задаються параметром `work_type`.

```bash
python -m core run academic.write \
  --arg topic="Багатоагентні системи та RAG у штучному інтелекті" \
  --arg work_type=курсова \
  --arg sources=sources \
  --arg 'meta={"university":"Львівська політехніка","author":"Іваненко І.І.","supervisor":"доц. Петренко П.П.","city":"Львів","year":"2026"}' \
  --workspace ./ws
```

Найкраща якість українською — з моделлю **Lapa LLM** (див. вище). Реалізація —
в [`core/academic/`](core/academic/): `templates.py` (типи робіт, титул),
`writer.py` (конвеєр), `export.py` (DOCX/PDF/MD).

## Структура

```
core/               платформа «сети скилов»
  policy.py         маршрутизация моделей по тирам (Ollama/OpenAI)
  llm.py            единый LLM-шлюз (OpenAI-совместимый, fallback)
  skills.py         реестр скилов (Skill / SkillRegistry / @skill)
  registry.py       processor-операции + LLM-скилы + RAG-скилы в реестре
  orchestrator.py   роутер: цель → план из скилов → исполнение
  rag/              RAG: chunk.py, store.py (Qdrant), service.py
  __main__.py       CLI платформы
agents/
  study/            воркер + движок
    agent.py        цикл обработки, авто-конвертация, HTTP-статус
    processor/      движок: convert, pdf_ops, ocr, images, jobs, CLI
    requirements.txt / Dockerfile
  orchestrator/     «мозг»: планировщик (offline-rules / CrewAI) + статус
  webdev/           дашборд на Node stdlib
markitdown-main/    исходники MarkItDown (движок конвертации + MCP-сервер)
docker-compose.yml  оркестрация 4 сервисов (порты 5180–5183)
shared_workspace/   общий том обмена
```
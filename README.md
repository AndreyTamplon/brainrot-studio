# Brainrot Studio

Учебный проект по курсу «Мультиагентные системы»: локальная студия коротких видео. Пользователь задаёт тему, язык, фон и рассказчиков; система исследует тему, пишет сценарий, подбирает изображения, озвучивает реплики и собирает вертикальный MP4.

## Как устроено

Продюсер на Google ADK управляет четырьмя подагентами: исследователем, сценаристом, визуализатором и монтажёром. Они обмениваются структурированными артефактами. Проверки возвращают замечания продюсеру для адресной доработки. TTS, Whisper и FFmpeg используются как инструменты.

- React / TypeScript / Vite — интерфейс; FastAPI — API и очередь заданий.
- Google ADK + OpenRouter — агенты, поиск и модельные проверки.
- Fish Audio / Gemini TTS — озвучка, faster-whisper — распознавание и тайминги.
- FFmpeg / PyAV / Pillow — монтаж и пословные субтитры.
- SQLite — история, события и учёт расходов.

Подробнее: [архитектура](docs/design.md).

## Возможности

- Русский и английский, 1–3 рассказчика, длительность 15–90 секунд.
- Игровые фоны и загрузка собственных материалов.
- Исследование с источниками и иллюстрациями Wikimedia Commons.
- H.264/AAC, 1080×1920, 30 fps, MP4, SRT и отчёт проверки.
- История версий, отмена, восстановление после сбоев и частичные правки без полной перегенерации.
- Контроль расходов и проверки сценария, изображений, звука и таймингов.

## Локальный запуск

Нужны Python 3.12 или 3.13, [uv](https://docs.astral.sh/uv/), Node.js 22+ и FFmpeg/ffprobe в PATH.

```sh
cp .env.example .env
uv sync --frozen
uv run python scripts/bootstrap_media.py
uv run python -c 'from brainrot.media import recognizer; recognizer()'
./run.sh
```

Откройте http://127.0.0.1:8000. Для другого порта: `PORT=8001 ./run.sh`.

Укажите свой `OPENROUTER_API_KEY` в `.env` или через настройки интерфейса. Интерфейс принимает ключ с суммарным лимитом не выше $10 без периодического сброса. Модели и лимиты задаются в `.env.example`. Генерация использует платные API; стандартный предел — $1.50 на задание и $10 суммарно.

Установка пресетов скачивает и перекодирует медиа, первая загрузка Whisper скачивает модель. Готовые ролики, кэши и база не входят в репозиторий: они создаются в `data/`. Предпросмотры голосов появляются только при наличии локальных образцов.

## Docker

Для публикации на сервере перейдите к [развёртыванию на VPS](#развёртывание-на-vps-с-нуля). Для локального запуска создайте `.env` из `.env.example` и выполните команды ниже.

```sh
mkdir -p data
docker compose build
docker compose run --rm studio python scripts/bootstrap_media.py
docker compose up
```

На Linux каталог `data/` должен быть доступен для записи UID 1000. Локальный сервер и контейнер не должны одновременно использовать одну базу. Ключ для контейнера храните в файле `.env` на хосте.

## Развёртывание на VPS с нуля

После подготовки сервера выберите **один** способ запуска. Для [Docker Compose](#docker-compose-на-vps) нужен Docker на хосте. Для [systemd](#запуск-через-systemd) Python и инструменты сборки устанавливаются на сам VPS. Оба варианта используют один порт и одну базу SQLite, поэтому одновременно их запускать нельзя.

### 1. Подготовьте сервер и домен

Подключитесь к чистому серверу Ubuntu 26.04 LTS по SSH от имени пользователя с правом `sudo`. Создайте A-запись поддомена с публичным IPv4 сервера. Для сайта откройте TCP-порты 80 и 443. В примерах замените `video.example.org` своим доменом, а `192.0.2.10` своим IP.

Nginx работает на хосте. Он принимает HTTPS-запросы, проверяет пароль и передаёт их приложению на `127.0.0.1:8000`. Порт 8000 оставьте локальным. У всех участников демонстрации общие файлы, история и бюджет.

```sh
umask 022
sudo apt update
sudo apt install -y git curl nginx apache2-utils certbot
sudo systemctl enable --now nginx
sudo install -d -m 755 -o "$(id -un)" /opt/brainrot-studio
git clone https://github.com/AndreyTamplon/brainrot-studio.git /opt/brainrot-studio
cd /opt/brainrot-studio || exit 1
```

### 2. Запустите приложение

#### Docker Compose на VPS

Установите [Docker Engine и плагин Compose для Ubuntu](https://docs.docker.com/engine/install/ubuntu/#install-using-the-apt-repository). Выполняйте команды из `/opt/brainrot-studio`.

[Dockerfile](Dockerfile) собирает интерфейс в Node.js 22 и копирует готовые файлы в образ с Python 3.12 и FFmpeg. Один контейнер `studio` обслуживает интерфейс, API и медиа. [Compose](compose.yaml) публикует порт контейнера только на `127.0.0.1:8000` хоста и перезапускает контейнер после перезагрузки VPS, если вы не остановили его вручную.

**Подготовьте данные и соберите образ.** Контейнер работает от UID 1000. Создайте для него каталог `data/`, который Compose подключит как `/app/data`. В нём сохраняются SQLite, загруженные файлы, кэш Whisper и готовые ролики.

```sh
sudo systemctl enable --now docker
sudo docker compose version
test -e .env || install -m 600 .env.example .env
sudo install -d -o 1000 -g 1000 -m 700 data
sudo docker compose config --quiet
sudo docker compose build studio
```

**Настройки.** Для первого запуска ключ можно оставить пустым. Для генерации задайте `OPENROUTER_API_KEY` в `.env` на VPS. Compose передаёт переменные из файла в контейнер. Если ввести ключ только в интерфейсе, он потеряется при пересоздании контейнера. Если меняете `.env` у работающей студии, дождитесь завершения заданий и выполните `sudo docker compose up -d --force-recreate --wait studio`.

**Медиатека по желанию.** До запуска сервиса выполните `sudo docker compose run --rm studio python scripts/bootstrap_media.py`. Временный контейнер запишет пресеты в тот же каталог данных. Если нужны только свои материалы, пропустите этот шаг.

**Запустите и проверьте контейнер.** Параметр [`--wait`](https://docs.docker.com/reference/cli/docker/compose/up/) позволяет дождаться успешной проверки `/api/health`.

```sh
sudo docker compose up -d --wait --wait-timeout 180 studio
sudo docker compose ps
sudo docker compose exec -T studio test -w /app/data
sudo test -s data/studio.sqlite
```

В выводе `ps` ожидайте статус `healthy`. При ошибке посмотрите `sudo docker compose logs --tail=80 studio`. Дальше переходите к [проверке приложения](#3-проверьте-приложение-на-сервере).

<details>
<summary>Как обновить установку Docker Compose</summary>

Дождитесь завершения активных заданий. Из корня проекта соберите новый образ, затем остановите контейнер, чтобы во время копирования в SQLite не было записей. Архив содержит ключ и пользовательские данные. Храните его вне репозитория в закрытом каталоге.

```sh
git pull --ff-only &&
sudo docker compose build studio &&
sudo install -d -m 700 /var/backups/brainrot-studio &&
sudo docker compose stop studio &&
sudo tar -czf "/var/backups/brainrot-studio/$(date -u +%Y%m%dT%H%M%SZ).tar.gz" .env data &&
sudo docker compose up -d --wait --wait-timeout 180 studio &&
curl -fsS http://127.0.0.1:8000/api/health
```

Если архив не удалось создать, верните остановленный контейнер командой `sudo docker compose start studio` и проверьте свободное место перед повторной попыткой.

</details>

#### Запуск через systemd

Этот раздел нужен только для установки без Docker. Установите [Node.js](https://packages.ubuntu.com/source/resolute/web/nodejs) версии 22.12 или новее, npm и [uv](https://docs.astral.sh/uv/getting-started/installation/). Python 3.12 установит uv.

```sh
sudo apt install -y ffmpeg fonts-dejavu-core nodejs npm pipx
sudo install -d -m 755 -o "$(id -un)" /opt/brainrot-python
pipx install uv
export PATH="$HOME/.local/bin:$PATH"
uv --version
node --version
npm --version
```

Установите зависимости по `uv.lock` и `frontend/package-lock.json`. FastAPI подключает `frontend/dist` при старте, поэтому соберите интерфейс до запуска службы.

```sh
export UV_PYTHON_INSTALL_DIR=/opt/brainrot-python
uv sync --managed-python --frozen --no-dev --python 3.12
npm --prefix frontend ci
npm --prefix frontend run build
```

Создайте отдельного пользователя для службы. Дайте ему доступ на запись к каталогу данных и файлу настроек. Секреты храните только на сервере.

```sh
sudo useradd --system --user-group --home-dir "$PWD/data" --no-create-home --shell /usr/sbin/nologin brainrot-app
sudo install -d -o brainrot-app -g brainrot-app -m 700 data
test -e .env || sudo install -o brainrot-app -g brainrot-app -m 600 .env.example .env
sudo -H -u brainrot-app .venv/bin/python -c 'from brainrot.app import app; from pathlib import Path; assert Path("frontend/dist/index.html").read_bytes()'
```

**Медиатека по желанию.** Студию можно запустить без пресетов и загрузить свои материалы через интерфейс. Для установки пресетов выполните `sudo -H -u brainrot-app .venv/bin/python scripts/bootstrap_media.py`.

Для одной очереди заданий и базы SQLite достаточно одного процесса Uvicorn. Выполните `sudoedit /etc/systemd/system/brainrot-studio.service` и вставьте конфигурацию из блока ниже.

<details>
<summary>Конфигурация службы</summary>

```ini
[Unit]
Description=Brainrot Studio
After=network-online.target

[Service]
User=brainrot-app
WorkingDirectory=/opt/brainrot-studio
ExecStart=/opt/brainrot-studio/.venv/bin/uvicorn brainrot.app:app --host 127.0.0.1 --port 8000 --workers 1 --no-access-log
Restart=on-failure
RestartSec=5
UMask=0077
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ReadWritePaths=/opt/brainrot-studio/data /opt/brainrot-studio/.env

[Install]
WantedBy=multi-user.target
```

</details>

Включите автозапуск службы. Журнал доступен через `sudo journalctl -u brainrot-studio -n 40 --no-pager`.

```sh
sudo systemctl daemon-reload
sudo systemctl enable --now brainrot-studio
```

### 3. Проверьте приложение на сервере

Для обоих способов запуска команда одна.

```sh
curl -fsS --retry 5 --retry-connrefused http://127.0.0.1:8000/api/health
```

Ожидайте `"ok":true` и `"ffmpeg":true`. До добавления ключа OpenRouter значение `"configured":false` нормально. Доступны интерфейс, медиатека, загрузка файлов и история. Для генерации нужны ключ и доступ с VPS к API провайдера.

<details>
<summary>Если не удалось подготовить пресеты</summary>

Если загрузка фонов возвращает `404`, в [скрипте](scripts/bootstrap_media.py) замените оба вхождения `Srinivasan-78/study-brainrot-generator` на `Srinivasan-78/devshed`, сохранив `GAMEPLAY_COMMIT`. На одном ядре при тайм-ауте перекодирования увеличьте `timeout` для FFmpeg с 600 до 1800 секунд и выберите профиль `veryfast`. При использовании Docker после правок повторите сборку образа и запуск скрипта.

</details>

### 4. Настройте HTTPS и вход по паролю

Когда домен указывает на VPS, получите сертификат Let’s Encrypt через [Certbot](https://eff-certbot.readthedocs.io/en/stable/using.html#webroot). Для проверки домена используйте каталог стартовой страницы Nginx `/var/www/html`. Задайте отдельные логин и пароль для сайта. Команда `htpasswd` запросит пароль интерактивно.

```sh
sudo certbot certonly --webroot -w /var/www/html -d video.example.org --deploy-hook "systemctl reload nginx"
printf 'Логин для сайта> '
read -r login
sudo test -e /etc/nginx/brainrot.htpasswd || sudo install -m 640 -g www-data /dev/null /etc/nginx/brainrot.htpasswd
sudo htpasswd -B /etc/nginx/brainrot.htpasswd "$login"
```

Выполните `sudoedit /etc/nginx/conf.d/brainrot-studio.conf`. Вставьте конфигурацию ниже и замените домен во всём примере, включая пути к сертификату. Basic Auth защищает интерфейс, `/api/` и `/media/`.

<details>
<summary>Конфигурация Nginx для одного домена</summary>

```nginx
map $http_origin $brainrot_origin_allowed {
    default 0;
    "" 1;
    "https://video.example.org" 1;
}

server {
    listen 80;
    server_name video.example.org;
    location ^~ /.well-known/acme-challenge/ { root /var/www/html; }
    location / { return 301 https://video.example.org$request_uri; }
}

server {
    listen 443 ssl;
    server_name video.example.org;
    ssl_certificate /etc/letsencrypt/live/video.example.org/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/video.example.org/privkey.pem;
    if ($host != video.example.org) { return 404; }
    if ($brainrot_origin_allowed = 0) { return 403; }

    auth_basic "Brainrot Studio";
    auth_basic_user_file /etc/nginx/brainrot.htpasswd;
    client_max_body_size 250m;
    add_header Cache-Control "private, no-store" always;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_set_header Host 127.0.0.1:8000;
        proxy_set_header Origin "";
        proxy_set_header Authorization "";
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_buffering off;
        proxy_request_buffering off;
        proxy_read_timeout 600s;
    }
}
```

</details>

[Приложение](brainrot/app.py) рассчитано на локальные запросы. Поэтому Nginx проверяет внешний `Host` и переданный браузером `Origin` до того, как подставить локальный `Host` и убрать `Origin`. Заголовок `Authorization` с паролем сайта остаётся в Nginx. Отключение буферизации позволяет видеть ход задания сразу.

```sh
sudo nginx -t && sudo systemctl reload nginx
sudo systemctl enable --now certbot.timer
sudo certbot renew --dry-run
```

### 5. Проверьте доступ с другого компьютера

```sh
dig +short video.example.org A
curl -sSI https://video.example.org/
curl -sSI --resolve video.example.org:443:192.0.2.10 https://video.example.org/
```

Оба HTTPS-запроса без пароля должны вернуть `401` и заголовок `WWW-Authenticate`. Откройте сайт в браузере, войдите и проверьте, что загружаются интерфейс и каталог, а при наличии фона воспроизводится видео.

**Что учесть при проверке**

- Если работает только запрос с `--resolve`, сравните ответ DNS с IP сервера. Провайдер может хранить предыдущую запись до истечения её TTL. Команда с `--resolve` проверяет HTTPS для домена на указанном IP без изменения системного DNS.
- Для входа напрямую по `https://IP/` нужен отдельный сертификат на IP. Если поддерживаете оба адреса, назначьте блок с IP-сертификатом основным через `listen 443 ssl default_server` для соединений без SNI и добавьте HTTPS-адрес IP в список разрешённых источников.
- Если локальный `/api/health` отвечает, а внешние запросы зависают, проверьте порты 80 и 443 в панели хостинга и журналы Nginx. Повторите проверку из другой сети. Успешный ответ приложения сам по себе не подтверждает доступ к платным моделям.

## Проверки

[Эксперименты со сценариями](docs/experiments/README.md) — обнаружение ошибок, стоимость повторной проверки и объём речи для разной длительности.

```sh
uv run pytest -q
uv run ruff check brainrot scripts tests
npm --prefix frontend ci
npm --prefix frontend test
npm --prefix frontend run build
```

Эти проверки не вызывают платные модели. `scripts/check_runtime.py` проверяет UI/API и настоящий рендер; ему нужен отдельный пустой `DATA_DIR`. `scripts/audit_backgrounds.py` и `scripts/audit_video.py` проверяют уже существующие материалы.

`scripts/smoke.py` и `scripts/acceptance.py` вызывают **платные API**. Smoke запускается при остановленном сервере; acceptance обращается к работающему серверу. Подробности и результаты: [проверки](docs/validation.md).

## Ограничения и данные

Приложение рассчитано на одного локального пользователя и один worker. Это не публичный многопользовательский сервис. При генерации текст, изображения, голосовые образцы и финальная аудиодорожка для проверки передаются OpenRouter и поставщикам моделей; Whisper работает локально.

Автоматические проверки не гарантируют фактическую точность, качество юмора или точное сходство голоса. Перед использованием результата нужен просмотр человеком. Неопределённые расходы после сетевых ошибок остаются зарезервированными до сверки с провайдером.

Медиа не включены в исходники. Персонажи, голоса и игровые записи имеют отдельные условия использования: [источники и атрибуция](docs/media-credits.md). Для распространения роликов используйте материалы с подходящими разрешениями.

## Структура

- `brainrot/` — API, агенты, хранение, медиа и проверки.
- `frontend/` — интерфейс и его тесты.
- `scripts/` — установка пресетов, диагностика и проверки.
- `tests/` — тесты Python.
- `docs/` — архитектура, результаты проверок и источники.
- `project-proposal-defense/` - [презентация для защиты Project Proposal](project-proposal-defense/README.md), ее исходники и материалы.

## Участники команды
- Кривоносов Андрей, github username: AleksKids (https://github.com/AleksKids)
- Тамплон Андрей, github username: AndreyTamplon (https://github.com/AndreyTamplon)
- Швецов Данил, github username: ShvDanil (https://github.com/ShvDanil)
- Козлова Мария, github username: m1ri1k (https://github.com/m1ri1k)

## Используемые LLM-провайдер, модели и их назначение

Внешние модели вызываются через **OpenRouter API** с одним `OPENROUTER_API_KEY`. OpenRouter служит шлюзом к моделям Xiaomi, Google и Fish Audio. Google ADK управляет агентами и их инструментами; отдельный ключ Google для этого не нужен.

В `.env.example` заданы следующие модели по умолчанию:

| Настройка | Модель и разработчик | Что делает в проекте |
|---|---|---|
| `ORCHESTRATOR_MODEL` | Xiaomi · `xiaomi/mimo-v2.6-pro` | Продюсер выбирает следующий этап, делегирует работу и назначает адресные правки. Монтажёр на той же модели составляет план сборки и вызывает инструменты рендера и проверки. Отдельный вызов проверяет исследование по выдержкам из источников. |
| `WRITER_MODEL` | Xiaomi · `xiaomi/mimo-v2.6-pro` | Пишет и исправляет сценарий: реплики выбранных рассказчиков, сцены, запросы иллюстраций и подписи с учётом темы, языка и длительности. Также разбирает спорные замечания к фактам сценария. |
| `SPECIALIST_MODEL` | Xiaomi · `xiaomi/mimo-v2.6-flash` | Исследователь собирает факты и источники через веб-поиск OpenRouter/Exa. Визуализатор ищет и выбирает иллюстрации Wikimedia Commons для сцен. При повторяющихся ошибках инструмента эти агенты переводятся на `ORCHESTRATOR_MODEL`. |
| `VISION_MODEL` | Google · `google/gemini-3.8-flash` | Осматривает найденные изображения и выбранные кадры готового ролика: релевантность иллюстраций, читаемость и расположение текста. Также разбирает спорные замечания к исследованию. |
| `SCRIPT_REVIEW_MODEL` | Google · `google/gemini-3.8-flash` | Перед озвучкой отдельно сверяет сценарий с запросом пользователя и выдержками из источников, возвращает конкретные замечания для исправления. |
| `AUDIO_REVIEW_MODEL` | Google · `google/gemini-3.8-flash` | Слушает дорожку из итогового видео, расшифровывает её и проверяет разборчивость, произношение, обрывы слов и слышимые дефекты склейки. |
| `TTS_MODEL` | Fish Audio · `fish-audio/s2.1-pro` | Синтезирует речь по репликам сценария, в том числе с голосовым образцом персонажа. Это модель озвучки, а не агент, принимающий решения. |

У рассказчика может быть собственная `tts_model`, которая имеет приоритет над `TTS_MODEL`. Встроенные пресеты используют Fish Audio. Для добавленного пользователем рассказчика без голосового образца API назначает стандартный голос Google · `google/gemini-3.8-flash-lite-tts`, также через OpenRouter.

LLM нужны для работы со свободным запросом: отбора сведений, написания связного сценария и выбора доработок по результатам проверок. Агенты вызывают ограниченный набор инструментов и передают результаты как структурированные артефакты. Модели не генерируют видеокадры: ролик собирается из фона, портретов, иллюстраций, озвучки и субтитров.

Распознавание речи и тайминги выполняет локальный **Whisper `small`** через `faster-whisper` (`WHISPER_MODEL`), а сборку видео и технические проверки — FFmpeg, PyAV и Python. Эти операции не требуют LLM API. Модельные рецензии помогают находить ошибки, но итоговый ролик всё равно требует просмотра человеком.

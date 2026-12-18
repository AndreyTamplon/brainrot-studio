# Однопользовательская версия · архив

Эта инструкция относится к ревизии `06d2c30`, где Nginx запрашивает общий пароль. Установка на чистый сервер ниже фиксирует именно эту ревизию. Для проекта с личными кабинетами и Keycloak используйте [текущий README](../README.md#локальный-запуск).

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
git switch --detach 06d2c309097e7ed7b71abde8d2c37fdf2fa3c4a2
```

### 2. Запустите приложение

#### Docker Compose на VPS

Установите [Docker Engine и плагин Compose для Ubuntu](https://docs.docker.com/engine/install/ubuntu/#install-using-the-apt-repository). Выполняйте команды из `/opt/brainrot-studio`.

[Dockerfile](https://github.com/AndreyTamplon/brainrot-studio/blob/06d2c309097e7ed7b71abde8d2c37fdf2fa3c4a2/Dockerfile) собирает интерфейс в Node.js 22 и копирует готовые файлы в образ с Python 3.12 и FFmpeg. Один контейнер `studio` обслуживает интерфейс, API и медиа. [Compose](https://github.com/AndreyTamplon/brainrot-studio/blob/06d2c309097e7ed7b71abde8d2c37fdf2fa3c4a2/compose.yaml) публикует порт контейнера только на `127.0.0.1:8000` хоста и перезапускает контейнер после перезагрузки VPS, если вы не остановили его вручную.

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

Если загрузка фонов возвращает `404`, в [скрипте](https://github.com/AndreyTamplon/brainrot-studio/blob/06d2c309097e7ed7b71abde8d2c37fdf2fa3c4a2/scripts/bootstrap_media.py) замените оба вхождения `Srinivasan-78/study-brainrot-generator` на `Srinivasan-78/devshed`, сохранив `GAMEPLAY_COMMIT`. На одном ядре при тайм-ауте перекодирования увеличьте `timeout` для FFmpeg с 600 до 1800 секунд и выберите профиль `veryfast`. При использовании Docker после правок повторите сборку образа и запуск скрипта.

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

[Приложение](https://github.com/AndreyTamplon/brainrot-studio/blob/06d2c309097e7ed7b71abde8d2c37fdf2fa3c4a2/brainrot/app.py) рассчитано на локальные запросы. Поэтому Nginx проверяет внешний `Host` и переданный браузером `Origin` до того, как подставить локальный `Host` и убрать `Origin`. Заголовок `Authorization` с паролем сайта остаётся в Nginx. Отключение буферизации позволяет видеть ход задания сразу.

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

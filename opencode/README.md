# Работа с проектами / Working with projects

На настроенной Debian VM войдите как `user`, откройте корень конкретного проекта. Пример для нового проекта:

```sh
mkdir -p ~/projects/demo
cd ~/projects/demo
git init
~/.opencode/bin/opencode
```

Для существующего репозитория вместо первых трёх команд перейдите в его каталог. Не запускайте от root. Дайте задачу основному агенту:

> Поручи architect изучить README и src/ и предложить план импорта CSV. Пока ничего не меняй. Укажи критерии приёмки.

После проверки плана:

> Реализуй первый этап и тесты. Поручи reviewer проверить изменённые файлы и пустые строки CSV. Запусти тесты, покажи diff, не делай commit.

Субагенты наследуют выбранную локальную конфигурацию. Оба предназначены для чтения, команды и редактирование запрещены правилами. Это не изолированная песочница. Подтверждайте команды после проверки. Два агента используют одну очередь генерации. Для большого проекта разделяйте этапы и сохраняйте решения в файле проекта: история, системный текст, инструменты и ответ делят 32K. Лимит ответа клиента 4096.

На VM всё уже применено. Для другого проекта `agents.json` — фрагмент для OpenCode V2: если в корне нет конфигурации, скопируйте как `opencode.json`; иначе объедините только ключи `agents.architect` и `agents.reviewer`, сохранив прочие настройки. Подключение к серверу на другой машине настраивается отдельно. Файл не содержит ключей доступа. Проверка на Debian: `curl -fsS http://127.0.0.1:11450/health`. На свободном сервере из корня репозитория запустите `python3 opencode/test-context.py`: длинный запрос проверяет извлечение случайной метки из начала текста.

## English

As an unprivileged user, run the commands above for a new project or start the CLI from an existing repository. Ask the primary agent to delegate planning to `architect`, approve the plan, then request implementation and tests. Ask `reviewer` to check the edited files before committing. Both roles deny shell and edits; this is not a sandbox. They share one generation queue. Keep milestones in a project file; the 32K context includes history, tools and output (4096 client output limit).

The VM is already configured. Elsewhere merge the two `agents` entries from `agents.json` into your V2 project config, or copy it to `opencode.json` if none exists. Configure the local endpoint separately. Run `python3 opencode/test-context.py` on an idle Debian server to check retrieval from a prompt longer than 16K.

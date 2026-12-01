# BestBotAtomic — бот для lichess.org

Аккаунт: **https://lichess.org/@/BestBotAtomic**

Бот играет **все варианты lichess** (atomic, antichess, crazyhouse, horde,
kingOfTheHill, racingKings, threeCheck, chess960, fromPosition) **и классические
шахматы**. Для каждого варианта подключён самый сильный доступный движок, а не
один универсальный.

Основа — [lichess-bot](https://github.com/lichess-bot-devs/lichess-bot)
(GPL-3.0). Наш форк добавляет выбор движка под каждый вариант (`engine.per_variant`),
см. [Что изменено](#что-изменено-по-сравнению-с-lichess-bot).

---

## Какой движок играет какой вариант

| Вариант | Движок | Нейросеть | Почему так |
| --- | --- | --- | --- |
| **atomic** | **Atomic-Stockfish** (dev-сборка от 2026-11-22) | встроенная atomic-NNUE (`atomic-ft5-0p8B.nnue`) | Специализированный atomic-движок на современном Stockfish. В матчах этого проекта выиграл **40:0** у Fairy-Stockfish 14 + atomic-NNUE и **20:0** у Fairy-Stockfish 16 + atomic-NNUE. Плюс Fairy-Stockfish играет в *другую* версию atomic: на lichess бьющая фигура взрывается и король не может бить, а FSF такие ходы делает (ловили в матчах) |
| **standard**, **chess960**, **fromPosition** | **Stockfish 19** (официальный) | встроенная | Классика — сильнейший движок мира; Fairy-Stockfish в стандарте примерно на 100 Эло слабее |
| **horde** | **Horde-Stockfish** 1.0.0 | встроенная (Horde Run 6B) | Специализированный движок на современном Stockfish. Матч этого проекта: 0:12 Fairy-Stockfish 16 + horde-сеть против него, после перехода на него — 3-1-4 (равенство) |
| **antichess**, **crazyhouse**, **kingOfTheHill**, **racingKings**, **threeCheck** | **Fairy-Stockfish 16** (dev, largeboards bmi2) | `antichess-…`, `crazyhouse-…`, `kingofthehill-…`, `racingkings-…`, `3check-…` | Fairy-Stockfish — сильнейший движок в этих вариантах, а вариантная NNUE даёт от +200 до +1100 Эло к обычной оценке (официальный список сетей: <https://fairy-stockfish.github.io/nnue/>) |

Нейросети лежат отдельными файлами `.nnue`, их скачивает `tools/get_engines.py`.

Проверялись и не подошли: **varifish 0.4.0** (падает вне antichess),
**CrazyAra / Lc0** (нужен GPU — здесь встроенная Intel Iris Xe), **MV-SF**
(мультивариантный Stockfish, проект закрыт в пользу Fairy-Stockfish).

---

## Настройки под контроль времени (пуля / блиц / рапид / классика)

Движок выбирается по варианту, а **потоки, память и запас на сеть — по контролю
времени**, причём отдельно для каждого (см. `extra_game_handlers.py`):

| Контроль | Threads | Hash | Move Overhead | Логика |
| --- | --- | --- | --- | --- |
| ultraBullet (до 30 с) | 4 | 128 МБ | 15 мс | минимальная задержка старта поиска |
| **bullet (30–179 с, в т. ч. 30+0)** | **6** | **256 МБ** | **25 мс** | 6 потоков = физические P-ядра, предсказуемое время хода |
| blitz (180–479 с) | 8 | 512 МБ | 60 мс | компромисс |
| rapid (480–1499 с) | 12 | 1024 МБ | 80 мс | времени хватает на широкий поиск |
| classical / correspondence | 16 | 2048 МБ | 100 мс | максимум силы |

Дополнительно под пулю:

- `move_overhead: 150` — из часов вычитается всего 150 мс на ход;
- `bullet_requires_increment: false` и `min_base: 30` — бот принимает **30+0, 60+0, 1+0**,
  но не ultraBullet;
- `ponder: true` — движок бесплатно думает на времени соперника;
- `matchmaking.challenge_initial_time` начинается с 30 секунд;
- онлайн-таблицы включаются при остатке от 8 с (`online_egtb.min_time`).

### Когда остаётся мало времени

- Движку передаётся **не фиксированное время на ход, а часы** (`wtime`/`btime`/инкремент),
  поэтому Stockfish / Atomic-Stockfish / Fairy-Stockfish сами считают всё быстрее по
  мере убывания времени — в цейтноте ход делается почти мгновенно.
- Исправлен первый ход: раньше lichess-bot всегда отдавал на него **10 секунд**
  (в 30-секундной пуле это треть часов). Теперь на первый ход уходит не больше
  10% начального времени: 30+0 → 3 с, 60+0 → 6 с, длинные контроли → 10 с.
- `Move Overhead` у движка в пуле 20 мс (а не 100), в классике 80 мс — запас на
  сеть, а не «мёртвое» время.
- Ход из дебютной книги делается мгновенно, что в пуле экономит 1–3 секунды.

Хук применяется к любому варианту: в пуле atomic играет Atomic-Stockfish с
6 потоками, в рапиде — он же с 12, в классике — с 16.

---

## Дебютные книги

Книги **не скачиваются со стороны**, а генерируются нашими же движками
(`python tools/make_books.py`): в каждой позиции движок делает поиск, в книгу
пишутся 2 лучших хода с весами по оценке. Поэтому книга не уводит бота в
сомнительные варианты, а в пуле экономит время на дебюте.

- Для классики первой идёт книга `gm2001.bin` (проверенный GM-дебютник, 475 КБ),
  затем наша `standard.bin`.
- Формат — стандартный Polyglot, файлы в `engines/books/*.bin`
  (`standard`, `atomic`, `antichess`, `crazyhouse`, `horde`, `kingofthehill`,
  `racingkings`, `3check`).
- Для chess960 книги нет: расстановки случайные, книга почти никогда не
  совпадёт с позицией.
- Параметры генерации: `--plies` (глубина в полуходах), `--breadth` (сколько
  ходов писать), `--depth` (глубина поиска движка).
- Если файла книги нет, бот просто играет движком (предупреждение в лог, партия
  не падает).

```powershell
python tools/make_books.py --plies 8 --breadth 2 --depth 16
```

---

## Таблицы эндшпилей

Скачиваются с открытого сервера lichess (`tools/get_endgames.py`):

| Набор | Файлы | Куда | Кто использует |
| --- | --- | --- | --- |
| standard 3-4-5 | `.rtbw` + `.rtbz` (~0.9 ГБ) | `engines/syzygy/standard/` | Stockfish 19 (`standard`, `chess960`, `fromPosition`) |
| atomic 3-4-5 | `.atbw` + `.atbz` (~1.2 ГБ) | `engines/syzygy/atomic/` | Atomic-Stockfish (`atomic`) |

- Путь прописан каждому движку в `engine.per_variant.*.uci_options.SyzygyPath`,
  поэтому таблицы использует сам движок — без сетевых запросов.
- Дополнительно включён онлайн-эндшпиль lichess (`online_egtb`) для позиций до
  6 фигур: он покрывает и те варианты, для которых локальных таблиц нет.
- Экономия места: `--wdl-only` (без DTZ), `--max-pieces 4`, `--sets atomic`.

```powershell
python tools/get_endgames.py                 # standard + atomic, 3-4-5, WDL+DTZ
python tools/get_endgames.py --wdl-only      # примерно вдвое меньше места
```

---

## Быстрый старт

1. **Python 3.11+** (проверено на 3.13 и 3.14). Зависимости: `chess`, `PyYAML`,
   `requests`, `backoff`, `rich` — `start.ps1` поставит их сам, если их нет.
2. **Токен lichess** для аккаунта BestBotAtomic:
   - откройте <https://lichess.org/account/oauth/token/create?scopes[]=bot:play&description=BestBotAtomic>,
   - оставьте только галочку **`bot:play`**, нажмите «Create»,
   - скопируйте токен в файл **`token.txt`** в этой папке — одной строкой, без кавычек.
3. Запустите **`start.cmd`** (двойной клик).

При первом запуске скрипт скачает движки и сети (~400 МБ) в `engines/` и запустит бота.

### Что делает бот после запуска

- принимает вызовы **людей и ботов** на все варианты, время от 15 секунд до 30 минут;
- если простаивает 15 минут — сам вызывает подходящего бота
  (`matchmaking.challenge_timeout`), режим по умолчанию — *casual*;
- пишет приветствие в чат и сохраняет PGN в `game_records/`;
- живёт в консоли: остановить — `Ctrl+C`.

### Апгрейд до BOT-аккаунта

Аккаунт BestBotAtomic **уже поднят до BOT**. Для нового аккаунта это делается
один раз и **необратимо**:

```
start.cmd -Upgrade
```

После апгрейда играть этим аккаунтом вручную нельзя, только ботом.

---

## Проверки и матчи (без запуска бота)

```powershell
# Все ли движки, опции и сети на месте для каждого варианта
python tools/test_all_variants.py

# Или через launcher
start.cmd -SelfTest

# Матч двух движков в конкретном варианте
python tools/match.py --variant atomic `
    --a engines/fairy-stockfish-largeboard-dev-bmi2.exe --a-eval engines/atomic-2cf13ff256cc.nnue `
    --b engines/atomic-stockfish-windows-x86-64-bmi2.exe --games 40 --movetime 400
```

Результаты наших матчей (`tools/match.py`, 400 мс/ход, 4 потока):

| Матч | Счёт |
| --- | --- |
| Atomic-Stockfish vs Fairy-Stockfish 14 LB + atomic-NNUE | **40 : 0** |
| Atomic-Stockfish vs Fairy-Stockfish 16 (dev) + atomic-NNUE | **20 : 0** |

---

## Структура папки

```
config.yml                  настройки бота (движки по вариантам, вызовы, приветствия)
start.cmd / start.ps1       запуск: токен из token.txt, проверка движков, старт
token.txt                   ваш токен (в .gitignore, в git не попадёт)
lichess-bot.py, lib/        сам lichess-bot
engines/                    движки и нейросети (скачиваются, в .gitignore)
game_records/               PGN сыгранных партий
lichess_bot_auto_logs/      логи запусков
docs/                       документация lichess-bot (upstream)
tools/
  get_engines.py            скачать/докачать все движки и сети
  test_all_variants.py      проверка «движок+опции+сеть+легальный ход» по вариантам
  match.py                  матч двух движков в заданном варианте
  uci.py                    минимальный UCI-клиент для тестов
  variants.py               соответствие вариантов lichess и python-chess
```

---

## Настройка

Всё в `config.yml`. Главное:

- `engine.per_variant` — какой движок и какие UCI-опции играют каждый вариант.
  `uci_options` базовой секции `engine` объединяются с опциями варианта, поэтому
  в варианте указывают только отличия (например, свой `EvalFile`).
  Важно: в базовых `uci_options` должны быть только опции, которые понимают **все**
  движки (`Threads`, `Hash`, `Move Overhead`), — python-chess падает на неизвестной опции.
- `challenge` — какие вызовы принимать (`variants`, `time_controls`, лимиты времени,
  casual/rated, рейтинги).
- `matchmaking` — вызовы другим ботам (`challenge_timeout`, режим, разброс рейтинга).
- `engine.uci_options` — `Threads: 16`, `Hash: 2048` под эту машину
  (i7-12700H: 20 логических ядер, 16 ГБ ОЗУ). На другой машине поправьте.

Ограничение lichess: бот может играть **100 партий в день против ботов**;
партии с людьми не ограничены.

---

## Что изменено по сравнению с lichess-bot

1. `lib/engine_wrapper.py` — добавлены `VARIANT_KEYS`, `variant_key()` и
   `engine_settings()`; `create_engine()` берёт движок под вариант партии из
   `engine.per_variant`. Плюс два исправления под пулю: время на **первый ход**
   считается как 10% начального времени (было жёстко 10 с) и отсутствующий файл
   дебютной книги больше не роняет партию.
2. `lib/config.py` — проверка секции `engine.per_variant` при старте (движки на
   месте, ключи вариантов известны) и чтение `config.yml` в UTF-8 (иначе русский
   текст в конфиге ломает загрузку на Windows с cp1251).
3. `config.yml` — конфигурация под все варианты и выбранные движки.
4. `extra_game_handlers.py` — профили Threads/Hash/Move Overhead под контроль
   времени (пуля отдельно от блица, рапида и классики).
5. `start.cmd`, `start.ps1`, `tools/*` — запуск, самопроверка, матчи, загрузка движков.

Остальной код lichess-bot не изменялся, обновления upstream остаются совместимыми
(кроме перечисленных мест).

---

## Если что-то не работает

| Симптом | Что делать |
| --- | --- |
| «Не найден токен Lichess» | положить токен в `token.txt` (одна строка, без кавычек) |
| «is not a bot account» | `start.cmd -Upgrade` (необратимо) |
| «The engine … does not exist» | `python tools/get_engines.py` |
| Движок ругается на опцию | у варианта в `config.yml` есть опция, которой нет у движка — уберите её |
| Бот отваливается по времени | увеличьте `move_overhead` и `Move Overhead`, уменьшите `Threads` |
| Не грузится нейросеть | проверьте целостность файла: `python tools/test_all_variants.py` |
| Хочется сильнее в atomic | ничего не менять: Atomic-Stockfish уже сильнейший из проверенных |

Логи: `lichess_bot_auto_logs/` и файл, указанный launcher'ом (`-l`).

---

## Лицензия и благодарности

- Проект распространяется на условиях **GPL-3.0**, как и lichess-bot
  (см. `LICENSE`), потому что является его производной.
- [lichess-bot](https://github.com/lichess-bot-devs/lichess-bot) — каркас бота.
- [Atomic-Stockfish](https://github.com/Belzedar94/Atomic-Stockfish) — atomic-движок.
- [Stockfish](https://github.com/official-stockfish/Stockfish) — классика.
- [Fairy-Stockfish](https://github.com/fairy-stockfish/Fairy-Stockfish) и
  [вариантные сети](https://fairy-stockfish.github.io/nnue/) — остальные варианты.
- [python-chess](https://github.com/niklasf/python-chess) — правила и протокол.


---

## ?????? 24/7 ?? GitHub Actions

??? ????????? ? GitHub ? ???????? ??? ?????? ??????????:

- `.github/workflows/bot.yml` ? ?????? ?? ?????????? ?????? 5 ?????; ???? ??????
  ?????? ~5.5 ???? (????? GitHub), ????? ??? ???????????? ?????????;
- `concurrency: lichess-bot` ???????????, ??? ???? ? ??? ?? ????? ??????? ??
  ??????????? ? lichess ??????;
- ????? ???????? ? ??????? ??????????? `LICHESS_BOT_TOKEN`, ? ??? ?? ????????;
- ?????? ??????????? ?? ??????? ? ??????????, ????? ????? ? ???????????;
- `config.github.yml` ? ?????? ??????? ??? Linux-??????: 3?4 ?????? ??? 4 vCPU,
  ??????-???????? lichess ?????? ????????? ??????.

????????? ???????: ??????? **Actions** ? workflow **BestBotAtomic 24/7** ?
**Run workflow**. ??? ??????? ??????? ??????????? ?????????? `bot-log`.

## ??????? ??????? ? ?????? ???????

? atomic ? ????? ???????, ??????? ????? ??? ??? ? ?????? ?????. ???????:

- `engine.draw_or_resign.offer_draw_enabled: false` ? ??? ?? ?????????? ? ??
  ????????? ?????;
- `engine.never_draw_as_white: true` ? ????? **??????**, ??? ?? ???????? ????,
  ??????? ? ???????? ?????????? ??????? (?????? `repetition_safe_moves`);
- ????? **???????**, ????? ???????? ?????????? ???????????, ? ?????? ????????.

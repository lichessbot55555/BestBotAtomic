# BestBotAtomic — бот для lichess.org

Аккаунт: **https://lichess.org/@/BestBotAtomic**

Бот играет **все варианты lichess** (atomic, antichess, crazyhouse, horde,
kingOfTheHill, racingKings, threeCheck, chess960, fromPosition) **и классические
шахматы**. Для каждого варианта подключён самый сильный доступный движок, а не
один универсальный.

Основа — [BotLi](https://github.com/Torom/BotLi) (AGPLv3) с нашими доработками,
описанными ниже.

## Почему BotLi, а не lichess-bot

| Возможность | lichess-bot | BotLi |
|---|---|---|
| Турниры (арены) | нет | **есть, со слотом под арену** |
| Движок под контроль времени и цвет | частично | **`atomic_bullet`, `atomic_blitz`** |
| Онлайн-источники ходов | 1 (эндшпили) | **4** (облако lichess, chessdb, atomicdb, эндшпили) |
| Правила вызова отдельно для людей и ботов | нет | **есть** |
| `instant_play` из таблиц | нет | **есть** |
| Книги под контроль и цвет | только по варианту | **`bullet_white`, `atomic_black`** |

## Наши доработки поверх BotLi

Три настройки перенесены из прежней версии на lichess-bot, потому что в BotLi
их не было:

1. **`move_time_cap`** — предел времени на ход как доля остатка часов.
   В пуле 30+0 движок иначе тратит 2–3 секунды на отдельных ходах и сжигает
   половину времени за десяток ходов. Сейчас: пуля 4%, блиц 8%, ультрапуля 3%.
2. **Ничьи по цвету** (`offer_draw.only_as_black`, `offer_draw.never_draw_as_white`).
   Белыми бот играет только на победу: не предлагает и не принимает ничьи,
   а движку запрещены ходы, ведущие к третьему повторению. Чёрными ничья —
   хороший результат, поэтому предложение соперника принимается
   (`POST /api/bot/game/{id}/draw`).
3. **Ключи движков по скорости для вариантов** — `atomic_bullet` (4 потока)
   и `atomic_blitz` (8 потоков), а не один общий профиль на вариант.

## Движки по вариантам

| Вариант | Движок | Нейросеть |
|---|---|---|
| standard, chess960, fromPosition | Stockfish 19 | встроенная |
| **atomic** | **Atomic-Stockfish** | `atomic-ft3b-1p2B.nnue` (+70 Эло к встроенной) |
| **horde** | **Horde-Stockfish 1.0.0** | встроенная «Run 6B» |
| antichess | Fairy-Stockfish 16 dev | `antichess-dd3cbe53cd4e.nnue` |
| crazyhouse | Fairy-Stockfish 16 dev | `crazyhouse-8ebf84784ad2.nnue` |
| kingOfTheHill | Fairy-Stockfish 16 dev | `kingofthehill-978b86d0e6a4.nnue` |
| racingKings | Fairy-Stockfish 16 dev | `racingkings-636b95f085e3.nnue` |
| threeCheck | Fairy-Stockfish 16 dev | `3check-cb5f517c228b.nnue` |

## Книги и таблицы

Дебютные книги сгенерированы своими движками, веса считаются **от лица
ходящего** (это исправленный баг: раньше чёрные получали слабые ответы):

| Книга | Записей |
|---|---|
| chess960 (все 960 расстановок) | 5760 |
| gm2001 (GM-дебютник) | 30 416 |
| atomic | 725 |
| kingOfTheHill | 654 |
| horde | 410 |
| racingKings | 400 |
| standard | 396 |
| crazyhouse | 1606 |
| threeCheck | 319 |
| antichess | 274 |

Таблицы эндшпилей Syzygy: стандартные и атомные, 3–4–5 фигур (290 + 290
файлов). Шесть фигур — только онлайн, потому что локально это 117 ГБ.

Книга crazyhouse строится только по позициям с пустыми карманами: Polyglot-ключ
не учитывает карманы, а drop-ходы в Polyglot надёжно не кодируются.

## Запуск

```bash
pip install aiohttp chess pyyaml prompt-toolkit psutil rich tenacity
python tools/get_engines.py        # движки и сети (~400 МБ)
python tools/get_endgames.py       # таблицы эндшпилей (по желанию)
python user_interface.py --config config.yml matchmaking
```

`config.yml` — Linux (GitHub Actions), `config.windows.yml` — Windows (локально).
Токен берётся из переменной окружения `LICHESS_BOT_TOKEN`, если поле `token`
пустое.

## Развёртывание 24/7

Бот работает на GitHub Actions (`.github/workflows/bot.yml`): запуск каждые
5 часов, одно задание ~5.5 часов (лимит GitHub — 6), `concurrency` не даёт
двум копиям подключиться одним токеном. Движки и таблицы кешируются.

**Репозиторий должен оставаться публичным**: приватным дают 2000 минут Actions
в месяц, а бот тратит около 1700 минут в день.

## Проверка

```bash
python -c "from config import Config; c = Config.from_yaml('config.yml'); print(len(c.engines))"
```

Замеры силы (30+0, реальные часы): против BeliberdoZavr atomic 9–11–10
(паритет), против GlupoZavr 24 из 40 (60%, +70 Эло).

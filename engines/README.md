# engines/ — движки и нейросети

Содержимое этой папки **не коммитится** (см. `.gitignore`) — оно скачивается скриптом:

```powershell
python tools/get_engines.py
```

Что нужно боту (Windows):

| Файл | Что это | Для каких вариантов |
| --- | --- | --- |
| `fairy-stockfish-largeboard-dev-bmi2.exe` | Fairy-Stockfish 16 (dev, largeboards, bmi2) | antichess, crazyhouse, horde, kingOfTheHill, racingKings, threeCheck + запасной для всех |
| `atomic-stockfish-windows-x86-64-bmi2.exe` | Atomic-Stockfish (атомная нейросеть внутри) | atomic |
| `stockfish-windows-x86-64-universal.exe` | официальный Stockfish 19 | standard, chess960, fromPosition |
| `atomic-2cf13ff256cc.nnue` | atomic-сеть Fairy-Stockfish | запасной вариант для atomic |
| `antichess-dd3cbe53cd4e.nnue` | сеть antichess | antichess |
| `crazyhouse-8ebf84784ad2.nnue` | сеть crazyhouse | crazyhouse |
| `horde-28173ddccabe.nnue` | сеть horde | horde |
| `kingofthehill-978b86d0e6a4.nnue` | сеть king of the hill | kingOfTheHill |
| `racingkings-636b95f085e3.nnue` | сеть racing kings | racingKings |
| `3check-cb5f517c228b.nnue` | сеть three-check | threeCheck |

Соответствие «вариант → движок → опции» задаётся в `config.yml` в секции
`engine.per_variant`. После смены движка проверьте всё командой:

```powershell
python tools/test_all_variants.py
```

<#
    BestBotAtomic — запуск бота для lichess.org

    Использование:
        start.cmd                 обычный запуск (или двойной клик по start.cmd)
        start.cmd -SelfTest       проверить движки/сети по всем вариантам и выйти
        start.cmd -Upgrade        поднять аккаунт до BOT-аккаунта и запустить
                                  (НЕОБРАТИМО, нужен обычный аккаунт без титула BOT)
        start.cmd -VerboseLog     подробный лог общения с lichess

    Токен берётся из переменной окружения LICHESS_BOT_TOKEN, а если её нет —
    из файла token.txt в этой же папке (первая строка, без кавычек).
#>
[CmdletBinding()]
param(
    [switch]$Upgrade,
    [switch]$VerboseLog,
    [switch]$SelfTest,
    [switch]$NoPause,
    [string]$ConfigFile = "config.yml"
)

$ErrorActionPreference = "Stop"

# Работаем всегда из папки бота, откуда бы скрипт ни запустили.
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

function Write-Step([string]$text) {
    Write-Host "==> $text" -ForegroundColor Cyan
}

function Write-Problem([string]$text) {
    Write-Host "!!  $text" -ForegroundColor Red
}

function Read-EnterIfInteractive {
    if (-not $NoPause) {
        Read-Host "Нажмите Enter, чтобы закрыть" | Out-Null
    }
}

# Запуск внешней программы с перехватом вывода.
# Важно: при $ErrorActionPreference = "Stop" любой вывод в stderr от нативной
# программы превращается в исключение, поэтому внутри временно ставим "Continue".
$script:NativeExitCode = 0
function Invoke-Native([string]$exe, [string[]]$arguments) {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $output = & $exe @arguments 2>&1 | ForEach-Object { "$_" }
        $script:NativeExitCode = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $previous
    }
    return $output
}

# ---------------------------------------------------------------------------
# 1-2. Python с зависимостями (chess, PyYAML, requests, backoff, rich).
# ---------------------------------------------------------------------------
$checkEnv = Join-Path $root "tools\check_env.py"

$candidates = @()
$venvPython = Join-Path $root ".venv\Scripts\python.exe"
if (Test-Path $venvPython) {
    $candidates += [pscustomobject]@{ Exe = $venvPython; Args = @() }
}
if (Get-Command py -ErrorAction SilentlyContinue) {
    $candidates += [pscustomobject]@{ Exe = "py"; Args = @("-3.14") }
    $candidates += [pscustomobject]@{ Exe = "py"; Args = @("-3.13") }
    $candidates += [pscustomobject]@{ Exe = "py"; Args = @("-3") }
}
if (Get-Command python -ErrorAction SilentlyContinue) {
    $candidates += [pscustomobject]@{ Exe = "python"; Args = @() }
}

if ($candidates.Count -eq 0) {
    Write-Problem "Python не найден. Установите Python 3.11+ с https://www.python.org/downloads/"
    Write-Host "При установке отметьте галочку 'Add python.exe to PATH'."
    Read-EnterIfInteractive
    exit 1
}

$pythonExe = $null
$pythonArgs = @()
$fallback = $null
$fallbackVersion = ""

foreach ($candidate in $candidates) {
    $candidateArgs = @($candidate.Args)
    $output = Invoke-Native $candidate.Exe ($candidateArgs + @($checkEnv))
    $text = (($output | Out-String).Trim())
    if (-not $text.StartsWith("{")) { continue }   # этот интерпретатор не запустился

    $info = $text | ConvertFrom-Json
    if ($info.too_old) { continue }
    if (-not $fallback) {
        $fallback = $candidate
        $fallbackVersion = ($info.version -join ".")
    }
    if ($info.ok) {
        $pythonExe = $candidate.Exe
        $pythonArgs = $candidateArgs
        break
    }
}

if (-not $pythonExe) {
    if (-not $fallback) {
        Write-Problem "Не найден Python 3.11+. Установите его с https://www.python.org/downloads/"
        Read-EnterIfInteractive
        exit 1
    }
    $pythonExe = $fallback.Exe
    $pythonArgs = @($fallback.Args)
    Write-Step ("Python {0} найден, но не хватает модулей — ставлю зависимости ..." -f $fallbackVersion)
    Invoke-Native $pythonExe ($pythonArgs + @("-m", "pip", "install", "--user", "-r", (Join-Path $root "requirements.txt"))) |
        ForEach-Object { Write-Host $_ }
    if ($script:NativeExitCode -ne 0) {
        Write-Problem "pip не смог поставить зависимости. Поставьте вручную:"
        Write-Host "    $pythonExe $($pythonArgs -join ' ') -m pip install -r requirements.txt"
        Read-EnterIfInteractive
        exit 1
    }
    $output = Invoke-Native $pythonExe ($pythonArgs + @($checkEnv))
    $info = (($output | Out-String).Trim()) | ConvertFrom-Json
    if (-not $info.ok) {
        Write-Problem ("Не хватает модулей: " + ($info.missing -join ", "))
        Read-EnterIfInteractive
        exit 1
    }
}

Write-Step ("Python: {0} {1}" -f $pythonExe, ($pythonArgs -join " "))

# UTF-8 во всех файловых операциях Python (в config.yml есть русский текст).
$env:PYTHONUTF8 = "1"

# ---------------------------------------------------------------------------
# 3. Движки и нейросети под все варианты.
# ---------------------------------------------------------------------------
$requiredFiles = @(
    "engines\fairy-stockfish-largeboard-dev-bmi2.exe",
    "engines\atomic-stockfish-windows-x86-64-bmi2.exe",
    "engines\stockfish-windows-x86-64-universal.exe",
    "engines\crazyhouse-8ebf84784ad2.nnue"
)
$missing = @($requiredFiles | Where-Object { -not (Test-Path (Join-Path $root $_)) })
if ($missing.Count -gt 0) {
    Write-Step "Не хватает движков/сетей — скачиваю (~400 МБ, только при первом запуске) ..."
    Invoke-Native $pythonExe ($pythonArgs + @((Join-Path $root "tools\get_engines.py"))) | ForEach-Object { Write-Host $_ }
    if ($script:NativeExitCode -ne 0) {
        Write-Problem "Не удалось скачать движки. Проверьте интернет и запустите start.cmd ещё раз."
        Read-EnterIfInteractive
        exit 1
    }
}

# ---------------------------------------------------------------------------
# 4. Самопроверка (по флагу -SelfTest).
# ---------------------------------------------------------------------------
if ($SelfTest) {
    Write-Step "Самопроверка: движок, опции, нейросеть и легальный ход по каждому варианту ..."
    Invoke-Native $pythonExe ($pythonArgs + @((Join-Path $root "tools\test_all_variants.py"))) | ForEach-Object { Write-Host $_ }
    $selfTestExit = $script:NativeExitCode
    if ($selfTestExit -eq 0) {
        Write-Step "Самопроверка пройдена."
    } else {
        Write-Problem "Самопроверка не пройдена (код $selfTestExit)."
    }
    Read-EnterIfInteractive
    exit $selfTestExit
}

# ---------------------------------------------------------------------------
# 5. Токен lichess.
# ---------------------------------------------------------------------------
$token = $env:LICHESS_BOT_TOKEN
if (-not $token) {
    $tokenFile = Join-Path $root "token.txt"
    if (Test-Path $tokenFile) {
        $token = Get-Content $tokenFile -Encoding UTF8 -TotalCount 1
    }
}

if ($token) {
    $token = ($token -replace "[\s`"']", "")
}

if (-not $token -or $token.Length -lt 20) {
    Write-Problem "Не найден токен Lichess."
    Write-Host ""
    Write-Host "Как получить токен (1 минута):"
    Write-Host "  1. Войдите на lichess.org под аккаунтом BestBotAtomic."
    Write-Host "  2. Откройте ссылку:"
    Write-Host "     https://lichess.org/account/oauth/token/create?scopes[]=bot:play&description=BestBotAtomic"
    Write-Host "  3. Оставьте только галочку 'bot:play', нажмите 'Create'."
    Write-Host "  4. Скопируйте токен (показывается один раз) в файл token.txt"
    Write-Host "     в этой папке — одной строкой, без кавычек и пробелов."
    Write-Host ""
    Write-Host "Затем снова запустите start.cmd"
    Read-EnterIfInteractive
    exit 1
}

$env:LICHESS_BOT_TOKEN = $token
Write-Step ("Токен найден: {0}...{1}" -f $token.Substring(0, 4), $token.Substring($token.Length - 4))

# ---------------------------------------------------------------------------
# 6. Запуск.
# ---------------------------------------------------------------------------
$botArgs = @((Join-Path $root "lichess-bot.py"), "--config", (Join-Path $root $ConfigFile))
if ($VerboseLog) { $botArgs += "-v" }
if ($Upgrade) {
    Write-Host ""
    Write-Host "ВНИМАНИЕ: сейчас аккаунт станет BOT-аккаунтом." -ForegroundColor Yellow
    Write-Host "Это необратимо: играть вручную этим аккаунтом будет нельзя." -ForegroundColor Yellow
    $answer = Read-Host "Продолжить? Введите yes"
    if ($answer -ne "yes") {
        Write-Host "Отменено."
        exit 1
    }
    $botArgs += "-u"
}

Write-Host ""
Write-Step "Запускаю бота. Остановить — Ctrl+C."
Write-Host ""

# Запуск бота в живом режиме: вывод идёт прямо в консоль.
$previous = $ErrorActionPreference
$ErrorActionPreference = "Continue"
try {
    & $pythonExe @pythonArgs @botArgs
    $exitCode = $LASTEXITCODE
} finally {
    $ErrorActionPreference = $previous
}

Write-Host ""
if ($exitCode -eq 0) {
    Write-Step "Бот завершил работу."
} else {
    Write-Problem "Бот завершился с кодом $exitCode. Полный лог — в папке lichess_bot_auto_logs."
}

Read-EnterIfInteractive
exit $exitCode

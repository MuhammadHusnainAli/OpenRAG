# Starts all of OpenRAG: UI, API, workers and data stores. Needs only Docker Desktop.
#
#   .\start.ps1            build if needed, start, wait until everything is healthy
#   .\start.ps1 stop       stop everything (data is kept)
#   .\start.ps1 status     show the services
#   .\start.ps1 logs [service]
#
# If Windows blocks the script: powershell -ExecutionPolicy Bypass -File .\start.ps1
param(
    [ValidateSet('start', 'stop', 'status', 'logs')][string]$Command = 'start',
    [string]$Service
)
# not 'Stop': Windows PowerShell 5.1 would turn docker's progress output into errors
$ErrorActionPreference = 'Continue'
Set-Location -LiteralPath $PSScriptRoot
$EnvFile = Join-Path $PSScriptRoot '.env'

function Fail([string]$Message) { Write-Host "Error: $Message" -ForegroundColor Red; exit 1 }

function Get-Setting([string]$Key) {
    $line = Get-Content -LiteralPath $EnvFile -Encoding UTF8 | Where-Object { $_.StartsWith("$Key=") } | Select-Object -Last 1
    if ($line) { $line.Substring($Key.Length + 1).Trim() } else { '' }
}

function Save-Lines([string[]]$Lines) {
    # UTF-8 without BOM and LF endings: docker compose reads this file
    [IO.File]::WriteAllText($EnvFile, (($Lines -join "`n") + "`n"), (New-Object Text.UTF8Encoding $false))
}

function Set-Setting([string]$Key, [string]$Value) {
    $found = $false
    $lines = @(foreach ($line in Get-Content -LiteralPath $EnvFile -Encoding UTF8) {
        if ($line.StartsWith("$Key=")) { if (-not $found) { "$Key=$Value"; $found = $true } } else { $line }
    })
    if (-not $found) { $lines += "$Key=$Value" }
    Save-Lines $lines
}

function New-Hex([int]$Bytes) {
    $buffer = New-Object byte[] $Bytes
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    $rng.GetBytes($buffer)
    $rng.Dispose()
    -join ($buffer | ForEach-Object { $_.ToString('x2') })
}

function Assert-Docker {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { Fail 'Docker is not installed. See https://docs.docker.com/get-docker/' }
    docker compose version *> $null
    if ($LASTEXITCODE -ne 0) { Fail 'Docker Compose v2 is missing. Update Docker Desktop.' }
    docker info *> $null
    if ($LASTEXITCODE -ne 0) { Fail 'Docker is not running. Start Docker Desktop and try again.' }
}

function Initialize-Settings {
    if (-not (Test-Path -LiteralPath $EnvFile)) {
        # databases remember the password they were created with
        docker volume inspect openrag_pgdata *> $null
        if ($LASTEXITCODE -eq 0) {
            Fail ".env is missing, but there is data from an earlier installation. Restore that .env, or delete the old data for good with: docker volume rm openrag_pgdata openrag_rabbitmqdata openrag_qdrantdata openrag_uploads"
        }
        Save-Lines (Get-Content -LiteralPath (Join-Path $PSScriptRoot '.env.example') -Encoding UTF8)
        Write-Host 'Created .env.'
    }
    # only ever fills in blanks
    $secrets = [ordered]@{ SECRET_KEY = 32; POSTGRES_PASSWORD = 24; RABBITMQ_PASSWORD = 24; QDRANT_API_KEY = 24; APP_DB_PASSWORD = 24 }
    foreach ($key in $secrets.Keys) {
        if (-not (Get-Setting $key)) { Set-Setting $key (New-Hex $secrets[$key]); Write-Host "Generated $key." }
    }
    if (-not (Get-Setting 'LLM_API_KEY')) {
        $apiKey = ''
        if (-not [Console]::IsInputRedirected) {
            $secure = Read-Host -AsSecureString "API key for $(Get-Setting 'LLM_MODEL') (Enter to skip)"
            $apiKey = (New-Object Net.NetworkCredential '', $secure).Password
        }
        if ($apiKey) {
            Set-Setting 'LLM_API_KEY' $apiKey
            if (-not (Get-Setting 'EMBEDDING_API_KEY')) { Set-Setting 'EMBEDDING_API_KEY' $apiKey }
        } else {
            Write-Host "Note: LLM_API_KEY and EMBEDDING_API_KEY are empty in .env. The app starts, but it can't"
            Write-Host '      read documents or answer until you set them and run .\start.ps1 again.'
        }
    }
}

function Start-Stack {
    Initialize-Settings
    Write-Host 'Building and starting. The first time takes several minutes.'
    docker compose up -d --build --wait --wait-timeout 300 frontend worker bulk-worker beat admin-frontend
    if ($LASTEXITCODE -ne 0) {
        docker compose ps -a
        Fail 'Something did not start. Look at: .\start.ps1 logs'
    }
    $url = Get-Setting 'PUBLIC_URL'
    $port = Get-Setting 'WEB_PORT'
    if (-not $port) { $port = '5000' }
    if (-not $url) { $url = "http://localhost:$port" }
    Write-Host ''
    Write-Host "OpenRAG is running at $url" -ForegroundColor Green
    Write-Host 'Stop it with .\start.ps1 stop'
}

Assert-Docker
switch ($Command) {
    'start'  { Start-Stack }
    'stop'   { docker compose down }
    'status' { docker compose ps -a }
    'logs'   { if ($Service) { docker compose logs -f --tail 200 $Service } else { docker compose logs -f --tail 200 } }
}
exit $LASTEXITCODE

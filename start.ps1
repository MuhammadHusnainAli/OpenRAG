# Starts all of OpenRAG: UI, API, workers and data stores. Needs only Docker Desktop.
#
#   .\start.ps1            build if needed, start, wait until everything is healthy
#                          (stops what else uses its ports, see FREE_PORTS in .env)
#   .\start.ps1 stop       stop everything (data is kept)
#   .\start.ps1 status     show the services
#   .\start.ps1 logs [service]
#   .\start.ps1 backup [folder]    save the database and the uploaded files
#   .\start.ps1 restore <folder>   replace the current data with a backup
#
# If Windows blocks the script: powershell -ExecutionPolicy Bypass -File .\start.ps1
param(
    [ValidateSet('start', 'stop', 'status', 'logs', 'backup', 'restore')][string]$Command = 'start',
    [Alias('Folder')][string]$Service
)
# not 'Stop': Windows PowerShell 5.1 would turn docker's progress output into errors
$ErrorActionPreference = 'Continue'
Set-Location -LiteralPath $PSScriptRoot
$EnvFile = Join-Path $PSScriptRoot '.env'
$Project = if ($env:COMPOSE_PROJECT_NAME) { $env:COMPOSE_PROJECT_NAME } else { 'openrag' }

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
        if (docker volume ls -q --filter "name=^${Project}_pgdata") {
            Fail ".env is missing, but there is data from an earlier installation. Restore that .env. To start over instead, delete the old data for good with: docker compose --env-file .env.example down -v"
        }
        Save-Lines (Get-Content -LiteralPath (Join-Path $PSScriptRoot '.env.example') -Encoding UTF8)
        Write-Host 'Created .env.'
    }
    # only ever fills in blanks
    $secrets = [ordered]@{ SECRET_KEY = 32; POSTGRES_PASSWORD = 24; RABBITMQ_PASSWORD = 24; QDRANT_API_KEY = 24; APP_DB_PASSWORD = 24; KONG_DB_PASSWORD = 24 }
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

function Test-Port([int]$Port) {
    $client = New-Object Net.Sockets.TcpClient
    try { $client.ConnectAsync('127.0.0.1', $Port).Wait(300) -and $client.Connected } catch { $false } finally { $client.Dispose() }
}

$Ports = [ordered]@{ WEB_PORT = 5000; API_PORT = 5001; POSTGRES_PORT = 5002; QDRANT_PORT = 5003; RABBITMQ_PORT = 5004
    RABBITMQ_UI_PORT = 5005; ADMIN_PORT = 5006; ADMIN_API_PORT = 5007; KONG_ADMIN_PORT = 5008; KONG_MANAGER_PORT = 5009 }
# Ending one of these would take down Docker, WSL or Windows, not free a port.
$Untouchable = '^(com\.docker|docker|wsl|vmmem|vpnkit|svchost|System$|Idle$|services$|lsass$|wininit$|csrss$)'

# What else uses a port we need: Kind is container, program or fixed (can't be stopped by us).
function Get-PortHolders {
    # `...`: Windows PowerShell drops double quotes inside arguments
    $running = @(docker ps --format '{{.Label `com.docker.compose.project`}}|{{.Names}}|{{.Ports}}')
    foreach ($key in $Ports.Keys) {
        $port = Get-Setting $key
        if (-not $port) { $port = $Ports[$key] }
        $holders = @($running | Where-Object { $_.Contains(":$port->") })
        if ($holders | Where-Object { $_.StartsWith("$Project|") }) { continue }
        if ($holders) {
            foreach ($holder in $holders) {
                $name = $holder.Split('|')[1]
                [pscustomobject]@{ Port = $port; Kind = 'container'; Id = $name; Name = "the container $name" }
            }
            continue
        }
        $ids = @(Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess -Unique)
        foreach ($id in $ids) {
            $name = (Get-Process -Id $id -ErrorAction SilentlyContinue).ProcessName
            $kind = if (-not $name -or $id -le 4 -or $name -match $Untouchable) { 'fixed' } else { 'program' }
            [pscustomobject]@{ Port = $port; Kind = $kind; Id = $id; Name = "$name (process $id)" }
        }
        if (-not $ids -and (Test-Port $port)) { [pscustomobject]@{ Port = $port; Kind = 'fixed'; Id = 0; Name = 'an unknown program' } }
    }
}

function Format-Holders($Holders) { ($Holders | ForEach-Object { "       $($_.Port): $($_.Name)" }) -join "`n" }

# Before the build: is there something in the way that we may not stop?
function Assert-Ports {
    $holders = @(Get-PortHolders)
    if ((Get-Setting 'FREE_PORTS') -ne 'false') { $holders = @($holders | Where-Object { $_.Kind -eq 'fixed' }) }
    if ($holders) { Fail "These ports are taken:`n$(Format-Holders $holders)`n       Stop what uses them, or set other ports in .env." }
}

# After the build, so nothing is stopped for a version that doesn't build.
function Clear-Ports {
    $holders = @(Get-PortHolders)
    if (-not $holders) { return }
    Assert-Ports
    Write-Host "Stopping what uses our ports:`n$(Format-Holders $holders)" -ForegroundColor Yellow
    $containers = @($holders | Where-Object { $_.Kind -eq 'container' } | Select-Object -ExpandProperty Id -Unique)
    if ($containers) {
        docker stop @containers | Out-Null
        Write-Host "       Their data is kept. To start them again, stop OpenRAG or change its ports, then:`n       docker start $($containers -join ' ')"
    }
    foreach ($id in @($holders | Where-Object { $_.Kind -eq 'program' } | Select-Object -ExpandProperty Id -Unique)) {
        Stop-Process -Id $id -Force -Confirm:$false -ErrorAction SilentlyContinue
    }
    foreach ($try in 1..20) {
        $holders = @(Get-PortHolders)
        if (-not $holders) { return }
        Start-Sleep -Milliseconds 500
    }
    Fail "These ports are still taken:`n$(Format-Holders $holders)`n       It may need administrator rights, or something starts it again. Stop it, or set other ports in .env."
}

# A start that failed on a taken port can leave containers that run without a network.
# They hold no data, so they are simply made again.
function Remove-Stranded {
    foreach ($id in @(docker ps -aq --filter "label=com.docker.compose.project=$Project")) {
        $state = docker inspect -f '{{.HostConfig.NetworkMode}}|{{len .NetworkSettings.Networks}}' $id
        if ($state -notlike 'none|*' -and $state -like '*|0') { docker rm -f $id | Out-Null }
    }
}

# PostgreSQL 19 takes the data over from 18 on the first start, which needs 18 stopped.
function Stop-OldPostgres {
    $id = docker compose ps -q postgres
    if ($id -and (docker inspect -f '{{.Config.Image}}' $id) -like 'postgres:18*') {
        Write-Host 'Stopping the old version. Its data moves to PostgreSQL 19 now; the old copy is kept.'
        docker compose stop
    }
}

function Start-Stack {
    Initialize-Settings
    Assert-Ports
    Write-Host 'Building and starting. The first time takes several minutes.'
    docker compose build
    if ($LASTEXITCODE -ne 0) { Fail 'The images could not be built.' }
    Stop-OldPostgres
    Clear-Ports
    Remove-Stranded
    docker compose up -d --wait --wait-timeout 600 kong worker bulk-worker beat
    if ($LASTEXITCODE -eq 0) { docker compose run --rm kong-config }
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
    $port = Get-Setting 'ADMIN_PORT'
    if (-not $port) { $port = '5006' }
    Write-Host "Administration:       http://localhost:$port/admin/ on this machine, or /admin/ at the address above"
    Write-Host 'Stop it with .\start.ps1 stop'
}

# Both need a POSIX shell for the steps inside the container; single quotes keep $ for it.
function Save-Backup([string]$Folder) {
    if (-not $Folder) { $Folder = "backups/$(Get-Date -Format yyyyMMdd-HHmmss)" }
    if (Test-Path -LiteralPath $Folder) { Fail "$Folder already exists." }
    New-Item -ItemType Directory -Path $Folder | Out-Null
    docker compose exec -T postgres sh -c 'pg_dump -U $POSTGRES_USER -d $POSTGRES_DB -Fc -f /tmp/openrag.dump && pg_restore -l /tmp/openrag.dump >/dev/null'
    if ($LASTEXITCODE -ne 0) { Fail 'The database could not be saved. Is OpenRAG running?' }
    docker compose cp postgres:/tmp/openrag.dump "$Folder/database.dump"
    if ($LASTEXITCODE -ne 0) { Fail 'The database could not be copied.' }
    docker compose exec -T postgres rm /tmp/openrag.dump
    docker compose cp backend:/data/uploads "$Folder/uploads"
    if ($LASTEXITCODE -ne 0) { Fail 'The uploaded files could not be copied.' }
    Write-Host "Saved to $Folder. Keep a copy of .env with it, but not in the same place."
    Write-Host 'The search index is not in it: after a restore on a new server, run: docker compose exec backend python -m app.cli reindex'
}

function Restore-Backup([string]$Folder) {
    if (-not $Folder -or -not (Test-Path -LiteralPath "$Folder/database.dump")) { Fail 'Name a backup folder: .\start.ps1 restore backups/<folder>' }
    docker compose exec -T postgres true *> $null
    if ($LASTEXITCODE -ne 0) { Fail 'Start OpenRAG first: .\start.ps1' }
    if ((Read-Host "This replaces everyone's current data with $Folder. Type 'restore' to go on") -ne 'restore') { Fail 'Nothing was changed.' }
    docker compose cp "$Folder/database.dump" postgres:/tmp/openrag.dump
    docker compose exec -T postgres sh -c 'pg_restore -l /tmp/openrag.dump >/dev/null'
    if ($LASTEXITCODE -ne 0) { Fail "The backup can't be read. Nothing was changed." }
    docker compose stop backend worker bulk-worker beat admin-backend
    # into a new database first, so a failure leaves the current one as it is
    $steps = 'set -e; dropdb -U $POSTGRES_USER --if-exists restoring; createdb -U $POSTGRES_USER restoring; ' +
        'pg_restore -U $POSTGRES_USER -d restoring --no-owner --single-transaction --exit-on-error /tmp/openrag.dump; rm /tmp/openrag.dump; ' +
        'dropdb -U $POSTGRES_USER --if-exists --force before_restore; ' +
        'psql -q -v ON_ERROR_STOP=1 -U $POSTGRES_USER -d postgres -c ''ALTER DATABASE ''$POSTGRES_DB'' RENAME TO before_restore'' -c ''ALTER DATABASE restoring RENAME TO ''$POSTGRES_DB'
    docker compose exec -T postgres sh -c $steps
    if ($LASTEXITCODE -ne 0) { Fail 'The restore failed. The data from before is still there: .\start.ps1 starts it again.' }
    Start-Stack
    if (Test-Path -LiteralPath "$Folder/uploads") {
        docker compose cp "$Folder/uploads/." backend:/data/uploads
        docker compose exec -T -u root backend chown -R appuser /data/uploads
    }
    Write-Host 'Restored. The data from before is kept in the database before_restore until the next restore.'
}

Assert-Docker
switch ($Command) {
    'start'  { Start-Stack }
    'stop'   { docker compose down }
    'status' { docker compose ps -a }
    'backup' { Save-Backup $Service }
    'restore' { Restore-Backup $Service }
    'logs'   { if ($Service) { docker compose logs -f --tail 200 $Service } else { docker compose logs -f --tail 200 } }
}
exit $LASTEXITCODE

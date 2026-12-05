# PHR Contable - funciones compartidas (instalador y comandos del dia a dia).
# Este archivo se guarda como UTF-8 CON BOM para que Windows PowerShell 5.1 lea bien los acentos.

$ErrorActionPreference = 'Continue'   # los comandos nativos (docker) escriben a stderr; se comprueba $LASTEXITCODE a mano
$script:AppDir  = Split-Path -Parent $PSScriptRoot        # carpeta de instalacion (la que contiene compose.yaml)
$script:EnvPath = Join-Path $script:AppDir '.env'
$script:StatePath = Join-Path $script:AppDir '.install-state.json'
$script:LogDir  = Join-Path $script:AppDir 'logs'
$script:TaskResume = 'PHR-Contable-Continuar-Instalacion'
$script:TaskBackup = 'PHR-Contable-Respaldo-Diario'
$script:TaskIp     = 'PHR-Contable-Revisar-IP'
$script:FirewallRule = 'PHR Contable (HTTP/HTTPS)'

# ----------------------------------------------------------------------------------------------- mensajes
function Write-Step([string]$Text) { Write-Host ''; Write-Host "==> $Text" -ForegroundColor Cyan }
function Write-Ok([string]$Text)   { Write-Host "    [OK] $Text" -ForegroundColor Green }
function Write-Warn2([string]$Text){ Write-Host "    [AVISO] $Text" -ForegroundColor Yellow }
function Write-Err([string]$Text)  { Write-Host "    [ERROR] $Text" -ForegroundColor Red }

function Test-IsAdmin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    return (New-Object Security.Principal.WindowsPrincipal $id).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

# ----------------------------------------------------------------------------------------------- Docker
function Get-DockerExe {
    $bin = Join-Path $env:ProgramFiles 'Docker\Docker\resources\bin'
    if ((Test-Path $bin) -and ($env:Path -notlike "*$bin*")) { $env:Path = "$env:Path;$bin" }   # docker-credential-desktop vive ahi
    $c = Get-Command docker.exe -ErrorAction SilentlyContinue
    if ($c) { return $c.Source }
    $p = Join-Path $bin 'docker.exe'
    if (Test-Path $p) { return $p }
    return $null
}

function Test-DockerReady {
    $d = Get-DockerExe
    if (-not $d) { return $false }
    & $d info 2>&1 | Out-Null
    return ($LASTEXITCODE -eq 0)
}

function Start-DockerDesktop {
    $exe = Join-Path $env:ProgramFiles 'Docker\Docker\Docker Desktop.exe'
    if (-not (Get-Process -Name 'Docker Desktop' -ErrorAction SilentlyContinue) -and (Test-Path $exe)) {
        Start-Process -FilePath $exe | Out-Null
    }
}

function Wait-DockerReady([int]$TimeoutSeconds = 600) {
    $sw = [Diagnostics.Stopwatch]::StartNew()
    $next = 15
    $first = $true
    while ($sw.Elapsed.TotalSeconds -lt $TimeoutSeconds) {
        if (Test-DockerReady) { return $true }
        if ($first) { Write-Host '    Esperando a que Docker Desktop termine de arrancar (la primera vez puede tardar varios minutos)...'; $first = $false }
        if ($sw.Elapsed.TotalSeconds -ge $next) { Write-Host ("    ... Docker arrancando ({0:mm\:ss} transcurridos)" -f $sw.Elapsed) -ForegroundColor DarkGray; $next += 15 }
        Start-DockerDesktop
        Start-Sleep -Seconds 5
    }
    return $false
}

# ----------------------------------------------------------------------------------------------- archivo .env
function Read-EnvFile([string]$Path = $script:EnvPath) {
    $h = @{}
    if (Test-Path $Path) {
        foreach ($line in (Get-Content -Path $Path -Encoding UTF8)) {
            $t = $line.Trim()
            if ($t -eq '' -or $t.StartsWith('#')) { continue }
            $i = $t.IndexOf('=')
            if ($i -lt 1) { continue }
            $h[$t.Substring(0, $i).Trim()] = $t.Substring($i + 1).Trim()
        }
    }
    return $h
}

function Write-TextUtf8([string]$Path, [string]$Text) {
    [IO.File]::WriteAllText($Path, $Text, (New-Object Text.UTF8Encoding($false)))   # sin BOM: Docker Compose no lo tolera en .env
}

function Set-EnvValues([hashtable]$Values, [string]$Path = $script:EnvPath) {
    $text = [IO.File]::ReadAllText($Path)
    foreach ($k in $Values.Keys) {
        $v = [string]$Values[$k]
        $rx = New-Object Text.RegularExpressions.Regex("(?m)^$([Text.RegularExpressions.Regex]::Escape($k))=.*$")
        if ($rx.IsMatch($text)) { $text = $rx.Replace($text, [Text.RegularExpressions.MatchEvaluator]{ param($m) "$k=$v" }, 1) }
        else { $text = $text.TrimEnd() + "`r`n$k=$v`r`n" }
    }
    Write-TextUtf8 $Path $text
}

function Protect-EnvFile([string]$Path = $script:EnvPath) {
    # Solo Administradores y SYSTEM (por SID: funciona en Windows en cualquier idioma) + el usuario actual.
    $me = [Security.Principal.WindowsIdentity]::GetCurrent().Name
    & icacls.exe $Path /inheritance:r /grant:r '*S-1-5-32-544:F' '*S-1-5-18:F' "${me}:F" 2>&1 | Out-Null
}

function New-RandomString([int]$Length = 32) {
    $alphabet = 'abcdefghijkmnopqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789'   # sin 0/O/1/l/I (evita confusiones al copiar)
    $limit = 256 - (256 % $alphabet.Length)                                     # descarta sesgo de modulo
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    $buf = New-Object byte[] 256
    $sb = New-Object Text.StringBuilder
    while ($sb.Length -lt $Length) {
        $rng.GetBytes($buf)
        foreach ($b in $buf) {
            if ($b -lt $limit -and $sb.Length -lt $Length) { [void]$sb.Append($alphabet[$b % $alphabet.Length]) }
        }
    }
    return $sb.ToString()
}

# ----------------------------------------------------------------------------------------------- red
function Get-LanIPs {
    $ips = @()
    try {
        $cfgs = Get-NetIPConfiguration -ErrorAction Stop | Where-Object { $_.IPv4DefaultGateway -and $_.NetAdapter.Status -eq 'Up' }
        foreach ($c in $cfgs) {
            if ($c.InterfaceAlias -match 'vEthernet|WSL|Docker|VirtualBox|VMware|Hyper-V|Loopback|Bluetooth|Tailscale|ZeroTier|VPN') { continue }
            foreach ($a in $c.IPv4Address) { $ips += $a.IPAddress }
        }
    } catch { }
    if (-not $ips) {   # sin puerta de enlace (red aislada): cualquier IP privada de un adaptador fisico
        try {
            $ips = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction Stop |
                Where-Object { $_.InterfaceAlias -notmatch 'vEthernet|WSL|Docker|VirtualBox|VMware|Hyper-V|Loopback|Bluetooth' } |
                ForEach-Object { $_.IPAddress }
        } catch { }
    }
    return @($ips | Where-Object { $_ -match '^(10\.|192\.168\.|172\.(1[6-9]|2[0-9]|3[01])\.)' } | Select-Object -Unique)
}

function Test-PortAvailable([int]$Port) {
    $conns = Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue
    if (-not $conns) { return $true }
    foreach ($c in $conns) {   # si lo ocupa el propio Docker (reinstalacion) se considera nuestro
        $p = Get-Process -Id $c.OwningProcess -ErrorAction SilentlyContinue
        if ($p -and $p.ProcessName -match '^(com\.docker\.backend|wslrelay|wslhost|vpnkit|docker)') { return $true }
    }
    return $false
}

function Select-Ports([string]$Mode, [hashtable]$Previous) {
    if ($Previous.ContainsKey('HTTP_PORT') -and $Previous['HTTP_PORT'] -match '^\d+$') {   # conserva los de una instalacion anterior
        $h = [int]$Previous['HTTP_PORT']; $s = if ($Previous.ContainsKey('HTTPS_PORT') -and $Previous['HTTPS_PORT'] -match '^\d+$') { [int]$Previous['HTTPS_PORT'] } else { 443 }
        if ((Test-PortAvailable $h) -and ($Mode -eq 'http' -or (Test-PortAvailable $s))) { return @{ Http = $h; Https = $s } }
    }
    $candidates = @(@(80, 443), @(8080, 8443), @(8081, 8444))   # http usa solo el primero de cada par
    foreach ($pair in $candidates) {
        if ((Test-PortAvailable $pair[0]) -and ($Mode -eq 'http' -or (Test-PortAvailable $pair[1]))) { return @{ Http = $pair[0]; Https = $pair[1] } }
    }
    return $null
}

function Get-NetworkConfig([string]$Mode, [string[]]$Ips, [int]$HttpPort, [int]$HttpsPort) {
    # En LAN_HOSTS NO va el puerto del anfitrion: dentro del contenedor Caddy escucha siempre en 80/443.
    $hostName = $env:COMPUTERNAME.ToLower()
    $primaryIp = if ($Ips.Count -gt 0) { $Ips[0] } else { '127.0.0.1' }
    $port = if ($Mode -eq 'https') { $HttpsPort } else { $HttpPort }
    $defaultPort = if ($Mode -eq 'https') { 443 } else { 80 }
    $scheme = if ($Mode -eq 'https') { 'https' } else { 'http' }
    $suffix = if ($port -eq $defaultPort) { '' } else { ":$port" }

    if ($hostName -notmatch '^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$') { $hostName = $null }   # un nombre con caracteres raros rompería el certificado
    $names = @($Ips) + @($hostName, 'localhost', '127.0.0.1') | Where-Object { $_ } | Select-Object -Unique
    $origins = @($names | ForEach-Object { "${scheme}://$_$suffix" })
    return @{
        Mode       = $Mode
        PrimaryIp  = $primaryIp
        PrimaryUrl = "${scheme}://$primaryIp$suffix"
        AllUrls    = @(@($Ips | ForEach-Object { "${scheme}://$_$suffix" }) + @("${scheme}://localhost$suffix") | Select-Object -Unique)
        LanHosts   = (($names | ForEach-Object { "https://$_" }) -join ' ')
        Origins    = ($origins -join ',')
    }
}

# ----------------------------------------------------------------------------------------------- Docker Compose
function Get-OverlayFile([string]$Mode) { if ($Mode -eq 'http') { 'compose.lan-http.yaml' } else { 'compose.lan-https.yaml' } }

function Get-CurrentMode {
    $e = Read-EnvFile
    if ($e.ContainsKey('PHR_MODE') -and $e['PHR_MODE'] -eq 'http') { return 'http' }
    return 'https'
}

function Invoke-Compose([string[]]$ComposeArgs) {
    $docker = Get-DockerExe
    $overlay = Get-OverlayFile (Get-CurrentMode)
    Push-Location $script:AppDir
    try { & $docker compose -f compose.yaml -f $overlay @ComposeArgs }
    finally { Pop-Location }
}

function Wait-AppHealthy([int]$TimeoutSeconds = 300) {
    $docker = Get-DockerExe
    $limit = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $limit) {
        $cid = (Invoke-Compose @('ps', '-q', 'app') | Select-Object -First 1)
        if ($cid) {
            $st = (& $docker inspect -f '{{.State.Health.Status}}' $cid 2>$null)
            if ($st -eq 'healthy') { return $true }
        }
        Start-Sleep -Seconds 4
    }
    return $false
}

# ----------------------------------------------------------------------------------------------- certificado
function Export-CaddyRoot([string]$OutFile, [int]$TimeoutSeconds = 120) {
    $limit = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $limit) {
        Invoke-Compose @('cp', 'caddy:/data/caddy/pki/authorities/local/root.crt', $OutFile) 2>&1 | Out-Null
        if ($LASTEXITCODE -eq 0 -and (Test-Path $OutFile)) { return $true }
        Start-Sleep -Seconds 3
    }
    return $false
}

function Get-CertFingerprint([string]$CertFile) {
    $cert = New-Object Security.Cryptography.X509Certificates.X509Certificate2 -ArgumentList $CertFile
    $sha = [Security.Cryptography.SHA256]::Create()
    $hash = $sha.ComputeHash($cert.RawData)
    return (($hash | ForEach-Object { $_.ToString('X2') }) -join ':')
}

function Update-CertificatePage([string]$CertFile, [string]$AppUrl) {
    $fp = Get-CertFingerprint $CertFile
    $tpl = [IO.File]::ReadAllText((Join-Path $script:AppDir 'deploy\lan\certificado.template.html'), [Text.Encoding]::UTF8)
    $html = $tpl.Replace('__FINGERPRINT__', $fp).Replace('__APP_URL__', $AppUrl)
    Write-TextUtf8 (Join-Path $script:AppDir 'deploy\lan\certificado.html') $html
    return $fp
}

# ----------------------------------------------------------------------------------------------- estado de la instalacion
function Get-InstallState {
    $st = [pscustomobject]@{ Mode = 'https'; AdminEmail = ''; AdminCreated = $false; RootThumbprint = ''; Installed = ''; RebootCount = 0 }
    if (Test-Path $script:StatePath) {
        try {
            $saved = Get-Content $script:StatePath -Raw -Encoding UTF8 | ConvertFrom-Json
            foreach ($prop in $saved.PSObject.Properties) { $st | Add-Member -NotePropertyName $prop.Name -NotePropertyValue $prop.Value -Force }
        } catch { }
    }
    return $st
}

function Save-InstallState($State) {
    Write-TextUtf8 $script:StatePath ($State | ConvertTo-Json)
}

function Remove-ScheduledTaskSafe([string]$Name) {
    # Solo si existe: así no se genera un error "terminante" (Start-Transcript lo anota aunque se capture).
    if (Get-ScheduledTask -TaskName $Name -ErrorAction SilentlyContinue) {
        Unregister-ScheduledTask -TaskName $Name -Confirm:$false -ErrorAction SilentlyContinue
    }
}

# ----------------------------------------------------------------------------------------------- compatibilidad y progreso visible
function Get-InteractiveUser {
    # Usuario que tiene la sesión abierta (puede diferir del administrador que aceptó el aviso UAC).
    try { $u = (Get-CimInstance Win32_ComputerSystem -ErrorAction Stop).UserName; if ($u) { return $u } } catch { }
    return "$env:USERDOMAIN\$env:USERNAME"
}

function Disable-QuickEdit {
    # Un clic dentro de la ventana de consola "congela" el script hasta pulsar Enter (modo Selección rápida): se desactiva.
    try {
        Add-Type -Namespace PhrWin -Name Con -MemberDefinition @'
[DllImport("kernel32.dll")] public static extern System.IntPtr GetStdHandle(int h);
[DllImport("kernel32.dll")] public static extern bool GetConsoleMode(System.IntPtr h, out uint m);
[DllImport("kernel32.dll")] public static extern bool SetConsoleMode(System.IntPtr h, uint m);
'@ -ErrorAction Stop
        $h = [PhrWin.Con]::GetStdHandle(-10)
        [uint32]$mode = 0
        if ([PhrWin.Con]::GetConsoleMode($h, [ref]$mode)) {
            [int64]$m = $mode
            if ($m -band 0x40) { $m -= 0x40 }          # quita ENABLE_QUICK_EDIT_MODE
            if (-not ($m -band 0x80)) { $m += 0x80 }   # exige ENABLE_EXTENDED_FLAGS
            [void][PhrWin.Con]::SetConsoleMode($h, [uint32]$m)
        }
    } catch { }
}

function Disable-SystemSleep {
    # Evita que Windows se suspenda a mitad de la instalación (solo mientras este script corre; no cambia ajustes del sistema).
    try {
        Add-Type -Namespace PhrWin -Name Pwr -MemberDefinition '[DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint f);' -ErrorAction Stop
        [void][PhrWin.Pwr]::SetThreadExecutionState([uint32]2147483649)   # ES_CONTINUOUS | ES_SYSTEM_REQUIRED
    } catch { }
}

function Test-PendingReboot {
    foreach ($k in 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending',
                   'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired') {
        if (Test-Path $k) { return $true }
    }
    return $false
}

function Wait-ProcessVisible($Process, [string]$Label, [int]$TimeoutMinutes = 30) {
    # Espera un proceso mostrando cada 15 s que sigue vivo (así nunca parece "trabado"). $false si se agotó el tiempo.
    $sw = [Diagnostics.Stopwatch]::StartNew()
    $next = 15
    while (-not $Process.HasExited) {
        Start-Sleep -Seconds 2
        if ($sw.Elapsed.TotalSeconds -ge $next) {
            Write-Host ("    ... {0}: sigue en curso ({1:mm\:ss} transcurridos)" -f $Label, $sw.Elapsed) -ForegroundColor DarkGray
            $next += 15
        }
        if ($sw.Elapsed.TotalMinutes -ge $TimeoutMinutes) { try { $Process.Kill() } catch { }; return $false }
    }
    return $true
}

function Invoke-Visible([string]$Exe, [string[]]$ArgList, [string]$Label, [int]$TimeoutMinutes = 15) {
    # Ejecuta un programa MOSTRANDO su salida en esta ventana. Devuelve su código de salida, o $null si se agotó el tiempo.
    $p = Start-Process -FilePath $Exe -ArgumentList $ArgList -NoNewWindow -PassThru
    $null = $p.Handle   # necesario para poder leer ExitCode después
    if (-not (Wait-ProcessVisible $p $Label $TimeoutMinutes)) { return $null }
    return $p.ExitCode
}

function Add-DockerUsers {
    # Docker Desktop solo deja usarlo a los miembros del grupo docker-users.
    foreach ($u in @((Get-InteractiveUser), "$env:USERDOMAIN\$env:USERNAME") | Select-Object -Unique) {
        try { Add-LocalGroupMember -Group 'docker-users' -Member $u -ErrorAction Stop } catch { }
    }
}

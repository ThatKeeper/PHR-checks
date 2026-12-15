# PHR Consultas - funciones compartidas (instalador y comandos del dia a dia).
# Este archivo se guarda como UTF-8 CON BOM para que Windows PowerShell 5.1 lea bien los acentos.

$ErrorActionPreference = 'Continue'   # los comandos nativos (docker) escriben a stderr; se comprueba $LASTEXITCODE a mano
$script:AppDir  = Split-Path -Parent $PSScriptRoot        # carpeta de instalacion (la que contiene compose.yaml)
$script:EnvPath = Join-Path $script:AppDir '.env'
$script:StatePath = Join-Path $script:AppDir '.install-state.json'
$script:LogDir  = Join-Path $script:AppDir 'logs'
$script:TaskResume = 'PHR-Consultas-Continuar-Instalacion'
$script:TaskBackup = 'PHR-Consultas-Respaldo-Diario'
$script:TaskIp     = 'PHR-Consultas-Revisar-IP'
$script:FirewallRule = 'PHR Consultas (HTTP/HTTPS)'
# Nombres de la v1.5 y anteriores («PHR Contable»): se quitan al instalar o actualizar para no duplicar tareas ni accesos.
$script:LegacyTasks = @('PHR-Contable-Continuar-Instalacion', 'PHR-Contable-Respaldo-Diario', 'PHR-Contable-Revisar-IP')
$script:LegacyFirewallRule = 'PHR Contable (HTTP/HTTPS)'

function Remove-LegacyNames {
    # Tareas programadas, regla del cortafuegos y accesos directos con el nombre anterior. Sin permisos de
    # administrador solo se quitan los accesos directos del usuario (el resto lo limpia el instalador).
    foreach ($t in $script:LegacyTasks) { Remove-ScheduledTaskSafe $t }
    Remove-NetFirewallRule -DisplayName $script:LegacyFirewallRule -ErrorAction SilentlyContinue
    $desk = [Environment]::GetFolderPath('Desktop'); $menu = Join-Path ([Environment]::GetFolderPath('Programs')) ''
    foreach ($dir in @($desk, $menu, [Environment]::GetFolderPath('CommonDesktopDirectory'), [Environment]::GetFolderPath('CommonPrograms'))) {
        if (-not $dir) { continue }
        Get-ChildItem -Path $dir -Filter 'PHR Contable*.lnk' -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction SilentlyContinue
    }
}

# ----------------------------------------------------------------------------------------------- mensajes
# Modo "ventana" (setup.exe): todo lo que se escribe con Write-Host se copia, en ANSI, a $script:GuiLog para que el asistente
# lo muestre en su propia ventana. Sin ese modo, Write-Host se comporta exactamente igual que siempre.
$script:GuiLog = $null
$script:Ansi = [Text.Encoding]::GetEncoding(1252)

function Write-Host {
    [CmdletBinding()]
    param(
        [Parameter(Position = 0, ValueFromRemainingArguments = $true)][object[]]$Object,
        [object]$ForegroundColor, [object]$BackgroundColor, [switch]$NoNewline, [object]$Separator
    )
    $sep = if ($null -ne $Separator) { [string]$Separator } else { ' ' }
    $text = (@($Object) | ForEach-Object { "$_" }) -join $sep
    if ($script:GuiLog) { try { [IO.File]::AppendAllText($script:GuiLog, $text + "`r`n", $script:Ansi) } catch { } }
    $p = @{}
    if ($null -ne $ForegroundColor) { $p['ForegroundColor'] = $ForegroundColor }
    if ($null -ne $BackgroundColor) { $p['BackgroundColor'] = $BackgroundColor }
    Microsoft.PowerShell.Utility\Write-Host -Object $text -NoNewline:$NoNewline @p
}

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

function Test-AppHealthy {
    # Comprobación rápida (sin esperar): ¿Docker responde y la aplicación ya está sana?
    if (-not (Test-DockerReady)) { return $false }
    $docker = Get-DockerExe
    $cid = (Invoke-Compose @('ps', '-q', 'app') 2>$null | Select-Object -First 1)
    if (-not $cid) { return $false }
    return ((& $docker inspect -f '{{.State.Health.Status}}' $cid 2>$null) -eq 'healthy')
}

function Get-AppVersion {
    $f = Join-Path $script:AppDir 'app\__init__.py'
    if (Test-Path $f) { $m = Select-String -Path $f -Pattern '__version__\s*=\s*"([^"]+)"' | Select-Object -First 1; if ($m) { return $m.Matches[0].Groups[1].Value } }
    return '?'
}

function New-AppShortcuts {
    # "PHR Consultas" (escritorio): abre la aplicación, arrancando todo si hace falta, sin ventanas.
    # "PHR Consultas - Panel" (menú Inicio): todas las opciones del día a día (copias, actualizar, celulares...).
    try {
        $sh = New-Object -ComObject WScript.Shell
        $ico = Join-Path $script:AppDir 'windows\phr.ico'
        $phr = Join-Path $script:AppDir 'windows\phr.ps1'
        $desk = [Environment]::GetFolderPath('Desktop')
        $menu = Join-Path ([Environment]::GetFolderPath('Programs')) 'PHR Consultas'
        New-Item -ItemType Directory -Path $menu -Force | Out-Null
        foreach ($target in @(
                @{ Path = (Join-Path $desk 'PHR Consultas.lnk'); Args = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$phr`" abrir"; Style = 7 },
                @{ Path = (Join-Path $menu 'PHR Consultas.lnk'); Args = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$phr`" abrir"; Style = 7 },
                @{ Path = (Join-Path $menu 'PHR Consultas - Panel.lnk'); Args = "-NoProfile -ExecutionPolicy Bypass -File `"$phr`" menu"; Style = 1 })) {
            $lnk = $sh.CreateShortcut($target.Path)
            $lnk.TargetPath = 'powershell.exe'
            $lnk.Arguments = $target.Args
            $lnk.WorkingDirectory = $script:AppDir
            $lnk.WindowStyle = $target.Style
            if (Test-Path $ico) { $lnk.IconLocation = "$ico,0" }
            $lnk.Save()
        }
        return $true
    } catch { Write-Warn2 "No se pudieron crear los accesos directos: $($_.Exception.Message)"; return $false }
}

function Show-Notice([string]$Title, [string]$Text, [int]$Seconds = 6) {
    # Aviso tipo "globo" junto al reloj de Windows: así el acceso directo (que corre oculto) da señales de vida.
    try {
        Add-Type -AssemblyName System.Windows.Forms, System.Drawing -ErrorAction Stop
        $n = New-Object System.Windows.Forms.NotifyIcon
        $n.Icon = [System.Drawing.SystemIcons]::Information
        $n.BalloonTipTitle = $Title
        $n.BalloonTipText = $Text
        $n.Visible = $true
        $n.ShowBalloonTip($Seconds * 1000)
        Start-Sleep -Milliseconds 300
        $script:LastNotice = $n   # se libera al salir; si se libera ya, el aviso desaparece
    } catch { }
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

function Read-NewText([string]$Path, [ref]$Pos) {
    try {
        $fs = New-Object IO.FileStream($Path, 'Open', 'Read', 'ReadWrite')
        try {
            if ($fs.Length -le $Pos.Value) { return '' }
            $null = $fs.Seek($Pos.Value, 'Begin')
            $buf = New-Object byte[] ($fs.Length - $Pos.Value)
            $n = $fs.Read($buf, 0, $buf.Length)
            $Pos.Value += $n
            $enc = [Text.Encoding]::GetEncoding([Globalization.CultureInfo]::CurrentCulture.TextInfo.OEMCodePage)
            return ($enc.GetString($buf, 0, $n) -replace "`0", '')   # wsl.exe escribe UTF-16: se quitan los NUL
        } finally { $fs.Dispose() }
    } catch { return '' }
}

function Write-ToolLines([string]$Text, [ref]$LastDecile, [ref]$LastLine) {
    foreach ($l in ($Text -split '[\r\n]+')) {
        $t = $l.Trim()
        if (-not $t) { continue }
        if ($t -match '(\d{1,3})(?:[.,]\d+)?\s*%') {   # barras de progreso de DISM: solo se muestra cada 10 %
            $d = [math]::Floor([int]$Matches[1] / 10)
            if ($d -eq $LastDecile.Value) { continue }
            $LastDecile.Value = $d
        }
        if ($t -eq $LastLine.Value) { continue }
        $LastLine.Value = $t
        Write-Host "      $t"
    }
}

function Get-ServicingCpu {
    # CPU acumulada de los procesos que hacen el trabajo (DISM, TiWorker, WSL...). Si no sube, de verdad no están haciendo nada.
    $t = 0.0
    foreach ($pr in @(Get-Process -Name dism, DismHost, TiWorker, TrustedInstaller, wsl, msiexec -ErrorAction SilentlyContinue)) {
        try { $t += $pr.TotalProcessorTime.TotalSeconds } catch { }
    }
    return $t
}

function Invoke-Visible([string]$Exe, [string[]]$ArgList, [string]$Label, [int]$TimeoutMinutes = 15, [int]$StallMinutes = 0) {
    # Ejecuta un programa y MUESTRA su salida en vivo (consola o ventana del setup). Devuelve su código de salida, o $null si se agotó el tiempo.
    $out = [IO.Path]::GetTempFileName(); $err = [IO.Path]::GetTempFileName()
    try {
        $p = Start-Process -FilePath $Exe -ArgumentList $ArgList -NoNewWindow -PassThru -RedirectStandardOutput $out -RedirectStandardError $err
        $null = $p.Handle   # necesario para poder leer ExitCode después
        $po = [int64]0; $pe = [int64]0; $dec = -1; $last = ''
        $sw = [Diagnostics.Stopwatch]::StartNew(); $next = 15; $lastChange = Get-Date; $lastCpu = Get-ServicingCpu
        $script:VisibleStalled = $false
        while (-not $p.HasExited) {
            Start-Sleep -Milliseconds 1500
            $t1 = Read-NewText $out ([ref]$po); $t2 = Read-NewText $err ([ref]$pe)
            if ($t1 -or $t2) { $lastChange = Get-Date }
            if ($StallMinutes -gt 0) {   # trabajando en silencio (CPU) no es estar bloqueado
                $cpu = Get-ServicingCpu
                if (($cpu - $lastCpu) -gt 0.3) { $lastChange = Get-Date }
                $lastCpu = $cpu
            }
            Write-ToolLines $t1 ([ref]$dec) ([ref]$last)
            Write-ToolLines $t2 ([ref]$dec) ([ref]$last)
            $quiet = ((Get-Date) - $lastChange).TotalMinutes
            if ($sw.Elapsed.TotalSeconds -ge $next) {
                $extra = if ($quiet -ge 1) { (' - sin cambios desde hace {0:N0} min' -f $quiet) } else { '' }
                Write-Host ("    ... {0}: sigue en curso ({1:mm\:ss} transcurridos{2})" -f $Label, $sw.Elapsed, $extra) -ForegroundColor DarkGray
                $next += 15
            }
            if ($StallMinutes -gt 0 -and $quiet -ge $StallMinutes) {   # sin ninguna salida nueva: está bloqueado
                Write-Warn2 "$Label no muestra avance ni actividad desde hace $StallMinutes minutos: se cancela."
                & taskkill.exe /f /t /pid $p.Id 2>&1 | Out-Null
                Get-Process -Name DismHost -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
                $script:VisibleStalled = $true
                return $null
            }
            if ($sw.Elapsed.TotalMinutes -ge $TimeoutMinutes) { & taskkill.exe /f /t /pid $p.Id 2>&1 | Out-Null; return $null }
        }
        $p.WaitForExit()
        Write-ToolLines (Read-NewText $out ([ref]$po)) ([ref]$dec) ([ref]$last)
        Write-ToolLines (Read-NewText $err ([ref]$pe)) ([ref]$dec) ([ref]$last)
        return $p.ExitCode
    } finally { Remove-Item -Path $out, $err -Force -ErrorAction SilentlyContinue }
}

function Invoke-ComposeLive([string[]]$ComposeArgs) {
    # Como Invoke-Compose, pero cada línea de salida pasa por Write-Host (así también se ve en la ventana del setup).
    $docker = Get-DockerExe
    $overlay = Get-OverlayFile (Get-CurrentMode)
    Push-Location $script:AppDir
    try { & $docker compose -f compose.yaml -f $overlay @ComposeArgs 2>&1 | ForEach-Object { Write-Host "      $_" } }
    finally { Pop-Location }
}

function Add-DockerUsers {
    # Docker Desktop solo deja usarlo a los miembros del grupo docker-users.
    foreach ($u in @((Get-InteractiveUser), "$env:USERDOMAIN\$env:USERNAME") | Select-Object -Unique) {
        try { Add-LocalGroupMember -Group 'docker-users' -Member $u -ErrorAction Stop } catch { }
    }
}

function Repair-ServicingServices {
    # Los Windows "optimizados/recortados" suelen dejar desactivados los servicios que DISM necesita para activar funciones;
    # entonces DISM se queda eternamente en un porcentaje. Se dejan en Manual y se arrancan.
    $names = 'TrustedInstaller', 'cryptsvc', 'wuauserv', 'bits', 'msiserver'
    foreach ($n in $names) {
        try {
            $svc = Get-Service -Name $n -ErrorAction Stop
            $mode = (Get-CimInstance Win32_Service -Filter "Name='$n'" -ErrorAction Stop).StartMode
            if ($mode -eq 'Disabled') { Set-Service -Name $n -StartupType Manual -ErrorAction Stop; Write-Host "    Servicio $n estaba desactivado: se dejó en Manual." }
            if (($n -in @('TrustedInstaller', 'cryptsvc')) -and $svc.Status -ne 'Running') { Start-Service -Name $n -ErrorAction SilentlyContinue }
        } catch { }
    }
}

# ----------------------------------------------------------------------------------------------- certificado: perfil iPhone, sincronización y diagnóstico
function New-MobileConfig([string]$CertFile, [string]$OutFile) {
    # Perfil .mobileconfig con el certificado raíz (sin firmar: iOS avisa "no firmado", es normal). Es lo que mejor instala Safari.
    $cert = New-Object Security.Cryptography.X509Certificates.X509Certificate2 -ArgumentList $CertFile
    $b64 = [Convert]::ToBase64String($cert.RawData, [Base64FormattingOptions]::InsertLineBreaks)
    $u1 = [guid]::NewGuid().ToString().ToUpper()
    $u2 = [guid]::NewGuid().ToString().ToUpper()
    $xml = @"
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>PayloadContent</key>
  <array>
    <dict>
      <key>PayloadCertificateFileName</key><string>PHR-Consultas-CA.cer</string>
      <key>PayloadContent</key>
      <data>
$b64
      </data>
      <key>PayloadDescription</key><string>Certificado raiz de PHR Consultas (servidor local)</string>
      <key>PayloadDisplayName</key><string>PHR Consultas - Autoridad local</string>
      <key>PayloadIdentifier</key><string>com.phrcontable.local.ca</string>
      <key>PayloadType</key><string>com.apple.security.root</string>
      <key>PayloadUUID</key><string>$u1</string>
      <key>PayloadVersion</key><integer>1</integer>
    </dict>
  </array>
  <key>PayloadDescription</key><string>Permite que este dispositivo confie en el servidor local de PHR Consultas.</string>
  <key>PayloadDisplayName</key><string>PHR Consultas</string>
  <key>PayloadIdentifier</key><string>com.phrcontable.local</string>
  <key>PayloadRemovalDisallowed</key><false/>
  <key>PayloadType</key><string>Configuration</string>
  <key>PayloadUUID</key><string>$u2</string>
  <key>PayloadVersion</key><integer>1</integer>
</dict>
</plist>
"@
    Write-TextUtf8 $OutFile $xml
}

function Sync-Certificate([string]$AppUrl) {
    # Vuelve a tomar el certificado raíz que Caddy usa AHORA, lo instala en este PC y regenera la página y el perfil del celular.
    $dir = Join-Path $script:AppDir 'certificado'
    New-Item -ItemType Directory -Path $dir -Force | Out-Null
    $root = Join-Path $dir 'PHR-Consultas-CA.crt'
    $tmp = Join-Path $dir 'nuevo.crt'
    Remove-Item -Path $tmp -Force -ErrorAction SilentlyContinue
    if (-not (Export-CaddyRoot $tmp 120)) { return $null }
    $changed = $true
    if (Test-Path $root) { $changed = ((Get-CertFingerprint $root) -ne (Get-CertFingerprint $tmp)) }
    Move-Item -Path $tmp -Destination $root -Force
    $thumb = $null
    try { $thumb = (Import-Certificate -FilePath $root -CertStoreLocation 'Cert:\LocalMachine\Root' -ErrorAction Stop).Thumbprint }
    catch { Write-Warn2 'No se pudo instalar el certificado en este PC (ejecuta como administrador).' }
    $fp = Update-CertificatePage $root $AppUrl
    New-MobileConfig $root (Join-Path $script:AppDir 'deploy\lan\PHR-Consultas.mobileconfig')
    return @{ Fingerprint = $fp; Changed = $changed; Thumbprint = $thumb; RootFile = $root }
}

function Test-ServerCertificate([string]$HostName, [int]$Port, [string]$RootFile) {
    # Se conecta como lo haría un celular entrando por la IP (sin SNI) y explica qué certificado entrega Caddy y si este PC confía.
    $script:TlsErrors = $null; $script:TlsChain = $null
    $tcp = New-Object Net.Sockets.TcpClient
    try {
        $tcp.Connect('127.0.0.1', $Port)
        $cb = [Net.Security.RemoteCertificateValidationCallback]{ param($s, $c, $ch, $e) $script:TlsErrors = $e; $script:TlsChain = $ch; $true }
        $ssl = New-Object Net.Security.SslStream($tcp.GetStream(), $false, $cb)
        $ssl.AuthenticateAsClient($HostName)
        $leaf = New-Object Security.Cryptography.X509Certificates.X509Certificate2 -ArgumentList $ssl.RemoteCertificate
        $san = ($leaf.Extensions | Where-Object { $_.Oid.Value -eq '2.5.29.17' } | ForEach-Object { $_.Format($false) }) -join ' '
        Write-Host ''
        Write-Host "Certificado que entrega el servidor al entrar por https://$HostName :" -ForegroundColor White
        Write-Host "    Direcciones incluidas : $san"
        Write-Host "    Emitido por           : $($leaf.Issuer)"
        Write-Host "    Válido hasta          : $($leaf.NotAfter)"
        $rootInChain = $null
        if ($script:TlsChain -and $script:TlsChain.ChainElements.Count -gt 0) {
            $rootInChain = $script:TlsChain.ChainElements[$script:TlsChain.ChainElements.Count - 1].Certificate
            Write-Host "    Raíz de la cadena     : $($rootInChain.Subject)  (huella $($rootInChain.Thumbprint))"
        }
        $ok = $true
        if (Test-Path $RootFile) {
            $mine = New-Object Security.Cryptography.X509Certificates.X509Certificate2 -ArgumentList $RootFile
            if ($rootInChain -and $rootInChain.Thumbprint -eq $mine.Thumbprint) { Write-Ok 'La raíz del servidor coincide con el certificado que se reparte a los celulares.' }
            else { $ok = $false; Write-Warn2 'La raíz que usa el servidor NO coincide con el archivo de certificado guardado. Ejecuta "phr.ps1 certificado" y reinstala el certificado en los celulares.' }
        }
        if ($san -notmatch [regex]::Escape($HostName)) { $ok = $false; Write-Warn2 ('La dirección ' + $HostName + ' no está dentro del certificado. Ejecuta: phr.ps1 ip') }
        if ("$($script:TlsErrors)" -eq 'None') { Write-Ok 'Este PC confía en el certificado.' }
        else { $ok = $false; Write-Warn2 ("Este PC NO confía en el certificado ($($script:TlsErrors)). Ejecuta como administrador: phr.ps1 certificado") }
        return $ok
    } catch {
        Write-Warn2 "No se pudo comprobar el certificado: $($_.Exception.Message)"
        return $false
    } finally { $tcp.Close() }
}

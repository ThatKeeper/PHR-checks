<#
 PHR Consultas - instalador para un PC servidor con Windows 10/11 (64 bits).

 Instala lo necesario (WSL2 + Docker Desktop), genera las claves, construye y arranca la aplicacion, crea el
 administrador, prepara el certificado HTTPS local, abre el firewall solo para la red local y programa las copias diarias.

   .\instalar.ps1 -Modo https     (recomendado: cifrado + camara del celular)
   .\instalar.ps1 -Modo http      (mas simple, sin cifrado, la camara del celular no funciona)

 Se puede ejecutar de nuevo sin riesgo: conserva las claves, la base de datos y los documentos.
 Si Windows necesita reiniciar, el propio instalador se reanuda al volver a iniciar sesion.
#>
param(
    [ValidateSet('https', 'http')][string]$Modo = 'https',
    [switch]$Continuar,
    # --- Modo "ventana": lo usa PHR-Consultas-Setup.exe (PowerShell oculto, sin preguntas; el asistente muestra el avance) ---
    [switch]$Ventana,
    [string]$LogFile,        # copia ANSI de todo lo que se "imprime", para que el asistente la muestre
    [string]$ResultFile,     # primera línea: OK | ERROR | REBOOT ; las siguientes, detalles
    [string]$AdminFile,      # línea 1 correo, línea 2 contraseña (se lee una vez y se borra)
    [string]$ResumeExe       # setup.exe que debe reabrirse tras un reinicio
)

# Inno Setup es un proceso de 32 bits y lanza PowerShell de 32 bits, que no puede activar WSL: se relanza en 64 bits.
if ([Environment]::Is64BitOperatingSystem -and -not [Environment]::Is64BitProcess) {
    $ps64 = Join-Path $env:windir 'sysnative\WindowsPowerShell\v1.0\powershell.exe'
    $a = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $PSCommandPath, '-Modo', $Modo)
    if ($Continuar) { $a += '-Continuar' }
    if ($Ventana) { $a += '-Ventana' }
    foreach ($kv in @(@('-LogFile', $LogFile), @('-ResultFile', $ResultFile), @('-AdminFile', $AdminFile), @('-ResumeExe', $ResumeExe))) { if ($kv[1]) { $a += $kv[0]; $a += $kv[1] } }
    & $ps64 @a
    exit $LASTEXITCODE
}

. (Join-Path $PSScriptRoot 'lib.ps1')

# --------------------------------------------------------------------------------------------- permisos de administrador
if ($Ventana) {
    $script:GuiLog = $LogFile
    function Write-Result([string]$Status, [string[]]$Lines = @()) {
        if ($ResultFile) { [IO.File]::WriteAllLines($ResultFile, @($Status) + $Lines, [Text.Encoding]::GetEncoding(1252)) }
    }
    if (-not (Test-IsAdmin)) { Write-Result 'ERROR' @('El instalador necesita permisos de administrador.'); exit 1 }
}
if (-not (Test-IsAdmin)) {
    Write-Host 'Se necesitan permisos de administrador. Aceptando el aviso de Windows continua la instalacion...'
    $argList = "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`" -Modo $Modo" + $(if ($Continuar) { ' -Continuar' } else { '' })
    Start-Process -FilePath 'powershell.exe' -Verb RunAs -ArgumentList $argList
    exit 0
}

[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
New-Item -ItemType Directory -Path $script:LogDir -Force | Out-Null
$transcript = Join-Path $script:LogDir ("instalacion-{0}.log" -f (Get-Date -Format 'yyyyMMdd-HHmmss'))
try { Start-Transcript -Path $transcript | Out-Null } catch { }
if (-not $Ventana) { $Host.UI.RawUI.WindowTitle = 'Instalador de PHR Consultas' }
Disable-QuickEdit     # un clic en la ventana ya no pausa la instalación
Disable-SystemSleep   # el PC no se suspende mientras se instala

# --------------------------------------------------------------------------------------------- utilidades locales
function ConvertTo-PlainText([securestring]$Secure) {
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($Secure)
    try { return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
}

function Read-AdminCredentials([string]$DefaultEmail) {
    Write-Host ''
    Write-Host 'Crea la cuenta del administrador. Con ella entrarás a la aplicación.' -ForegroundColor White
    while ($true) {
        $prompt = 'Correo del administrador' + $(if ($DefaultEmail) { " [$DefaultEmail]" } else { '' })
        $email = (Read-Host $prompt).Trim()
        if (-not $email -and $DefaultEmail) { $email = $DefaultEmail }
        if ($email -notmatch '^[^@\s]+@[^@\s]+\.[^@\s]+$') { Write-Warn2 'Ese correo no parece válido.'; continue }
        $p1 = Read-Host 'Contraseña (mínimo 12 caracteres)' -AsSecureString
        $p2 = Read-Host 'Repite la contraseña' -AsSecureString
        $a = ConvertTo-PlainText $p1; $b = ConvertTo-PlainText $p2
        if ($a -ne $b) { Write-Warn2 'Las contraseñas no coinciden. Inténtalo de nuevo.'; continue }
        if ($a.Length -lt 12) { Write-Warn2 'La contraseña debe tener al menos 12 caracteres.'; continue }
        return @{ Email = $email; Password = $p1 }
    }
}

$script:AdminSecretPath = Join-Path $script:AppDir '.install-admin.dat'

function Save-AdminSecret($Cred) {
    # La contraseña se guarda cifrada con DPAPI (solo este usuario de Windows en este PC puede leerla) y se borra al terminar.
    $json = @{ Email = $Cred.Email; Password = (ConvertFrom-SecureString $Cred.Password) } | ConvertTo-Json
    Write-TextUtf8 $script:AdminSecretPath $json
    Protect-EnvFile $script:AdminSecretPath
}

function Get-AdminSecret {
    if (-not (Test-Path $script:AdminSecretPath)) { return $null }
    try {
        $o = Get-Content $script:AdminSecretPath -Raw -Encoding UTF8 | ConvertFrom-Json
        return @{ Email = $o.Email; Password = (ConvertTo-SecureString $o.Password) }
    } catch { return $null }   # otro usuario/equipo: no se puede descifrar, se pedirá de nuevo
}

function Remove-AdminSecret { Remove-Item -Path $script:AdminSecretPath -Force -ErrorAction SilentlyContinue }

function Register-ResumeTask {
    $user = Get-InteractiveUser
    if ($ResumeExe -and (Test-Path $ResumeExe)) { $action = New-ScheduledTaskAction -Execute $ResumeExe -Argument '/RESUME=1' }
    else { $action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`" -Modo $Modo -Continuar" }
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
    $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Highest
    Register-ScheduledTask -TaskName $script:TaskResume -Action $action -Trigger $trigger -Principal $principal -Force | Out-Null
}

function Request-Reboot($State, [string]$Reason) {
    $State.Mode = $Modo
    $State.RebootCount = [int]$State.RebootCount + 1
    Save-InstallState $State
    Register-ResumeTask
    Write-Host ''
    Write-Host "Windows necesita reiniciar para continuar ($Reason)." -ForegroundColor Yellow
    if ($Ventana) {
        # El asistente muestra su propio aviso de reinicio; al volver a iniciar sesión se reabre solo y continúa.
        Write-Result 'REBOOT' @($Reason)
        try { Stop-Transcript | Out-Null } catch { }
        exit 0
    }
    Write-Host 'El equipo se reiniciará en 60 segundos. Al volver a iniciar sesión, ESTA VENTANA SE ABRIRÁ SOLA y la instalación continuará' -ForegroundColor Yellow
    Write-Host 'sin pedirte nada más (el correo y la contraseña ya quedaron guardados de forma segura hasta terminar).' -ForegroundColor Yellow
    Write-Host 'Para cancelar el reinicio ejecuta:  shutdown /a   (y vuelve a abrir el instalador cuando quieras).'
    & shutdown.exe /r /t 60 /c "PHR Consultas: reinicio necesario para continuar la instalación"
    try { Stop-Transcript | Out-Null } catch { }
    exit 0
}

function Get-DockerInstaller {
    $offline = Join-Path $script:AppDir 'prereqs\Docker Desktop Installer.exe'   # instalación sin Internet: copia aquí el instalador
    if (Test-Path $offline) { Write-Ok 'Usando el instalador de Docker Desktop de la carpeta prereqs.'; return $offline }
    $arch = if ($env:PROCESSOR_ARCHITECTURE -eq 'ARM64') { 'arm64' } else { 'amd64' }
    $url = "https://desktop.docker.com/win/main/$arch/Docker%20Desktop%20Installer.exe"
    $dest = Join-Path $env:TEMP 'DockerDesktopInstaller.exe'
    Write-Host '    Descargando Docker Desktop (~600 MB)...'
    try {
        $job = Start-BitsTransfer -Source $url -Destination $dest -DisplayName 'Docker Desktop' -Asynchronous -ErrorAction Stop
        $sw = [Diagnostics.Stopwatch]::StartNew(); $lastPct = -5
        while ($job.JobState -in 'Queued', 'Connecting', 'Transferring', 'TransientError') {
            Start-Sleep -Seconds 3
            if ($job.BytesTotal -gt 0) {
                $pct = [int](100 * $job.BytesTransferred / $job.BytesTotal)
                if ($pct -ge $lastPct + 5) { Write-Host "    Descargando Docker Desktop: $pct %"; $lastPct = $pct }
            }
            if ($sw.Elapsed.TotalMinutes -gt 60) { break }
        }
        if ($job.JobState -eq 'Transferred') { Complete-BitsTransfer -BitsJob $job }
        else { $st = $job.JobState; Remove-BitsTransfer -BitsJob $job -ErrorAction SilentlyContinue; throw "BITS terminó con estado $st" }
    } catch {
        Write-Warn2 "La descarga con BITS falló ($($_.Exception.Message)); se usa la descarga normal (puede tardar unos minutos)."
        $ProgressPreference = 'SilentlyContinue'
        Invoke-WebRequest -Uri $url -OutFile $dest -UseBasicParsing
    }
    return $dest
}

# =============================================================================================== PROGRAMA PRINCIPAL
try {
    if (-not $Ventana) { Clear-Host }
    Write-Host '=====================================================' -ForegroundColor Cyan
    Write-Host '   PHR Consultas - instalación del servidor local' -ForegroundColor Cyan
    Write-Host '=====================================================' -ForegroundColor Cyan
    Write-Host "Modo de conexión: $($Modo.ToUpper())    Carpeta: $script:AppDir"
    if ($Continuar) { Write-Host 'Continuando la instalación después del reinicio...' -ForegroundColor Yellow }
    Remove-ScheduledTaskSafe $script:TaskResume   # si veníamos de un reinicio, esta tarea ya cumplió

    $state = Get-InstallState
    $state.Mode = $Modo

    # Datos del administrador que pidió el asistente: se guardan cifrados YA (antes de cualquier reinicio) y se borra el archivo en claro.
    if ($Ventana -and $AdminFile -and (Test-Path $AdminFile)) {
        $lines = @([IO.File]::ReadAllLines($AdminFile, [Text.Encoding]::Default))   # el asistente lo escribe en ANSI
        Remove-Item -Path $AdminFile -Force -ErrorAction SilentlyContinue
        if ($lines.Count -ge 2 -and $lines[0] -and $lines[1]) {
            Save-AdminSecret @{ Email = $lines[0].Trim(); Password = (ConvertTo-SecureString $lines[1] -AsPlainText -Force) }
            $state.AdminEmail = $lines[0].Trim(); Save-InstallState $state
        }
    }

    # ----------------------------------------------------------------------------------- 1. requisitos
    Write-Step '1/9  Comprobando el equipo'
    $build = [Environment]::OSVersion.Version.Build
    if (-not [Environment]::Is64BitOperatingSystem -or $build -lt 19041) {
        throw 'Se necesita Windows 10 (versión 2004 o posterior, 64 bits) o Windows 11.'
    }
    Write-Ok "Windows compilación $build"

    $os = Get-CimInstance Win32_OperatingSystem
    if ($os.ProductType -ne 1) { throw 'Este instalador es para Windows 10/11. Docker Desktop no es compatible con Windows Server; en un servidor usa Docker Engine (ver docs/servidor-local.md, instalación manual).' }
    Write-Ok $os.Caption

    $cs = Get-CimInstance Win32_ComputerSystem
    $cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
    if (-not $cs.HypervisorPresent -and -not $cpu.VirtualizationFirmwareEnabled) {
        if ($cs.Model -match 'Virtual|VMware|KVM|QEMU|HVM') {
            Write-Warn2 'Estás en una máquina virtual: debe tener activada la "virtualización anidada" para que Docker funcione.'
        } else {
            throw 'La virtualización está desactivada. Entra a la BIOS/UEFI del equipo y activa "Intel VT-x / Virtualization Technology" (o "SVM Mode" en AMD); luego vuelve a ejecutar el instalador.'
        }
    } else { Write-Ok 'Virtualización disponible' }

    if ((Test-PendingReboot) -and [int]$state.RebootCount -lt 2) {
        Write-Warn2 'Windows tiene un reinicio pendiente (actualizaciones). Se reinicia ahora para evitar que la instalación se quede trabada.'
        Request-Reboot $state 'terminar actualizaciones pendientes'
    }

    $ramGb = [math]::Round($cs.TotalPhysicalMemory / 1GB, 1)
    if ($ramGb -lt 4) { Write-Warn2 "Solo hay $ramGb GB de memoria. Se recomiendan 8 GB; la aplicación puede ir lenta." } else { Write-Ok "$ramGb GB de memoria" }

    $drive = (Get-Item $script:AppDir).PSDrive
    $freeGb = [math]::Round($drive.Free / 1GB, 1)
    if ($freeGb -lt 15) { throw "Quedan solo $freeGb GB libres en $($drive.Name):. Se necesitan al menos 15 GB (Docker, la base de datos y los documentos)." }
    Write-Ok "$freeGb GB libres en $($drive.Name):"

    $offlineDocker = Test-Path (Join-Path $script:AppDir 'prereqs\Docker Desktop Installer.exe')
    $dockerInstalled = (Test-Path (Join-Path $env:ProgramFiles 'Docker\Docker\Docker Desktop.exe')) -or (Test-DockerReady)
    $online = $false
    for ($i = 0; $i -lt 12 -and -not $online; $i++) {   # tras un reinicio la red tarda unos segundos en estar lista
        try { [void][Net.Dns]::GetHostAddresses('registry-1.docker.io'); $online = $true } catch { if ($i -eq 0) { Write-Host '    Esperando conexión a Internet...' }; Start-Sleep -Seconds 5 }
    }
    if ($online) { Write-Ok 'Conexión a Internet disponible' }
    else { throw 'No hay conexión a Internet. Es necesaria durante la instalación (para descargar Docker y construir la aplicación). Después, el servidor funciona sin Internet.' }

    # ----------------------------------------------------------------------------------- 2. datos del administrador
    Write-Step '2/9  Cuenta del administrador (se pide UNA sola vez)'
    $admin = $null
    if ($state.AdminCreated) { Write-Ok "Ya existe ($($state.AdminEmail))" }
    else {
        $admin = Get-AdminSecret
        if (-not $admin -and $Ventana) { Remove-AdminSecret; throw 'No se pudieron leer el correo y la contraseña del administrador. Vuelve a ejecutar el instalador: te los pedirá de nuevo.' }
        if ($admin) { Write-Ok "Se usan los datos que ya escribiste ($($admin.Email)); no se vuelven a pedir." }
        else {
            $admin = Read-AdminCredentials $state.AdminEmail
            Save-AdminSecret $admin
            $state.AdminEmail = $admin.Email
            Save-InstallState $state
        }
    }

    # ----------------------------------------------------------------------------------- 3. WSL2
    Write-Step '3/9  Preparando WSL2 y la plataforma de máquina virtual (requisitos de Docker)'
    Write-Host '    Puede tardar entre 2 y 10 minutos. Verás el avance de Windows en esta ventana; NO la cierres.' -ForegroundColor White
    $needReboot = $false
    $featureError = $null
    foreach ($feature in 'Microsoft-Windows-Subsystem-Linux', 'VirtualMachinePlatform') {
        Write-Host "    Comprobando $feature ..."
        $f = Get-WindowsOptionalFeature -Online -FeatureName $feature -ErrorAction SilentlyContinue
        if ($f -and $f.State -eq 'Enabled') { Write-Ok "$feature ya activado"; continue }
        if ($f -and $f.State -eq 'EnablePending') { Write-Ok "$feature activado (falta reiniciar)"; $needReboot = $true; continue }
        Write-Host "    Activando $feature (verás el porcentaje a continuación)..."
        $code = $null
        for ($try = 1; $try -le 2; $try++) {
            Repair-ServicingServices
            $code = Invoke-Visible 'dism.exe' @('/online', '/enable-feature', "/featurename:$feature", '/all', '/norestart') "Activando $feature" 25 6
            if (-not $script:VisibleStalled) { break }
            Write-Warn2 "DISM dejó de avanzar (intento $try de 2). Se cancela y se reintenta tras reparar los servicios de Windows."
            Start-Sleep -Seconds 5
        }
        if ($script:VisibleStalled) { $featureError = 'DISM se queda sin avanzar (servicio de Windows bloqueado o almacén de componentes dañado)'; break }
        if ($null -eq $code) { $featureError = 'Windows tardó más de 25 minutos en responder'; break }
        elseif ($code -eq 0) { Write-Ok "$feature activado" }
        elseif ($code -eq 3010) { Write-Ok "$feature activado (falta reiniciar)"; $needReboot = $true }
        else { $featureError = "DISM terminó con el código $code"; break }
    }
    if ($featureError) {
        Write-Warn2 "No se pudo activar la función por el método normal: $featureError"
        Write-Host '    Plan B: instalando WSL con el comando propio de Windows (wsl --install)...'
        $code = $null
        try { $code = Invoke-Visible 'wsl.exe' @('--install', '--no-distribution') 'Instalando WSL' 20 6 } catch { }
        if ($code -ne 0 -and $code -ne 3010) {   # segunda vía: descargar WSL directamente (no depende de Windows Update)
            Write-Host '    Reintentando con descarga directa de WSL (--web-download)...'
            try { $code = Invoke-Visible 'wsl.exe' @('--install', '--no-distribution', '--web-download') 'Instalando WSL (descarga directa)' 20 6 } catch { }
        }
        if ($code -eq 0 -or $code -eq 3010) { $needReboot = $true }
        else {
            throw ("Windows no pudo activar WSL ($featureError).`n" +
                "    Suele significar que el almacén de componentes de Windows está dañado, que faltan servicios de Windows o que es un Windows modificado. Repáralo así y vuelve a ejecutar el instalador:`n" +
                "      1) Abre PowerShell como administrador y ejecuta:  DISM /Online /Cleanup-Image /RestoreHealth`n" +
                "      2) Luego:  sfc /scannow`n" +
                "      3) Reinicia el PC y ejecuta de nuevo el instalador.`n" +
                "    Si DISM también se queda parado, usa una ISO oficial de Windows como origen de reparación o instala un Windows sin modificar (ver INSTRUCCIONES.md, sección 7).")
        }
    }
    if ($needReboot) { Request-Reboot $state 'activar WSL2' }

    Write-Host '    Actualizando el componente WSL (máximo 3 minutos; si no responde se continúa)...'
    $c = $null
    try { $c = Invoke-Visible 'wsl.exe' @('--update') 'Actualizando WSL' 3 } catch { Write-Warn2 'No se encontró wsl.exe; Docker Desktop lo completará.' }
    if ($null -eq $c) { Write-Warn2 'WSL tardó en actualizarse; se continúa (Docker Desktop termina de configurarlo).' }
    try { [void](Invoke-Visible 'wsl.exe' @('--set-default-version', '2') 'Configurando WSL 2' 2) } catch { }
    Write-Ok 'WSL2 listo'

    # ----------------------------------------------------------------------------------- 4. Docker Desktop
    Write-Step '4/9  Docker Desktop'
    $dockerFresh = $false
    if (-not $dockerInstalled) {
        $installer = Get-DockerInstaller
        $sig = Get-AuthenticodeSignature -FilePath $installer
        if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch 'Docker') {
            throw "El instalador de Docker no tiene una firma digital válida de Docker Inc. (estado: $($sig.Status)). Se detiene por seguridad."
        }
        Write-Ok 'Firma digital de Docker verificada'
        Write-Host '    Instalando Docker Desktop (5 a 15 minutos; se muestra que sigue trabajando)...'
        $p = Start-Process -FilePath $installer -ArgumentList 'install', '--quiet', '--accept-license', '--backend=wsl-2' -PassThru
        $null = $p.Handle
        if (-not (Wait-ProcessVisible $p 'Instalando Docker Desktop' 40)) { throw 'La instalación de Docker Desktop tardó más de 40 minutos. Reinicia el PC y vuelve a ejecutar el instalador.' }
        if ($p.ExitCode -ne 0 -and $p.ExitCode -ne 3010) { throw "La instalación de Docker Desktop terminó con código $($p.ExitCode). Revisa el registro: $transcript" }
        Write-Ok 'Docker Desktop instalado'
        $dockerFresh = $true
        Add-DockerUsers
        if ($p.ExitCode -eq 3010) { Request-Reboot $state 'terminar de instalar Docker Desktop' }
    } else { Write-Ok 'Docker Desktop ya está instalado'; Add-DockerUsers }

    Start-DockerDesktop
    if (-not (Wait-DockerReady 600)) {
        if ($dockerFresh -and [int]$state.RebootCount -lt 3) { Request-Reboot $state 'terminar de configurar Docker Desktop' }
        throw 'Docker Desktop no llegó a iniciar. Ábrelo desde el menú Inicio, acepta lo que pida, espera a que diga "Engine running" y vuelve a ejecutar el instalador.'
    }
    Write-Ok 'Docker está funcionando'

    # ----------------------------------------------------------------------------------- 5. configuración
    Write-Step '5/9  Configuración y claves'
    $prev = Read-EnvFile
    $ports = Select-Ports $Modo $prev
    if (-not $ports) { throw 'Los puertos 80/443 y 8080/8443 están ocupados por otros programas. Ciérralos o libéralos y vuelve a ejecutar el instalador.' }
    $ips = Get-LanIPs
    if (-not $ips) { Write-Warn2 'No se detectó una IP de red local. ¿Está el equipo conectado al router? Se usará solo "localhost"; corrige con "phr.ps1 ip" cuando haya red.' }
    $net = Get-NetworkConfig $Modo $ips $ports.Http $ports.Https

    $secret = if ($prev['APP_SECRET_KEY'] -and $prev['APP_SECRET_KEY'].Length -ge 32) { $prev['APP_SECRET_KEY'] } else { New-RandomString 64 }
    $pgpass = if ($prev['POSTGRES_PASSWORD'] -and $prev['POSTGRES_PASSWORD'] -match '^[A-Za-z0-9]{16,}$') { $prev['POSTGRES_PASSWORD'] } else { New-RandomString 28 }
    $backupKey = if ($prev['BACKUP_PASSPHRASE'] -and $prev['BACKUP_PASSPHRASE'].Length -ge 20) { $prev['BACKUP_PASSPHRASE'] } else { New-RandomString 32 }
    $firstTimeKey = -not ($prev['BACKUP_PASSPHRASE'] -and $prev['BACKUP_PASSPHRASE'].Length -ge 20)
    $secure = if ($Modo -eq 'https') { 'true' } else { 'false' }

    $envText = @"
# Generado por el instalador de PHR Consultas ($(Get-Date -Format 'yyyy-MM-dd HH:mm')). NO lo compartas: contiene las claves.
# Si lo pierdes, la base de datos existente deja de ser accesible. Haz copia de este archivo junto con las copias de seguridad.
APP_ENV=production
LAN_MODE=true
PHR_MODE=$Modo
APP_SECRET_KEY=$secret
DATABASE_URL=postgresql+psycopg://phr:$pgpass@db:5432/phr_contable
STORAGE_ROOT=./storage
SESSION_COOKIE_SECURE=$secure
ALLOWED_ORIGINS=$($net.Origins)

MAX_UPLOAD_SIZE=31457280
MAX_SCAN_PAGES=20
MAX_REQUEST_SIZE=36700160
SESSION_IDLE_MINUTES=180
SESSION_MAX_DAYS=30
LOGIN_MAX_FAILURES=5
LOGIN_LOCKOUT_MINUTES=15
RATE_LIMIT_ENABLED=true
RATE_LIMIT_API_PER_MIN=600
RATE_LIMIT_UPLOAD_PER_MIN=30
RATE_LIMIT_EXPORT_PER_MIN=60
LOG_LEVEL=INFO

POSTGRES_USER=phr
POSTGRES_PASSWORD=$pgpass
POSTGRES_DB=phr_contable

# Red local
HTTP_PORT=$($ports.Http)
HTTPS_PORT=$($ports.Https)
LAN_HOSTS=$($net.LanHosts)
LAN_PRIMARY_URL=$($net.PrimaryUrl)
LAN_PRIMARY_IP=$($net.PrimaryIp)

# Copias de seguridad
BACKUP_PASSPHRASE=$backupKey
BACKUP_KEEP_DAYS=14
BACKUP_KEEP_MIN=3
BACKUP_STALE_HOURS=36
"@
    Write-TextUtf8 $script:EnvPath $envText
    Protect-EnvFile
    Write-Ok "Archivo .env listo (claves aleatorias, accesible solo para administradores)"
    Write-Ok "Dirección principal: $($net.PrimaryUrl)"

    # ----------------------------------------------------------------------------------- 6. firewall
    Write-Step '6/9  Firewall de Windows (solo red local)'
    Remove-NetFirewallRule -DisplayName $script:FirewallRule -ErrorAction SilentlyContinue
    $fwPorts = if ($Modo -eq 'https') { @($ports.Http, $ports.Https) } else { @($ports.Http) }
    New-NetFirewallRule -DisplayName $script:FirewallRule -Direction Inbound -Action Allow -Protocol TCP `
        -LocalPort $fwPorts -Profile Any -RemoteAddress LocalSubnet | Out-Null
    Write-Ok "Puertos $($fwPorts -join ', ') abiertos únicamente para dispositivos de tu misma red (no desde Internet)"

    # ----------------------------------------------------------------------------------- 7. construir y arrancar
    Write-Step '7/9  Construyendo e iniciando la aplicación (la primera vez descarga ~1 GB: 5 a 15 minutos)'
    Invoke-ComposeLive @('up', '-d', '--build')
    if ($LASTEXITCODE -ne 0) { throw "No se pudo construir/arrancar la aplicación (código $LASTEXITCODE). Revisa el registro: $transcript" }
    if (-not (Wait-AppHealthy 360)) {
        Invoke-ComposeLive @('logs', '--tail=40', 'app')
        throw 'La aplicación no llegó a estar saludable. Arriba se ven sus últimos mensajes.'
    }
    Write-Ok 'Aplicación y base de datos en marcha (las migraciones se aplicaron solas)'

    # ----------------------------------------------------------------------------------- 8. administrador y certificado
    Write-Step '8/9  Administrador y certificado'
    if ($admin) {
        $docker = Get-DockerExe
        $plain = ConvertTo-PlainText $admin.Password
        $oldEnc = $OutputEncoding
        $OutputEncoding = New-Object Text.UTF8Encoding($false)
        Push-Location $script:AppDir
        try {
            $out = $plain | & $docker compose -f compose.yaml -f (Get-OverlayFile $Modo) exec -T app python -m scripts.create_admin --email $admin.Email --password-stdin 2>&1
            $code = $LASTEXITCODE
        } finally { Pop-Location; $OutputEncoding = $oldEnc; $plain = $null }
        $outText = ($out | ForEach-Object { "$_" }) -join ' '
        if ($code -eq 0) { Write-Ok "Administrador creado: $($admin.Email)"; $state.AdminCreated = $true }
        elseif ($outText -match 'Ya existe un administrador') { Write-Ok 'Ya había un administrador (se conserva).'; $state.AdminCreated = $true }
        else { Write-Warn2 "No se pudo crear el administrador: $outText"; Write-Warn2 'Créalo después con:  windows\phr.ps1 clave' }
        Save-InstallState $state
    }
    if ($state.AdminCreated) { Remove-AdminSecret }   # ya no hace falta guardar la contraseña

    if ($Modo -eq 'https') {
        $r = Sync-Certificate $net.PrimaryUrl
        if ($r) {
            $state.RootThumbprint = $r.Thumbprint
            Save-InstallState $state
            Write-Ok 'Certificado instalado en este PC y preparado para los celulares (perfil iPhone + archivo Android)'
            Write-Host "    Huella SHA-256: $($r.Fingerprint)"
            [void](Test-ServerCertificate $net.PrimaryIp $ports.Https (Join-Path $script:AppDir 'certificado\PHR-Consultas-CA.crt'))
        } else {
            Write-Warn2 'No se pudo obtener el certificado de Caddy. Prueba más tarde con:  windows\phr.ps1 certificado'
        }
    } else { Write-Ok 'Modo HTTP: no se necesita certificado' }

    # ----------------------------------------------------------------------------------- 9. tareas programadas y primera copia
    Write-Step '9/9  Copias diarias, vigilancia de la IP y primera copia de seguridad'
    $me = Get-InteractiveUser
    $psExe = 'powershell.exe'
    $phr = Join-Path $script:AppDir 'windows\phr.ps1'
    $principal = New-ScheduledTaskPrincipal -UserId $me -LogonType Interactive -RunLevel Limited

    $a1 = New-ScheduledTaskAction -Execute $psExe -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$phr`" respaldo-silencioso"
    $t1 = New-ScheduledTaskTrigger -Daily -At '3:00AM'
    $s1 = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 2)
    Remove-LegacyNames
    Register-ScheduledTask -TaskName $script:TaskBackup -Action $a1 -Trigger $t1 -Settings $s1 -Principal $principal -Force | Out-Null
    Write-Ok 'Copia de seguridad cifrada diaria a las 3:00 (si el PC está apagado, se hace al encenderlo)'

    $a2 = New-ScheduledTaskAction -Execute $psExe -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$phr`" revisar-ip"
    $t2 = New-ScheduledTaskTrigger -AtLogOn -User $me
    $t2.Delay = 'PT1M'
    $s2 = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 1)
    Register-ScheduledTask -TaskName $script:TaskIp -Action $a2 -Trigger $t2 -Settings $s2 -Principal $principal -Force | Out-Null
    Write-Ok 'Si el router cambia la IP del servidor, el certificado se actualiza solo al iniciar sesión'

    Write-Host '    Haciendo la primera copia de seguridad y comprobando que se puede restaurar...'
    Invoke-ComposeLive @('--profile', 'tools', 'run', '--rm', '-T', 'backup')
    if ($LASTEXITCODE -eq 0) {
        Invoke-ComposeLive @('--profile', 'tools', 'run', '--rm', '-T', 'verify')
        if ($LASTEXITCODE -eq 0) { Write-Ok 'Copia creada y restauración verificada' }
        else { Write-Warn2 'La copia se creó pero la verificación falló. Ejecuta "windows\phr.ps1 verificar" y revisa el mensaje.' }
    } else { Write-Warn2 'No se pudo crear la primera copia. Ejecuta "windows\phr.ps1 respaldo" y revisa el mensaje.' }

    # Clave de las copias: se deja en el escritorio para que la guarden FUERA del servidor.
    if ($firstTimeKey) {
        $desk = [Environment]::GetFolderPath('Desktop')
        $keyFile = Join-Path $desk 'CLAVE-DE-COPIAS-PHR-Consultas.txt'
        $keyText = @"
CLAVE DE LAS COPIAS DE SEGURIDAD DE PHR CONSULTAS
=================================================
Creada: $(Get-Date -Format 'yyyy-MM-dd HH:mm')

$backupKey

QUÉ HACER CON ESTE ARCHIVO:
1. Guárdala FUERA de este PC (gestor de contraseñas, USB guardado en un lugar seguro o impresa).
2. Después BORRA este archivo del escritorio.

Sin esta clave las copias NO se pueden restaurar (si el PC se daña, no recuperarás nada).
Con esta clave y una copia, cualquiera puede leer tus datos: no la compartas.
"@
        Write-TextUtf8 $keyFile $keyText
        Write-Warn2 "Se guardó la clave de las copias en tu escritorio: $keyFile"
    }

    if (-not $Ventana) {   # el asistente .exe crea sus propios accesos; aquí se crean para la instalación con INSTALAR.bat
        if (New-AppShortcuts) { Write-Ok 'Accesos directos creados: "PHR Consultas" en el escritorio y "PHR Consultas - Panel" en el menú Inicio' }
    }

    $state.Installed = (Get-Date).ToString('s')
    Save-InstallState $state

    # ----------------------------------------------------------------------------------- resumen
    Write-Host ''
    Write-Host '=====================================================' -ForegroundColor Green
    Write-Host '   INSTALACIÓN TERMINADA' -ForegroundColor Green
    Write-Host '=====================================================' -ForegroundColor Green
    Write-Host ''
    Write-Host 'Desde ESTE PC:' -ForegroundColor White
    $localUrl = @($net.AllUrls | Where-Object { $_ -like '*localhost*' })[0]
    Write-Host "    $localUrl"
    Write-Host ''
    Write-Host 'Desde el CELULAR o cualquier equipo de la misma red wifi:' -ForegroundColor White
    foreach ($u in $net.AllUrls) { Write-Host "    $u" }
    if ($Modo -eq 'https') {
        $certSuffix = if ($ports.Http -eq 80) { '' } else { ":$($ports.Http)" }
        Write-Host ''
        Write-Host 'Primera vez en cada celular: abre esta dirección para instalar el certificado (una sola vez):' -ForegroundColor White
        Write-Host "    http://$($net.PrimaryIp)$certSuffix/certificado" -ForegroundColor Yellow
    } else {
        Write-Host ''
        Write-Warn2 'Modo HTTP: la cámara del escáner no funciona en el celular y los datos viajan sin cifrar por tu red.'
    }
    Write-Host ''
    Write-Host 'Recomendado: reserva esta IP para el PC en tu router ("reserva DHCP") para que no cambie.'
    Write-Host "Guía de uso: $(Join-Path $script:AppDir 'README-USUARIO.md')"
    Write-Host "Registro de la instalación: $transcript"
    Write-Host ''
    try { Start-Process $net.PrimaryUrl } catch { }
    if ($Ventana) {
        $certUrl = if ($Modo -eq 'https') { "http://$($net.PrimaryIp)$(if ($ports.Http -ne 80) { ':' + $ports.Http })/certificado" } else { '' }
        Write-Result 'OK' @("MODO=$Modo", "URL=$($net.PrimaryUrl)", "CERT=$certUrl", "LOG=$transcript")
    }
}
catch {
    Write-Host ''
    Write-Err $_.Exception.Message
    Write-Host "Registro completo: $transcript" -ForegroundColor Yellow
    Write-Host 'Corrige lo indicado y vuelve a ejecutar el instalador: no pierde lo ya hecho.' -ForegroundColor Yellow
    try { Stop-Transcript | Out-Null } catch { }
    if ($Ventana) { Write-Result 'ERROR' @($_.Exception.Message, "LOG=$transcript"); exit 1 }
    Read-Host 'Pulsa Enter para cerrar'
    exit 1
}
try { Stop-Transcript | Out-Null } catch { }
if (-not $Ventana) { Read-Host 'Pulsa Enter para cerrar' }

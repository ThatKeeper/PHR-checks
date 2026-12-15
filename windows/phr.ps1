<#
 PHR Consultas - comandos del día a día (los accesos del menú Inicio llaman a este archivo).

   phr.ps1 menu           Panel con todas las opciones (lo abre PHR-Consultas.bat)
   phr.ps1 abrir          Arranca todo si hace falta y abre la aplicación en el navegador
   phr.ps1 actualizar     Tras copiar una versión nueva o un parche: reconstruye y reinicia (los datos se conservan)
   phr.ps1 iniciar        Arranca Docker y la aplicación
   phr.ps1 detener        Detiene la aplicación (los datos se conservan)
   phr.ps1 reiniciar      Reinicia la aplicación
   phr.ps1 estado         Muestra si todo funciona y las direcciones de acceso
   phr.ps1 respaldo       Hace una copia de seguridad cifrada ahora
   phr.ps1 verificar      Prueba que la última copia se puede restaurar
   phr.ps1 ip             Actualiza el certificado si cambió la IP del servidor
   phr.ps1 certificado    Renueva/instala el certificado, lo comprueba y muestra su huella (para el celular)
   phr.ps1 clave          Restablece la contraseña del administrador
   phr.ps1 logs           Muestra los últimos mensajes de la aplicación
   phr.ps1 desinstalar    Quita tareas, firewall y certificado (NO borra datos)
#>
param([Parameter(Position = 0)][string]$Comando = 'ayuda')

. (Join-Path $PSScriptRoot 'lib.ps1')
New-Item -ItemType Directory -Path $script:LogDir -Force | Out-Null

function Confirm-Env {
    if (-not (Test-Path $script:EnvPath)) { Write-Err 'No existe el archivo .env: la instalación no se completó. Ejecuta de nuevo el instalador.'; exit 1 }
}

function Ensure-Running {
    Confirm-Env
    Start-DockerDesktop
    Write-Host 'Comprobando Docker...'
    if (-not (Wait-DockerReady 600)) { Write-Err 'Docker Desktop no arrancó. Ábrelo desde el menú Inicio y espera a que diga "Engine running".'; exit 1 }
    Invoke-Compose @('up', '-d')
    if ($LASTEXITCODE -ne 0) { Write-Err 'No se pudo arrancar la aplicación.'; exit 1 }
    if (-not (Wait-AppHealthy 240)) { Write-Err 'La aplicación no respondió a tiempo. Usa "phr.ps1 logs" para ver el motivo.'; exit 1 }
}

function Show-Urls {
    $e = Read-EnvFile
    Write-Host "Dirección principal: $($e['LAN_PRIMARY_URL'])" -ForegroundColor Green
    if ((Get-CurrentMode) -eq 'https') {
        $suffix = if ($e['HTTP_PORT'] -and $e['HTTP_PORT'] -ne '80') { ":$($e['HTTP_PORT'])" } else { '' }
        $ip = ([uri]$e['LAN_PRIMARY_URL']).Host
        Write-Host "Certificado para celulares: http://$ip$suffix/certificado"
    }
}

function Update-LanAddresses {
    Confirm-Env
    $e = Read-EnvFile
    $mode = Get-CurrentMode
    $ips = Get-LanIPs
    if (-not $ips) { Write-Warn2 'No se detectó una IP de red local; no se cambia nada.'; return }
    $net = Get-NetworkConfig $mode $ips ([int]$e['HTTP_PORT']) ([int]$e['HTTPS_PORT'])
    $oldSet = (($e['LAN_HOSTS'] -split '\s+') | Sort-Object) -join ' '
    $newSet = (($net.LanHosts -split '\s+') | Sort-Object) -join ' '
    if ($oldSet -eq $newSet -and $e['LAN_PRIMARY_IP'] -eq $net.PrimaryIp) { Write-Ok 'La IP no cambió.'; Show-Urls; return }

    Write-Host "Actualizando la configuración de red del servidor (IP principal: $($net.PrimaryIp))" -ForegroundColor Yellow
    Set-EnvValues @{ LAN_HOSTS = $net.LanHosts; ALLOWED_ORIGINS = $net.Origins; LAN_PRIMARY_URL = $net.PrimaryUrl; LAN_PRIMARY_IP = $net.PrimaryIp }
    Start-DockerDesktop
    if (-not (Wait-DockerReady 300)) { Write-Err 'Docker no está listo; vuelve a ejecutar "phr.ps1 ip" cuando arranque.'; return }
    Invoke-Compose @('up', '-d')
    if ($mode -eq 'https') {
        $root = Join-Path $script:AppDir 'certificado\PHR-Consultas-CA.crt'
        if (Test-Path $root) { [void](Update-CertificatePage $root $net.PrimaryUrl) }   # la raíz no cambia con la IP: solo se actualiza el enlace de la página
    }
    Write-Ok 'Certificado y direcciones actualizados.'
    Show-Urls
    Write-Host 'No hace falta reinstalar el certificado en los celulares: solo usa la nueva dirección.'
}

function Open-App {
    Confirm-Env
    $e = Read-EnvFile
    if (Test-AppHealthy) { Start-Process $e['LAN_PRIMARY_URL']; return }   # ya está en marcha: se abre al instante
    Show-Notice 'PHR Consultas' 'Iniciando el servidor... se abrirá solo en cuanto esté listo (la primera vez tras encender el PC puede tardar 1-2 minutos).'
    Ensure-Running
    Start-Process $e['LAN_PRIMARY_URL']
}

function Update-App {
    Confirm-Env
    Write-Step "Actualizando PHR Consultas a la versión $(Get-AppVersion) (tus datos, claves y copias se conservan)"
    Start-DockerDesktop
    if (-not (Wait-DockerReady 600)) { Write-Err 'Docker no arrancó.'; return }
    Remove-LegacyNames      # v1.6: «PHR Contable» pasó a llamarse «PHR Consultas»
    if ((Test-IsAdmin) -and -not (Get-ScheduledTask -TaskName $script:TaskBackup -ErrorAction SilentlyContinue)) {
        Write-Warn2 'Tras el cambio de nombre, vuelve a ejecutar INSTALAR.bat (como administrador) para recrear la copia diaria y la revisión de IP.'
    }
    Invoke-ComposeLive @('up', '-d', '--build', '--remove-orphans')
    if ($LASTEXITCODE -ne 0) { Write-Err 'No se pudo reconstruir. Revisa los mensajes de arriba.'; return }
    Write-Host '    Esperando a que la aplicación responda (aplica sola las migraciones de la base de datos)...'
    if (-not (Wait-AppHealthy 360)) { Write-Err 'La aplicación no respondió a tiempo. Usa la opción "Ver registros".'; return }
    & (Get-DockerExe) image prune -f 2>&1 | Out-Null   # borra imágenes viejas que ya no se usan (libera disco)
    Write-Ok "Actualizado. Versión en marcha: $(Get-AppVersion)"
    Show-Urls
}

function Find-Tailscale {
    $cmd = Get-Command tailscale.exe -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    foreach ($p in @("$env:ProgramFiles\Tailscale\tailscale.exe", "${env:ProgramFiles(x86)}\Tailscale\tailscale.exe")) { if (Test-Path $p) { return $p } }
    return $null
}

function Enable-Gateway {
    # Pasarela Vercel (v1.6): la app y los datos se quedan en ESTE equipo; Vercel solo da la dirección pública HTTPS y
    # reenvía cada petición por un túnel cifrado (Tailscale Funnel) hasta aquí. Ver docs\pasarela-vercel.md
    Confirm-Env
    Write-Step 'Pasarela Vercel: túnel seguro hacia este equipo'
    $ts = Find-Tailscale
    if (-not $ts) {
        Write-Err 'Tailscale no está instalado. Instálalo desde https://tailscale.com/download, inicia sesión y vuelve a elegir esta opción.'
        Start-Process 'https://tailscale.com/download/windows'
        return
    }
    $status = & $ts status --json 2>$null | Out-String | ConvertFrom-Json -ErrorAction SilentlyContinue
    if (-not $status -or $status.BackendState -ne 'Running') {
        Write-Err 'Tailscale no tiene la sesión iniciada. Ábrelo desde la bandeja (junto al reloj), inicia sesión y repite.'
        return
    }
    $tunnelHost = ([string]$status.Self.DNSName).TrimEnd('.').ToLower()
    if (-not $tunnelHost) { Write-Err 'No se pudo leer el nombre de este equipo en Tailscale.'; return }

    $e = Read-EnvFile
    $port = if ($e['GATEWAY_PORT'] -match '^\d+$') { $e['GATEWAY_PORT'] } else { '8099' }
    Write-Host "    Activando Funnel: https://$tunnelHost  ->  http://127.0.0.1:$port"
    & $ts funnel --bg $port
    if ($LASTEXITCODE -ne 0) {
        Write-Err 'Tailscale no pudo activar Funnel. En https://login.tailscale.com/admin/dns activa «HTTPS Certificates» y, en Access controls, permite «funnel» para este equipo (la primera vez Tailscale abre la página para aprobarlo). Luego repite.'
        return
    }

    $secret = if ($e['GATEWAY_SECRET'] -and $e['GATEWAY_SECRET'].Length -ge 32) { $e['GATEWAY_SECRET'] } else { New-RandomString 48 }
    $current = if ($e['APP_PUBLIC_URL']) { $e['APP_PUBLIC_URL'] } else { 'https://phr-consultas.vercel.app' }
    $answer = (Read-Host "    Dirección de Vercel (Enter = $current)").Trim()
    $public = $(if ($answer) { $answer } else { $current }).TrimEnd('/')
    if (-not $public.StartsWith('https://')) { Write-Err 'La dirección de Vercel debe empezar por https://'; return }
    $origins = @(([string]$e['ALLOWED_ORIGINS']).Split(',') | ForEach-Object { $_.Trim() } | Where-Object { $_ })
    if ($origins -notcontains $public) { $origins += $public }
    Set-EnvValues @{
        GATEWAY_SECRET = $secret; GATEWAY_ONLY_HOSTS = $tunnelHost; GATEWAY_PORT = $port
        APP_PUBLIC_URL = $public; ALLOWED_ORIGINS = ($origins -join ',')
    }
    Protect-EnvFile
    Invoke-Compose @('up', '-d')
    Write-Ok 'Pasarela activada en este equipo.'
    Write-Host ''
    Write-Host '    Copia estos dos valores en Vercel (proyecto -> Settings -> Environment Variables) y vuelve a desplegar:' -ForegroundColor White
    Write-Host "      PHR_ORIGIN          = https://$tunnelHost" -ForegroundColor Yellow
    Write-Host "      PHR_GATEWAY_SECRET  = $secret" -ForegroundColor Yellow
    Write-Host ''
    Write-Host '    La clave es secreta: no la compartas ni la envíes por correo. Si se filtra, borra GATEWAY_SECRET del .env y repite esta opción.'
    Set-Clipboard -Value $secret -ErrorAction SilentlyContinue
    Write-Host '    (La clave quedó copiada en el portapapeles.)'
}

function Show-Menu {
    $items = [ordered]@{
        '1' = @('Abrir PHR Consultas en el navegador', 'abrir')
        '2' = @('Ver estado y direcciones de acceso', 'estado')
        '3' = @('Hacer una copia de seguridad ahora', 'respaldo')
        '4' = @('Comprobar que la última copia se puede restaurar', 'verificar')
        '5' = @('Actualizar (después de copiar una versión nueva o un parche)', 'actualizar')
        '6' = @('Celulares: renovar y comprobar el certificado', 'certificado')
        '7' = @('Cambió la IP del servidor: actualizar direcciones', 'ip')
        '8' = @('Restablecer la contraseña del administrador', 'clave')
        '9' = @('Reiniciar la aplicación', 'reiniciar')
        'P' = @('Pasarela Vercel: acceso por Internet sin guardar datos en la nube', 'pasarela')
        'O' = @('Cambiar la cuenta propietaria (p. ej. a phrconsultas@gmail.com)', 'propietario')
        'R' = @('Ver registros (para diagnosticar problemas)', 'logs')
        'D' = @('Detener la aplicación (los datos se conservan)', 'detener')
        'S' = @('Salir', $null)
    }
    while ($true) {
        if ($Host.Name -eq 'ConsoleHost') { Clear-Host }
        Write-Host ''
        Write-Host '   ╔══════════════════════════════════════════════╗' -ForegroundColor Cyan
        Write-Host ("   ║   PHR Consultas  ·  panel del servidor  v{0,-5} ║" -f (Get-AppVersion)) -ForegroundColor Cyan
        Write-Host '   ╚══════════════════════════════════════════════╝' -ForegroundColor Cyan
        $running = Test-AppHealthy
        if ($running) { $url = (Read-EnvFile)['LAN_PRIMARY_URL']; Write-Host '    ● En marcha  ' -ForegroundColor Green -NoNewline; Write-Host $url }
        else { Write-Host '    ○ Detenida (la opción 1 la arranca)' -ForegroundColor Yellow }
        Write-Host ''
        foreach ($k in $items.Keys) {
            $color = if ($k -eq '1') { 'White' } else { 'Gray' }
            Write-Host ("    [{0}] {1}" -f $k, $items[$k][0]) -ForegroundColor $color
        }
        Write-Host ''
        $choice = (Read-Host '    Elige una opción y pulsa Enter (Enter solo = 1)').Trim().ToUpper()
        if (-not $choice) { $choice = '1' }
        if (-not $items.Contains($choice)) { continue }
        $cmd = $items[$choice][1]
        if (-not $cmd) { return }
        if ($cmd -eq 'certificado') {   # necesita permisos de administrador: se abre en su propia ventana
            Start-Process -FilePath 'powershell.exe' -Verb RunAs -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`" certificado"
            continue
        }
        & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $PSCommandPath $cmd
        if ($cmd -eq 'abrir') { return }   # ya está abierta en el navegador: el panel se cierra
    }
}

switch ($Comando.ToLower()) {
    'menu'       { Show-Menu }
    'abrir'      { Open-App }
    'actualizar' { Update-App }
    'iniciar'    { Ensure-Running; Write-Ok 'PHR Consultas está en marcha.'; Show-Urls }
    'detener'    { Confirm-Env; if (Wait-DockerReady 60) { Invoke-Compose @('stop'); Write-Ok 'Detenido. Los datos se conservan.' } else { Write-Warn2 'Docker no está en marcha.' } }
    'reiniciar'  { Confirm-Env; Invoke-Compose @('restart'); Show-Urls }
    'estado'     {
        Confirm-Env
        if (-not (Test-DockerReady)) { Write-Warn2 'Docker no está en marcha. Usa "phr.ps1 iniciar".'; break }
        Invoke-Compose @('ps')
        Write-Host ''; Show-Urls
        $ips = Get-LanIPs; Write-Host "IP(s) actuales de este PC: $($ips -join ', ')"
    }
    'respaldo'   { Ensure-Running; Invoke-Compose @('--profile', 'tools', 'run', '--rm', '-T', 'backup'); Write-Host "Las copias están en: $(Join-Path $script:AppDir 'backups')" }
    'respaldo-silencioso' {
        $log = Join-Path $script:LogDir 'respaldo.log'
        "[{0}] Inicio de la copia programada" -f (Get-Date -Format 's') | Add-Content -Path $log -Encoding UTF8
        Start-DockerDesktop
        if (Wait-DockerReady 600) {
            Invoke-Compose @('--profile', 'tools', 'run', '--rm', '-T', 'backup') 2>&1 | Add-Content -Path $log -Encoding UTF8
            "[{0}] Fin (código {1})" -f (Get-Date -Format 's'), $LASTEXITCODE | Add-Content -Path $log -Encoding UTF8
        } else { "[{0}] Docker no arrancó: no se hizo la copia." -f (Get-Date -Format 's') | Add-Content -Path $log -Encoding UTF8 }
    }
    'verificar'  { Ensure-Running; Invoke-Compose @('--profile', 'tools', 'run', '--rm', '-T', 'verify') }
    { $_ -in 'ip', 'revisar-ip' } { Update-LanAddresses }
    { $_ -in 'certificado', 'diagnostico-certificado' } {
        Confirm-Env
        if ((Get-CurrentMode) -ne 'https') { Write-Warn2 'Estás en modo HTTP: no hay certificado.'; break }
        if (-not (Test-IsAdmin)) {   # instalar el certificado en este PC requiere permisos de administrador
            Start-Process -FilePath 'powershell.exe' -Verb RunAs -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`" certificado"
            break
        }
        Start-DockerDesktop
        if (-not (Wait-DockerReady 300)) { Write-Err 'Docker no está listo. Inicia la aplicación (phr.ps1 iniciar) y repite.'; break }
        Invoke-Compose @('up', '-d')
        $e = Read-EnvFile
        $r = Sync-Certificate $e['LAN_PRIMARY_URL']
        if (-not $r) { Write-Err 'No se pudo obtener el certificado de Caddy. Mira "phr.ps1 logs".'; break }
        Write-Host ''
        Write-Host 'Huella SHA-256 del certificado (debe ser IGUAL a la que muestra el celular al abrir la página del certificado):' -ForegroundColor White
        Write-Host ('    ' + $r.Fingerprint) -ForegroundColor Yellow
        if ($r.Changed) { Write-Warn2 'El certificado raíz CAMBIÓ respecto al anterior: los celulares deben volver a instalarlo (borra el viejo y sigue GUIA-CELULAR.md).' }
        $ip = ([uri]$e['LAN_PRIMARY_URL']).Host
        [void](Test-ServerCertificate $ip ([int]$e['HTTPS_PORT']) $r.RootFile)
        Write-Host ''
        Show-Urls
        Start-Process explorer.exe (Join-Path $script:AppDir 'certificado')
    }
    'clave' {
        Ensure-Running
        $email = (Read-Host 'Correo del administrador').Trim()
        Invoke-Compose @('exec', 'app', 'python', '-m', 'scripts.create_admin', '--email', $email, '--reset-password')
    }
    'logs'       { Confirm-Env; Invoke-Compose @('logs', '--tail=80', 'app', 'caddy') }
    'pasarela'   { Ensure-Running; Enable-Gateway }
    'propietario' {
        # Deja una cuenta como ÚNICA propietaria (la crea si no existe); las demás pasan a usuario normal.
        Ensure-Running
        $email = (Read-Host 'Correo de la nueva cuenta propietaria (Enter = phrconsultas@gmail.com)').Trim()
        if (-not $email) { $email = 'phrconsultas@gmail.com' }
        Invoke-Compose @('exec', 'app', 'python', '-m', 'scripts.create_admin', '--email', $email, '--sole-owner')
    }
    'desinstalar' {
        if (-not (Test-IsAdmin)) { Write-Err 'Ejecuta este comando como administrador.'; exit 1 }
        foreach ($t in $script:TaskBackup, $script:TaskIp, $script:TaskResume) { Remove-ScheduledTaskSafe $t }
        Remove-NetFirewallRule -DisplayName $script:FirewallRule -ErrorAction SilentlyContinue
        Remove-Item -Path (Join-Path $script:AppDir '.install-admin.dat') -Force -ErrorAction SilentlyContinue
        $st = Get-InstallState
        if ($st.RootThumbprint) { Remove-Item -Path ("Cert:\LocalMachine\Root\" + $st.RootThumbprint) -ErrorAction SilentlyContinue }
        if (Test-DockerReady) { Invoke-Compose @('down') }   # sin -v: la base de datos y los documentos NO se borran
        Write-Ok 'Tareas, firewall y certificado quitados. Los datos siguen guardados en Docker y en la carpeta backups.'
    }
    default {
        Write-Host 'Comandos:  menu | abrir | iniciar | detener | reiniciar | estado | actualizar | respaldo | verificar | ip | certificado | clave | logs | desinstalar'
        Write-Host 'Ejemplo:   powershell -ExecutionPolicy Bypass -File phr.ps1 estado'
    }
}

if ($Comando -in 'actualizar', 'iniciar', 'estado', 'respaldo', 'verificar', 'ip', 'revisar-ip', 'clave', 'logs', 'detener', 'reiniciar', 'certificado', 'diagnostico-certificado') {
    if ($Host.Name -eq 'ConsoleHost' -and [Environment]::UserInteractive -and $Comando -ne 'revisar-ip') { Read-Host 'Pulsa Enter para cerrar' }
}

<#
 PHR Contable - comandos del día a día (los accesos del menú Inicio llaman a este archivo).

   phr.ps1 menu           Panel con todas las opciones (lo abre PHR-Contable.bat)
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
        $root = Join-Path $script:AppDir 'certificado\PHR-Contable-CA.crt'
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
    Show-Notice 'PHR Contable' 'Iniciando el servidor... se abrirá solo en cuanto esté listo (la primera vez tras encender el PC puede tardar 1-2 minutos).'
    Ensure-Running
    Start-Process $e['LAN_PRIMARY_URL']
}

function Update-App {
    Confirm-Env
    Write-Step "Actualizando PHR Contable a la versión $(Get-AppVersion) (tus datos, claves y copias se conservan)"
    Start-DockerDesktop
    if (-not (Wait-DockerReady 600)) { Write-Err 'Docker no arrancó.'; return }
    Invoke-ComposeLive @('up', '-d', '--build', '--remove-orphans')
    if ($LASTEXITCODE -ne 0) { Write-Err 'No se pudo reconstruir. Revisa los mensajes de arriba.'; return }
    Write-Host '    Esperando a que la aplicación responda (aplica sola las migraciones de la base de datos)...'
    if (-not (Wait-AppHealthy 360)) { Write-Err 'La aplicación no respondió a tiempo. Usa la opción "Ver registros".'; return }
    & (Get-DockerExe) image prune -f 2>&1 | Out-Null   # borra imágenes viejas que ya no se usan (libera disco)
    Write-Ok "Actualizado. Versión en marcha: $(Get-AppVersion)"
    Show-Urls
}

function Show-Menu {
    $items = [ordered]@{
        '1' = @('Abrir PHR Contable en el navegador', 'abrir')
        '2' = @('Ver estado y direcciones de acceso', 'estado')
        '3' = @('Hacer una copia de seguridad ahora', 'respaldo')
        '4' = @('Comprobar que la última copia se puede restaurar', 'verificar')
        '5' = @('Actualizar (después de copiar una versión nueva o un parche)', 'actualizar')
        '6' = @('Celulares: renovar y comprobar el certificado', 'certificado')
        '7' = @('Cambió la IP del servidor: actualizar direcciones', 'ip')
        '8' = @('Restablecer la contraseña del administrador', 'clave')
        '9' = @('Reiniciar la aplicación', 'reiniciar')
        'R' = @('Ver registros (para diagnosticar problemas)', 'logs')
        'D' = @('Detener la aplicación (los datos se conservan)', 'detener')
        'S' = @('Salir', $null)
    }
    while ($true) {
        if ($Host.Name -eq 'ConsoleHost') { Clear-Host }
        Write-Host ''
        Write-Host '   ╔══════════════════════════════════════════════╗' -ForegroundColor Cyan
        Write-Host ("   ║   PHR Contable  ·  panel del servidor  v{0,-5} ║" -f (Get-AppVersion)) -ForegroundColor Cyan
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
    'iniciar'    { Ensure-Running; Write-Ok 'PHR Contable está en marcha.'; Show-Urls }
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

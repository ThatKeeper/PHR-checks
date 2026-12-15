# PHR Consultas — Instrucciones detalladas (instalación, parche y uso)

> Cómo leer este documento: todos los comandos se escriben en **PowerShell abierto dentro de la carpeta del proyecto**.
> Forma fácil de abrirlo: en el Explorador de Windows entra a la carpeta `phr-contable`, haz clic en la **barra de direcciones**, escribe `powershell` y pulsa **Enter**.

---

## 0. Versión 1.1 — lo nuevo y la forma más simple de usarla

**Un solo archivo para todo: `PHR-Consultas.bat`.**
- Si el servidor **no está instalado**, lo instala (igual que `INSTALAR.bat`).
- Si **ya está instalado**, abre el **panel** con un menú numerado: abrir la app, estado, copia de seguridad, verificar copia,
  **actualizar**, certificado del celular, cambio de IP, contraseña, reiniciar, registros y detener. Pulsar **Enter** sin escribir nada abre la app.

**Accesos directos automáticos** (también al instalar con `INSTALAR.bat`): "PHR Consultas" en el escritorio (abre la app; si estaba apagada
muestra un aviso junto al reloj y la abre en cuanto esté lista) y "PHR Consultas - Panel" en el menú Inicio.

**Actualizar desde la 1.0 (o aplicar cualquier parche futuro):**
1. Descomprime la versión nueva **encima** de tu carpeta de instalación y acepta **Reemplazar** (no trae `.env`, `backups`, `logs`, `certificado`
   ni `.install-state.json`, así que no se pisan).
2. Doble clic en `PHR-Consultas.bat` → opción **5 (Actualizar)**. Reconstruye la aplicación (la primera vez unos minutos; las siguientes, segundos
   gracias a la caché), aplica las migraciones y borra las imágenes viejas.
3. En el navegador basta con recargar la página: los archivos nuevos se cargan solos.
4. Opcional: `installer\construir-instalador.bat` para generar el `PHR-Consultas-Setup.exe` 1.1.

Equivalente por comando: `powershell -ExecutionPolicy Bypass -File windows\phr.ps1 actualizar`.

**Interfaz:** tema claro/oscuro (menú del usuario, arriba a la derecha), `Ctrl + K` para buscar secciones y acciones, pantalla de inicio de sesión
y dashboard renovados, animaciones en toda la app. En el celular puedes usar **Compartir → Agregar a pantalla de inicio** para tenerla como app.

---

## 1. Qué cambió en la versión anterior (parche 1.0.x)

| Archivo | Dónde va | Qué corrige |
|---|---|---|
| `Caddyfile.lan-https` | `deploy\` | Añade `default_sni`: arregla **ERR_SSL_PROTOCOL_ERROR** al entrar por IP (`https://192.168.x.x`) |
| `compose.lan-https.yaml` | raíz del proyecto | Pasa la variable `LAN_PRIMARY_IP` a Caddy |
| `instalar.ps1` | `windows\` | Escribe `LAN_PRIMARY_IP` en el `.env`; evita un aviso falso de la tarea de reanudación; plan B si Windows no activa WSL |
| `phr.ps1` | `windows\` | El comando `ip` ahora también aplica `LAN_PRIMARY_IP` |

También se corrigió `lib.ps1` (aviso `Unregister-ScheduledTask` que solo era ruido del registro). Si instalaste con el zip anterior a este, usa el **zip completo nuevo** o copia también `windows\lib.ps1`.

**Por qué fallaba:** al escribir una IP, el navegador no indica a qué "nombre" se conecta (SNI). Caddy, dentro de Docker, no sabía qué certificado entregar y cortaba la conexión. `https://localhost` sí funcionaba porque `localhost` es un nombre.

---

## 1b. Mejoras del instalador (versión actual)

- **Usuario y contraseña una sola vez.** Se piden al inicio y se guardan **cifrados con Windows (DPAPI: solo tu usuario en este PC puede leerlos)** en `.install-admin.dat`. Tras cada reinicio la instalación continúa sola; el archivo se **borra al terminar**.
- **Todo se ve en la ventana.** DISM (WSL y máquina virtual) muestra su porcentaje, Docker muestra que sigue trabajando cada 15 s con el tiempo transcurrido, y la descarga de Docker usa barra de progreso. Ya no queda en silencio.
- **Sin congelarse:** se desactiva la «Selección rápida» de la consola (un clic en la ventana ya no pausa el script) y se evita que el PC se suspenda mientras se instala.
- **Menos reinicios:** solo reinicia si Windows lo exige (antes siempre reiniciaba tras instalar Docker). Al reiniciar, la ventana se abre sola.
- **Más compatible:** detecta Windows Server (no soportado), máquinas virtuales, reinicios pendientes de Windows Update (los resuelve antes de empezar), red lenta tras reiniciar, y usa la cuenta que tiene la sesión abierta para las tareas programadas y para el grupo `docker-users`.
- Límites de tiempo: `wsl --update` máx. 3 min (si no responde, continúa), DISM 25 min, Docker 40 min; si se agotan, el mensaje dice qué hacer.

---

## 1c. El `setup.exe` sin ventana de PowerShell

Al instalar con `PHR-Consultas-Setup.exe` **ya no se abre ninguna consola**: PowerShell corre oculto y todo lo que antes se veía allí aparece en el **cuadro de registro dentro de la página «Instalando»** del propio asistente (con barra de progreso).

Flujo del asistente: Bienvenida → **Tipo de conexión** (HTTPS/HTTP) → **Cuenta del administrador** (correo y contraseña, una sola vez) → Listo para instalar → **Instalando** (registro en vivo) → Finalizado (muestra las direcciones y el enlace del certificado para el celular).

- **Reinicios:** si Windows lo exige, el asistente muestra su aviso normal «¿Reiniciar ahora?». Al volver a iniciar sesión **el mismo asistente se abre solo** (tarea programada `PHR-Consultas-Continuar-Instalacion`), salta las preguntas y continúa mostrando el registro.
- **Errores:** la página final dice «La instalación NO se completó», el motivo y dónde está el registro (`C:\PHR-Consultas\logs`). Se puede volver a ejecutar sin perder lo hecho.
- **Contraseña:** el asistente la pasa al script mediante un archivo temporal restringido a administradores que se borra al leerlo, y queda cifrada con DPAPI hasta crear la cuenta.
- Seguirás viendo la ventana de **Docker Desktop** abrirse (es su propia aplicación y no se puede ocultar) y, al instalar, avisos de Windows (UAC).
- `INSTALAR.bat` sigue existiendo y usa la consola clásica.
- Para recompilar el `.exe` tras estos cambios: `installer\construir-instalador.bat`.

---

## 2. Aplicar el parche (instalación ya hecha)

1. Descarga la carpeta `parche` y copia cada archivo a su lugar según la tabla de arriba (acepta **Reemplazar**).
   Atajo: puedes descomprimir el zip completo `phr-contable-fase6-entrega.zip` y reemplazar la carpeta del proyecto **conservando** los archivos `.env`, `backups\`, `logs\`, `certificado\` y `.install-state.json` (no vienen en el zip, así que no se pisan).
2. En PowerShell, dentro de la carpeta del proyecto:
   ```
   powershell -ExecutionPolicy Bypass -File windows\phr.ps1 ip
   ```
   Debe mostrar *"Actualizando la configuración de red del servidor"* y terminar con las direcciones de acceso.
3. Espera ~30 segundos y prueba `https://TU-IP` (la IP que muestra el comando).

**Si `ip` responde "La IP no cambió" y sigue fallando**, hazlo a mano:
1. Abre el archivo `.env` con el Bloc de notas y añade al final (con tu IP real):
   ```
   LAN_PRIMARY_IP=192.168.x.x
   ```
2. Ejecuta:
   ```
   docker compose -f compose.yaml -f compose.lan-https.yaml up -d caddy
   ```

### Cómo saber tu IP
```
powershell -ExecutionPolicy Bypass -File windows\phr.ps1 estado
```
Muestra "IP(s) actuales de este PC". Usa la que empieza por `192.168.` o `10.`.

---

## 3. Probar que todo funciona (checklist)

| # | Prueba | Resultado esperado |
|---|---|---|
| 1 | `windows\phr.ps1 estado` | `app`, `db` y `caddy` en marcha; `app` "healthy" |
| 2 | `https://localhost` en el PC servidor | Candado, pantalla de login |
| 3 | `https://TU-IP` en el PC servidor | Igual que el anterior, sin `ERR_SSL_PROTOCOL_ERROR` |
| 4 | Celular en el mismo wifi: `http://TU-IP/certificado` | Página con instrucciones y botón de descarga |
| 5 | Instalar el certificado en el celular y abrir `https://TU-IP` | Sin avisos |
| 6 | Escáner → **Usar cámara** en el celular | La cámara se abre |
| 7 | Reiniciar el PC, iniciar sesión en Windows, esperar ~3 min | La app vuelve sola |

---

## 4. Instalar el certificado en el celular (una vez por dispositivo)

La guía completa, con **iPhone (Safari + perfil + activar confianza)** y **Android**, y su tabla de problemas, está en **`GUIA-CELULAR.md`**. Resumen:

1. Mismo wifi → en el celular abre `http://TU-IP/certificado` (con **http**).
2. **iPhone (solo Safari):** «Descargar perfil para iPhone» → Permitir → Ajustes → *Perfil descargado* → Instalar → **Ajustes → General → Información → Ajustes de confianza de certificados → activar «PHR Consultas - Autoridad local»** (el paso que más se olvida) → cerrar Safari y abrir `https://TU-IP`.
3. **Android:** «Descargar certificado» → Ajustes → *Instalar un certificado → **Certificado de CA*** → elegir `PHR-Consultas-CA.crt` → cerrar Chrome y abrir `https://TU-IP`.
4. Compara la **huella SHA-256** de la página con la del PC (`windows\phr.ps1 certificado`).

**Si sale «autoridad de certificado no válida» (ERR_CERT_AUTHORITY_INVALID) incluso en el PC:** ejecuta `windows\phr.ps1 certificado` (o *Inicio → PHR Consultas → Certificado para el celular*). Toma el certificado vigente del servidor, lo instala en el PC, regenera el perfil del iPhone y **diagnostica** qué falla (raíz que no coincide, IP fuera del certificado, PC que no confía). Si dice que la raíz *cambió*, hay que reinstalar el certificado en los celulares.

**Firefox en el PC:** `about:config` → `security.enterprise_roots.enabled` = `true`.

---

## 5. Uso diario

- El PC servidor debe estar **encendido y con la sesión de Windows iniciada** (Docker Desktop solo corre así). Desactiva la suspensión en Opciones de energía.
- La app arranca sola tras iniciar sesión (2–3 min). Luego entra a `https://TU-IP` o `https://localhost`.
- Para forzarla/abrirla:
  ```
  powershell -ExecutionPolicy Bypass -File windows\phr.ps1 abrir
  ```

### Comandos disponibles
Formato: `powershell -ExecutionPolicy Bypass -File windows\phr.ps1 COMANDO`

| Comando | Qué hace |
|---|---|
| `menu` | Panel con todas las opciones (es lo que abre `PHR-Consultas.bat`) |
| `abrir` | Arranca todo si hace falta y abre el navegador (si ya está en marcha, al instante) |
| `actualizar` | Tras copiar una versión nueva o un parche: reconstruye, migra y limpia (conserva datos) |
| `iniciar` / `detener` / `reiniciar` | Controla la app (detener **no** borra datos) |
| `estado` | Estado, direcciones e IP actuales |
| `respaldo` | Copia de seguridad cifrada ahora |
| `verificar` | Comprueba que la última copia se puede restaurar |
| `ip` | Actualiza certificado/direcciones si cambió la IP |
| `certificado` | Muestra la huella y abre la carpeta del certificado |
| `clave` | Restablece la contraseña del administrador |
| `logs` | Últimos mensajes de la app y de Caddy |
| `desinstalar` | Quita tareas, firewall y certificado (conserva datos) |

### Crear un acceso directo en el escritorio (solo si no se creó solo)
Desde la versión 1.1 el instalador lo crea. Si lo borraste, vuelve a ejecutar `INSTALAR.bat` (es seguro) o hazlo a mano:
1. Clic derecho en el escritorio → **Nuevo → Acceso directo**.
2. Ubicación (ajusta la ruta a donde esté tu carpeta):
   ```
   powershell.exe -NoProfile -ExecutionPolicy Bypass -File "C:\RUTA\phr-contable\windows\phr.ps1" abrir
   ```
3. Nómbralo "PHR Consultas".

### Recomendación: mover la carpeta fuera de Descargas
Muévela a `C:\PHR-Consultas` y vuelve a ejecutar `INSTALAR.bat` desde ahí, para que la copia diaria y demás tareas programadas apunten a la ruta correcta. Es seguro repetirlo: conserva claves, base de datos y documentos.

---

## 6. Copias de seguridad (importante)

- Automática: **todos los días 3:00 a. m.** (si el PC estaba apagado, al encenderlo). Carpeta: `backups\` dentro del proyecto.
- Copia esa carpeta **fuera del PC** (USB, otro equipo o nube) al menos una vez por semana.
- La **clave de las copias** está en `CLAVE-DE-COPIAS-PHR-Consultas.txt` en el escritorio (creado al instalar). Guárdala fuera del PC y borra el archivo. **Sin la clave no se pueden restaurar las copias.**
- Guarda también una copia del archivo `.env` en un lugar seguro.

---

## 7. Solución de problemas

### 7.1 Errores al instalar

| Mensaje | Causa y solución |
|---|---|
| `Unregister-ScheduledTask ... No se encontraron objetos ... Continuar-Instalacion` | Es **ruido del registro**, no un fallo. Corregido en `lib.ps1`. Si la instalación se detuvo ahí, revisa el último mensaje real del log (`logs\instalacion-*.log`). |
| `Se dañó el almacén del componente` al activar WSL | Problema de Windows (frecuente en Windows modificado/recortado). En PowerShell **como administrador**: `DISM /Online /Cleanup-Image /RestoreHealth`, luego `sfc /scannow`, reinicia y repite `INSTALAR.bat`. Si falla con `0x800f081f`, repara con una ISO oficial: `DISM /Online /Cleanup-Image /RestoreHealth /Source:WIM:X:\sources\install.wim:1 /LimitAccess` (X: = unidad de la ISO montada; si es `install.esd` usa `ESD:`). Si tampoco: usa un Windows oficial sin modificar. El instalador ahora prueba antes `wsl --install --no-distribution` como plan B. |
| "La virtualización está desactivada" | Activa Intel VT-x / AMD SVM en la BIOS/UEFI. |
| "No hay conexión a Internet" | Necesaria solo durante la instalación. |
| "Puertos 80/443 y 8080/8443 ocupados" | Cierra el programa que los usa (IIS, Skype, otro servidor web) y repite. |

#### El instalador se queda en un porcentaje (p. ej. 14.6 %) en el paso 3

Es **DISM esperando a un servicio de Windows** que no responde (muy típico en Windows modificado/optimizado). La versión actual lo detecta sola: si en 6 minutos no hay ni avance en pantalla ni actividad de CPU, lo cancela, repara los servicios y reintenta; luego prueba `wsl --install` y `--web-download`. Si estás atascado **ahora mismo**:

1. Cierra el instalador. En PowerShell **como administrador**:
   ```
   taskkill /f /im dism.exe
   taskkill /f /im dismhost.exe
   ```
2. Deja los servicios de Windows en modo normal y arráncalos:
   ```
   sc config TrustedInstaller start= demand
   sc config wuauserv start= demand
   sc config bits start= demand
   sc config cryptsvc start= auto
   net start cryptsvc
   net start TrustedInstaller
   ```
3. Si había actualizaciones pendientes: **reinicia** el PC y espera a que terminen.
4. Prueba a activar a mano y mira si avanza: `DISM /Online /Enable-Feature /FeatureName:VirtualMachinePlatform /All /NoRestart`
5. Si sigue parado: `DISM /Online /Cleanup-Image /RestoreHealth` y `sfc /scannow`, reinicia, repite.
6. Para ver la causa real, mira las últimas líneas de `C:\Windows\Logs\DISM\dism.log` y de `C:\Windows\Logs\CBS\CBS.log`.
7. Si nada de esto funciona, Windows no puede activar la virtualización: usa un Windows oficial (sin Tiny11/Atlas/ReviOS…) o repáralo con una ISO oficial (sección 7.1).

### 7.2 Errores del navegador

| Mensaje | Causa y solución |
|---|---|
| `ERR_SSL_PROTOCOL_ERROR` con la IP (pero `localhost` funciona) | Es el problema que este parche corrige (sección 2). |
| "Su conexión no es privada" / `ERR_CERT_AUTHORITY_INVALID` | Ese dispositivo/navegador aún no confía en el certificado: sección 4, o `phr.ps1 certificado` en el PC. |
| `ERR_CONNECTION_REFUSED` | La app no está en marcha o el puerto es otro. `phr.ps1 estado`. Si se instaló con puertos alternativos, la URL lleva `:8443`. |
| `ERR_CONNECTION_TIMED_OUT` desde el celular | Otro wifi (p. ej. "invitados" aislado), IP equivocada o firewall. Revisa que el celular esté en la misma red y usa la IP de `estado`. |
| Antes funcionaba, hoy no | El router cambió la IP. Ejecuta `phr.ps1 ip`; mejor, **reserva la IP del PC en el router** (reserva DHCP). Los celulares no reinstalan nada. |

### 7.3 Si necesitas pedir ayuda
Envía:
1. El texto exacto (o captura) del error y la dirección que escribiste.
2. La salida de `windows\phr.ps1 estado` y `windows\phr.ps1 logs`.
3. Las últimas ~30 líneas de `logs\instalacion-*.log` si es un error de instalación.

---

## 8. Cambiar de modo, reinstalar o desinstalar

- **Cambiar HTTP ↔ HTTPS o reinstalar:** ejecuta `INSTALAR.bat` de nuevo y elige el modo. Conserva datos y claves. (Si cambias de modo, los celulares que ya instalaron el certificado siguen sirviendo.)
- **Desinstalar sin perder datos:** `windows\phr.ps1 desinstalar`.
- **Borrado total e irreversible:** `docker compose -f compose.yaml -f compose.lan-https.yaml down -v` y borrar la carpeta del proyecto. Se pierden base de datos, documentos **y la CA** (los celulares deberán reinstalar el certificado). Haz antes una copia fuera del PC.

---

## 9. Limitaciones conocidas

- El instalador de Windows y el HTTPS con la CA interna de Caddy se probaron con revisión estática y en tu equipo, **no con una batería de pruebas en varios PC**. Haz la checklist de la sección 3 en cada instalación nueva.
- `https://127.0.0.1` mostrará aviso de certificado (usa `https://localhost` en el propio PC).
- Con Docker Desktop, la app puede ver todos los dispositivos como una misma IP; el límite de intentos/peticiones por IP actúa entonces de forma global.
- En modo HTTP no hay cifrado ni cámara en el celular.

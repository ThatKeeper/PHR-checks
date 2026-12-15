# Guía para conectar el celular (iPhone y Android)

Para que un celular use PHR Consultas con **HTTPS sin avisos** (y con la cámara del escáner) hay que instalar **una vez** el certificado de tu servidor. Si no, el navegador dice **«autoridad de certificado no válida»** (`ERR_CERT_AUTHORITY_INVALID`): no significa que algo esté roto, sino que ese dispositivo aún no confía en tu servidor.

> Resumen: **1)** mismo wifi → **2)** abrir `http://IP-DEL-SERVIDOR/certificado` → **3)** instalar → **4)** *activar la confianza (iPhone)* → **5)** cerrar el navegador y abrir `https://IP-DEL-SERVIDOR`.

## 0. Antes de empezar

1. En el **PC servidor**, mira la IP: *Inicio → PHR Consultas → Estado del servidor* (algo como `192.168.1.50`).
2. El celular debe estar en el **mismo wifi**. Con datos móviles o con una red de «invitados» no funciona.
3. Fecha y hora del celular en **automático**.
4. Si cambiaste el certificado en el servidor (por ejemplo reinstalaste con «borrar todo»), **borra el perfil/certificado viejo** del celular antes de instalar el nuevo.

## 1. iPhone / iPad (iOS 16, 17, 18)

> **Tiene que ser Safari.** Chrome, Firefox, Instagram, WhatsApp, etc. en iPhone **no pueden instalar certificados**.

1. En **Safari** escribe: `http://192.168.1.50/certificado` (con **http**, sin «s», y tu IP).
2. Toca **«Descargar perfil para iPhone»**.
3. Safari pregunta: *«Este sitio web está intentando descargar un perfil de configuración. ¿Quieres permitirlo?»* → **Permitir**. Después: *«Perfil descargado»* → **Cerrar**.
4. Abre **Ajustes**. Arriba aparece **«Perfil descargado»** → tócalo.
   - Si no aparece: **Ajustes → General → VPN y gestión de dispositivos → PHR Consultas**.
5. Toca **Instalar** (arriba a la derecha) → escribe el **código de desbloqueo** → **Instalar** → **Instalar** → **Listo**.
   - Verás *«No firmado»*: es normal; el perfil lo generó tu propio servidor.
6. ⚠️ **Paso que casi todos se saltan:** **Ajustes → General → Información** → baja hasta el final → **Ajustes de confianza de certificados**.
   En *«Activar confianza total para certificados raíz»* **activa el interruptor de «PHR Consultas - Autoridad local»** → **Continuar**.
   *Sin este paso, Safari seguirá diciendo «autoridad no válida».*
7. **Cierra Safari por completo** (desliza su tarjeta hacia arriba) y abre `https://192.168.1.50`. Debe salir el candado.

**Si algo falla en iPhone**

| Síntoma | Qué hacer |
|---|---|
| No pregunta nada al tocar el botón | Comprueba que estás en **Safari**. Mira la flecha de descargas junto a la barra de direcciones y abre el archivo. |
| «Perfil descargado» no aparece en Ajustes | Ve a *General → VPN y gestión de dispositivos*. Si no está, repite la descarga. |
| Instalé el perfil pero sigue el error | Falta el **paso 6** (activar la confianza). |
| La página `http://IP/certificado` no abre | Mismo wifi; apaga *Ajustes → Wi‑Fi → (i) → Retransmisión privada de iCloud*; revisa que la IP sea la actual. |
| Antes funcionaba y ahora no | El servidor pudo cambiar de certificado. Borra el perfil en *General → VPN y gestión de dispositivos*, y repite desde el paso 1. |
| Quiero ver si está instalado | *Ajustes → General → VPN y gestión de dispositivos* debe listar «PHR Consultas». |

## 2. Android

1. En **Chrome** abre `http://192.168.1.50/certificado` y toca **«Descargar certificado (Android)»**. Se guarda `PHR-Consultas-CA.crt` en *Descargas*.
2. Abre **Ajustes** y busca **«certificado»** → **Instalar un certificado**.
   - Pixel/Android puro: *Seguridad y privacidad → Más ajustes de seguridad → Cifrado y credenciales → Instalar un certificado*.
   - Samsung: *Seguridad y privacidad → Más ajustes de seguridad → Instalar desde el almacenamiento del dispositivo*.
   - Xiaomi/otros: busca «Cifrado y credenciales» o «Instalar certificado» en el buscador de Ajustes.
3. Elige **«Certificado de CA»**. ⚠️ **No** elijas «VPN y aplicaciones» ni «Wi‑Fi».
4. Aparece un aviso rojo («tu red podría ser monitoreada»): toca **Instalar de todos modos**. Si pide PIN, patrón o huella, es normal (Android exige bloqueo de pantalla).
5. Selecciona `PHR-Consultas-CA.crt` en Descargas. Debe confirmar *«Certificado de CA instalado»*.
6. **Cierra Chrome por completo** y abre `https://192.168.1.50`.

**Si algo falla en Android**

| Síntoma | Qué hacer |
|---|---|
| Sigue «Tu conexión no es privada» | Comprueba en *Ajustes → Seguridad → Cifrado y credenciales → Credenciales de confianza → pestaña **Usuario*** que aparece **«Caddy Local Authority»**. Si no, se instaló en la categoría equivocada: repite el paso 3. |
| No encuentro «Instalar un certificado» | Usa el buscador de Ajustes con la palabra «certificado». |
| El archivo se descargó como `.txt` o con otro nombre | Renómbralo a `PHR-Consultas-CA.crt` y repite. |
| Estoy en un navegador de fabricante (Samsung Internet, Mi Browser…) | Prueba en **Chrome**. |
| Pide «configurar bloqueo de pantalla» | Android exige PIN/patrón/huella para instalar certificados de usuario. |

## 3. Comprobar que es el certificado correcto (recomendado)

La página `/certificado` muestra la **huella SHA-256**. Compárala con la del PC servidor (*Inicio → PHR Consultas → Certificado para el celular*). Deben ser idénticas; si no, **no lo instales**: estás recibiendo un certificado que no es el de tu servidor.

## 4. Si en el PC servidor también sale «autoridad no válida»

En el PC servidor, **doble clic en *Inicio → PHR Consultas → Certificado para el celular*** (pide permisos de administrador). Hace tres cosas:

1. Toma el certificado que el servidor usa **ahora** y lo instala en el PC.
2. Regenera la página y el perfil del iPhone.
3. **Comprueba** el servidor como lo haría un celular y te dice, en claro, qué está mal (la raíz no coincide, la IP no está en el certificado, este PC no confía…).

Si dice *«El certificado raíz CAMBIÓ»*, **todos los celulares deben reinstalarlo** (borra el viejo e instala el nuevo siguiendo esta guía).

Firefox en el PC usa su propio almacén: *about:config* → `security.enterprise_roots.enabled` = `true`.

## 5. Dónde se ve que ya funciona

- Candado cerrado, sin avisos, al abrir `https://IP-DEL-SERVIDOR`.
- *Documentos → Escáner → Usar cámara* abre la cámara.

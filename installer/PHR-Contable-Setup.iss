; PHR Contable - instalador de Windows (Inno Setup 6). Se compila con installer\construir-instalador.bat
; Resultado: installer\Output\PHR-Contable-Setup.exe  (un solo archivo: doble clic, Siguiente, Instalar)

#define AppName "PHR Contable"
#define AppVersion "0.6.0"

[Setup]
AppId={{8D0C9B7A-4E55-4F5B-9B1E-5A6D2C1F0A77}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=PHR
DefaultDirName=C:\PHR-Contable
DisableDirPage=yes
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=admin
MinVersion=10.0.19041
OutputDir=Output
OutputBaseFilename=PHR-Contable-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayName={#AppName} (servidor local)
CloseApplications=no
RestartIfNeededByRun=no

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Dirs]
Name: "{app}\logs"
Name: "{app}\backups"

[Files]
; Todo el proyecto, salvo lo que es de datos/desarrollo (así reinstalar o actualizar nunca pisa .env, copias ni documentos).
Source: "..\*"; DestDir: "{app}"; Excludes: ".env,.git,.git\*,installer,installer\*,backups,backups\*,storage\*,tests,tests\*,__pycache__,*.pyc,.pytest_cache,logs,logs\*,certificado,certificado\*,.install-state.json,.install-admin.dat"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{group}\Abrir PHR Contable"; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\windows\phr.ps1"" abrir"; WorkingDir: "{app}"; Flags: runminimized
Name: "{group}\Estado del servidor"; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\windows\phr.ps1"" estado"; WorkingDir: "{app}"
Name: "{group}\Hacer copia de seguridad ahora"; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\windows\phr.ps1"" respaldo"; WorkingDir: "{app}"
Name: "{group}\Certificado para el celular"; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\windows\phr.ps1"" certificado"; WorkingDir: "{app}"
Name: "{group}\Cambiar contraseña del administrador"; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\windows\phr.ps1"" clave"; WorkingDir: "{app}"
Name: "{group}\Detener el servidor"; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\windows\phr.ps1"" detener"; WorkingDir: "{app}"
Name: "{group}\Guía de uso"; Filename: "notepad.exe"; Parameters: """{app}\README-USUARIO.md"""
Name: "{autodesktop}\PHR Contable"; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\windows\phr.ps1"" abrir"; WorkingDir: "{app}"; Flags: runminimized

[Run]
; Instala WSL2 + Docker Desktop, construye la app, crea el administrador y el certificado. Muestra su progreso en una ventana.
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\windows\instalar.ps1"" -Modo {code:GetModo}"; WorkingDir: "{app}"; StatusMsg: "Instalando los programas necesarios (sigue el avance en la ventana azul)..."; Flags: waituntilterminated

[UninstallRun]
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\windows\phr.ps1"" desinstalar"; Flags: runhidden waituntilterminated; RunOnceId: "PhrDesinstalar"

[Code]
var
  ModoPage: TInputOptionWizardPage;

procedure InitializeWizard;
begin
  ModoPage := CreateInputOptionPage(wpWelcome,
    'Tipo de conexión',
    '¿Cómo se conectarán los dispositivos a este servidor?',
    'Si dudas, deja la primera opción. Podrás cambiarla volviendo a ejecutar este instalador.',
    True, False);
  ModoPage.Add('HTTPS (recomendado): conexión cifrada y cámara del celular para el escáner. Cada celular instala un certificado una sola vez.');
  ModoPage.Add('HTTP: más simple y sin certificados, pero sin cifrado y sin cámara en el celular.');
  ModoPage.SelectedValueIndex := 0;
end;

function GetModo(Param: String): String;
begin
  if ModoPage.SelectedValueIndex = 1 then
    Result := 'http'
  else
    Result := 'https';
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
    MsgBox('Se desinstaló el servidor. Tus datos NO se borraron: siguen en Docker y en C:\PHR-Contable\backups.' + #13#10 +
           'Para borrarlos definitivamente consulta la sección "Desinstalar" de docs\servidor-local.md.', mbInformation, MB_OK);
end;

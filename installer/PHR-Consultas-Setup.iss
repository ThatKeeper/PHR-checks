; PHR Consultas - instalador de Windows (Inno Setup 6). Se compila con installer\construir-instalador.bat
; Resultado: installer\Output\PHR-Consultas-Setup.exe  (un solo archivo: doble clic, Siguiente, Instalar)
;
; Todo ocurre DENTRO de esta ventana: PowerShell se ejecuta oculto y su salida se muestra en el cuadro de registro de la
; página de instalación. El correo/contraseña del administrador se piden aquí (una sola vez). Si Windows necesita reiniciar,
; se usa el aviso normal de reinicio y, al volver a iniciar sesión, este mismo asistente se reabre solo y continúa.

#define AppName "PHR Consultas"
#define AppVersion "1.6.0"

[Setup]
AppId={{8D0C9B7A-4E55-4F5B-9B1E-5A6D2C1F0A77}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=PHR
DefaultDirName=C:\PHR-Consultas
DisableDirPage=yes
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=admin
MinVersion=10.0.19041
OutputDir=Output
OutputBaseFilename=PHR-Consultas-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayName={#AppName} (servidor local)
CloseApplications=no
SetupLogging=yes
SetupIconFile=..\windows\phr.ico
UninstallDisplayIcon={app}\windows\phr.ico

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Messages]
FinishedRestartLabel=Para continuar con la instalación de [name] hay que reiniciar el equipo.%n%nAl volver a iniciar sesión, este asistente se abrirá solo y la instalación continuará sin pedirte nada más.%n%n¿Reiniciar ahora?

[Dirs]
Name: "{app}\logs"
Name: "{app}\backups"

[Files]
; Todo el proyecto, salvo lo que es de datos/desarrollo (así reinstalar o actualizar nunca pisa .env, copias ni documentos).
Source: "..\*"; DestDir: "{app}"; Excludes: ".env,.git,.git\*,installer,installer\*,backups,backups\*,storage\*,tests,tests\*,__pycache__,*.pyc,.pytest_cache,logs,logs\*,certificado,certificado\*,.install-state.json,.install-admin.dat,certificado.html,PHR-Consultas.mobileconfig"; Flags: recursesubdirs createallsubdirs ignoreversion
; La página del certificado se genera en cada instalación (lleva SU huella): solo se crea si no existe, nunca se pisa al reinstalar.
Source: "..\deploy\lan\certificado.html"; DestDir: "{app}\deploy\lan"; Flags: onlyifdoesntexist
; Copia de este mismo instalador: se reabre tras un reinicio para continuar (no al reanudar, porque sería copiarse sobre sí mismo).
Source: "{srcexe}"; DestDir: "{app}"; DestName: "PHR-Consultas-Setup.exe"; Flags: external ignoreversion; Check: not IsResume

[Icons]
Name: "{group}\Abrir PHR Consultas"; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ""{app}\windows\phr.ps1"" abrir"; WorkingDir: "{app}"; Flags: runminimized; IconFilename: "{app}\windows\phr.ico"
Name: "{group}\Panel de PHR Consultas (todas las opciones)"; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\windows\phr.ps1"" menu"; WorkingDir: "{app}"; IconFilename: "{app}\windows\phr.ico"
Name: "{group}\Actualizar PHR Consultas"; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\windows\phr.ps1"" actualizar"; WorkingDir: "{app}"
Name: "{group}\Estado del servidor"; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\windows\phr.ps1"" estado"; WorkingDir: "{app}"
Name: "{group}\Hacer copia de seguridad ahora"; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\windows\phr.ps1"" respaldo"; WorkingDir: "{app}"
Name: "{group}\Certificado para el celular"; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\windows\phr.ps1"" certificado"; WorkingDir: "{app}"
Name: "{group}\Cambiar contraseña del administrador"; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\windows\phr.ps1"" clave"; WorkingDir: "{app}"
Name: "{group}\Detener el servidor"; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\windows\phr.ps1"" detener"; WorkingDir: "{app}"
Name: "{group}\Guía para conectar el celular"; Filename: "notepad.exe"; Parameters: """{app}\GUIA-CELULAR.md"""
Name: "{group}\Guía de uso"; Filename: "notepad.exe"; Parameters: """{app}\README-USUARIO.md"""
Name: "{autodesktop}\PHR Consultas"; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ""{app}\windows\phr.ps1"" abrir"; WorkingDir: "{app}"; Flags: runminimized; IconFilename: "{app}\windows\phr.ico"

[UninstallRun]
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\windows\phr.ps1"" desinstalar"; Flags: runhidden waituntilterminated; RunOnceId: "PhrDesinstalar"

[Code]
function SendMessage(hWnd: HWND; Msg: UINT; wParam: Longint; lParam: Longint): Longint;
  external 'SendMessageW@user32.dll stdcall';

var
  ModoPage: TInputOptionWizardPage;
  CredPage: TInputQueryWizardPage;
  LogMemo: TNewMemo;
  IsResumeRun: Boolean;
  NeedReboot: Boolean;
  InstallFailed: Boolean;
  FailMessage: String;
  OkUrl, OkCert, OkLog: String;
  LastLineCount: Integer;

function IsResume: Boolean;
begin
  Result := IsResumeRun;
end;

function AppDirPath: String;
begin
  Result := WizardDirValue;
end;

function ReadStateText: String;
var
  A: AnsiString;
  S: String;
begin
  Result := '';
  if LoadStringFromFile(AppDirPath + '\.install-state.json', A) then
  begin
    S := String(A);
    StringChangeEx(S, ' ', '', True);
    StringChangeEx(S, #13, '', True);
    StringChangeEx(S, #10, '', True);
    Result := S;
  end;
end;

{ ¿Ya hay administrador creado, o sus datos ya están guardados de un intento anterior? Entonces no se piden de nuevo. }
function HaveAdmin: Boolean;
begin
  Result := (Pos('"AdminCreated":true', ReadStateText) > 0) or FileExists(AppDirPath + '\.install-admin.dat');
end;

function CurrentMode: String;
begin
  if IsResumeRun and (Pos('"Mode":"http"', ReadStateText) > 0) then
    Result := 'http'
  else if (not IsResumeRun) and (ModoPage.SelectedValueIndex = 1) then
    Result := 'http'
  else
    Result := 'https';
end;

procedure InitializeWizard;
begin
  IsResumeRun := ExpandConstant('{param:RESUME|0}') = '1';

  ModoPage := CreateInputOptionPage(wpWelcome,
    'Tipo de conexión',
    '¿Cómo se conectarán los dispositivos a este servidor?',
    'Si dudas, deja la primera opción. Podrás cambiarla volviendo a ejecutar este instalador.',
    True, False);
  ModoPage.Add('HTTPS (recomendado): conexión cifrada y cámara del celular para el escáner. Cada celular instala un certificado una sola vez.');
  ModoPage.Add('HTTP: más simple y sin certificados, pero sin cifrado y sin cámara en el celular.');
  ModoPage.SelectedValueIndex := 0;

  CredPage := CreateInputQueryPage(ModoPage.ID,
    'Cuenta del administrador',
    'Crea el usuario con el que entrarás a la aplicación (se pide una sola vez).',
    'La contraseña debe tener al menos 12 caracteres.');
  CredPage.Add('Correo electrónico:', False);
  CredPage.Add('Contraseña:', True);
  CredPage.Add('Repite la contraseña:', True);

  { Cuadro de registro dentro de la página de instalación: aquí se ve todo lo que antes salía en la ventana azul. }
  LogMemo := TNewMemo.Create(WizardForm);
  LogMemo.Parent := WizardForm.InstallingPage;
  LogMemo.Left := 0;
  LogMemo.Top := WizardForm.ProgressGauge.Top + WizardForm.ProgressGauge.Height + ScaleY(16);
  LogMemo.Width := WizardForm.InstallingPage.ClientWidth;
  LogMemo.Height := WizardForm.InstallingPage.ClientHeight - LogMemo.Top;
  LogMemo.ScrollBars := ssVertical;
  LogMemo.ReadOnly := True;
  LogMemo.WordWrap := True;
  LogMemo.Font.Name := 'Consolas';
  LogMemo.Font.Size := 8;
  LogMemo.Visible := False;
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := False;
  if IsResumeRun then
  begin
    if (PageID = wpWelcome) or (PageID = wpReady) or (PageID = ModoPage.ID) or (PageID = CredPage.ID) then
      Result := True;
  end
  else if PageID = CredPage.ID then
    Result := HaveAdmin;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  Email, P1, P2: String;
  At: Integer;
begin
  Result := True;
  if CurPageID = CredPage.ID then
  begin
    Email := Trim(CredPage.Values[0]);
    P1 := CredPage.Values[1];
    P2 := CredPage.Values[2];
    At := Pos('@', Email);
    if (At < 2) or (Pos('.', Copy(Email, At, Length(Email))) = 0) or (Pos(' ', Email) > 0) then
    begin
      MsgBox('Escribe un correo válido, por ejemplo nombre@empresa.com.', mbError, MB_OK);
      Result := False;
    end
    else if Length(P1) < 12 then
    begin
      MsgBox('La contraseña debe tener al menos 12 caracteres.', mbError, MB_OK);
      Result := False;
    end
    else if P1 <> P2 then
    begin
      MsgBox('Las dos contraseñas no coinciden.', mbError, MB_OK);
      Result := False;
    end;
  end;
end;

procedure RefreshLog(LogPath: String);
var
  Lines: TArrayOfString;
  I, First: Integer;
  Text: String;
begin
  if not LoadStringsFromFile(LogPath, Lines) then Exit;
  if GetArrayLength(Lines) = LastLineCount then Exit;
  LastLineCount := GetArrayLength(Lines);
  First := LastLineCount - 400;           { solo las últimas 400 líneas: el cuadro se mantiene ágil }
  if First < 0 then First := 0;
  Text := '';
  for I := First to LastLineCount - 1 do
    Text := Text + Lines[I] + #13#10;
  LogMemo.Text := Text;
  SendMessage(LogMemo.Handle, $0115, 7, 0);   { WM_VSCROLL / SB_BOTTOM: baja al final }
  if LastLineCount > 0 then
    WizardForm.FilenameLabel.Caption := Trim(Lines[LastLineCount - 1]);
end;

procedure ReadResult(ResultPath: String);
var
  Lines: TArrayOfString;
  I: Integer;
  S: String;
begin
  NeedReboot := False;
  InstallFailed := False;
  if not LoadStringsFromFile(ResultPath, Lines) or (GetArrayLength(Lines) = 0) then
  begin
    InstallFailed := True;
    FailMessage := 'El instalador terminó sin informar el resultado.';
    Exit;
  end;
  S := Trim(Lines[0]);
  if S = 'REBOOT' then
    NeedReboot := True
  else if S <> 'OK' then
  begin
    InstallFailed := True;
    if GetArrayLength(Lines) > 1 then FailMessage := Lines[1] else FailMessage := 'Error desconocido.';
  end;
  for I := 1 to GetArrayLength(Lines) - 1 do
  begin
    if Pos('URL=', Lines[I]) = 1 then OkUrl := Copy(Lines[I], 5, MaxInt);
    if Pos('CERT=', Lines[I]) = 1 then OkCert := Copy(Lines[I], 6, MaxInt);
    if Pos('LOG=', Lines[I]) = 1 then OkLog := Copy(Lines[I], 5, MaxInt);
  end;
end;

procedure RunInstallScript;
var
  PsArgs, LogPath, ResultPath, AdminPath, ResumeArg, Exe: String;
  ResultCode: Integer;
  Started: Cardinal;
  Body: String;
begin
  LogPath := AppDirPath + '\logs\ventana.log';
  ResultPath := AppDirPath + '\logs\install-result.txt';
  AdminPath := AppDirPath + '\.install-admin.txt';
  ForceDirectories(AppDirPath + '\logs');
  DeleteFile(LogPath);
  DeleteFile(ResultPath);
  LastLineCount := -1;

  { Datos del administrador -> archivo temporal protegido (solo Administradores/SYSTEM), que el script lee una vez y borra. }
  DeleteFile(AdminPath);
  if (not IsResumeRun) and (not HaveAdmin) then
  begin
    SaveStringToFile(AdminPath, '', False);
    Exec(ExpandConstant('{sys}\icacls.exe'), '"' + AdminPath + '" /inheritance:r /grant:r *S-1-5-32-544:F *S-1-5-18:F',
         '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
    Body := Trim(CredPage.Values[0]) + #13#10 + CredPage.Values[1] + #13#10;
    SaveStringToFile(AdminPath, Body, False);
  end;

  WizardForm.CancelButton.Enabled := False;
  WizardForm.ProgressGauge.Style := npbstMarquee;
  WizardForm.StatusLabel.Caption := 'Instalando Docker y la aplicación. Puede tardar 15 a 40 minutos; no cierres esta ventana.';
  LogMemo.Visible := True;

  ResumeArg := '';
  if IsResumeRun then ResumeArg := ' -Continuar';
  Exe := AppDirPath + '\PHR-Consultas-Setup.exe';
  if IsResumeRun and (not FileExists(Exe)) then Exe := ExpandConstant('{srcexe}');

  PsArgs := '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + AppDirPath + '\windows\instalar.ps1"' +
            ' -Modo ' + CurrentMode + ' -Ventana' + ResumeArg +
            ' -LogFile "' + LogPath + '" -ResultFile "' + ResultPath + '" -AdminFile "' + AdminPath + '"' +
            ' -ResumeExe "' + Exe + '"';

  if not Exec('powershell.exe', PsArgs, AppDirPath, SW_HIDE, ewNoWait, ResultCode) then
  begin
    InstallFailed := True;
    FailMessage := 'No se pudo iniciar PowerShell (código ' + IntToStr(ResultCode) + ').';
    Exit;
  end;

  Started := GetTickCount;
  while not FileExists(ResultPath) do
  begin
    Sleep(700);
    Application.ProcessMessages;
    RefreshLog(LogPath);
    if (GetTickCount - Started) > Cardinal(4 * 3600 * 1000) then
    begin
      InstallFailed := True;
      FailMessage := 'La instalación tardó más de 4 horas y se detuvo.';
      Exit;
    end;
  end;
  Sleep(500);
  RefreshLog(LogPath);
  ReadResult(ResultPath);
  WizardForm.ProgressGauge.Style := npbstNormal;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
    RunInstallScript;
end;

{ Si Windows necesita reiniciar, se usa el aviso estándar de Setup (se reanuda solo al volver a iniciar sesión). }
function NeedRestart(): Boolean;
begin
  Result := NeedReboot;
end;

procedure CurPageChanged(CurPageID: Integer);
var
  Msg: String;
begin
  if CurPageID = wpFinished then
  begin
    if InstallFailed then
    begin
      WizardForm.FinishedHeadingLabel.Caption := 'La instalación NO se completó';
      Msg := FailMessage + #13#10#13#10 + 'Corrige lo indicado y vuelve a ejecutar este instalador: no pierde lo ya hecho.';
      if OkLog <> '' then Msg := Msg + #13#10 + 'Registro: ' + OkLog
      else Msg := Msg + #13#10 + 'Registro: ' + AppDirPath + '\logs';
      WizardForm.FinishedLabel.Caption := Msg;
    end
    else if (not NeedReboot) and (OkUrl <> '') then
    begin
      WizardForm.FinishedHeadingLabel.Caption := 'PHR Consultas quedó instalado';
      Msg := 'Desde este PC:  ' + OkUrl + #13#10;
      if OkCert <> '' then
        Msg := Msg + #13#10 + 'En cada celular (primera vez), abre esta dirección para instalar el certificado:' + #13#10 + OkCert + #13#10;
      Msg := Msg + #13#10 + 'Tienes un acceso "PHR Consultas" en el escritorio y en el menú Inicio.' + #13#10 +
             'La clave de las copias de seguridad quedó en el escritorio: guárdala fuera de este PC.';
      WizardForm.FinishedLabel.Caption := Msg;
    end;
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
    MsgBox('Se desinstaló el servidor. Tus datos NO se borraron: siguen en Docker y en C:\PHR-Consultas\backups.' + #13#10 +
           'Para borrarlos definitivamente consulta la sección "Desinstalar" de docs\servidor-local.md.', mbInformation, MB_OK);
end;

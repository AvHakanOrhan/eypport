; EypPort v1.0 Inno Setup Script
; Bu dosya profesyonel bir Windows kurulum sihirbazı oluşturur.

[Setup]
AppId={{E6D9272F-08E9-407B-9F52-6FA84E87022B}
AppName=EypPort
AppVersion=1.0.7
AppPublisher=Av. Hakan Orhan
AppPublisherURL=https://www.baroport.com
AppSupportURL=https://www.baroport.com
AppUpdatesURL=https://www.baroport.com
DefaultDirName={autopf}\EypPort
DefaultGroupName=EypPort
AllowNoIcons=yes
; Lisans Dosyası (Bu dosyayı ana dizinde bulundurmalısınız)
LicenseFile=LICENSE.txt
; Kurulum tamamlandığında uygulamanın çalıştırılması için gerekli
OutputDir=.
OutputBaseFilename=EypPort_v1.0_Setup
SetupIconFile=assets\app_icon.ico
Compression=lzma
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=admin

[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: checkedonce

[Files]
; PyInstaller ile oluşturulan dist klasöründeki dosyalar
Source: "dist\EypPort\EypPort.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "dist\EypPort\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
; Ek assetler veya lisans dosyaları
Source: "LICENSE.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "assets\app_icon.png"; DestDir: "{app}\assets"; Flags: ignoreversion

[Icons]
Name: "{group}\EypPort"; Filename: "{app}\EypPort.exe"
Name: "{group}\{cm:ProgramOnTheWeb,EypPort}"; Filename: "https://www.baroport.com"
Name: "{group}\{cm:UninstallProgram,EypPort}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\EypPort"; Filename: "{app}\EypPort.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\EypPort.exe"; Description: "{cm:LaunchProgram,EypPort}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\*"

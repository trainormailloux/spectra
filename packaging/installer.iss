; Inno Setup script -> dist\SpectraSetup.exe
; Build Spectra.exe first (packaging\spectra.spec), then:  ISCC /DAppVersion=1.2.0 packaging\installer.iss
#ifndef AppVersion
  #define AppVersion "1.2.0"
#endif

[Setup]
AppId={{8F1C5B2E-6B5D-4C1E-9D3A-5A7E2C1B9F40}
AppName=Spectra
AppVersion={#AppVersion}
AppVerName=Spectra {#AppVersion}
AppPublisher=TM
AppCopyright=made by TM
AppPublisherURL=https://github.com/trainormailloux/spectra
DefaultDirName={localappdata}\Programs\Spectra
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=SpectraSetup
SetupIconFile=..\spectra\assets\icon.ico
UninstallDisplayIcon={app}\Spectra.exe
UninstallDisplayName=Spectra
WizardStyle=modern
WizardImageFile=wizard_100.bmp,wizard_200.bmp
WizardSmallImageFile=wizard_small_100.bmp,wizard_small_200.bmp
Compression=lzma2/ultra
SolidCompression=yes
CloseApplications=force
RestartApplications=no

[Messages]
WelcomeLabel2=This puts Spectra on your computer.%n%nSpectra makes games pop: saturation, digital vibrance, per-game looks, a crosshair overlay, Dark Boost and more.%n%nmade by TM

[Tasks]
Name: "desktopicon"; Description: "Put Spectra on my Desktop"; GroupDescription: "Shortcuts:"

[Files]
Source: "..\dist\Spectra\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; leftovers from the old install.bat version
Type: files; Name: "{app}\uninstall.bat"

[Icons]
Name: "{autoprograms}\Spectra"; Filename: "{app}\Spectra.exe"; Comment: "made by TM"
Name: "{autodesktop}\Spectra"; Filename: "{app}\Spectra.exe"; Comment: "made by TM"; Tasks: desktopicon

[Registry]
; "Start with Windows" entry the app may have added: removed on uninstall
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "Spectra"; Flags: uninsdeletevalue

[Run]
Filename: "{app}\Spectra.exe"; Description: "Open Spectra"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{cmd}"; Parameters: "/c taskkill /im Spectra.exe /f"; Flags: runhidden; RunOnceId: "StopSpectra"

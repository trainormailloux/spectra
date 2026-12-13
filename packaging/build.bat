@echo off
rem Builds dist\Spectra\Spectra.exe, and dist\SpectraSetup.exe if Inno Setup 6 is installed.
cd /d "%~dp0.."
py -m pip install -r requirements.txt pyinstaller --quiet --disable-pip-version-check || goto fail
py -m PyInstaller packaging\spectra.spec --noconfirm --log-level WARN || goto fail
set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if exist "%ISCC%" (
  "%ISCC%" /Q packaging\installer.iss || goto fail
  echo Done: dist\SpectraSetup.exe
) else (
  echo Done: dist\Spectra\Spectra.exe   ^(install Inno Setup 6 to also get SpectraSetup.exe^)
)
pause
exit /b 0
:fail
echo Build failed - scroll up for the error.
pause
exit /b 1

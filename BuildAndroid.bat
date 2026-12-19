@echo off
cd /d "%~dp0android"
echo Building optional native Android app requires Android Studio SDK 35 and Gradle 8.9, JDK 17.
where gradle >nul 2>&1
if errorlevel 1 (
  echo Gradle command not found. Open the android folder in Android Studio and use Build - Build APK.
  pause
  exit /b 1
)
gradle assembleDebug
if errorlevel 1 (
  pause
  exit /b 1
)
echo APK: android\app\build\outputs\apk\debug\app-debug.apk
pause

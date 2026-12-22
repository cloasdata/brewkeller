===============================================================================
  BrewKeller v__VERSION__  —  Windows Portable Edition (DE / EN)
===============================================================================

DEUTSCH — SCHNELLSTART
----------------------
1. Entpacke das gesamte ZIP-Archiv in einen beliebigen Ordner
   (z. B. C:\BrewKeller oder auf den Desktop — nicht direkt aus der ZIP starten!).
2. Starte BrewKeller per Doppelklick auf:
       Start-BrewKeller.bat
3. BrewKeller startet ohne Installation (kein Python, Node.js oder Docker nötig),
   legt ein Symbol unten rechts in der Windows-Taskleiste (System Tray) an und
   öffnet sich automatisch im Browser.

Hinweis zu Windows SmartScreen:
  Beim allerersten Start aus dem Internet zeigt Windows eventuell eine Meldung
  "Der Computer wurde durch Windows geschützt". Klicke dort auf
  "Weitere Informationen" -> "Trotzdem ausführen".

Bedienung über das Taskleisten-Symbol (Tray Icon):
  - Linksklick / Doppelklick : BrewKeller im Browser öffnen
  - Rechtsklick              : Datenordner öffnen, Konfiguration bearbeiten,
                               Protokoll anzeigen oder BrewKeller sauber beenden

Deine Daten & Backup:
  Alle Rezepte, Sude, Rohstoffe und Einstellungen liegen im Ordner:
      data\brewkeller.sqlite3
      data\brewkeller.env
  Für ein Backup reicht es, den Ordner "data" zu kopieren.

Update auf eine neue Version:
  1. BrewKeller über das Tray-Symbol beenden.
  2. Neue BrewKeller-ZIP entpacken und die vorhandenen Dateien überschreiben.
     Dein "data"-Ordner bleibt vollständig erhalten; die Datenbank wird beim
     Start automatisch und verlustfrei aktualisiert.

Optional: Zugriff vom Handy/Tablet im WLAN (LAN) oder Passwortschutz:
  Rechtsklick auf das Tray-Symbol -> "Konfiguration bearbeiten (brewkeller.env)"
    - Für WLAN-Zugriff:  BREWKELLER_HOST=0.0.0.0
      (optional BREWKELLER_PUBLIC_BASE_URL=http://<DEINE-LAN-IP>:8000 für QR-Codes)
    - Für Login-Schutz:  BREWKELLER_AUTH_ENABLED=true
  Danach BrewKeller über das Tray-Symbol beenden und neu starten.

Fehlerdiagnose:
  Logs findest du in data\brewkeller.log oder per Start im Terminal:
      Start-BrewKeller.bat --console


===============================================================================

ENGLISH — QUICK START
---------------------
1. Extract the entire ZIP archive to any folder
   (e.g. C:\BrewKeller or your Desktop — do not run directly from inside the ZIP).
2. Double-click:
       Start-BrewKeller.bat
3. BrewKeller starts with zero prerequisites (no Python, Node.js, or Docker
   required), places an icon in the Windows system tray, and automatically opens
   in your default web browser.

Windows SmartScreen notice:
  On first launch of a downloaded archive, Windows may display "Windows
  protected your PC". Click "More info" -> "Run anyway".

System Tray Controls:
  - Left-click / Double-click : Open BrewKeller in your browser
  - Right-click               : Open Data Folder, Edit Configuration, View Log,
                                or Quit BrewKeller cleanly

Your Data & Backups:
  All recipes, brews, inventory, and settings are stored inside:
      data\brewkeller.sqlite3
      data\brewkeller.env
  To back up everything, simply copy the "data" folder.

Updating to a Newer Version:
  1. Quit BrewKeller from the system tray.
  2. Extract the new ZIP archive over your existing BrewKeller folder.
     Your "data" folder is never overwritten, and database migrations run
     automatically with zero data loss.

Optional: Wi-Fi / LAN Access or Password Login:
  Right-click the tray icon -> "Edit Configuration (brewkeller.env)"
    - For LAN access : BREWKELLER_HOST=0.0.0.0
      (optionally set BREWKELLER_PUBLIC_BASE_URL=http://<YOUR-LAN-IP>:8000)
    - For login guard: BREWKELLER_AUTH_ENABLED=true
  Then quit and restart BrewKeller from the system tray.

Troubleshooting:
  Check data\brewkeller.log or run from a terminal:
      Start-BrewKeller.bat --console

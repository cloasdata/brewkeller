===============================================================================
  BrewKeller v__VERSION__  |  Windows Portable Edition (DE / EN)
===============================================================================

DEUTSCH: SCHNELLSTART
---------------------
1. Entpacke das gesamte ZIP-Archiv in einen beliebigen Ordner
   (zum Beispiel C:\BrewKeller oder auf den Desktop).
   Starte BrewKeller nicht direkt aus der ZIP-Datei.
2. Starte BrewKeller per Doppelklick auf:
       Start-BrewKeller.bat
3. BrewKeller läuft ohne Python, Node.js oder Docker.
   Die Anwendung legt ein Symbol in der Windows-Taskleiste (System Tray) an
   und öffnet sich automatisch im Standardbrowser.

Hinweis zu Windows SmartScreen:
  Beim ersten Start eines heruntergeladenen Archivs zeigt Windows eventuell
  "Der Computer wurde durch Windows geschützt". Klicke dort auf
  "Weitere Informationen" und dann auf "Trotzdem ausführen".

Bedienung über das Taskleisten-Symbol (Tray Icon):
  - Linksklick / Doppelklick : BrewKeller im Browser öffnen
  - Rechtsklick              : Datenordner öffnen, Konfiguration bearbeiten,
                               Protokoll anzeigen oder BrewKeller beenden

Deine Daten & Backup:
  Alle Rezepte, Sude, Rohstoffe und Einstellungen liegen im Ordner "data":
      data\brewkeller.sqlite3
      data\brewkeller.env
  Beende BrewKeller über das Tray-Symbol und kopiere den Ordner "data" für ein Backup.

Update auf eine neue Version:
  1. Beende BrewKeller über das Tray-Symbol.
  2. Erstelle zur Sicherheit eine Kopie des Ordners "data".
  3. Entpacke die neue ZIP-Datei über deinen bestehenden BrewKeller-Ordner.
     Die ZIP-Datei enthält keinen "data"-Ordner. Beim nächsten Start führt
     BrewKeller notwendige Datenbank-Migrationen automatisch aus.

Optional: Zugriff vom Handy/Tablet im WLAN (LAN) oder Passwortschutz:
  Rechtsklick auf das Tray-Symbol > "Konfiguration bearbeiten (brewkeller.env)"
    - Für WLAN-Zugriff:  BREWKELLER_HOST=0.0.0.0
      (optional BREWKELLER_PUBLIC_BASE_URL=http://<DEINE-LAN-IP>:8000 für QR-Codes)
    - Für Anmeldeschutz: BREWKELLER_AUTH_ENABLED=true
  Beende BrewKeller danach über das Tray-Symbol und starte es neu.

Fehlerdiagnose:
  Protokolle liegen in data\brewkeller.log. Du kannst BrewKeller auch im Terminal starten:
      Start-BrewKeller.bat --console


===============================================================================

ENGLISH: QUICK START
--------------------
1. Extract the entire ZIP archive to any folder
   (for example C:\BrewKeller or your Desktop).
   Do not run BrewKeller directly from inside the ZIP archive.
2. Double-click:
       Start-BrewKeller.bat
3. BrewKeller runs without installing Python, Node.js, or Docker.
   It adds an icon to the Windows system tray and opens in your default browser.

Windows SmartScreen notice:
  On first launch of a downloaded archive, Windows may show "Windows
  protected your PC". Click "More info", then click "Run anyway".

System Tray Controls:
  - Left-click / Double-click : Open BrewKeller in your browser
  - Right-click               : Open Data Folder, Edit Configuration, View Log,
                                or Quit BrewKeller

Your Data & Backups:
  All recipes, brews, ingredients, and settings live inside the "data" folder:
      data\brewkeller.sqlite3
      data\brewkeller.env
  To back up your data, quit BrewKeller from the tray and copy the "data" folder.

Updating to a Newer Version:
  1. Quit BrewKeller from the system tray.
  2. Back up your "data" folder before updating.
  3. Extract the new ZIP archive over your existing BrewKeller folder.
     The ZIP archive does not include a "data" folder. Database migrations run
     automatically on the next start.

Optional: Wi-Fi / LAN Access or Password Sign-In:
  Right-click the tray icon > "Edit Configuration (brewkeller.env)"
    - For LAN access   : BREWKELLER_HOST=0.0.0.0
      (optionally set BREWKELLER_PUBLIC_BASE_URL=http://<YOUR-LAN-IP>:8000)
    - For sign-in guard: BREWKELLER_AUTH_ENABLED=true
  Quit BrewKeller from the system tray and start it again.

Troubleshooting:
  Check data\brewkeller.log or run from a terminal:
      Start-BrewKeller.bat --console

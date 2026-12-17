# Ruhepuls

**Verstehe deinen Windows-PC, ändere nur, was auf ihm sinnvoll ist, und prüfe, was die Änderung gebracht hat.**

[English version](README.md)

![Übersicht: Befunde, Ruhepuls und Vorschläge](docs/images/overview-de.png)

*Die Bilder zeigen einen erfundenen PC.*

Die meisten „Optimierer“ stellen auf jedem PC dieselbe Liste um. Ruhepuls macht es andersherum: Es liest
deine Hardware und deine Einstellungen aus, erklärt, was auffällt, zeigt jeden Wert, bevor es etwas
ändert, und misst vorher und nachher. Bringt eine Änderung nichts, sagt es das auch.

Der Name kommt von der wichtigsten Messung: Wie ruhig arbeitet dein PC, und wie oft funken Treiber einem
Programm dazwischen?

## Was es kann

- **Prüfen**: Windows-Support, Abstürze, Laufwerke, Speicherprofil, Grafiktreiber, Resizable BAR,
  Bildschirme, Netzwerkverbindung, Schutz. Befunde mit Belegen statt Punktzahl.
- **Vorschlagen**: Einstellungen mit einem Grund für *diesen* PC, zum Beispiel Spielmodus,
  Bildwiederholrate, Energieplan, GPU-Planung, Netzwerkkarte und Autostart.
- **Tweak-Reste finden**: über 30 Werte, die Tweak-Programme und angepasste Windows-Versionen
  hinterlassen, von abgeschalteten Schutzfunktionen bis zu ausgebremsten Downloads. Ruhepuls stellt die
  Standardwerte wieder her.
- **Messen**: Unterbrechungen durch Treiber, DPC- und ISR-Zeit je Treiber, Ping zu Router und Internet,
  Verzögerung unter Last, Bildzeiten und Startzeit. Dazu ein ehrlicher Vergleich vorher und nachher.
- **Grafiktreiber nachschlagen**: fragt bei NVIDIA nach dem Treiber für genau deine Karte und erklärt,
  welche Einstellungen sich lohnen. Für AMD und Intel öffnet es die offizielle Seite.
- **Platz schaffen**: zeigt, was das Laufwerk füllt, erklärt Ordner und löscht mit Rückweg.
- **Beliebte Tweaks erklären**, von denen du besser die Finger lässt, und was stattdessen hilft.

## Was es nicht tut

- kein Knopf „Alles optimieren“, keine Punktzahl, keine versprochenen FPS
- kein Abschalten von Defender, Updates oder Schutzfunktionen
- keine Eingriffe ins BIOS, in Firmware, in den physischen Speicher oder in Monitordaten
- keine Werbung, keine Datensammlung, kein Konto. Ins Internet geht es nur, wenn du es anstößt.

## Installieren

Windows 10 (1809) oder neuer, 64 Bit. Administratorrechte sind nicht nötig.

1. Installationsskript speichern. Du kannst es vor dem Start lesen.

   ```powershell
   irm https://github.com/JanniEinfach/ruhepuls/releases/latest/download/install.ps1 -OutFile "$env:TEMP\ruhepuls-install.ps1"
   ```

2. Starten. Es sagt, was es tun wird, und fragt vorher.

   ```powershell
   powershell -ExecutionPolicy Bypass -File "$env:TEMP\ruhepuls-install.ps1"
   ```

Danach öffnet der Befehl `ruhepuls` das Fenster. Das Skript lädt das Programm von dieser Seite und die
offizielle Python-Laufzeit von python.org und vergleicht beide mit ihren Prüfsummen. Für eine neuere
Version startest du es noch einmal, deine Daten bleiben. Entfernen kannst du es in Windows unter
„Installierte Apps“.

## Benutzen

![Prüfung: jeder Wert vorher und nachher](docs/images/review-de.png)

Ansehen und messen geht sofort. Vor der ersten Änderung musst du den Sicherheitshinweis lesen und
bestätigen. Danach:

1. *Messen* → dreimal den Puls messen.
2. *Optimieren* → eine Einstellung wählen, den Haken lesen, prüfen, ändern.
3. Wieder dreimal *messen* und vergleichen.
4. Nicht besser? *Verlauf* → rückgängig machen.

Alles geht auch in der PowerShell:

```powershell
ruhepuls health
ruhepuls list
ruhepuls plan fast-startup
ruhepuls apply fast-startup --restore-point
ruhepuls undo 1
```

[Alle Befehle](docs/commands.md) (Englisch), für Skripte mit `--json`.

## Sicherheit

Die Nutzung erfolgt auf eigene Verantwortung. Jeder PC ist anders, und eine Änderung kann zu
Instabilität, fehlenden Funktionen oder Datenverlust führen. Ruhepuls verringert dieses Risiko: genaue
Vorschau, Wiederherstellungspunkt auf Wunsch, gespeicherte alte Werte, Rückweg für jede einzelne
Änderung und gar keine riskanten Eingriffe. Ganz nehmen kann es dir das Risiko nicht. Sichere alles, was
du nicht verlieren darfst.

Wie Änderungen ablaufen, was getestet ist und was nicht: [Risiko und Rückweg](docs/risk-and-rollback.md)
(Englisch)

## Stand

Version 0.1.0, die erste. Neben den Tests mit erfundenen PCs vieler Arten lief sie auf einem echten PC und in
virtuellen Maschinen mit Windows 11 auf ARM und Windows Server. [Was wo ausprobiert wurde](docs/compatibility.md#what-has-been-tried)

## Lizenz

[MIT](LICENSE): Du darfst es nutzen, ändern und weitergeben, ohne jede Gewährleistung. Fremde Teile, die beim
Laufen benutzt werden: [THIRD_PARTY.md](THIRD_PARTY.md)

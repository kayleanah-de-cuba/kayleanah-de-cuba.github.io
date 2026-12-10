# Kontaktseite Kayleanah de Cuba

Statische Kontaktseite für eine NFC-Karte: Kontakt speichern (vCard), Anruf, Mail, LinkedIn.
Kein Tracking, keine externen Anfragen (Schrift liegt in `fonts/`).

- `index.html`: die Seite. `daten.json`: Name, Telefon, Mail, LinkedIn.
- `python3 build.py` erzeugt `kayleanah-de-cuba.vcf`; mit Foto: `python3 build.py foto.jpg` (braucht ffmpeg), dann in `index.html` den Initialen-Kreis durch `<img class="portrait" src="profil.jpg" ...>` ersetzen.
- Bei jeder vCard-Änderung `?v=` am Link in `index.html` erhöhen (Cache).

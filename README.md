# Digital business card

Static contact page for an NFC card: save contact, call, email, LinkedIn and a documents section. No tracking, no external requests.

- `data.json`: name, phone, email, LinkedIn, an optional title line, the font and the two colours. Edit this file in the browser.
- `documents/`: your folders and files. Folders become sections on the card.
- `photo.jpg` (or `photo.jpeg`, `photo.png`): upload it to the main folder; it is cropped to a round portrait automatically and the uploaded file is removed after the rebuild (no need to delete the old one).
- `build.py`, `index.template.html`: the builder. Do not edit; the automatic rebuild runs them after every change.

See the guide PDF for step-by-step instructions.

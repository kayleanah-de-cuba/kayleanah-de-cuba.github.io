#!/usr/bin/env python3
"""Builds index.html and kayleanah-de-cuba.vcf from data.json, the documents/ folder and an optional photo.

  python3 build.py                          # rebuild page and contact file
  python3 build.py FOTO.jpg                 # crop a centred square from the photo, then rebuild
  python3 build.py FOTO.jpg X:Y:KANTE       # own square (pixels in the original)

Cropping uses Pillow (square, 480 px, JPEG); ffmpeg is the fallback if Pillow is not installed.
"""
import base64
import html
import json
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote

HIER = Path(__file__).resolve().parent
FOTO = HIER / "profil.jpg"
ICON = HIER / "apple-touch-icon.png"
VCF = HIER / "kayleanah-de-cuba.vcf"
MAX_FOTO_BYTES = 80_000


def _zuschneiden_pillow(quelle: Path, ausschnitt: str | None) -> None:
    """Square crop, 480 px JPEG, with Pillow (also turns phone photos upright using their EXIF note)."""
    from PIL import Image, ImageOps

    bild = ImageOps.exif_transpose(Image.open(quelle)).convert("RGB")
    if ausschnitt:
        x, y, kante = (int(v) for v in ausschnitt.split(":"))
    else:
        kante = min(bild.size)
        x, y = (bild.width - kante) // 2, (bild.height - kante) // 2
    bild = bild.crop((x, y, x + kante, y + kante)).resize((480, 480), Image.LANCZOS)
    # lower the quality step by step until the photo is small enough for the contact file
    for q in (92, 85, 78, 70, 60):
        bild.save(FOTO, "JPEG", quality=q)
        if FOTO.stat().st_size <= MAX_FOTO_BYTES:
            break
    bild.resize((180, 180), Image.LANCZOS).save(ICON, "PNG")


def _zuschneiden_ffmpeg(quelle: Path, ausschnitt: str | None) -> None:
    if ausschnitt:
        x, y, kante = ausschnitt.split(":")
        quadrat = f"crop={kante}:{kante}:{x}:{y}"
    else:
        quadrat = "crop='min(iw,ih)':'min(iw,ih)'"
    for q in (3, 5, 7, 9, 12):
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", str(quelle),
             "-vf", f"{quadrat},scale=480:480", "-q:v", str(q), str(FOTO)],
            check=True,
        )
        if FOTO.stat().st_size <= MAX_FOTO_BYTES:
            break
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(FOTO), "-vf", "scale=180:180", str(ICON)],
        check=True,
    )


def foto_zuschneiden(quelle: Path, ausschnitt: str | None = None) -> None:
    try:
        import PIL  # noqa: F401
    except ImportError:
        _zuschneiden_ffmpeg(quelle, ausschnitt)  # fallback when Pillow is not installed
    else:
        _zuschneiden_pillow(quelle, ausschnitt)
    FOTO.write_bytes(jpeg_bereinigen(FOTO.read_bytes()))
    print(f"profil.jpg: {FOTO.stat().st_size // 1024} KB")


def jpeg_bereinigen(jpeg: bytes) -> bytes:
    """Removes metadata segments (EXIF/ICC/comments); the JFIF header and the image data stay.

    Manche vCard-Importe sind bei eingebetteten Fotos empfindlich; ein schlichtes Baseline-JPEG ist am sichersten.
    """
    if jpeg[:2] != b"\xff\xd8":
        raise ValueError("kein JPEG")
    raus, i = bytearray(b"\xff\xd8"), 2
    while i < len(jpeg):
        if jpeg[i] != 0xFF:
            raise ValueError(f"unerwartetes Byte an Position {i}")
        marker = jpeg[i + 1]
        if marker == 0xDA:  # start of scan: the rest is image data
            raus += jpeg[i:]
            break
        laenge = int.from_bytes(jpeg[i + 2:i + 4], "big")
        if not (0xE1 <= marker <= 0xEF or marker == 0xFE):
            raus += jpeg[i:i + 2 + laenge]
        i += 2 + laenge
    return bytes(raus)


def escape(wert: str) -> str:
    return (wert.replace("\\", "\\\\").replace(",", "\\,")
            .replace(";", "\\;").replace("\n", "\\n"))


def falten(zeile: str) -> str:
    """vCard line folding: at most 75 octets per line, continuation lines start with a space."""
    roh = zeile.encode("utf-8")
    teile, start, breite = [], 0, 75
    while start < len(roh):
        ende = min(start + breite, len(roh))
        # never split inside a UTF-8 character
        while ende < len(roh) and (roh[ende] & 0xC0) == 0x80:
            ende -= 1
        teile.append(roh[start:ende].decode("utf-8"))
        start, breite = ende, 74
    return "\r\n ".join(teile)


def vcard_bauen(d: dict) -> str:
    zeilen = [
        "BEGIN:VCARD",
        "VERSION:3.0",
        f"N:{escape(d['last_name'])};{escape(d['first_name'])};;;",
        f"FN:{escape(d['first_name'] + ' ' + d['last_name'])}",
        f"TITLE:{escape(d['title'])}",
        f"TEL;TYPE=CELL,VOICE:{d['phone']}",
        f"EMAIL;TYPE=INTERNET,PREF:{d['email']}",
        # deliberately no URL field: iOS would show LinkedIn twice (homepage + social profile)
        # iOS shows the TYPE value as the service name, hence capital L in LinkedIn
        f"X-SOCIALPROFILE;TYPE=LinkedIn;x-user={d['linkedin'].rstrip('/').rsplit('/', 1)[-1]}:{d['linkedin']}",
    ]
    if d.get("note"):
        zeilen.append(f"NOTE:{escape(chr(10).join(d['note']))}")
    if FOTO.exists():
        b64 = base64.b64encode(jpeg_bereinigen(FOTO.read_bytes())).decode("ascii")
        zeilen.append(f"PHOTO;ENCODING=b;TYPE=JPEG:{b64}")
    zeilen.append("END:VCARD")
    return "".join(falten(z) + "\r\n" for z in zeilen)


ORDNER = HIER / "documents"


SANS = '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif'
SERIF = '"Times New Roman", Georgia, serif'
# name in data.json (lower case) -> (CSS name, font files folder prefix, fallback)
FONTS = {
    "classic": None,  # the original look: Crimson Pro for the name, phone system font for the rest
    "playfair display": ("Playfair Display", "playfair-display", SERIF),
    "lora": ("Lora", "lora", SERIF),
    "inter": ("Inter", "inter", SANS),
    "montserrat": ("Montserrat", "montserrat", SANS),
    "poppins": ("Poppins", "poppins", SANS),
}


def schrift(wahl: str):
    """Returns the HTML pieces for the chosen font: (preload, @font-face, name font, body font)."""
    f = FONTS[(wahl or "classic").strip().lower()]
    if f is None:
        return (
            '<link rel="preload" href="fonts/crimson-pro.woff2" as="font" type="font/woff2" crossorigin>',
            '@font-face { font-family: "Crimson Pro"; src: url("fonts/crimson-pro.woff2") format("woff2"); font-weight: 200 900; font-display: swap; }',
            f'"Crimson Pro", {SERIF}',
            SANS,
        )
    name, datei, fallback = f
    faces = "\n  ".join(
        f'@font-face {{ font-family: "{name}"; src: url("fonts/{datei}-{w}.woff2") format("woff2"); font-weight: {w}; font-display: swap; }}'
        for w in (400, 500, 600)
    )
    fam = f'"{name}", {fallback}'
    return (f'<link rel="preload" href="fonts/{datei}-500.woff2" as="font" type="font/woff2" crossorigin>', faces, fam, fam)


def hexfarbe(wert, standard: str) -> str:
    """Accepts colours like #aabbcc or #abc; anything else falls back to the default."""
    w = str(wert or "").strip()
    if re.fullmatch(r"#[0-9a-fA-F]{3}", w):
        w = "#" + "".join(c * 2 for c in w[1:])
    return w.upper() if re.fullmatch(r"#[0-9a-fA-F]{6}", w) else standard


def anzeige(name: str) -> str:
    """Shows a name without the sort number ("1_Certificates" becomes "Certificates")."""
    return re.sub(r"^\d+[_ .-]+", "", name)


def doku_html(ordner: Path, tiefe: int = 0) -> str:
    teile = []
    for p in sorted(ordner.iterdir(), key=lambda x: (x.is_file(), x.name.lower())):
        if p.name.startswith((".", "_")):
            continue
        if p.is_dir():
            inhalt = doku_html(p, tiefe + 1)
            if inhalt:
                teile.append(f'<details><summary>{html.escape(anzeige(p.name))}</summary><div class="inhalt">{inhalt}</div></details>')
        else:
            url = quote(p.relative_to(HIER).as_posix())
            endung = p.suffix.lstrip(".") or "file"
            teile.append(f'<a class="datei" href="{url}" rel="noopener"><span>{html.escape(anzeige(p.stem))}</span><i>{html.escape(endung)}</i></a>')
    return "".join(teile)


def seite_bauen(d: dict) -> None:
    name = f"{d['first_name']} {d['last_name']}".strip()
    n = html.escape(name)
    teile = name.split()
    initialen = (teile[0][0] + teile[-1][0]).upper() if teile else "?"
    if FOTO.exists():
        bild = f'<img class="portrait" src="profil.jpg?v={FOTO.stat().st_size}" alt="Portrait of {n}" width="140" height="140">'
    else:
        bild = f'<div class="portrait initialen" role="img" aria-label="{n}">{html.escape(initialen)}</div>'
    tel = re.sub(r"[^\d+]", "", d.get("phone", ""))
    zeilen = []
    if d.get("phone"):
        zeilen.append(f'<li><a href="tel:{tel}"><span>Phone</span>{html.escape(d["phone"])}</a></li>')
    if d.get("email"):
        zeilen.append(f'<li><a href="mailto:{html.escape(d["email"])}"><span>Email</span>{html.escape(d["email"])}</a></li>')
    knoepfe = [f'<a class="knopf speichern" href="{VCF.name}?v={int(VCF.stat().st_mtime)}">Save contact</a>']
    if d.get("linkedin"):
        knoepfe.append(f'<a class="knopf linkedin" href="{html.escape(d["linkedin"])}" rel="noopener">Connect on LinkedIn</a>')
    titel = f'<p class="titel">{html.escape(d["title"])}</p>' if d.get("title") else ""
    doku = doku_html(ORDNER) if ORDNER.is_dir() else ""
    doku = f'<section class="documents"><h2>Documents</h2>{doku}</section>' if doku else ""
    block = f"""  {bild}

  <h1>{n}</h1>
  {titel}

  <div class="aktionen">
    {"".join(knoepfe)}
  </div>

  <ul class="direkt">
    {"".join(zeilen)}
  </ul>
  {doku}
"""
    t = (HIER / "index.template.html").read_text(encoding="utf-8")
    farben = d.get("colors", {})
    bg = hexfarbe(farben.get("background"), "#0E0F12")
    fg = hexfarbe(farben.get("text"), "#EDEEF0")
    rgb = ", ".join(str(int(fg[i:i + 2], 16)) for i in (1, 3, 5))
    t = re.sub(r"<!--KARTE-START-->.*?<!--KARTE-ENDE-->", lambda _: block, t, flags=re.S)
    vor, face, kopf, rumpf = schrift(d.get("font"))
    for k, v in {"<!--FONTPRELOAD-->": vor, "<!--FONTFACE-->": face, "<!--FONTHEAD-->": kopf, "<!--FONTBODY-->": rumpf, "<!--NAME-->": n, "<!--INITIALS-->": html.escape(initialen), "<!--BG-->": bg, "<!--FG-->": fg, "<!--FGRGB-->": rgb, "<!--BGRAW-->": bg[1:], "<!--FGRAW-->": fg[1:]}.items():
        t = t.replace(k, v)
    (HIER / "index.html").write_text(t, encoding="utf-8")


def lenient_json(text: str) -> dict:
    """Reads data.json with // comment lines and forgiving trailing commas, and explains mistakes in plain words."""
    out, i, n, in_str = [], 0, len(text), False
    while i < n:
        c = text[i]
        if in_str:
            out.append(c)
            if c == "\\" and i + 1 < n:
                out.append(text[i + 1]); i += 1
            elif c == '"':
                in_str = False
        elif c == '"':
            in_str = True; out.append(c)
        elif c == "/" and text[i:i + 2] == "//":
            while i < n and text[i] != "\n":
                i += 1
            continue
        elif c == ",":
            j = i + 1
            while j < n and text[j] in " \t\r\n":
                j += 1
            if not (j < n and text[j] in "}]"):
                out.append(c)
        else:
            out.append(c)
        i += 1
    try:
        return json.loads("".join(out))
    except json.JSONDecodeError as e:
        sys.exit(f"ERROR in data.json, line {e.lineno}: {e.msg}. Check for a missing or extra quotation mark or comma near that line. "
                 "Every value needs quotation marks, and lines must end with a comma except the last one in a block.")


def check_data(d: dict) -> None:
    for k in ("first_name", "last_name", "phone", "email"):
        if not str(d.get(k, "")).strip():
            sys.exit(f'ERROR in data.json: "{k}" is empty. Please fill it in.')
    if "@" not in d["email"]:
        sys.exit('ERROR in data.json: "email" must contain an @ sign.')
    li = d.get("linkedin", "")
    if li and not li.startswith("https://"):
        sys.exit('ERROR in data.json: "linkedin" must start with https://')
    if str(d.get("font") or "classic").strip().lower() not in FONTS:
        sys.exit('ERROR in data.json: "font" must be one of: ' + ", ".join(FONTS) + ".")
    for k, v in (d.get("colors") or {}).items():
        if v and not re.fullmatch(r"#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})", str(v).strip()):
            sys.exit(f'ERROR in data.json: colour "{k}" must look like #0E0F12 (a # and 3 or 6 letters/digits).')


def main() -> None:
    if len(sys.argv) > 1:
        foto_zuschneiden(Path(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else None)
    else:
        # A new photo.jpg / photo.jpeg / photo.png in the main folder becomes the card photo
        # (cropped copy in profil.jpg). The uploaded file is removed afterwards, so the next
        # upload is always the only one and can never be ignored because of an older file.
        neue = [f for f in sorted(HIER.glob("photo.*")) if f.suffix.lower() in (".jpg", ".jpeg", ".png")]
        if neue:
            foto_zuschneiden(neue[0])
            for f in neue:
                f.unlink()
    daten = lenient_json((HIER / "data.json").read_text(encoding="utf-8"))
    check_data(daten)
    VCF.write_bytes(vcard_bauen(daten).encode("utf-8"))
    seite_bauen(daten)
    print(f"{VCF.name}: {VCF.stat().st_size // 1024} KB, photo: {'yes' if FOTO.exists() else 'no'}")


if __name__ == "__main__":
    main()

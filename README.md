# PA Announcer 📢

Workshop PA intercom system — plays voice announcements through a specific audio
output device without touching the system default.

Built with **Chatterbox Multilingual TTS** (23 languages, voice cloning from 5 sec reference).

---

## Krav / Requirements

- **Python 3.11** (chatterbox-tts krever akkurat 3.11)
- Windows 10/11, macOS, eller Linux
- PA-system koblet som en separat lydutgang (USB-lydkort, aux-utgang, osv.)

---

## Installasjon

```bash
# 1. Klon / last ned prosjektet
cd pa_announcer

# 2. Opprett virtuelt miljø med Python 3.11
python3.11 -m venv venv

# Windows:
venv\Scripts\activate

# macOS/Linux:
source venv/bin/activate

# 3. Installer avhengigheter
pip install -r requirements.txt

# 4. Start appen
python main.py
```

> **Første gang:** modellen (~500 MB) lastes normalt ned automatisk fra Hugging Face.
> Det tar litt tid — vent på grønn status-indikator øverst til høyre.
>
> Hvis bedrifts-PC-en blokkerer Hugging Face, kan du bruke en lokal modellkopi i stedet.
> Legg disse filene i `models/chatterbox/` eller pek til mappen via `CHATTERBOX_MODEL_DIR`
> eller `model_dir` i `config/settings.json`:
> `ve.pt`, `t3_mtl23ls_v2.safetensors`, `s3gen.pt`, `grapheme_mtl_merged_expanded_v1.json`, `Cangjie5_TC.json`
>
> Hvis du vil bruke appen uten aktiv stemme-kloning, må lokal modellmappe også inneholde
> `conds.pt` (innebygd standardstemme). Uten `conds.pt` må du velge en aktiv stemme i Admin.

---

## Oppsett av PA-enhet

1. Koble PA-systemet til PC (f.eks. via USB-lydkort eller 3,5 mm aux → PA-inngang)
2. Åpne **Admin → Lyd-enhet**
3. Velg riktig utgang fra listen (klikk for å fylle inn feltets navn)
4. Klikk **Lagre og lukk**

Appen spiller alltid til denne spesifikke enheten — Teams-møter og systemlyd
bruker fremdeles standard lydutgang.

---

## Oppsett av stemme (valgfritt)

For å klone en stemme (f.eks. en kollega, resepsjonisten):

1. Ta opp 5–10 sekunder med tydelig tale uten bakgrunnsstøy
2. Lagre som `.wav` eller `.mp3`
3. Åpne **Admin → Stemmer → + Importer…**
4. Velg filen, sett den som aktiv stemme

---

## Legg til ansatte

**Admin → Ansatte → + Legg til**

Skriv inn navn. Ansatte vises som knapper på hovedskjermen.

---

## Endre standard melding

**Admin → Melding**

Standard: `Kan {name} komme til kontoret, takk.`

Bruk `{name}` som plassholder — erstattes automatisk med ansattes navn.

---

## Mappestruktur

```
pa_announcer/
├── main.py              # Tkinter UI
├── tts_engine.py        # Chatterbox TTS wrapper + lydutsending
├── config_manager.py    # Last/lagre innstillinger
├── requirements.txt
├── config/
│   └── settings.json    # Innstillinger (redigeres via Admin)
├── voices/              # Referanselyder for stemme-kloning (legg .wav/.mp3 her)
└── cache/               # (fremtidig: hurtigbuffer for forhåndsgenerte lyder)
```

---

## Feilsøking

| Problem | Løsning |
|---|---|
| `chatterbox-tts not installed` | `pip install chatterbox-tts` |
| Lyd spilles på feil enhet | Admin → Lyd-enhet, velg riktig utgang |
| Modell laster ikke | Sjekk internett første gang, eller bruk lokal modellmappe som beskrevet over |
| `Python 3.11 required` | Bruk `pyenv` eller last ned Python 3.11 fra python.org |
| Treg generering | Normalt på CPU; første kunngjøring tar lengst tid (warm-up) |
| `Please prepare_conditionals first...` / "Ingen standardstemme er tilgjengelig" | Velg aktiv stemme i Admin → Stemmer, eller legg `conds.pt` i `models/chatterbox/` |

---

## Tips

- **RPi-installasjon:** Samme oppsett fungerer på Raspberry Pi 4 (bruk CPU-modus).
  Koblet direkte til PA gir en dedikert, alltid-på løsning.
- **Forhåndsgenererte lyder:** For de vanligste navnene kan du generere `.wav`-filer
  én gang og erstatte TTS-kallet med direkte avspilling for øyeblikkelig respons.
- **Paralinguistic tags (Turbo):** Hvis du bytter til Turbo-modellen, kan du bruke
  `[pause]`, `[chuckle]` osv. i meldingsteksten.

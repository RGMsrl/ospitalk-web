#!/usr/bin/env python3
"""Prova che check.py trova gli errori di listino. Uso, dalla radice:  python3 _i18n/test_check.py

Copia il sito in una cartella temporanea, altera un punto per volta e pretende che check.py esca con 1 nominando
quella pagina; prima controlla che la copia intatta passi. Il sito vero non viene mai modificato.
Esce con codice 1 se un errore introdotto non viene trovato."""
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
FAQ_LD, FAQ_HTML = "\"text\": \"", "<details>"

# (cosa si prova, file, testo prima del quale non si tocca nulla, testo giusto, testo sbagliato)
CASES = [
    ("FAQ inglese: 70 risposte invece di 60", "en/index.html", FAQ_HTML, "plus 60 a month", "plus 70 a month"),
    ("JSON-LD inglese: 70 risposte invece di 60", "en/index.html", FAQ_LD, "plus 60 a month", "plus 70 a month"),
    ("Prezzi tedeschi: 150 e 60 scambiati", "de/index.html", 'id="prezzi"',
     "60 automatische Antworten im Monat zu den 150", "150 automatische Antworten im Monat zu den 60"),
    ("Prezzi: stagione e anno scambiati (importi)", "fr/index.html", 'id="prezzi"',
     "€25 par saison ou €35 par an", "€35 par saison ou €25 par an"),
    ("Pagina B&B: stagione e anno scambiati (importi)", "en/bnb/index.html", "",
     "€25 a season or €35 a year", "€35 a season or €25 a year"),
    ("Pagina B&B: stagione e anno scambiati (parole)", "en/bnb/index.html", "",
     "€25 a season or €35 a year", "€25 a year or €35 a season"),
    ("Pagina agriturismi giapponese: stagione e anno scambiati", "ja/agriturismi/index.html", "",
     "シーズン€25、年間€35", "シーズン€35、年間€25"),
    ("Pagina affittacamere cinese: sovrapprezzo mensile", "zh/affittacamere/index.html", "", "每月 €4,90", "每月 €5,90"),
    ("Pagina case vacanza: prezzi base scambiati", "es/case-vacanza/index.html", "", "Anual por €149", "Anual por €99"),
    ("Scheda prezzi: annuale al prezzo della stagione", "nl/index.html", 'id="prezzi"', "€149</p>", "€99</p>"),
    ("Offerta JSON-LD: prezzo sbagliato", "pl/index.html", "", '"price": "149"', '"price": "129"'),
    ("Pacchetto: 200 risposte invece di 300", "pt/index.html", 'id="prezzi"', "300 respostas", "200 respostas"),
    ("Pacchetto: €29 invece di €19", "ru/index.html", FAQ_HTML, "ответов за €19", "ответов за €29"),
    ("Avviso al 90% invece che all'80%", "ja/index.html", FAQ_HTML, "80%と100%", "90%と100%"),
    ("Prova: 20 ospiti nuovi al giorno", "en/index.html", 'id="prezzi"', "up to 10 new guests", "up to 20 new guests"),
    ("Durata: 12 e 7 mesi scambiati", "it", 'id="prezzi"',
     "Stagione (7 mesi) e l'Annuale (12 mesi)", "Stagione (12 mesi) e l'Annuale (7 mesi)"),
    ("Home italiana: 70 invece di 60 nella FAQ", "it", FAQ_HTML, "più 60 al mese", "più 70 al mese"),
    ("Tabella: una cella sbagliata", "de/index.html", "units-table", "1470 Antworten", "1740 Antworten"),
    ("Tabella: colonne scambiate", "en/index.html", "units-table",
     '<th scope="col">Season</th><th scope="col">Annual</th>', '<th scope="col">Annual</th><th scope="col">Season</th>'),
    ("Frase sul pacchetto tolta da una lingua", "es/index.html", 'id="prezzi"', "300 respuestas por €19", "más respuestas"),
    ("Welcome book: stagione e anno scambiati", "welcome-book-digitale/index.html", FAQ_HTML,
     "€25 a stagione o €35 all'anno", "€35 a stagione o €25 all'anno"),
    ("llms.txt: 70 risposte invece di 60", "llms.txt", "", "e 60 risposte automatiche", "e 70 risposte automatiche"),
    ("llms.txt: stagione e anno scambiati", "llms.txt", "", "€25 a stagione o €35 all'anno", "€35 a stagione o €25 all'anno"),
    ("llms.txt: quota della tabella", "llms.txt", "", "(2730 risposte)", "(2370 risposte)"),
    ("llms.txt: limite della prova", "llms.txt", "", "10 ospiti nuovi", "15 ospiti nuovi"),
    ("Pagina case vacanza: Stagione senza il limite", "case-vacanza/index.html", "€99",
     ", prezzo di lancio per le prime 100 strutture", ""),
    ("Pagina agriturismi giapponese: Stagione senza il limite", "ja/agriturismi/index.html", "€99",
     "、先着100施設の発売記念価格", ""),
    ("Scheda prezzi: etichetta senza il limite", "de/index.html", 'id="prezzi"', " · erste 100 Unterkünfte", ""),
    ("Offerta JSON-LD: Stagione senza il limite", "en/index.html", '"price": "99"',
     " Launch price for the first 100 properties.", ""),
    ("llms.txt: Stagione senza il limite", "llms.txt", "€99", " Prezzo di lancio per le prime 100 strutture.", ""),
]


def run_check(site):
    done = subprocess.run([sys.executable, "-B", str(site / "_i18n" / "check.py")], capture_output=True, text=True)
    return done.returncode, done.stdout + done.stderr


def main():
    failures = 0
    with tempfile.TemporaryDirectory() as tmp:
        site = pathlib.Path(tmp) / "sito"
        shutil.copytree(ROOT, site, ignore=shutil.ignore_patterns(".git", "__pycache__"))
        code, output = run_check(site)
        if code != 0:
            print("La copia intatta non passa check.py:\n" + output[-1500:])
            return 1
        for what, name, after, right, wrong in CASES:
            name = "index.html" if name == "it" else name
            page = site / name
            original = page.read_text()
            start = original.find(after)
            at = original.find(right, max(start, 0))
            if start < 0 or at < 0:
                print(f"DA AGGIORNARE  {what}: testo non trovato in {name}")
                failures += 1
                continue
            page.write_text(original[:at] + wrong + original[at + len(right):])
            code, output = run_check(site)
            page.write_text(original)
            # Un errore del listino su quella pagina, non un arresto anomalo dello script.
            found = code == 1 and "PROBLEMI:" in output and f" - {name}" in output
            print(f"{'trovato     ' if found else 'NON TROVATO '}  {what}")
            failures += not found
    print(f"\n{len(CASES) - failures} errori trovati su {len(CASES)}.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

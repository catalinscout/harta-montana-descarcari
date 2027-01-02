# Harta montană: descărcări

Aplicația și hărțile ei pentru Android. Fișierele sunt la [Releases, „proba”](../../releases/tag/proba).

Hărțile sunt făcute din date © contribuitorii [OpenStreetMap](https://www.openstreetmap.org/copyright), disponibile sub licența ODbL.
Relieful: © DLR e.V. 2010-2014 și © Airbus Defence and Space GmbH 2014-2018, oferit prin COPERNICUS de Uniunea Europeană și ESA; toate drepturile rezervate.
Imaginea din satelit și terenul: conțin date Copernicus Sentinel modificate.

## Harta de bază

`harta-verifica.yml` întreabă la 15 minute dacă trebuie o hartă nouă: o dată pe lună, de la 1 ale lunii, sau când administratorul apasă „Actualizează harta” în aplicație. Atunci pornește `harta.yml`, care cere depozitului privat să construiască harta din OpenStreetMap, o verifică și o publică în Releases și pe site. O hartă prea mică, prea mare sau fără trasee nu se publică; rămâne cea veche.

Construirea are nevoie de secretul `HARTA_TOKEN`: o cheie GitHub „fine-grained”, doar pentru depozitul privat, cu drepturile Actions (scriere) și Contents (citire). Proba regulilor: `python3 harta/proba.py`.

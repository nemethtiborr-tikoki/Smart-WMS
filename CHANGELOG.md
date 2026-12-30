## 1.4.0 – Riadenie skladových úloh
- Stavy Nová → Pridelená → Rozpracovaná → Dokončená / Zrušená.
- Automatické prideľovanie najmenej vyťaženému skladníkovi, prevzatie, preradenie, hromadné rozdelenie.
- Priorita, termín, úlohy po termíne.
- Potvrdenie zdrojovej a cieľovej pozície skenom (LOC kód alebo kód pozície).
- Rezervácie zásob a slotov pre nedokončené úlohy.
- História udalostí, čas trvania, prehľad vyťaženosti.
- Vytvorenie úlohy priamo zo stránky Operácie.
- Opravené zarovnanie políčka „Aktívny“ v Používateľoch.

## 1.3.3 – Opravy a zabezpečenie
- Opravené prekročenie kapacity cez riadok zásoby s nulovým množstvom.
- Pravidlá zón povoľujú poschodie 0 a platia aj mimo regálov.
- Z blokovanej pozície sa dá vybrať tovar a robiť inventúra.
- Kontrola rozmerov palety pri úlohách presunu; voliteľne pri priamych operáciách.
- Priame operácie neprijmú korekčné pohyby z upraveného formulára.
- Skener a mapa otvárajú správnu pozíciu aj pri rovnakom kóde vo viacerých skladoch.
- Rola Čitateľ vidí Karty a Lokácie iba na čítanie.
- Zrušenie úlohy v zozname, slovenské stavy a typy úloh.
- Deaktivácia účtu, zmena roly a hesla; limit neúspešných prihlásení.
- Zjednotené číslo verzie, verzia aj v /health; skutočné rozmery v pohľade na regál.

## 1.3.2 – Poschodia pri tvorbe a editovaní lokácií
- Výber poschodia 0–20 priamo na stránke Lokácie.
- Trvalé uloženie samostatných lokácií, synchronizácia s regálmi.
- Kontrola existujúceho miesta a maximálneho poschodia regálu.
- Správna farba tlačených štítkov mimo regálov.

# SmartWMS v1.3.1
- Fyzické rozmery paletových pozícií a kontrola výšky pri inteligentnom zaskladnení.
- Farebné tlačové štítky Code128 podľa poschodia 0–5.
- Aditívne tabuľky bez zmeny histórie.

## 1.3.0 – 2026-12-01
- Farebná obsadenosť na mape a pohľade na regál; päť jasných stavov a percentuálne indikátory.
- Jednotný výpočet a súhrny pozícií; bez databázovej migrácie.
- Testy stavov a ochrana historických dát.

## 1.1.6
- Viditeľné tlačidlo upraviť pozíciu na stránke Lokácie.
- Verifikácia verzovania v lište a na stránke Lokácie.
- Bez databázovej migrácie.

## v1.1.4 – Hierarchické regály
- Pohľad na regál spredu a poschodia/miesta.
- Nastavenie počtu poschodí a miest; generovanie skladových pozícií a QR.
- Priradenie existujúcej skladovej pozície bez zmeny jej ID alebo zásob.
- Bezpečné odpojenie, ochrana pred odstránením regálu s priradeniami, audit zmien.
- Dve nové tabuľky `rack_layouts` a `rack_slots` bez zmeny existujúcich tabuliek.

# SmartWMS v1.1.3 – editovanie skladových pozícií

- Editovanie existujúcich pozícií zo zoznamu a z mapy.
- Zmena kódu, zóny, kapacity, súradníc a blokovania.
- Validácia duplicít kódu, kapacity podľa obsadených slotov a hraníc mapy.
- Zachovanie ID pozície, skladových zásob, histórie a väzieb na úlohy.
- Audit zmeny.
- Opravená šablóna mapy v1.1.2 je súčasťou balíka.
- Bez databázovej migrácie.


SmartWMS v1.1.5: úprava skladov, objektov mapy a poschodia/miesta existujúcich pozícií bez zmeny ich ID.


## 1.2.0 – Inteligentné zaskladňovanie
- Odporúčanie pozície podľa typu a šarže, slotovej kapacity, skladovej zóny a poschodia regálu.
- Konfigurovateľné pravidlá skladu a zóny (nová tabuľka putaway_rules).
- Vytvorenie skladovej úlohy z odporúčania; príjem sa zaúčtuje až pri potvrdení.
- Zachovanie existujúcich ID, skladových operácií a histórie.

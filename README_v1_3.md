# SmartWMS v1.3.0 – vizualizácia obsadenosti

## Čo sa zmenilo
- Farebné stavy na pôdoryse skladu aj na pohľade na regál: **prázdna (sivá)**, **voľná (zelená)**, **takmer plná od 75 % (oranžová)**, **plná (červená)** a **blokovaná (tmavá šrafovaná)**.
- Percento a pomer použitých slotov na každej pozícii, farebná legenda a súčty stavov.
- Výpočet na serveri je spoločný pre obe obrazovky (modul `occupancy.py`).
- Zobrazená verzia v hornej lište: **1.3.0**.

## Ako sa počíta obsadenosť
Jeden slot = kombinácia SKU a šarže (LOT) s kladným množstvom na konkrétnej pozícii. Percento = počet aktívnych slotov / nastavená kapacita pozície × 100. Zobrazenie sa zastaví na 100 % aj pri starých nekonzistentných údajoch. **Nejde o fyzický objem ani percento hmotnosti.** Blokovaná pozícia má vlastný stav bez ohľadu na jej obsadenosť. Nevytvorené miesta regálov sa zobrazujú prerušovane a nezapočítavajú do súčtu pozícií.

## Nasadenie
1. Zálohuj databázu PostgreSQL a prever možnosť obnovy.
2. Nahraj obsah ZIP priamo do **koreňa** existujúceho GitHub repozitára SmartWMS (nie nový priečinok).
3. Skontroluj súbory `app.py`, `occupancy.py`, `static/style.css`, `templates/map.html`, `templates/rack_detail.html`, `templates/base.html`.
4. Commit a Render → Manual Deploy → Deploy latest commit. Skontroluj označenie verzie **1.3.0**.
5. Otvor Mapu, následne regál. Otestuj pozíciu s 0/4, 1/4, 3/4, 4/4 slotmi a blokovanú pozíciu.

## Kompatibilita
Verzia nemení modely ani databázové tabuľky; existujúce skladové karty, zásoby, lokácie, regály, pravidlá, skladové úlohy a história zostávajú zachované. Bez novej závislosti.

## Testovanie
`python -m pytest -q` (ak sú dostupné testovacie knižnice) a kontrola kompilácie všetkých Jinja šablón. Živé nasadenie na Render musí byť otestované po aktualizácii.

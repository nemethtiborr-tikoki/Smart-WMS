# SmartWMS v1.3.2 – Poschodia v lokáciách

V sekcii **Lokácie** pri vytvorení a úprave pozície pribudol výber **Poschodie (0–20)**.

- 0 = prízemie; 1–20 = poschodia. Pre 0–5 zostáva súčasná farebná schéma štítkov; vyššie poschodia majú neutrálne sivé označenie.
- Pri pozíciách mimo regálov sa poschodie ukladá samostatne do tabuľky `location_floors`.
- Pri pozíciách v regáli zostáva pravdivým zdrojom `rack_slots.level`. Zmena poschodia v editácii kontroluje počet poschodí regálu aj konflikt miesta.
- Pri priradení a odpojení z regálu sa hodnota synchronizuje, sklady a zásoby zostávajú naviazané na pôvodné ID.
- V zozname lokácií a na farebnom štítku sa zobrazuje správne poschodie aj pri voľne stojacich pozíciách.

## Aktualizácia

1. Zálohuj PostgreSQL databázu.
2. Nahraj obsah ZIP do koreňa repozitára GitHub, prepíš existujúce súbory a vytvor commit.
3. V Render over aktuálny commit a nasadenie.
4. Otvor Lokácie a over nové pole Poschodie aj označenie 1.3.2.

`Base.metadata.create_all()` vytvorí novú tabuľku `location_floors` automaticky. Existujúce tabuľky sa nemenia.

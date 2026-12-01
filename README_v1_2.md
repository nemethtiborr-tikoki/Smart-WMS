# SmartWMS 1.2.0 – Inteligentné zaskladňovanie

## Nasadenie
1. Sprav zálohu PostgreSQL databázy a otestuj jej obnovu.
2. Nahraj obsah ZIP do **koreňa** existujúceho SmartWMS GitHub repozitára, nie do vnoreného priečinka.
3. Over na GitHube `app.py`, `services.py`, `models.py`, `templates/putaway.html`, `templates/putaway_rules.html` a `templates/base.html`.
4. Commit a Render Deploy latest commit. Nezakladaj novú DB.
5. Skontroluj v hlavičke **1.2.0**, potom v Zaskladnenie vyber produkt, množstvo, šaržu a sklad.
6. Administrátor alebo manažér nastaví pravidlá. Odporúčanie vytvorí prijímaciu úlohu; až dokončenie úlohy zmení zásoby.

## Rozsah a obmedzenia
- Bez zmeny existujúcich tabuliek; nová tabuľka `putaway_rules` sa automaticky vytvorí pri štarte aplikácie.
- Kapacita pozície predstavuje **počet rôznych SKU/LOT slotov**. **Nezohľadňuje kg, objem ani rozmery.**
- Skóre je deterministická heuristika, nie optimalizácia trasy.
- Množstvo je kontrolované ako kladné s max. tromi desatinnými miestami; pri dokončení úlohy sa kapacita opätovne overí.
- V otvorenej úlohe sa materiál nerezervuje; viac úloh môže smerovať na rovnaký slot, preto môže posledné potvrdenie vyžadovať zmenu cieľa.
- Rozsah povolených poschodí je obmedzením odporúčania, nie priamo schémou skladových pozícií.
- Pre produkčné nasadenie najprv otestuj na kópii databázy.

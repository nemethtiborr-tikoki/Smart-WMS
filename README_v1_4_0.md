# SmartWMS v1.4.0 – skladové úlohy

## Pred nasadením
1. **Zálohuj PostgreSQL databázu** – Render nasadí commit do `main` automaticky.
2. Ak sa dá, dokonči alebo zruš staré otvorené úlohy.

## Nasadenie (pozor na priečinky)
1. Rozbaľ ZIP.
2. GitHub → koreň repozitára → **Add file → Upload files**.
3. Označ **všetko vrátane priečinkov `templates`, `static`, `tests`** a pretiahni to naraz. Nepoužívaj „choose your files“, ten priečinky nenahrá.
4. Pred potvrdením skontroluj, že v zozname sú riadky ako `templates/task_detail.html` a `static/app.js`.
5. Jeden commit, potom v Render počkaj na **Live**.
6. `/health` musí vrátiť `"version":"1.4.0"` a to isté číslo má byť v hlavičke. Nová stránka úlohy je na `/tasks`.

## Čo vyskúšať
- Vytvor skladníka (rola Skladník), potom úlohu – má sa mu prideliť sama.
- Prihlás sa ako skladník na telefóne: otvor úlohu, naskenuj zdroj a cieľ, dokonči.
- Skontroluj rezervované množstvo v **Zásobách**.

## Zmeny v správaní
- Úloha výdaja/presunu **rezervuje** zásobu; nedá sa naplánovať tovar, ktorý na pozícii nie je.
- Sloty cieľovej pozície sa rátajú aj s naplánovanými úlohami.
- Skladník musí naskenovať pozície a pracuje len so svojimi úlohami. Admin a manažér môžu dokončiť aj bez skenu (zapíše sa do histórie).
- Automaticky sa prideľuje iba aktívnym účtom s rolou Skladník.
- Staré otvorené úlohy sa pri prvom štarte prevezmú a zásoba sa im rezervuje, ak jej je dosť. Ostanú nepridelené – tlačidlo **Rozdeliť nepridelené**.
- Stránka Operácie má nové tlačidlo **Vytvoriť úlohu**.

## Databáza a návrat
Pribudnú iba tabuľky `task_info` a `task_events`. **Pred návratom na 1.3.3 (Render Rollback) zruš všetky nedokončené úlohy**, inak rezervované množstvá zostanú zablokované.

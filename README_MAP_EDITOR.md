# SmartWMS v1.1 – editor mapy skladu

## Aktualizácia Render
1. Vykonaj overenú zálohu PostgreSQL databázy.
2. Nahraj obsah ZIP **priamo do koreňa existujúceho SmartWMS GitHub repozitára**. Nepouži repozitár Filament Skladu.
3. Commit zmeny; Render automaticky nasadí aktualizáciu, prípadne spusti Deploy latest commit.
4. Nezmeň DATABASE_URL ani prepojenie s existujúcou databázou.
5. V menu Mapa vyber sklad. Pridaj regál/uličku/pracovisko a presuň ho myšou. Polohu uloží aplikácia po pustení.
6. Presuň skladovú pozíciu a po obnovení stránky skontroluj jej polohu aj zásoby.

## Funkčné obmedzenia
- Mapa používa schematické percentuálne súradnice, nie fyzické metre.
- Pri presune regálu sa posúvajú pozície, ktorých ľavý horný bod je v jeho pôvodnom obdĺžniku.
- Pozície a regály sa môžu prekrývať; automatické zabránenie prekrytia a optimalizácia uličiek sú až ďalšie etapy.
- Mapové objekty sú samostatné vizuálne objekty. Ich odstránenie neodstraňuje existujúce skladové lokácie ani zásoby.
- Aktualizácia pridáva iba tabuľku map_objects. `Base.metadata.create_all()` ju vytvorí pri štarte aplikácie.
- Táto verzia ešte neobsahuje inteligentné zaskladňovanie podľa fyzickej kapacity, nové automatické úlohy ani vyhľadávanie produktu v mape.
- V produkcii používaj PostgreSQL a pravidelne testuj obnovu databázy.

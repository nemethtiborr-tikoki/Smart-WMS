# SmartWMS v1.3.3 – opravná verzia

## Pred nasadením
Render nasadzuje každý commit do vetvy `main` automaticky. Najprv zálohuj PostgreSQL databázu.

## Nasadenie
1. Rozbaľ ZIP.
2. Na GitHube: **Add file → Upload files**, pretiahni *obsah* rozbaleného priečinka (vrátane priečinkov `templates`, `static`, `tests`) do koreňa a potvrď **jedným** commitom.
3. V Render počkaj na stav **Live**.
4. Otvor `/health` – musí vrátiť `"version":"1.3.3"`.

## Po nasadení skontroluj
- Všetci používatelia sa musia **raz znova prihlásiť**.
- **Pravidlá zaskladňovania:** majú uložené minimum 1. Po novom sa poschodia kontrolujú aj pri pozíciách mimo regálov, takže pri takom pravidle sa prízemné pozície neponúknu. Ak ich chceš, ulož pravidlo znova s minimom **0**.
- **Úlohy presunu** vyžadujú výšku palety a cieľovú pozíciu s nastavenou maximálnou výškou.
- Vyskúšaj príjem, presun, inventúru a zaskladnenie na testovacej karte.

## Zmeny v správaní
- Z blokovanej pozície sa dá vydávať, presúvať preč a robiť inventúra. Prijímať na ňu sa nedá.
- Po 10 neúspešných prihláseniach je meno zablokované na 15 minút (heslo resetované správcom blok zruší).
- Priame operácie overujú rozmery iba vtedy, keď vyplníš výšku palety.

## Databáza
Pribudne jediná nová tabuľka `login_attempts`. Existujúce tabuľky a dáta sa nemenia. Návrat na 1.3.2 je možný cez Render Rollback.

## Voliteľné upratanie repozitára
Staré súbory v koreni aplikácia nepoužíva (platné sú tie v `templates/`, `static/`, `tests/`). Môžeš ich na GitHube zmazať – zoznam je v `ZASTARANE_SUBORY.txt`.

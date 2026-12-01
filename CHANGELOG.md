# Zmeny SmartWMS

## v1.1.0 – grafický editor skladu
- Editor regálov, uličiek, pracovísk a stien vrátane rozmerov (v % mapy).
- Presúvanie objektov a skladových pozícií myšou alebo dotykom, uloženie súradníc do PostgreSQL.
- Pri presune regálu sa presúvajú aj existujúce pozície nachádzajúce sa vo vnútri jeho pôvodného obdĺžnika.
- Nová tabuľka `map_objects` sa vytvára automaticky bez zmeny existujúcich tabuliek.
- Administrátor a manažér môžu mapu upravovať; operátor a viewer ju iba zobrazujú.
- Audit vytvorenia, presunu a odstránenia grafických objektov.
- Zachované pôvodné produkty, sklady, lokácie, zásoby a skladové pohyby.

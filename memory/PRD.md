# OVIGO – piattaforma viaggi di gruppo (imported from GitHub)
## Problem statement
"Leggi e procedi a creare tutto quanto il progetto che trovi su GitHub che ti ho importato" – set up and run the imported OVIGO project without rewriting it. User choices: load demo data; the admin/developer must be able to delete demo data and see/do everything; email (Brevo) and photos (Cloudinary) later.
## Architecture
- backend/server.py FastAPI (all /api), MongoDB (MONGO_URL, DB_NAME=ovigo), seed from demo_seed.json when SEED_DEMO=true
- frontend/public/index.html single-page app served by `serve` on 3000, calls relative /api
## Done (2026-06)
- backend/.env + frontend/.env created, admin admin@ovigo.it, demo data seeded
- NEW admin section "Dati di prova" (GET/DELETE /api/admin/demo): counts and one-click delete of demo data and linked docs; once deleted, demo data is not loaded again on restart (db.meta demo_rimossa)
- Deleting a user now also removes their login record
- Tested: 15/15 backend tests, main frontend flows, demo delete checked by hand, then demo data loaded again
## Done (2026-06, iteration 2) – telefono, tablet e app installabile
- app-mobile.css/js: menu ☰ sul sito, menu a scomparsa nelle aree riservate, tabelle che scorrono di lato, header centrato, niente pagina che esce dallo schermo
- PWA (manifest, icone, sw.js): installabile su Android/iOS/desktop senza store; modale «Scarica l'app» + banner in basso
- Web Push con VAPID (pywebpush): /api/push/chiave|iscrivi|disiscrivi|stato|prova; ogni nuova notifica (notify() + PUT notifications) arriva anche come push a user/org/admin
- iOS: notifiche solo dopo «Aggiungi alla schermata Home» (iOS 16.4+)
## Done (2026-06, iteration 3) – Notifica al gruppo
- CRM → «📲 Notifica al gruppo» + pulsante «📲 Notifica» in Programmazione gruppi: messaggio (max 500, modelli veloci) a tutti gli iscritti del viaggio → notifica in app + push sul telefono (+ email se Brevo attivo)
- API GET/POST /api/tour/{tid}/gruppo (solo agenzia del viaggio o admin), storico in db.avvisi_gruppo; «Messaggio al gruppo» in Convocazioni usa lo stesso invio
## Done (2026-06, iteration 4-5) – Bug editor Gita di un giorno
- Root cause: due funzioni chiamate quoteBox → la scheda «Quote e margini» non mostrava le quote (rinominata shareQuoteBox)
- Nuovo riquadro «Quota a persona» per viaggi senza camere: adulto + bambini (età max, sconto % o quota fissa €), prezzo bambino usato in pagina pubblica e prenotazione
- Documenti: il certificato medico del «Cammino» non resta più cambiando tipologia; chip per togliere qualsiasi documento + aggiunta documenti personalizzati
- Gita di un giorno: una sola data, «1 giorno», trattamento «Nessuno» visibile; pulsanti di pagamento che non si sovrappongono
## Done (2026-06, iteration 6) – Foto personalizzate per card e locandine
- Root cause: upload solo su Cloudinary (non configurato). Ora fallback su archivio Emergent: POST /api/foto (agenzia/admin, corpo immagine), GET /api/foto/{id} pubblico; db.foto_store (soft delete)
- Editor «Foto e mappa»: ★ sceglie la copertina della card, «Immagine della locandina» (fotoLocandina) usata in locandina e immagine social; nuovo viaggio: «Salva bozza e aggiungi foto»
## Done (2026-06, iteration 7) – Cloudinary attivo
- CLOUDINARY_URL configurato (tollerato anche il prefisso «CLOUDINARY_URL=»): tutte le foto vanno su Cloudinary (cartella ovigo/<agenzia>), POST /api/foto risponde 409
- Migrazione automatica all'avvio (e POST /api/admin/migra-foto) delle foto caricate prima sull'archivio di riserva, solo quelle usate
- Catalogo foto: ogni caricamento entra nel catalogo dell'agenzia; admin vede tutte le agenzie con badge e filtro per agenzia
## Done (2026-06, iteration 8-10) – Ricarichi e commissioni in % o €
- Ogni ricarico dell'editor (quota a persona, pullman, camere/cabine, servizi) ha selettore % / € (vendX, ricInp, vtCell); € = sommati al netto (pullman/servizi di gruppo: al totale, poi divisi)
- Commissione alle agenzie che vendono (tour, collaborazioni, pullman condiviso): % sul prezzo o € a persona (commOf/commTxt/commAmt); la regola viene fissata sulla prenotazione al momento della vendita
## Done (2026-12, iteration 11-12) – Estratti conto agenzie
- backend/estratti.py: estratto per coppia (agenzia che paga → agenzia che ha venduto) e mese, regola salvata sulla vendita (% o € a persona), PDF con reportlab (IBAN beneficiario, righe, totali)
- API /api/estratti (lista, dettaglio, genera, pdf, pagato) + cron .emergent/crons.yml «estratti-mensili» il 1° del mese alle 05:00 UTC → /api/cron/estratti (Bearer WEBHOOK_CRON_SECRET), notifica entrambe le agenzie
- CRM «🧾 Estratti conto agenzie» (da pagare / da ricevere, segna pagato) + sezione admin
## Done (2026-12, iteration 13-14) – Sfondo della hero a foto
- Home: sfondo della hero con foto a tutto schermo in dissolvenza e zoom lento (heroBg/heroBgGo, HERO_SLIDES), copertine dei viaggi pubblicati per prime, didascalia cliccabile e pallini; overlay scuro per leggibilità
## Done (2026-12, iteration 15-16) – Admin crea società organizzatrici
- POST /api/admin/organizzatori (società + titolare organizzatore + link invito 14 gg), POST /api/admin/organizzatori/{id}/invito (nuovo link senza toccare la password)
- Admin «🏢 Società organizzatrici»: elenco, ricerca, filtri, crea, verifica/sospendi (notifica), link di accesso copiabile
- Sicurezza: /api/sync non espone tour pubblicati di società non verificate; link nelle email costruiti dall'host instradato (non dall'header Origin), PUBLIC_URL vuoto
## Done (2026-12, iteration 17-18) – Password temporanea organizzatori
- Nuova società: obbligatori solo ragione sociale, nome, cognome, email del titolare
- Password temporanea (36 ore, lettere+numeri, «Genera») alla creazione o da «🔑 Link accesso»; auth.mustChange/tempExp; al primo accesso finestra obbligatoria per sceglierne una nuova; API protette rispondono 403 finché non cambiata; scaduta → login rifiutato
## Done (2026-12, iteration 19-20) – Team dell'agenzia
- CRM «👥 Team e accessi» (solo titolare): crea collaboratori (permessi crea/prezzi/pagamenti, mansione) e accompagnatori (compenso, lingue) con password temporanea 36h o link; stato accesso, ultimo accesso, nuovo accesso, disattiva/riattiva
- API /api/org/membri (GET/POST), /{id}/accesso, /{id}/disattiva; titolare backfill all'avvio; check_write: solo il titolare modifica i membri, campi protetti (ruolo, permessi, titolare, disattivato); permesso «pagamenti» applicato anche lato server
- Nota: permesso «prezzi» nasconde i prezzi nell'interfaccia, i dati restano nel sync
## Backlog
- Messaggi programmati inviati dal server (oggi partono solo quando l'agenzia ha il CRM aperto)
- P1: add BREVO_API_KEY, MAIL_FROM (emails), CLOUDINARY_URL (photos), PUBLIC_URL after deploy
- P2: original design issues: search form overflows on mobile, header nav alignment, "Ho cliccato il link (simula)" label

# Guida per l'amministratore Repanier

Questa guida spiega, con esempi pratici, come usare quotidianamente l'interfaccia di amministrazione di Repanier: configurare il gruppo, gestire soci e produttori, preparare le offerte, usare la cassa, fatturare, esportare e comunicare.

## Repanier è pensato per tre diversi casi d'uso

Fin dall'inizio, Repanier è progettato per adattarsi a diversi modi di funzionare. La scelta della **modalità contabile** (Configurazione > Modalità contabile) determina quali funzionalità sono attive: saldi dei soci, conto bancario, pagamenti ai produttori, o semplicemente gestione degli ordini. Scegliete la modalità che corrisponde alla vostra realtà.

| Modalità contabile | A chi si rivolge | Cosa gestisce Repanier | Esempio concreto |
| --- | --- | --- | --- |
| **Gruppo d'acquisto con cassa / conto bancario comune** Contabilità completa | Gruppi d'acquisto, GAS, cooperative alimentari dove i soci versano in una cassa comune e il gruppo paga i produttori. | Saldi soci, movimenti bancari, pagamenti ai produttori, fatture, quote associative, vuoti a rendere, esportazioni contabili. | *Il GAS di quartiere*: i soci versano 50 € in anticipo sul loro conto. Ogni settimana i loro ordini vengono detratti dal saldo. Il coordinatore registra i bonifici ricevuti e paga i produttori in base alle fatture generate da Repanier. |
| **Produttore in vendita diretta** Nessuna cassa centrale, pagamento al produttore | Produttore, azienda agricola, panetteria o artigiano che vende direttamente ai clienti, senza cassa comune del gruppo. | Catalogo, ordini, preparazione, totali per ordine; nessun conto bancario centrale né saldi soci gestiti dal gruppo. Il pagamento è incassato direttamente dal produttore. | *La Fattoria del Frutteto*: i clienti ordinano i loro panieri di verdura online prima di giovedì. Il produttore prepara gli ordini e incassa alla consegna (contanti, QR, bonifico diretto). Repanier serve a organizzare gli ordini, non a gestire una cassa comune. |
| **Ordini semplici senza tracciamento contabile** Solo organizzazione ordini | Gruppi, scuole, associazioni o collettivi che vogliono solo organizzare ordini o liste, senza tracciamento finanziario in Repanier. | Catalogo, offerte, ordini, liste di preparazione, comunicazioni. Nessun saldo, nessun movimento bancario, nessuna fatturazione contabile. | *L'associazione dei genitori*: organizza un ordine di gruppo di forniture o formaggio. I partecipanti ordinano tramite Repanier, l'organizzatore recupera la lista ordini, paga il fornitore e gestisce il pagamento fuori da Repanier. |

> **Buon riflesso:** configurate la modalità contabile fin dall'avvio del gruppo in **Gestione > Parametri... > Configurazione**. Influenza menu, campi visibili e flussi di fatturazione. In caso di dubbio, chiedete consiglio prima di cambiare modalità su un gruppo esistente.

## Introduzione

Repanier aiuta un gruppo d'acquisto a gestire il proprio funzionamento: catalogo produttori, ordini dei soci, preparazione, distribuzione, vuoti a rendere, fatturazione e comunicazione. L'interfaccia di amministrazione è accessibile dal menu **Gestione** nella barra degli strumenti di Django CMS, visibile agli utenti autorizzati.

> **Esempio:** prima di una distribuzione, il team prepara l'offerta, i soci effettuano gli ordini, poi la cassa viene usata per correggere le quantità realmente consegnate prima della fatturazione.

## Accesso e ruoli

Le azioni visibili dipendono dal ruolo dell'utente connesso (caselle in Gestione > Team di gestione). I ruoli sono combinabili sulla stessa persona.

| Ruolo | Accesso |
| --- | --- |
| **Amministratore di Repanier** | Tutta l'amministrazione Repanier, incluso il team di gestione e la configurazione — tranne la revisione dei duplicati di prodotto e gli alias di prodotto (solo superutente Django) e il conto bancario (vedi sotto). |
| **Responsabile dei pagamenti** | Fatturazione, cassa, movimenti bancari, esportazioni contabili, configurazione (tranne conto bancario). |
| **Responsabile delle offerte** | Preparazione delle offerte, seguimiento degli ordini, cassa, report duplicati, configurazione (tranne conto bancario). |
| **Responsabile del catalogo prodotti** | Solo produttori, prodotti e relative etichette (modalità di produzione, reparto), più il report duplicati. |

Note:

- Team di gestione: l'elenco resta leggibile da tutto il team di gestione; solo l'amministratore di Repanier può modificarlo.
- Revisione duplicati di prodotto e alias di prodotto: solo superutente Django (funzionalità in sviluppo). Il report «trova duplicati» resta aperto a tutti i ruoli sopra.
- Conto bancario: mostrato in sola lettura nella schermata di configurazione; si imposta solo tramite REPANIER_SETTINGS_BANK_ACCOUNT nel file .ini del sito, poi riavvio del server.
- Tutti i membri del team di gestione hanno inoltre accesso al CMS (pagine, menu e contenuti del sito): non serve un ruolo webmaster separato. Il superutente Django ha accesso a tutto.
## Dashboard

La dashboard offre una panoramica rapida del gruppo: avvisi prioritari, finanze, soci e dinamica del gruppo. Ogni scheda rimanda a un elenco o a una schermata mirata.

> **Esempio:** prima di una distribuzione, apri la dashboard per verificare se ci sono soci debitori, quote scadute o una permanenza ancora da fatturare.

### Come leggere i dati finanziari

L'istantanea più affidabile si fa alla **stessa data di chiusura**: dopo la fatturazione, quando tutti i movimenti bancari fino a quella data sono stati registrati. Gli acquisti non ancora fatturati sono "in attesa" (futuro) e non fanno parte di questa istantanea.

| Indicatore | Cosa significa | Cosa verificare |
| --- | --- | --- |
| **Saldo bancario (ancora)** | Ultimo totale bancario registrato in Repanier alla data di chiusura. | Punto di riferimento bancario. Tutti i movimenti bancari devono essere registrati fino a questa data. |
| **Totale saldi membri** | Somma dei saldi di tutti i membri (escluso il gruppo). | Positivo = il gruppo deve questo importo al membro. Negativo = il membro deve questo importo al gruppo. |
| **Importo gruppo stimato (convenzione)** | Saldo bancario (ancora) − totale saldi membri. | Convenzione di riferimento del gruppo, se la stessa regola di chiusura è applicata in modo coerente. Non è un importo da distribuire automaticamente. |
| **Proiezione prudente dopo la fatturazione** | Importo gruppo stimato meno gli acquisti dei consumatori non ancora fatturati. | Riferimento prudente: tiene conto degli ordini già fatti ma non ancora fatturati. |

> **Importante:** usare sempre la stessa data di chiusura (dopo fatturazione, banca registrata). Tenere separati gli acquisti non fatturati. In caso di differenza, verificare banca, saldi membri e pagamenti produttori. Questo riferimento indica anche il margine del gruppo per le spese comuni (sito web, locale, imprevisti, eventi, ecc.) e si basa sulla fiducia del gruppo nel tesoriere e in Repanier (discarico).

### Avvisi e ordini

La dashboard mostra anche una sezione **Ordini**:

| Indicatore | Significato | Da verificare |
| --- | --- | --- |
| **Differenze di prezzo da convalidare** | Prodotti attivi il cui prezzo di catalogo differisce dall'ultimo prezzo fatturato. | Aprire l'elenco filtrato, verificare il prezzo e fare clic su **Applica** se il nuovo prezzo deve diventare il prezzo di catalogo. |
| **Prodotti mai venduti** | Prodotti attivi mai venduti in una permanenza inviata/fatturata/archiviata. | Verificare se devono restare nell'offerta, essere corretti o disattivati. |

## Configurazione

Menu: **Gestione > Parametri... > Configurazione**. È l'impostazione centrale del gruppo.

| Sezione | Cosa si imposta | Esempio concreto |
| --- | --- | --- |
| Generale | Nome del gruppo, email, etichetta visualizzata, sito di riferimento. | Nome: *GASAP di quartiere*; email: *<contact@gasap.be>*. |
| Modalità di funzionamento & funzioni progressive | Modalità contabile, gruppi, fatturazione per paniere, vuoti a rendere, preparazione mobile. | Attivare i vuoti a rendere se si gestiscono bottiglie restituibili. |
| Ordini e partecipazione | Visualizzazione anonima, chi è chi, partecipazione, chiusura automatica, promemoria, testo di registrazione. | Chiusura automatica martedì alle 20:00 con promemoria 24 h prima. |
| Quota associativa | Importo, durata, data di quota associativa obbligatoria. | 20 € per 12 mesi, obbligatoria dal 01/01/2027. |
| Pagamenti e fatturazione | Conto bancario, valuta, partita IVA. | IBAN del gruppo e valuta EUR. |
| Email apertura / ordine | Modelli di email inviati a soci, produttori e team. | Aggiungere "Riportate i vuoti a rendere" all'email di apertura. |

> **Quota associativa obbligatoria:** alla data scelta, durante la prima fatturazione pertinente, i soci attivi che devono la quota saranno fatturati anche se non hanno effettuato un ordine. Esempio: una quota annuale obbligatoria dal 01/01/2027 viene applicata alla prima fatturazione a partire da tale data.

## Parametri

Menu: **Gestione > Parametri...**. Questi elenchi strutturano il funzionamento quotidiano.

| Elemento | Utilità | Esempio |
| --- | --- | --- |
| Compiti | Ruoli di permanenza da distribuire tra i soci. | Accoglienza, preparazione, distribuzione, pulizia. |
| Etichette | Modalità di produzione o etichette visibili sui prodotti. | Biologico, locale, equo-solidale. |
| Reparti | Classificazione dei prodotti per facilitare ordine e preparazione. | Frutta e verdura, panetteria, drogheria secca. |
| Punti di consegna | Luoghi di ritiro/consegna o gruppi, secondo la configurazione. | Casa di quartiere, scuola, deposito del martedì. |
| Registro email | Storico tecnico delle email inviate da Repanier. | Verificare se l'email di apertura è stata inviata a un socio. |

## Team di gestione

Menu: **Gestione > Team di gestione**. Create gli account dei coordinatori, assegnate i diritti (amministratore di Repanier, responsabile dei pagamenti, responsabile delle offerte, responsabile del catalogo prodotti, altra responsabilità) e indicate chi può essere contattato. La modifica di questo elenco è riservata all'amministratore di Repanier.

> **Esempio:** creare un account "Cassa martedì" con accesso alla gestione ordini per la persona che accoglie i soci e registra i resi dei vuoti a rendere.

## Clienti e gruppi

Menu: **Gestione > Clienti** ed eventualmente **Gruppi**.

### Scheda socio

- **Identità e contatto**: nome, email, telefono, nome breve del paniere.
- **Accesso agli ordini**: attivare o disattivare la possibilità di ordinare.
- **Partecipazione**: monitoraggio di compiti/permanenze secondo la vostra organizzazione.
- **Saldo e quota associativa**: visibili a seconda della modalità contabile.

### Esempi

- **Nuovo socio:** creare la scheda, verificare l'email, definire il nome breve paniere, poi attivare l'ordine.
- **Socio inattivo:** disattivare l'ordine invece di eliminare la scheda, per conservare lo storico.
- **Gruppo:** usare un gruppo per una consegna comune o un ordine collettivo, con il punto di consegna appropriato.

### Gestione dei gruppi

I gruppi permettono di organizzare i soci che ordinano o si fanno consegnare insieme. A seconda della configurazione, un gruppo può anche essere collegato a un punto di consegna.

| Azione | Perché | Esempio |
| --- | --- | --- |
| Creare un gruppo | Riunire soci con un funzionamento comune. | Gruppo "Scuola del centro" per le famiglie che ritirano i panieri a scuola. |
| Attivare/disattivare un gruppo | Conservare lo storico interrompendo temporaneamente l'uso. | Disattivare un punto di ritiro non usato in estate. |
| Associare i soci | Associare i soci al gruppo di consegna/ordine corretto. | Marie e Paul fanno parte del gruppo "Casa di quartiere". |
| Definire responsabile / info consegna | Precisare chi riceve le informazioni e come è organizzata la consegna. | Il responsabile del gruppo riceve il riepilogo ordini del punto di ritiro. |

### Gestione dei punti di consegna

I punti di consegna si usano quando una permanenza funziona con luoghi di ritiro o consegna. Permettono di organizzare preparazione e distribuzione per luogo.

- **Attivare la funzione:** in *Configurazione*, attivare l'opzione gruppi/punti di consegna se la vostra organizzazione ne ha bisogno.
- **Creare o verificare i punti:** menu **Gestione > Parametri... > Punti di consegna**.
- **Collegare un gruppo se necessario:** un punto di consegna può essere associato a un gruppo per semplificare la gestione. Un punto collegato a un gruppo è riservato ai membri di quel gruppo.
- **Punto pubblico « À confirmer »:** quando una permanenza usa punti di consegna, Repanier garantisce che almeno un punto pubblico (senza gruppo) resti disponibile per i soci non appartenenti a un gruppo. Se non è presente alcun punto pubblico, « À confirmer » viene aggiunto automaticamente.
- **Usare nelle permanenze:** quando una permanenza usa punti di consegna, i soci scelgono il loro punto secondo le regole previste (nella schermata dell'ordine o in « Il mio paniere »).

> **Esempio:** il vostro gruppo distribuisce il martedì alla "Casa di quartiere" e il giovedì alla "Scuola". Create due punti di consegna. Nelle permanenze interessate, gli ordini sono preparati e seguiti per punto di consegna, evitando scambi di panieri.

## Passaporto Repanier

Il **Passaporto Repanier** permette a un socio della famiglia di siti Repanier di accedere più facilmente a un altro sito della stessa famiglia, senza dover ricreare tutto. È utile quando un socio partecipa a più gruppi che usano Repanier.

### A cosa serve?

- **Semplificare l'accesso:** un socio già noto sul suo sito di origine può usare il passaporto per accedere a un altro sito della famiglia.
- **Evitare doppie inserzioni:** il sito di origine può trasmettere le informazioni di profilo necessarie, secondo le regole del passaporto.
- **Facilitare l'accoglienza di soci di un altro gruppo:** un gruppo può accettare i soci che arrivano tramite passaporto.

### La scelta "Accetta i soci che arrivano con il passaporto Repanier"

Questa impostazione si trova nella scheda **Gruppo**. Determina se un gruppo accetta i soci che arrivano tramite Passaporto Repanier da un altro sito della famiglia.

| Scelta | Effetto | Esempio |
| --- | --- | --- |
| Opzione attivata | Il gruppo accetta i soci che arrivano tramite passaporto. Un socio riconosciuto dal passaporto può essere inserito in questo gruppo secondo la configurazione sito di origine/gruppo specchio. | Il gruppo "Soci GasAth" accetta soci provenienti da un altro sito Repanier della famiglia. |
| Opzione disattivata | Il gruppo non accetta automaticamente questi arrivi tramite passaporto. | Un gruppo interno o temporaneo non vuole ricevere soci tramite passaporto. |

### Impatto da prevedere

- **Accoglienza dei soci:** attivare l'opzione permette a un gruppo di essere punto d'ingresso per soci provenienti da un altro sito Repanier.
- **Organizzazione interna:** verificare che il gruppo scelto corrisponda al pubblico previsto.
- **Follow-up amministrativo:** come per ogni nuovo socio, verificare poi contatti, diritto di ordinare e assegnazione al gruppo/punto di consegna corretto.

### Come configurare

1. Andare in **Gestione > Gruppi** (se i gruppi sono attivati).
2. Aprire il gruppo che deve accogliere i soci tramite passaporto.
3. Spuntare **Accetta i soci che arrivano con il passaporto Repanier**.
4. Salvare.
5. Testare con un socio interessato: l'accesso tramite passaporto deve indirizzarlo al sito/gruppo previsto.

> **Esempio:** un socio del "Sito A" partecipa occasionalmente al "Sito B". Se il "Sito B" ha un gruppo specchio configurato per accettare soci tramite passaporto, il socio può accedere più facilmente ed essere associato al gruppo previsto, senza ricreare manualmente tutta la sua scheda.

> **Buon riflesso:** attivare questa opzione solo sui gruppi destinati a ricevere questi soci. Verificare poi diritti di ordine e informazioni di contatto al primo arrivo.

## Produttori

Menu: **Gestione > Produttori**. Ogni produttore raggruppa i suoi prodotti, le condizioni e le fatture.

| Campo / opzione | A cosa serve | Esempio |
| --- | --- | --- |
| Profilo e descrizione | Presentare il produttore ai soci. | "Frutteto — mele, succo e composte". |
| Attivo / inattivo | Nascondere un produttore che temporaneamente non consegna. | Disattivare l'orticoltore in inverno. |
| Fattura per paniere | Facilitare preparazione/fatturazione per socio per alcuni produttori. | Panetteria: preparare un sacchetto per socio invece che per prodotto. |
| Contatti | Contattare rapidamente il produttore in caso di aggiustamento. | Numero da chiamare se la quantità consegnata è diversa. |

## Prodotti e tipi di prodotto

Menu: **Gestione > Prodotti**. Il catalogo prodotti è la base delle offerte. In una permanenza, questi prodotti vengono poi proposti ai soci.

### Tipi di prodotto comuni

| Tipo | Quando usarlo | Esempio |
| --- | --- | --- |
| Pezzo / unità | Prodotto venduto per unità. | Una baguette, un vasetto di marmellata, un sapone. |
| Kg | Prodotto venduto a peso. | Patate a 2,80 €/kg, formaggio a peso. |
| Pezzo al kg | Venduto a pezzo ma fatturato secondo il peso reale. | Un pollo stimato 1,8 kg, fatturato al peso reale consegnato. |
| Litro | Prodotto venduto a volume. | Latte crudo a 1,60 €/L. |
| Pezzo visualizzato al kg / litro | Il prezzo è visualizzato al kg o litro, ma l'ordine è a pezzo. | Yogurt venduto a vasetto, prezzo visualizzato al kg per confronto. |
| Vuoto a rendere / reso | Imballaggio a rendere collegato a un produttore. | Vuoto bottiglia di vetro 0,50 €. |
| Quota associativa | Quota di adesione al gruppo. | Quota annuale 20 €. |
| Costo trasporto / servizio | Costo aggiunto all'ordine secondo la vostra organizzazione. | Contributo trasporto 1,00 € per consegna. |

### Punti pratici

- **Prezzo e stock modificabili in elenco:** nell'elenco prodotti, il prezzo produttore e lo stock si modificano direttamente nella riga (salvataggio automatico alla modifica). Nessun pulsante globale «Salva».
- **Differenza di prezzo fatturato:** se l'ultimo prezzo fatturato (permanenza inviata/fatturata/archiviata) è diverso dal prezzo di catalogo, l'elenco mostra la differenza e un pulsante **Applica** per aggiornare il catalogo. L'azione è esplicita e non modifica le offerte aperte.
- **Mai venduto:** l'indicazione «Mai venduto» appare quando il prodotto non è ancora stato venduto in una permanenza inviata/fatturata/archiviata.
- **Anteprima «Visto dai membri»:** nella scheda prodotto (blocco Prezzo e unità), un'anteprima mostra il nome del prodotto e le scelte di quantità viste dai membri. Si aggiorna automaticamente quando si modificano nome, prezzo, unità, min/passo, scorta, ecc. Per un deposito cauzionale, l'IVA non è applicabile (nascosta).
- **Visualizzazione elenco:** un selettore permette di scegliere il numero di prodotti per pagina (25/50/100/200).
- **Decimali:** le quantità consentite si adattano al tipo di prodotto. Esempio: un prodotto al kg può accettare 1,250 kg; un prodotto a pezzo si esprime in unità intere.
- **Prodotto inattivo:** disattivate un prodotto stagionale invece di eliminarlo.
- **Vuoto a rendere:** vedere la sezione dedicata qui sotto, perché il suo comportamento in cassa è specifico.

> **Esempio:** per mele vendute a peso, scegliere *Kg*, prezzo 2,80 €/kg, quantità minima 0,500 kg. Per una torta venduta a pezzo, scegliere *Pezzo*, prezzo 8,50 €, passo 1.

## Permanenze / offerte

Menu: **Gestione > Offerte in preparazione** e **Storico offerte**. Una permanenza è un periodo di ordine/distribuzione.

### Ciclo di vita

| Fase | Cosa succede | Esempio |
| --- | --- | --- |
| In preparazione | Creare la permanenza, scegliere produttori, prodotti, date e messaggi. | Preparare la distribuzione di martedì 12 maggio. |
| Aperta | I soci effettuano gli ordini. | Ordini aperti fino a domenica 20:00. |
| Chiusa / inviata | Ordini bloccati per la preparazione; si correggono le quantità reali. | L'orticoltore ha consegnato solo 8 insalate invece di 10. |
| Fatturata / archiviata | Le fatture vengono generate e la permanenza passa nello storico. | I saldi di soci e produttori vengono aggiornati. |

### Azioni frequenti

- **Duplicare un'offerta:** utile per riutilizzare la struttura da una settimana all'altra.
- **Aggiungere un imprevisto:** registrare in cassa un prodotto dimenticato o una vendita dell'ultimo minuto.
- **Segnare come non consegnato:** indica che un prodotto ordinato non è stato consegnato, mantenendo la traccia dell'ordine.

### Conferma dell'ordine

Quando il membro clicca « Conferma il mio paniere », Repanier registra una conferma con data e ora del paniere così com'era in quel momento (tecnicamente un « sigillo »: il termine è riservato alla documentazione, il membro parla di paniere confermato). È la prova consultabile in Repanier — non la mail. Le quantità confermate formano un minimo: finché gli ordini sono aperti, il membro può ancora aumentare le sue quantità, ma non più diminuirle.

Qualsiasi modifica del paniere da parte del membro (quantità, punto di ritiro, fascia oraria) annulla la conferma delle nuove quantità — le quantità confermate in precedenza restano riservate — e il membro deve confermare di nuovo. Alla riapertura degli ordini, le conferme esistenti vengono conservate e firmate nuovamente a nome del responsabile se il contenuto è cambiato. Nella schermata degli acquisti, ogni modifica di un responsabile riconvalida la conferma (sia in aumento che in diminuzione); la casella « Conferma questo paniere dopo il salvataggio » consente anche di forzare la convalida di un paniere non ancora confermato.

La prova si scarica ovunque appaia il badge « Paniere confermato il … »: pulsante « Scarica la mia conferma (Excel) » nella casella di conferma del membro e nel suo storico dei panieri (su un sito senza conferma obbligatoria, il pulsante si chiama « Scarica il mio paniere (Excel) »). Nell'amministrazione, lo stato di conferma e l'impronta del sigillo sono visibili nel percorso di navigazione della schermata degli acquisti; ogni conferma viene registrata (data e ora, autore, sigillo, contenuto confermato).

### Liste degli ordini (xlsx)

Alla chiusura degli ordini, Repanier genera una volta sola le liste degli ordini Excel (xlsx) della permanenza. Restano disponibili:

- tramite il pulsante «Accedi agli elenchi di preparazione per fare il mio compito» della mail di chiusura;
- nella pagina delle liste degli ordini della permanenza (`/repanier/permanence/<id>/exports/`), riservata ai membri con un compito in quella permanenza e al team di coordinamento;
- sotto il selettore di compito del membro, nella pagina dei compiti;
- dalla pagina di preparazione mobile, dopo la chiusura.

Il link di download è valido **30 giorni** e non richiede l'accesso. Se gli ordini vengono riaperti o la permanenza annullata, la lista memorizzata non viene più servita: viene rigenerata alla prossima chiusura.

### Reinvio manuale delle e-mail ai produttori

Alla chiusura, ogni produttore della permanenza riceve automaticamente un'e-mail con un **pulsante di download** del suo foglio d'ordine: niente più allegato (e-mail più leggere, migliore consegnabilità) e il documento scaricato è sempre aggiornato, rigenerato su richiesta. Se il servizio di invio e-mail è temporaneamente satura (quota del fornitore superata), le e-mail vengono conservate ma consegnate in ritardo. Per non aspettare:

1. Apra **Gestire → Rapporto / liste**, selezioni la permanenza (il pulsante « E-mail ai produttori » compare solo durante la chiusura — passo 2 — o una volta chiusi gli ordini), quindi sulla scheda **Ordini ai produttori** faccia clic su **E-mail ai produttori**: l'elenco delle e-mail di chiusura si apre, già filtrato su questa permanenza.
2. Ogni riga del produttore offre un **reinvio manuale**:
   - **Apri la casella**: il suo client di posta si apre con destinatario, oggetto e messaggio già redatti. Il testo spiega al produttore che l'e-mail gli viene inviata in anticipo e che potrebbe ricevere più tardi l'e-mail originale, identica, che potrà ignorare;
   - **Scarica il file xlsx**: il foglio d'ordine del produttore, rigenerato su richiesta. L'e-mail del produttore contiene già questo stesso pulsante; il link è valido 30 giorni.

Lo stato di ricezione di ogni e-mail (inviata, consegnata, errore…) è visibile nello stesso elenco.

### Tracciamento dei download dei produttori

Ogni download di un foglio d'ordine tramite il link firmato viene registrato:

- in **Offerte in preparazione**, accanto al nome di ogni produttore che ha già ritirato il suo documento compare un **punto verde** (passare sopra con il mouse per data e ora). Un punto assente individua i produttori da sollecitare: a questo serve il reinvio manuale qui sopra;
- nel **dashboard**, la scheda "Download dei fogli d'ordine" mostra, per giorno della settimana e fascia di 2 ore, il momento del primo download di ogni produttore (90 giorni scorrevoli). Un picco a tarda sera o nel fine settimana suggerisce di spostare l'ora di chiusura.

## Unire le permanenze

L'unione permette di integrare una permanenza sorgente in una permanenza di destinazione. Serve soprattutto a **raggruppare più offerte o consegne in un'unica permanenza di preparazione** prima della preparazione effettiva.

### Perché usarla?

- **Raggruppare ordini:** ad esempio due piccole permanenze o due consegne da preparare insieme.
- **Semplificare la preparazione:** una lista di preparazione, una cassa, una fatturazione.
- **Risparmiare tempo:** evitare di trattare due permanenze separate quando la distribuzione è comune.

### Come funziona?

1. Aprire la permanenza di destinazione in **Offerte in preparazione**.
2. Scegliere l'azione di unione e selezionare la permanenza sorgente.
3. Controllare il riepilogo visualizzato e confermare.

| Situazione | Risultato |
| --- | --- |
| Lo stesso prodotto esiste in entrambe le permanenze | Le quantità vengono sommate nella permanenza di destinazione. |
| Un prodotto esiste solo nella permanenza sorgente | Viene spostato nella permanenza di destinazione. |
| Entrambe le permanenze hanno ordini dei soci | Gli ordini vengono raggruppati nella destinazione. |

### Conseguenze importanti

- **La permanenza sorgente viene eliminata** dopo un'unione riuscita.
- **L'unione è pensata prima della preparazione effettiva.** Usarla con attenzione.
- **L'unione può essere bloccata** se i dati sono incompatibili: stati incompatibili, modalità di consegna diverse, permanenza già fatturata/archiviata, catena di pagamento divisa, conflitti di punti di consegna, ecc.
- **Controllare sempre la destinazione dopo l'unione:** produttori, prodotti, quantità, punti di consegna e totali.

> **Esempio:** avete creato per errore "Consegna formaggio martedì" e "Consegna verdura martedì". Potete unire la seconda nella prima prima della preparazione: ordini e quantità vengono raggruppati, poi gestite una sola permanenza.

## Preparazione e cassa

La cassa è lo schermo di lavoro per una permanenza chiusa. Qui il team registra ciò che è stato realmente consegnato, prepara la fatturazione e gestisce i vuoti a rendere.

### Prendere in mano la cassa: passo dopo passo

1. **Aprire la permanenza interessata.** Dallo storico o dalla cassa, selezionare la permanenza da trattare.
2. **Scegliere un produttore nel pannello sinistro.** Ogni scheda produttore mostra contatori utili (prodotti/soci e vuoti a rendere).
3. **Aprire la modalità giusta.** Cliccare *Prodotti* o *Soci* a seconda della visualizzazione, oppure *Vuoti* per i resi.
4. **Controllare le quantità.** Confrontare l'ordine e ciò che è stato realmente consegnato.
5. **Usare le azioni appropriate.**

 *Regolare*: correggere quantità o prezzo se necessario.

6. *Non consegnato*: prodotto non consegnato; la quantità fatturata diventa zero ma l'ordine resta visibile per tracciabilità.
7. *Non reso*: vuoto non reso; stessa logica di tracciabilità.
8. *Aggiungere imprevisto*: registrare un prodotto non previsto inizialmente.
9. **Controllare i totali.** Prima della fatturazione, verificare differenze, vuoti e commenti.

### Capire lo schermo

| Zona | Ruolo | Esempio |
| --- | --- | --- |
| Pannello sinistro | Elenco dei produttori da trattare, con contatori e pulsanti. | "Casaro — Prodotti (8) — Vuoti (2)". |
| Pannello destro | Dettaglio del produttore selezionato: prodotti, soci o vuoti. | Elenco dei soci che hanno ordinato pane per regolare le quantità. |
| Scorrimento indipendente | Mantiene visibile l'elenco produttori mentre si scorre il dettaglio. | Scorrere 20 righe prodotto senza perdere il produttore selezionato. |

> **Esempio completo:** alla distribuzione, il produttore "Ortolano" ha consegnato 9 mazzi di carote invece di 10. In cassa, aprire "Ortolano", cliccare *Prodotti*, regolare la quantità fatturata. Se un prodotto non è arrivato affatto, usare *Non consegnato*: il socio non sarà fatturato per quel prodotto, ma l'ordine originale resta visibile.

> **Modificare una quantità o un importo:** durante una regolazione, modificare la quantità ricalcola automaticamente l'importo (quantità × prezzo unitario). Per i prodotti a peso/volume (kg, L, pezzo al kg), modificare l'importo ricalcola anche la quantità. La regola del tre è disponibile solo quando c'è più di una riga e tutte le righe sono prodotti a peso/volume. Finché la regolazione non è salvata, viene mostrato un messaggio di avviso e il riquadro diventa giallo.

## Vuoti a rendere / resi

I vuoti a rendere permettono di gestire gli imballaggi restituibili (bottiglie, vasetti, casse...) durante la distribuzione. Un vuoto è collegato a un **produttore** e a un **valore del vuoto**.

### Come creare un vuoto

1. Creare un prodotto presso il produttore interessato.
2. Scegliere il tipo **Vuoto a rendere / reso**.
3. Inserire il valore del vuoto come importo positivo. Esempio: `0,50` € per una bottiglia.
4. Salvare. Questo prodotto sarà usato in cassa per registrare i resi.

### Come funzionano i resi in cassa

- Il reso si fa per **produttore**: non è collegato a un prodotto venduto specifico.
- La quantità resa si inserisce normalmente. Esempio: 2 bottiglie rese.
- L'importo del vuoto appare come **detrazione** sulla fattura del socio, così il rimborso è comprensibile.
- Se il vuoto non è stato reso, usare **Non reso**: la traccia resta, senza fatturare la detrazione.

### Esempi

| Situazione | Registrazione | Risultato |
| --- | --- | --- |
| Marie rende 2 bottiglie a 0,50 € | Cassa > produttore > Vuoti > bottiglia 0,50 € > quantità 2 | 1,00 € di detrazione sulla fattura di Marie. |
| Paul doveva rendere un vasetto ma non l'ha riportato | Usare *Non reso* | Nessuna detrazione, ma la situazione resta tracciata. |
| Un produttore non ha un prodotto vuoto nell'offerta | La cassa può aggiungere il produttore/vuoto necessario durante il trattamento | Il reso può essere registrato senza bloccare la distribuzione. |

> **Da ricordare:** i vuoti non sono prodotti ordinati come gli altri. Servono a registrare i resi e rendere chiara la fattura per il socio.

## Fatturazione e chiusura

La fatturazione trasforma la preparazione validata in fatture e movimenti contabili. Prima di fatturare, prendersi il tempo di controllare la cassa.

### Checklist prima della fatturazione

- Le quantità fatturate corrispondono alle consegne reali.
- I prodotti mancanti sono segnati come **Non consegnato**.
- I vuoti non resi sono segnati come **Non reso**.
- Gli imprevisti sono stati inseriti per il socio e produttore corretti.
- Eventuali quote associative sono corrette, anche in caso di quota obbligatoria.

> **Esempio:** se un socio ha ordinato 3 formaggi ma ne ha ricevuti solo 2, correggere la quantità fatturata prima della fatturazione. Altrimenti la fattura sarà errata e richiederà una regolarizzazione.

## Movimenti bancari

Menu: **Gestione > Movimenti bancari** (visibile a seconda della modalità contabile). Questa schermata serve a registrare pagamenti, rimborsi, correzioni e altri movimenti legati ai conti.

- **Pagamento di un socio:** registrare un versamento per aumentare il saldo.
- **Rimborso:** registrare un movimento in uscita con una nota chiara.
- **Controllo:** verificare che un pagamento ricevuto in banca corrisponda al socio interessato.

> **Esempio:** Marie versa 50 € sul conto del gruppo. Si registra il movimento affinché il suo saldo rifletta questo pagamento.

## Esportazioni

Menu: **Gestione > Esportazioni**. Le esportazioni forniscono file Excel per preparare, controllare, fatturare o analizzare l'attività. Le esportazioni disponibili dipendono dalla modalità contabile e dai filtri selezionati.

### Catalogo / Offerta

| Esportazione | A cosa serve | Esempio |
| --- | --- | --- |
| Tariffe clienti | Listino prezzi clienti per uno o più produttori, eventualmente limitato a una permanenza. | Inviare al coordinatore il listino del panettiere della settimana. |
| Offerta sulla schermata ordine | Esportazione dell'offerta come proposta per una permanenza. | Conservare una traccia Excel dell'offerta aperta ai soci. |

### Preparazione / Ordini

| Esportazione | A cosa serve | Esempio |
| --- | --- | --- |
| Ordini soci | Ordini per socio per una permanenza. | Stampare i panieri da preparare per la distribuzione. |
| Ordini produttori | Ordini per produttore per una permanenza. | Inviare all'orticoltore il riepilogo delle quantità ordinate. |
| Lista acquisti (permanenza) | Lista preparazione/acquisti modificabile in Excel, poi reimportabile prima della fatturazione. | Correggere in massa le quantità consegnate in Excel e reimportare il file. |

### Fatturazione / Contabilità

| Esportazione | A cosa serve | Esempio |
| --- | --- | --- |
| Rapporto socio | Storico completo di un socio: contatto, saldo, fatture contabilizzate, dettagli ed elementi in corso. | Rispondere a un socio che chiede il dettaglio del suo saldo. |
| Rapporto produttore | Storico completo di un produttore: contatto, saldo, fatture contabilizzate, vendite ed elementi in corso. | Verificare l'importo dovuto a un produttore nel periodo. |
| Rapporto contabile (permanenza) | Rapporto combinato per una permanenza fatturata: banca, fatture, stock se applicabile. | Controllare la chiusura contabile di una permanenza. |

### Analisi / Controllo

| Esportazione | A cosa serve | Esempio |
| --- | --- | --- |
| Acquisti per socio | Analisi acquisti per socio, con filtri anno/permanenza/produttore/gruppo/stato. | Vedere quanto un socio ha acquistato nell'anno. |
| Acquisti per produttore | Analisi acquisti per produttore, con gli stessi filtri. | Misurare il volume acquistato da un produttore in un trimestre. |
| Traccia preparazione | Eventi di preparazione e ricevute vuoti, utili per il controllo. | Ritrovare chi ha registrato un reso di vuoti o un aggiustamento. |

> **Consiglio:** iniziare selezionando una permanenza o un anno, poi affinare con i filtri. Le esportazioni indicano quali filtri sono presi in considerazione e quali ignorati.

## Email, modelli e registro

### Registro email: perché e a cosa serve?

Il **registro email** (Parametri > Registro email) conserva una traccia tecnica delle email inviate da Repanier. Serve a:

- **Verificare un invio:** sapere se un'email di apertura, ordine o promemoria è stata emessa.
- **Diagnosticare un problema:** quando un socio dice "non ho ricevuto nulla", il registro aiuta a verificare l'invio lato Repanier.
- **Conservare una traccia:** utile per il team di coordinamento, soprattutto in caso di cambio volontari.

> **Esempio:** un socio non ha ricevuto l'email di apertura. Controllate il registro email: se l'email è presente, il problema è probabilmente nella casella del socio (spam, indirizzo errato); se è assente, controllare configurazione o trigger di invio.

### Email di apertura: a chi viene inviata?

L'email di apertura di una permanence viene inviata ai soci **abbonati** che **possono ordinare**, che non rappresentano il gruppo d'acquisto, che superano il filtro «**lettori**» (almeno un'email di apertura aperta negli ultimi 180 giorni, oppure accesso negli ultimi 60 giorni, oppure iscrizione negli ultimi 90 giorni, oppure un compito sulla permanence, oppure un ordine su una di queste permanence) e che **non hanno alcun ordine su quella permanence successivo alla sua ultima apertura**: un socio che ha già ordinato ha già visto l'offerta attuale. In caso di riapertura, la «ultima apertura» viene riregistrata: gli acquirenti del ciclo precedente superano quindi il filtro (porta «ordine») e ricevono l'email per poter modificare il loro ordine; vengono esclusi solo gli ordini successivi alla riapertura.

Più permanenze aperte nello stesso slot (8:00 / 17:00) vengono **unite in un'unica email per socio** (un blocco per permanence). L'invio differito è gestito dall'attività pianificata `send_opening_mail_batch`.

> **Se un socio segnala di non ricevere più le aperture:** controlla prima il registro email, poi le vie d'uscita del socio (accesso recente, iscrizione recente, compito sulla permanence) **prima** di modificare il suo abbonamento alle email.

### Chiusura automatica degli ordini e promemoria

La chiusura automatica chiude gli ordini a una data/ora prevista, senza intervento manuale all'ultimo momento. Si configura in **Configurazione** (ora di chiusura automatica e ritardo promemoria).

| Impostazione | Effetto | Esempio |
| --- | --- | --- |
| Ora di chiusura automatica | La permanenza si chiude automaticamente all'ora prevista. | Chiusura martedì 20:00: dopo le 20:00 i soci non possono più ordinare. |
| Ore prima della chiusura per il promemoria | Repanier può inviare un promemoria prima della chiusura ai soci interessati. | Con 24 h, un promemoria è previsto il giorno prima per i soci che non hanno ancora ordinato. |

**Impatto sull'email di apertura:** quando chiusura automatica e promemoria sono attivi, l'email di apertura può includere la data di chiusura (`{{ closing_datetime }}`) e un link/pulsante promemoria (`{{ reminder_link }}`). Il socio può chiedere di essere avvisato.

**Impatto sull'email di promemoria:** il promemoria è pensato per essere utile senza essere invadente: viene inviato ai soci che non hanno ancora effettuato un ordine prima della chiusura. Un socio che ha già ordinato non ha bisogno di essere sollecitato. Questo evita email inutili e rende i promemoria più efficaci.

> **Esempio:** la permanenza chiude martedì 20:00, promemoria impostato 24 h prima. Lunedì 20:00, Repanier invia un promemoria ai soci che non hanno ancora ordinato. Marie, che ha già ordinato domenica, non riceve questo promemoria.

### Tag nei modelli email

I modelli email si configurano in **Configurazione**. I tag tra `{{ ... }}` vengono sostituiti automaticamente da Repanier al momento dell'invio. Potete inserirli nel testo per personalizzare il messaggio. Per casi avanzati, potete anche usare condizioni, ad esempio ` if payment_needed ... endif `.


<!-- email-tag-docs:begin -->
#### Email di apertura ordini

| Tag | Cosa mostra | Esempio d'uso |
| --- | --- | --- |
| `{{ permanence_link }}` | Link cliccabile alla permanenza / ordine. | "Gli ordini per {{ permanence_link }} sono aperti." |
| `{{ offer_description }}` | Descrizione/messaggio dell'offerta della permanenza. | Mostrare un messaggio speciale: "Attenzione, distribuzione rinviata." |
| `{{ offer_detail }}` | Dettaglio dei prodotti offerti. | Aggiungere l'elenco prodotti sotto il messaggio di apertura. |
| `{{ offer_recent_detail }}` | Nuovi prodotti o elementi recenti. | "Novità: {{ offer_recent_detail }}". |
| `{{ offer_producer }}` | Elenco dei produttori presenti nell'offerta. | "Questa settimana: {{ offer_producer }}." |
| `{{ closing_datetime }}` | Data e ora di chiusura automatica, se configurate. | "Ordinate entro {{ closing_datetime }}." |
| `{{ exports_link }}` | Pulsante per accedere agli elenchi di preparazione (xlsx). — obbligatoria: reinserita automaticamente se mancante | Accedi agli elenchi di preparazione: {{ exports_link }}. |
| `{{ reminder_link }}` | Link per attivare un promemoria, se la funzione è attiva. — obbligatoria: reinserita automaticamente se mancante | "Serve un promemoria? {{ reminder_link }}". |
| `{{ permanence_board_reminder }}` | Promemoria dei compiti/permanenze a cui il socio è iscritto. — obbligatoria: reinserita automaticamente se mancante | Mostrare automaticamente "Sei iscritto all'accoglienza". |
| `{{ signature }}` | Firma team/coordinatore configurata. — obbligatoria: reinserita automaticamente se mancante | Chiudere l'email con {{ signature }}. |

*Tag obbligatori: `{{ exports_link }}`, `{{ reminder_link }}`, `{{ permanence_board_reminder }}`, `{{ signature }}`.*

#### Email di ordine / annullamento ordine al socio

| Tag | Cosa mostra | Esempio d'uso |
| --- | --- | --- |
| `{{ name }}` | Nome del socio / nome lungo paniere. | "Ciao {{ name }}," |
| `{{ basket_name }}` | Nome breve paniere. | "Il tuo paniere {{ basket_name }} è registrato." |
| `{{ permanence_link }}` | Link alla permanenza interessata. | "Il tuo ordine per {{ permanence_link }}." |
| `{{ last_balance_link }}` | Link allo storico/saldo del socio. | "Vedi dettaglio: {{ last_balance_link }}." |
| `{{ order_amount }}` | Importo dell'ordine. | "Importo ordine: {{ order_amount }}." |
| `{{ delivery_point }}` | Punto di consegna, se utilizzato. | "Ritiro: {{ delivery_point }}." |
| `{{ signature }}` | Firma del team. — obbligatoria: reinserita automaticamente se mancante | Chiudere l'email con {{ signature }}. |

*Tag obbligatori: `{{ signature }}`.*

#### Email al produttore

| Tag | Cosa mostra | Esempio d'uso |
| --- | --- | --- |
| `{{ name }}` | Nome del produttore. | "Ciao {{ name }}," |
| `{{ permanence }}` | Nome della permanenza. | "Per {{ permanence }}..." |
| `{{ permanence_link }}` | Link cliccabile alla permanenza. | "Ordine per {{ permanence_link }}." |
| `{{ order_empty }}` | Vero se nessun ordine è stato effettuato per questo produttore. | Condizione: mostrare "Nessun ordine questa settimana" se vuoto. |
| `{{ duplicate }}` | Vero se l'ordine è fornito in duplicato (due copie). | Condizione: avvisare che è allegato un duplicato. |
| `{{ order_download_link }}` | Pulsante per scaricare il foglio d'ordine del produttore (xlsx). — obbligatoria: reinserita automaticamente se mancante | Scarica il tuo foglio d'ordine: {{ order_download_link }}. |
| `{{ signature }}` | Firma del team. — obbligatoria: reinserita automaticamente se mancante | Chiudere l'email con {{ signature }}. |

*Tag obbligatori: `{{ order_download_link }}`, `{{ signature }}`.*

#### Email al team di preparazione

| Tag | Cosa mostra | Esempio d'uso |
| --- | --- | --- |
| `{{ permanence_link }}` | Link alla permanenza interessata. | "Preparazione per {{ permanence_link }}." |
| `{{ board_composition }}` | Composizione del team iscritto. | "Team: {{ board_composition }}." |
| `{{ permanence_board_reminder }}` | Promemoria dei compiti/permanenze a cui il socio è iscritto. — obbligatoria: reinserita automaticamente se mancante | Mostrare automaticamente "Sei iscritto all'accoglienza". |
| `{{ signature }}` | Firma del team. — obbligatoria: reinserita automaticamente se mancante | Chiudere l'email con {{ signature }}. |

*Tag obbligatori: `{{ permanence_board_reminder }}`, `{{ signature }}`.*

**Alias deprecati**: `{{ long_basket_name }}` → `{{ name }}`, `{{ short_basket_name }}` → `{{ basket_name }}`, `{{ board_composition_and_description }}` → `{{ board_composition }}`, `{{ long_profile_name }}` → `{{ name }}`. continuano a funzionare e vengono riscritti nel tag canonico all'invio

**Tag rimossi**: `{{ last_balance }}`, `{{ on_hold_movement }}`, `{{ payment_needed }}`. ancora accettate nei modelli esistenti ma rese vuote; un avviso viene mostrato nell'anteprima admin
<!-- email-tag-docs:end -->

> **Buon riflesso:** dopo aver modificato un modello email, testare con un piccolo gruppo o una permanenza di prova prima di un invio reale.

## Sondaggi / decisioni

Menu: **Gestione > Sondaggi / Decisioni** (se attivato). Questo strumento permette di consultare i soci o di conservare una traccia formale di una decisione collettiva.

### A cosa serve?

- **Sondaggio:** raccogliere l'opinione dei soci prima di scegliere.
- **Decisione:** documentare una scelta validata dal gruppo.

### Esempi

| Esigenza | Uso | Risultato atteso |
| --- | --- | --- |
| Scegliere una nuova fascia oraria di distribuzione | Creare un sondaggio con più opzioni orarie. | Vedere rapidamente l'opzione preferita. |
| Validare un nuovo produttore | Creare un sondaggio o una decisione secondo la vostra governance. | Conservare una traccia chiara dell'opinione o della scelta del gruppo. |
| Decidere una quota associativa eccezionale | Documentare la decisione e le sue modalità. | I coordinatori sanno cosa è stato deciso e quando. |

## Consigli e buone pratiche

- **Prima dell'apertura:** controllare produttori, prodotti, prezzi, stock, date, punti di consegna e testo delle email.
- **Durante l'ordine:** evitare grandi cambiamenti strutturali; preferire un aggiustamento in cassa o un imprevisto.
- **Prima della fatturazione:** controllare non consegnati, vuoti, quote associative, imprevisti e totali.
- **Tracciabilità:** usare "Non consegnato" o "Non reso" invece di eliminare una riga; conserva lo storico di ciò che è stato ordinato.
- **Comunicazione:** testare i modelli email e consultare il registro email in caso di dubbio.
- **Esportazioni:** usarle come strumento di controllo prima della fatturazione, non solo dopo.

> **Avete bisogno di aiuto?** Cercate aiuto presso altri membri del vostro gruppo e fate raccomandazioni di miglioramento a Patrick Colmant ([<pcolmant@repanier.be>](mailto:<pcolmant@repanier.be>)).

# Repanier Beheerdersgids

Deze gids legt met praktische voorbeelden uit hoe je de Repanier-beheerinterface dagelijks gebruikt: de groep configureren, leden en producenten beheren, aanbiedingen voorbereiden, de kassa gebruiken, factureren, exporteren en communiceren.

## Repanier is bedoeld voor drie verschillende gebruiksscenario's

Vanaf het begin is Repanier ontworpen om zich aan te passen aan verschillende werkingswijzen. De keuze van de **boekhoudmodus** (Configuratie > Boekhoudmodus) bepaalt welke functies actief zijn: ledenbalansen, bankrekening, betalingen aan producenten, of gewoon bestellingen organiseren. Kies de modus die bij jouw werking past.

| Boekhoudmodus | Voor wie | Wat Repanier beheert | Concreet voorbeeld |
| --- | --- | --- | --- |
| **Aankoopgroep met gemeenschappelijke kas / bankrekening** Volledige boekhouding | Aankoopgroepen, GASAP's, voedselcoöperaties waar leden in een gemeenschappelijke kas betalen en de groep de producenten betaalt. | Ledenbalansen, bankbewegingen, betalingen aan producenten, facturen, lidgelden, statiegeld, boekhoudkundige exports. | *De buurt-GASAP*: leden storten 50 € vooraf op hun rekening. Elke week worden hun bestellingen van hun saldo afgetrokken. De coördinator registreert ontvangen overschrijvingen en betaalt producenten op basis van facturen die Repanier genereert. |
| **Producent in rechtstreekse verkoop** Geen centrale kas, betaling aan de producent | Producent, boerderij, bakkerij of ambachtsman die rechtstreeks aan klanten verkoopt, zonder gemeenschappelijke groepskas. | Catalogus, bestellingen, voorbereiding, totalen per bestelling; geen centrale bankrekening of lidbalans beheerd door de groep. De betaling wordt rechtstreeks door de producent geïnd. | *De Boomgaardhoeve*: klanten bestellen hun groentemanden online vóór donderdag. De producent bereidt de bestellingen voor en int bij levering (cash, QR, rechtstreekse overschrijving). Repanier dient om bestellingen te organiseren, niet om een gemeenschappelijke kas te beheren. |
| **Eenvoudige bestellingen zonder boekhoudkundige opvolging** Alleen bestelorganisatie | Groepen, scholen, verenigingen of collectieven die enkel bestellingen of lijsten willen organiseren, zonder financiële opvolging in Repanier. | Catalogus, aanbiedingen, bestellingen, voorbereidingslijsten, communicatie. Geen saldi, geen bankbewegingen, geen boekhoudkundige facturatie. | *De oudervereniging*: organiseert een groepsbestelling van fournituren of kaas. Deelnemers bestellen via Repanier, de organisator haalt de bestellijst op, betaalt de leverancier en regelt de betaling buiten Repanier. |

> **Goede reflex:** stel de boekhoudmodus in bij de opstart van de groep in **Beheren > Parameters... > Configuratie**. Dit beïnvloedt menu's, zichtbare velden en facturatiestromen. Bij twijfel: vraag advies voordat je van modus verandert op een bestaande groep.

## Inleiding

Repanier helpt een aankoopgroep bij het beheren van zijn werking: producentencatalogus, ledenbestellingen, voorbereiding, verdeling, statiegeld, facturatie en communicatie. De beheerinterface is bereikbaar via het menu **Beheren** in de Django CMS-werkbalk, zichtbaar voor geautoriseerde gebruikers.

> **Voorbeeld:** voor een verdeling bereidt het team de aanbieding voor, plaatsen leden bestellingen, en daarna gebruikt de kassa de werkelijk geleverde hoeveelheden om te corrigeren vóór facturatie.

## Toegang en rollen

De zichtbare acties hangen af van de rol van de ingelogde gebruiker (vinkjes in Beheren > Beheerteam). Rollen zijn op één persoon combineerbaar.

| Rol | Toegang |
| --- | --- |
| **Repanier-beheerder** | De hele Repanier-beheer, inclusief het beheerteam en de configuratie — behalve de duplicaatcontrole van producten en productaliassen (alleen Django-supergebruiker) en de bankrekening (zie hieronder). |
| **Betalingsbeheerder** | Facturatie, kassa, bankbewegingen, boekhoudexport, configuratie (behalve bankrekening). |
| **Aanbiedingsbeheerder** | Aanbiedingen voorbereiden, bestellingen opvolgen, kassa, duplicaatrapport, configuratie (behalve bankrekening). |
| **Productcatalogusbeheerder** | Alleen producenten, producten en hun labels (productiemodus, afdeling), plus het duplicaatrapport. |

Notities:

- Beheerteam: de lijst blijft leesbaar voor het hele beheerteam; alleen de Repanier-beheerder mag deze bewerken.
- Duplicaatcontrole van producten en productaliassen: alleen Django-supergebruiker (in ontwikkeling). Het rapport «duplicaten zoeken» blijft open voor alle bovenstaande rollen.
- Bankrekening: wordt alleen-lezen weergegeven in het configuratiescherm; in te stellen via REPANIER_SETTINGS_BANK_ACCOUNT in het .ini-bestand van de site, daarna herstart van de server.
- Alle leden van het beheerteam hebben außerdem toegang tot het CMS (pagina's, menu's en inhoud van de site): geen aparte webmasterrol nodig. De Django-supergebruiker heeft overal toegang toe.
## Dashboard

Het dashboard geeft een snel overzicht van de groep: prioritaire waarschuwingen, financiën, leden en groepsdynamiek. Elke kaart linkt naar een gerichte lijst of scherm.

> **Voorbeeld:** vóór een verdeling open je het dashboard om te zien of leden debet staan, lidgelden vervallen zijn of een permanence nog gefactureerd moet worden.

### Hoe de financiële cijfers lezen

De meest betrouwbare momentopname neem je op hetzelfde **afsluitmoment**: na facturatie, wanneer alle bankbewegingen tot die datum zijn ingevoerd. Nog niet gefactureerde aankopen zijn "in behandeling" (toekomst) en horen niet bij deze momentopname.

| Indicator | Wat het betekent | Waarop letten |
| --- | --- | --- |
| **Banksaldo (anker)** | Laatst in Repanier geregistreerde banktotaal op de afsluitdatum. | Bankreferentiepunt. Alle bankbewegingen moeten tot deze datum zijn ingevoerd. |
| **Totaal ledensaldo's** | Som van de saldo's van alle leden (zonder de groep). | Positief = de groep is dit bedrag aan het lid verschuldigd. Negatief = het lid is dit bedrag aan de groep verschuldigd. |
| **Geschat groepsbedrag (afspraak)** | Banksaldo (anker) − totaal ledensaldo's. | Referentieafspraak van de groep, bij consequente toepassing van dezelfde afsluitregel. Geen bedrag om automatisch te verdelen. |
| **Voorzichtige projectie na facturatie** | Geschat groepsbedrag min nog niet gefactureerde consumenten aankopen. | Voorzichtige referentie: houdt rekening met reeds geplaatste maar nog niet gefactureerde bestellingen. |

> **Belangrijk:** gebruik altijd hetzelfde afsluitmoment (na facturatie, bank ingevoerd). Houd niet-gefactureerde aankopen apart. Bij een verschil: controleer bank, ledensaldo's en producentenbetalingen. Dit referentiecijfer toont ook de marge van de groep voor gemeenschappelijke uitgaven (website, lokaal, onvoorziene kosten, evenementen, enz.) en steunt op het vertrouwen van de groep in de penningmeester en in Repanier (kwijting).

### Meldingen en bestellingen

Het dashboard toont ook een sectie **Bestellingen**:

| Indicator | Betekenis | Te controleren |
| --- | --- | --- |
| **Prijsverschillen te valideren** | Actieve producten waarvan de catalogusprijs verschilt van de laatst gefactureerde prijs. | Open de gefilterde lijst, controleer de prijs en klik op **Toepassen** als de nieuwe prijs de catalogusprijs moet worden. |
| **Nooit verkochte producten** | Actieve producten die nooit verkocht zijn in een verzonden/gefactureerde/gearchiveerde permanence. | Controleer of ze in het aanbod moeten blijven, gecorrigeerd of gedeactiveerd moeten worden. |

## Configuratie

Menu: **Beheren > Parameters... > Configuratie**. Dit is de centrale instelling van de groep.

### Belangrijkste secties

| Sectie | Wat je instelt | Concreet voorbeeld |
| --- | --- | --- |
| Algemeen | Groepsnaam, e-mail, weergegeven label, startsite. | Naam: *Buurt-GASAP*; e-mail: *<contact@gasap.be>*. |
| Werkingsmodus & progressieve opties | Boekhoudmodus, groepen, facturatie per mand, statiegeld, mobiele voorbereiding. | Statiegeld inschakelen als je retourflessen beheert. |
| Bestellingen en deelname | Anonieme weergave, wie is wie, deelname, automatische sluiting, herinnering, inschrijvingstekst. | Automatische sluiting dinsdag 20:00 met herinnering 24 u ervoor. |
| Lidgeld | Bedrag, duur, datum verplicht lidgeld. | €20 voor 12 maanden, verplicht vanaf 01/01/2027. |
| Betalingen en facturatie | Bankrekening, munt, btw-nummer. | IBAN van de groep en EUR. |
| Openings-/bestelmails | E-mailsjablonen naar leden, producenten en team. | "Breng je statiegeld terug mee" toevoegen aan de openingsmail. |

> **Verplicht lidgeld:** op de gekozen datum worden actieve leden die het lidgeld verschuldigd zijn bij de eerste relevante facturatie gefactureerd, zelfs als ze geen bestelling plaatsten. Voorbeeld: een jaarlijks lidgeld verplicht vanaf 01/01/2027 wordt toegepast bij de eerste facturatie vanaf die datum.

## Parameters

Menu: **Beheren > Parameters...**. Deze lijsten structureren de dagelijkse werking.

| Item | Nut | Voorbeeld |
| --- | --- | --- |
| Taken | Permanence-rollen te verdelen onder leden. | Onthaal, voorbereiding, verdeling, opruimen. |
| Labels | Productiewijzen of labels zichtbaar op producten. | Bio, lokaal, fair trade. |
| Rayons | Productclassificatie om bestellen en voorbereiden te vergemakkelijken. | Groenten & fruit, bakkerij, droge kruidenierswaren. |
| Leveringspunten | Afhaal-/leverplaatsen of groepen, volgens configuratie. | Buurtcentrum, school, dinsdagdepot. |
| E-maillogboek | Technische historiek van e-mails verzonden door Repanier. | Controleren of de openingsmail naar een lid is verzonden. |

## Beheerteam

Menu: **Beheren > Beheerteam**. Maak coördinatoraccounts aan, wijs rechten toe (Repanier-beheerder, betalingsbeheerder, offeringsbeheerder, productcatalogusbeheerder, andere verantwoordelijkheid) en geef aan wie contacteerbaar is. Het bewerken van deze lijst is voorbehouden aan de Repanier-beheerder.

> **Voorbeeld:** maak een account "Kassa dinsdag" met toegangsrechten voor bestelbeheer voor de persoon die leden ontvangt en statiegeldretouren encodeert.

## Klanten en groepen

Menu's: **Beheren > Klanten** en eventueel **Groepen**.

### Ledenfiche

- **Identiteit en contact**: naam, e-mail, telefoon, korte mandnaam.
- **Besteltoegang**: de mogelijkheid om te bestellen in- of uitschakelen.
- **Deelname**: opvolging van taken/permanences volgens je organisatie.
- **Saldo en lidgeld**: zichtbaar afhankelijk van de boekhoudmodus.

### Voorbeelden

- **Nieuw lid:** fiche aanmaken, e-mail controleren, korte mandnaam instellen, dan bestellen activeren.
- **Inactief lid:** bestellen uitschakelen in plaats van de fiche te verwijderen, om historiek te bewaren.
- **Groep:** gebruik een groep voor een gemeenschappelijke levering of collectieve bestelling, met het geschikte leveringspunt.

### Groepenbeheer

Groepen organiseren leden die samen bestellen of geleverd worden. Afhankelijk van de configuratie kan een groep ook aan een leveringspunt gekoppeld zijn.

| Actie | Waarom | Voorbeeld |
| --- | --- | --- |
| Een groep aanmaken | Leden met een gemeenschappelijke werking samenbrengen. | Groep "Schoolcentrum" voor gezinnen die manden op school afhalen. |
| Groep activeren/deactiveren | Historiek bewaren terwijl het gebruik tijdelijk stopt. | Een afhaalpunt deactiveren dat in de zomer niet gebruikt wordt. |
| Leden koppelen | Leden aan de juiste leverings-/bestelgroep koppelen. | Marie en Paul behoren tot de groep "Buurtcentrum". |
| Verantwoordelijke / leverinfo bepalen | Aangeven wie informatie ontvangt en hoe de levering georganiseerd is. | De groepsverantwoordelijke ontvangt het besteloverzicht van het afhaalpunt. |

### Beheer van leveringspunten

Leveringspunten worden gebruikt wanneer een permanence werkt met afhaal- of leverplaatsen. Ze helpen voorbereiding en verdeling per plaats te organiseren.

- **Functionaliteit inschakelen:** in *Configuratie*, activeer groepen/leveringspunten als je organisatie dit nodig heeft.
- **Punten aanmaken of controleren:** menu **Beheren > Parameters... > Leveringspunten**.
- **Indien nodig een groep koppelen:** een leveringspunt kan aan een groep gekoppeld worden om het beheer te vereenvoudigen. Een aan een groep gekoppeld leveringspunt is voorbehouden aan leden van die groep.
- **Publiek punt « À confirmer »:** wanneer een permanence leveringspunten gebruikt, zorgt Repanier ervoor dat er minstens één publiek leveringspunt (zonder groep) beschikbaar blijft voor leden buiten een groep. Als er geen publiek punt is, wordt het punt « À confirmer » automatisch toegevoegd.
- **Gebruiken in permanences:** wanneer een permanence leveringspunten gebruikt, kiezen leden hun punt volgens de voorziene regels (op het bestelscherm of in "Mijn mand").

> **Voorbeeld:** je groep verdeelt op dinsdag in het "Buurtcentrum" en donderdag op de "School". Je maakt twee leveringspunten aan. Voor de betrokken permanences worden bestellingen per leveringspunt voorbereid en opgevolgd, zodat manden niet door elkaar raken.

## Repanier-paspoort

Het **Repanier-paspoort** laat een lid van de Repanier-sitefamilie eenvoudiger aanmelden op een andere site van dezelfde familie, zonder alles opnieuw aan te maken. Handig wanneer een lid deelneemt aan meerdere groepen die Repanier gebruiken.

### Waarvoor dient het?

- **Toegang vereenvoudigen:** een lid dat al bekend is op zijn thuissite kan via het paspoort toegang krijgen tot een andere familiesite.
- **Dubbele invoer vermijden:** de thuissite kan de nodige profielinformatie doorgeven, volgens de paspoortregels.
- **Leden van een andere groep makkelijker verwelkomen:** een groep kan leden accepteren die via paspoort aankomen.

### De keuze "Accepteert leden die via het Repanier-paspoort aankomen"

Deze instelling staat op de fiche **Groep**. Ze bepaalt of een groep leden accepteert die via het Repanier-paspoort van een andere familiesite aankomen.

| Keuze | Effect | Voorbeeld |
| --- | --- | --- |
| Optie ingeschakeld | De groep accepteert leden die via paspoort aankomen. Een via paspoort herkend lid kan in deze groep geplaatst worden volgens de configuratie van thuissite/spiegelgroep. | De groep "GasAth-leden" accepteert leden van een andere Repanier-familiesite. |
| Optie uitgeschakeld | De groep accepteert deze paspoortaankomsten niet automatisch. | Een interne of tijdelijke groep wil geen leden via paspoort ontvangen. |

### Impact om te voorzien

- **Onthaal van leden:** inschakelen maakt van een groep een toegangspunt voor leden van een andere Repanier-site.
- **Interne organisatie:** controleer of de gekozen groep overeenkomt met het verwachte publiek.
- **Administratieve opvolging:** zoals bij elk nieuw lid, controleer nadien contactgegevens, bestelrecht en toewijzing aan de juiste groep/leveringspunt.

### Hoe configureren

1. Ga naar **Beheren > Groepen** (als groepen ingeschakeld zijn).
2. Open de groep die paspoortleden moet ontvangen.
3. Vink **Accepteert leden die via het Repanier-paspoort aankomen** aan.
4. Sla op.
5. Test met een betrokken lid: de paspoortaanmelding moet naar de verwachte site/groep leiden.

> **Voorbeeld:** een lid van "Site A" neemt af en toe deel aan "Site B". Als "Site B" een spiegelgroep heeft die paspoortleden accepteert, kan het lid eenvoudiger aanmelden en aan de verwachte groep gekoppeld worden, zonder zijn volledige dossier manueel opnieuw aan te maken.

> **Goede reflex:** activeer deze optie alleen op groepen die bedoeld zijn om deze leden te ontvangen. Controleer nadien bestelrechten en contactgegevens bij de eerste aankomst.

## Producenten

Menu: **Beheren > Producenten**. Elke producent groepeert zijn producten, voorwaarden en facturen.

| Veld / optie | Waarvoor | Voorbeeld |
| --- | --- | --- |
| Profiel en beschrijving | De producent voorstellen aan leden. | "Boomgaardhoeve — appels, sap en compote". |
| Actief / inactief | Een producent verbergen die tijdelijk niet levert. | De groenteteler deactiveren tijdens de winter. |
| Factuur per mand | Voorbereiding/facturatie per lid vergemakkelijken voor sommige producenten. | Bakkerij: één zak per lid voorbereiden in plaats van per product. |
| Contactgegevens | De producent snel contacteren bij een aanpassing. | Telefoonnummer om te bellen als de geleverde hoeveelheid afwijkt. |

## Producten en producttypes

Menu: **Beheren > Producten**. De productcatalogus is de basis voor aanbiedingen. In een permanence worden deze producten dan aan leden voorgesteld.

### Veelvoorkomende producttypes

| Type | Wanneer gebruiken | Voorbeeld |
| --- | --- | --- |
| Stuk | Product verkocht per eenheid. | Een stokbrood, een pot confituur, een zeep. |
| Kg | Product verkocht per gewicht. | Aardappelen aan €2,80/kg, kaas op gewicht. |
| Stuk per kg | Verkocht per stuk maar gefactureerd volgens werkelijk gewicht. | Een kip geschat op 1,8 kg, gefactureerd op werkelijk geleverd gewicht. |
| Liter | Product verkocht per volume. | Rauwe melk aan €1,60/L. |
| Stuk weergegeven per kg / liter | Prijs wordt per kg of liter getoond, maar bestelling gebeurt per stuk. | Yoghurt per pot verkocht, prijs per kg getoond ter vergelijking. |
| Statiegeld / retour | Retourverpakking gekoppeld aan een producent. | Glazen fles statiegeld €0,50. |
| Lidgeld | Lidgeld van de groep. | Jaarlijks lidgeld €20. |
| Transport- / servicekost | Kost toegevoegd aan de bestelling volgens je organisatie. | Transportbijdrage €1,00 per levering. |

### Praktische punten

- **Prijs en voorraad bewerkbaar in lijst:** in de productlijst kunnen producentenprijs en voorraad rechtstreeks in de rij worden aangepast (automatisch opgeslagen bij wijziging). Geen globale knop "Opslaan".
- **Verschil met gefactureerde prijs:** als de laatst gefactureerde prijs (verzonden/gefactureerde/gearchiveerde permanence) verschilt van de catalogusprijs, toont de lijst het verschil en een knop **Toepassen** om de catalogus bij te werken. Deze actie is expliciet en wijzigt open offertes niet.
- **Nooit verkocht:** de vermelding "Nooit verkocht" verschijnt wanneer het product nog niet is verkocht in een verzonden/gefactureerde/gearchiveerde permanence.
- **Voorbeeld "Zichtbaar voor leden":** in het productformulier (blok Prijs en eenheid) toont een voorbeeld de productnaam en de hoeveelheidskeuzes die leden zien. Het wordt automatisch bijgewerkt wanneer u naam, prijs, eenheid, min/stap, voorraad enz. wijzigt. Voor leeggoed is btw niet van toepassing (verborgen).
- **Lijstweergave:** een selector laat toe het aantal producten per pagina te kiezen (25/50/100/200).
- **Decimalen:** toegestane hoeveelheden passen zich aan het producttype aan. Voorbeeld: een kg-product kan 1,250 kg accepteren; een stuk-product wordt in hele eenheden uitgedrukt.
- **Inactief product:** deactiveer een seizoensproduct in plaats van het te verwijderen.
- **Statiegeld:** zie de speciale sectie hieronder, want het gedrag in de kassa is specifiek.

> **Voorbeeld:** voor appels per gewicht, kies *Kg*, prijs €2,80/kg, minimumhoeveelheid 0,500 kg. Voor een taart per stuk, kies *Stuk*, prijs €8,50, stap van 1.

## Permanences / aanbiedingen

Menu's: **Beheren > Aanbiedingen in voorbereiding** en **Historiek van aanbiedingen**. Een permanence is een bestel-/verdeelperiode.

### Levenscyclus

| Fase | Wat gebeurt er | Voorbeeld |
| --- | --- | --- |
| In voorbereiding | Permanence aanmaken, producenten, producten, data en berichten kiezen. | Verdeling van dinsdag 12 mei voorbereiden. |
| Open | Leden plaatsen bestellingen. | Bestellingen open tot zondag 20:00. |
| Gesloten / verzonden | Bestellingen bevroren voor voorbereiding; werkelijke hoeveelheden worden aangepast. | De groenteteler leverde slechts 8 sla's in plaats van 10. |
| Gefactureerd / gearchiveerd | Facturen worden gegenereerd en de permanence gaat naar historiek. | Saldi van leden en producenten worden bijgewerkt. |

### Veelvoorkomende acties

- **Aanbieding dupliceren:** handig om de structuur van week tot week te hergebruiken.
- **Onvoorzien product toevoegen:** een vergeten product of last-minute verkoop in de kassa encoderen.
- **Niet geleverd markeren:** geeft aan dat een besteld product niet geleverd werd, terwijl de bestelspoor behouden blijft.

### Bevestiging van de bestelling

Wanneer het lid op « Mijn mandje bevestigen » klikt, registreert Repanier een bevestiging met tijdstempel van de mand zoals die op dat moment was (technisch een « zegel »: die term is voorbehouden aan de documentatie, het lid spreekt over een bevestigde mand). Dat is het bewijs dat in Repanier raadpleegbaar is — niet de e-mail. De bevestigde hoeveelheden vormen een ondergrens: zolang de bestellingen open zijn, kan het lid zijn hoeveelheden nog verhogen, maar niet meer verlagen.

Een wijziging van de mand door het lid (hoeveelheden, afhaallocatie, tijdslot) maakt de bevestiging van de nieuwe hoeveelheden ongedaan — de eerder bevestigde hoeveelheden blijven gereserveerd — en het lid moet opnieuw bevestigen. Bij de heropening van de bestellingen blijven de bestaande bevestigingen behouden en worden ze opnieuw ondertekend in naam van de verantwoordelijke als de inhoud gewijzigd is. In het aankoopscherm bevestigt elke wijziging van een verantwoordelijke de bevestiging opnieuw (zowel omhoog als omlaag); het vinkje « Dit mandje bevestigen na het opslaan » maakt het ook mogelijk om een nog niet bevestigde mand af te dwingen.

Het bewijs kan overal gedownload worden waar het merkteken « Mand bevestigd op … » verschijnt: knop « Mijn bevestiging downloaden (Excel) » in de bevestigingsbox van het lid en in zijn bestellingshistoriek (op een site zonder verplichte bevestiging heet de knop « Mijn mandje downloaden (Excel) »). In de admin zijn de bevestigingsstatus en de vingerafdruk van het zegel zichtbaar in het kruimelpad van het aankoopscherm; elke bevestiging wordt gelogd (tijdstip, auteur, zegel, bevestigde inhoud).

### Bestellijsten (xlsx)

Bij het afsluiten van de bestellingen genereert Repanier één keer de Excel-bestellijsten (xlsx) van de permanentie. Ze blijven beschikbaar:

- via de knop « Toegang tot de voorbereidingslijsten om mijn taak te doen » in de afsluitmail;
- op de bestellijstpagina van de permanentie (`/repanier/permanence/<id>/exports/`), voorbehouden aan leden met een taak op die permanentie en aan de coördinatie;
- onder de taakselector van het lid, op de takenpagina;
- vanuit de mobiele voorbereidingspagina, na de afsluiting.

De downloadlink is **30 dagen** geldig en vraagt geen aanmelding. Als de bestellingen heropend worden of de permanentie geannuleerd is, wordt de opgeslagen lijst niet meer aangeboden: ze wordt opnieuw gegenereerd bij de volgende afsluiting.

### Mails aan de producenten handmatig opnieuw versturen

Bij de afsluiting ontvangt elke producent van de permanentie automatisch een mail met een **downloadknop** voor zijn bestelfiche: geen bijlage meer (lichtere mails, betere aflevering), en het gedownloade document is altijd up-to-date, opnieuw gegenereerd op vraag. Als de maildienst tijdelijk verzadigd is (quotum van de provider overschreden), worden de mails bewaard maar met vertraging geleverd. Om niet te wachten:

1. Open **Beheren → Rapport / lijsten**, selecteer de permanentie (de knop « Mails aan de producenten » verschijnt enkel tijdens de afsluiting — stap 2 — of eens de bestellingen afgesloten zijn), klik op de kaart **Bestellingen producenten** op **Mails aan de producenten**: de lijst van afsluitmails opent, al gefilterd op deze permanentie.
2. Elke producentregel biedt een **Handmatige herzending** aan:
   - **Open mijn postvak**: uw mailprogramma opent met ontvanger, onderwerp en bericht al geschreven. De tekst legt aan de producent uit dat de mail vooraf wordt toegezonden en dat hij later mogelijk het oorspronkelijke, identieke bericht ontvangt, dat hij kan negeren;
   - **Het xlsx-bestand downloaden**: de bestelfiche van de producent, opnieuw gegenereerd op vraag. De mail van de producent bevat deze zelfde knop al; de link is 30 dagen geldig.

De ontvangststatus van elke mail (verzonden, geleverd, fout...) is zichtbaar in dezelfde lijst.

### Opvolging van de downloads door producenten

Elke download van een bestelfiche via de getekende link wordt geregistreerd:

- in **Aanbiedingen in voorbereiding** verschijnt een **groene stip** naast de naam van elke producent die zijn document al heeft opgehaald (houd de muis erop voor datum en uur). Een ontbrekende stip wijst de producenten aan die u moeten opvolgen: daarvoor is de handmatige herzending hierboven;
- in het **dashboard** toont de kaart "Downloads van bestelbonnen" per weekdag en per tijdslot van 2 uur het moment van de eerste download van elke producent (rol van 90 dagen). Een piek laat op de avond of in het weekend suggereert om het afsluituur te verplaatsen.

## Permanences samenvoegen

Samenvoegen laat toe een bron-permanence in een doel-permanence op te nemen. Dit dient vooral om **meerdere aanbiedingen of leveringen te groeperen in één voorbereidingspermanence** vóór de effectieve voorbereiding.

### Waarom gebruiken?

- **Bestellingen groeperen:** bijvoorbeeld twee kleine permanences of twee leveringen samen voorbereiden.
- **Voorbereiding vereenvoudigen:** één voorbereidingslijst, één kassa, één facturatie.
- **Tijd winnen:** vermijd twee afzonderlijke permanences te verwerken wanneer de verdeling gemeenschappelijk is.

### Hoe werkt het?

1. Open de doel-permanence in **Aanbiedingen in voorbereiding**.
2. Kies de samenvoegactie en selecteer de bron-permanence.
3. Controleer de samenvatting en bevestig.

| Situatie | Resultaat |
| --- | --- |
| Hetzelfde product bestaat in beide permanences | Hoeveelheden worden opgeteld in de doel-permanence. |
| Een product bestaat alleen in de bron-permanence | Het wordt verplaatst naar de doel-permanence. |
| Beide permanences hebben ledenbestellingen | Bestellingen worden gegroepeerd in de doel-permanence. |

### Belangrijke gevolgen

- **De bron-permanence wordt verwijderd** na een succesvolle samenvoeging.
- **De samenvoeging is bedoeld vóór de effectieve voorbereiding.** Gebruik ze voorzichtig.
- **De samenvoeging kan geblokkeerd worden** bij incompatibele gegevens: incompatibele statussen, verschillende leveringsmodi, reeds gefactureerde/gearchiveerde permanence, gesplitste betalingsketen, conflicten van leveringspunt, enz.
- **Controleer altijd de doel-permanence na samenvoeging:** producenten, producten, hoeveelheden, leveringspunten en totalen.

> **Voorbeeld:** je maakte per vergissing "Kaaslevering dinsdag" en "Groentenlevering dinsdag" aan. Je kan de tweede in de eerste samenvoegen vóór voorbereiding: bestellingen en hoeveelheden worden gegroepeerd, en je beheert nog maar één permanence.

## Voorbereiding en kassa

De kassa is het werkscherm voor een gesloten permanence. Hier encodeert het team wat werkelijk geleverd werd, bereidt de facturatie voor en beheert statiegeld.

### De kassa leren gebruiken: stap voor stap

1. **Open de betrokken permanence.** Vanuit historiek of kassa, selecteer de te verwerken permanence.
2. **Kies een producent in het linkerpaneel.** Elke producentkaart toont nuttige tellers (producten/leden en statiegeld).
3. **Open de juiste modus.** Klik op *Producten* of *Leden* afhankelijk van de weergave, of op *Statiegeld* voor retouren.
4. **Controleer hoeveelheden.** Vergelijk bestelling en wat werkelijk geleverd werd.
5. **Gebruik de geschikte acties.**

 *Aanpassen*: hoeveelheid of prijs corrigeren indien nodig.

6. *Niet geleverd*: product niet geleverd; gefactureerde hoeveelheid wordt nul maar de bestelling blijft zichtbaar voor traceerbaarheid.
7. *Niet teruggebracht*: statiegeld niet teruggebracht; dezelfde traceerbaarheidslogica.
8. *Onvoorzien toevoegen*: een niet voorzien product encoderen.
9. **Controleer totalen.** Voor facturatie: controleer verschillen, statiegeld en opmerkingen.

### Het scherm begrijpen

| Zone | Rol | Voorbeeld |
| --- | --- | --- |
| Linkerpaneel | Lijst van te verwerken producenten, met tellers en knoppen. | "Kaasmaker — Producten (8) — Statiegeld (2)". |
| Rechterpaneel | Detail van de geselecteerde producent: producten, leden of statiegeld. | Lijst van leden die brood bestelden om hoeveelheden aan te passen. |
| Onafhankelijk scrollen | Houdt de producentenlijst zichtbaar terwijl je door het detail scrolt. | 20 productlijnen doorlopen zonder de geselecteerde producent te verliezen. |

> **Volledig voorbeeld:** bij de verdeling leverde producent "Groenteteler" 9 bosjes wortelen in plaats van 10. In de kassa open je "Groenteteler", klik je op *Producten* en pas je de gefactureerde hoeveelheid aan. Als een product helemaal niet aankwam, gebruik je *Niet geleverd*: het lid wordt er niet voor gefactureerd, maar de oorspronkelijke bestelling blijft zichtbaar.

> **Hoeveelheid of bedrag wijzigen:** bij een aanpassing herberekent een wijziging van de hoeveelheid automatisch het bedrag (hoeveelheid × eenheidsprijs). Voor producten per gewicht/volume (kg, l, stuk per kg) herberekent een wijziging van het bedrag ook de hoeveelheid. De regel van drie is alleen beschikbaar wanneer er meer dan één lijn is en alle lijnen producten per gewicht/volume zijn. Zolang de aanpassing niet is opgeslagen, verschijnt een waarschuwing en krijgt het kader een gele rand.

## Statiegeld / retouren

Statiegeld laat toe retourverpakkingen (flessen, potten, kratten...) te beheren tijdens de verdeling. Een statiegeld is gekoppeld aan een **producent** en een **statiegeldwaarde**.

### Een statiegeld aanmaken

1. Maak een product aan bij de betrokken producent.
2. Kies het type **Statiegeld / retour**.
3. Voer de statiegeldwaarde in als positief bedrag. Voorbeeld: `0,50` € voor een fles.
4. Sla op. Dit product wordt in de kassa gebruikt om retouren te encoderen.

### Hoe retouren werken in de kassa

- De retour gebeurt per **producent**: ze wordt niet gekoppeld aan een specifiek verkocht product.
- De geretourneerde hoeveelheid wordt normaal ingevoerd. Voorbeeld: 2 flessen teruggebracht.
- Het statiegeldbedrag verschijnt als **aftrek** op de factuur van het lid, zodat de terugbetaling duidelijk is.
- Als het statiegeld niet werd teruggebracht, gebruik **Niet teruggebracht**: de spoor blijft behouden, zonder de aftrek te factureren.

### Voorbeelden

| Situatie | Encodering | Resultaat |
| --- | --- | --- |
| Marie brengt 2 flessen van €0,50 terug | Kassa > producent > Statiegeld > fles €0,50 > hoeveelheid 2 | €1,00 aftrek op de factuur van Marie. |
| Paul moest een pot terugbrengen maar deed het niet | Gebruik *Niet teruggebracht* | Geen aftrek, maar de situatie blijft getraceerd. |
| Een producent heeft geen statiegeldproduct in de aanbieding | De kassa kan de nodige producent/statiegeld tijdens de verwerking toevoegen | De retour kan geëncodeerd worden zonder de verdeling te blokkeren. |

> **Onthoud:** statiegeld zijn geen producten die besteld worden zoals andere. Ze dienen om retouren te registreren en de factuur duidelijk te maken voor het lid.

## Facturatie en afsluiting

Facturatie zet de gevalideerde voorbereiding om in facturen en boekhoudbewegingen. Neem voor de facturatie de tijd om de kassa te controleren.

### Checklist vóór facturatie

- Gefactureerde hoeveelheden komen overeen met werkelijke leveringen.
- Ontbrekende producten zijn gemarkeerd als **Niet geleverd**.
- Niet teruggebracht statiegeld is gemarkeerd als **Niet teruggebracht**.
- Onvoorziene items zijn bij het juiste lid en de juiste producent ingevoerd.
- Eventuele lidgelden zijn correct, ook bij verplicht lidgeld.

> **Voorbeeld:** als een lid 3 kazen bestelde maar er slechts 2 ontving, corrigeer de gefactureerde hoeveelheid vóór facturatie. Anders is de factuur fout en is een regularisatie nodig.

## Bankbewegingen

Menu: **Beheren > Bankbewegingen** (zichtbaar volgens boekhoudmodus). Dit scherm dient om betalingen, terugbetalingen, correcties en andere rekeningbewegingen te registreren.

- **Betaling van een lid:** een storting registreren om het saldo te verhogen.
- **Terugbetaling:** een uitgaande beweging registreren met een duidelijke nota.
- **Controle:** controleren of een ontvangen betaling in de bank overeenkomt met het betrokken lid.

> **Voorbeeld:** Marie stort €50 op de groepsrekening. Je registreert de beweging zodat haar saldo deze betaling weerspiegelt.

## Exports

Menu: **Beheren > Exports**. Exports leveren Excel-bestanden om activiteit voor te bereiden, te controleren, te factureren of te analyseren. Beschikbare exports hangen af van boekhoudmodus en gekozen filters.

### Catalogus / Aanbieding

| Export | Waarvoor | Voorbeeld |
| --- | --- | --- |
| Klantentarieven | Prijslijst klanten voor één of meerdere producenten, eventueel beperkt tot een permanence. | De coördinator de prijslijst van de bakker voor de week sturen. |
| Aanbieding op bestelscherm | Export van de aanbieding zoals voorgesteld voor een permanence. | Een Excel-spoor bewaren van de aan leden geopende aanbieding. |

### Voorbereiding / Bestellingen

| Export | Waarvoor | Voorbeeld |
| --- | --- | --- |
| Ledenbestellingen | Bestellingen per lid voor een permanence. | Manden afdrukken om voor te bereiden voor de verdeling. |
| Producentenbestellingen | Bestellingen per producent voor een permanence. | De groenteteler het overzicht van bestelde hoeveelheden sturen. |
| Aankooplijst (permanence) | Voorbereidings-/aankooplijst bewerkbaar in Excel, daarna opnieuw importeerbaar vóór facturatie. | Geleverde hoeveelheden massaal in Excel corrigeren en het bestand opnieuw importeren. |

### Facturatie / Boekhouding

| Export | Waarvoor | Voorbeeld |
| --- | --- | --- |
| Ledenrapport | Volledige historiek van één lid: contact, saldo, geboekte facturen, details en lopende elementen. | Een lid antwoorden dat detail van zijn saldo vraagt. |
| Producentenrapport | Volledige historiek van één producent: contact, saldo, geboekte facturen, verkopen en lopende elementen. | Het bedrag verschuldigd aan een producent over de periode controleren. |
| Boekhoudrapport (permanence) | Gecombineerd rapport voor een gefactureerde permanence: bank, facturen, voorraad indien van toepassing. | De boekhoudkundige afsluiting van een permanence controleren. |

### Analyse / Controle

| Export | Waarvoor | Voorbeeld |
| --- | --- | --- |
| Aankopen per lid | Aankoopanalyse per lid, met filters jaar/permanence/producent/groep/status. | Zien hoeveel een lid over het jaar kocht. |
| Aankopen per producent | Aankoopanalyse per producent, met dezelfde filters. | Volume gekocht bij een producent over een kwartaal meten. |
| Voorbereidingsspoor | Voorbereidingsgebeurtenissen en statiegeldbewijzen, nuttig voor controle. | Terugvinden wie een statiegeldretour of aanpassing encodeerde. |

> **Tip:** begin met een permanence of jaar te selecteren en verfijn dan met filters. Exports geven aan welke filters in aanmerking genomen worden en welke genegeerd.

## E-mails, sjablonen en logboek

### E-maillogboek: waarom en waarvoor?

Het **e-maillogboek** (Parameters > E-maillogboek) houdt een technische spoor bij van e-mails verzonden door Repanier. Het dient om:

- **Een verzending te controleren:** weten of een openings-, bestel- of herinneringsmail werd uitgegeven.
- **Een probleem te diagnosticeren:** wanneer een lid zegt "ik heb niets ontvangen", helpt het logboek de verzending aan Repanier-zijde te controleren.
- **Een spoor te bewaren:** nuttig voor het coördinatieteam, vooral bij wissel van vrijwilligers.

> **Voorbeeld:** een lid ontving de openingsmail niet. Je controleert het e-maillogboek: als de e-mail aanwezig is, ligt het probleem waarschijnlijk bij de mailbox van het lid (spam, verkeerd adres); als hij afwezig is, controleer configuratie of verzendtrigger.

### Openingsmail: wie ontvangt ze?

De openingsmail van een permanentie wordt gestuurd naar **geabonneerde** leden die **mogen bestellen**, die de aankoopgroep niet vertegenwoordigen, die door het «**lezers**»-filter geraken (minstens één openingsmail geopend in de laatste 180 dagen, of login in de laatste 60 dagen, of lid geworden in de laatste 90 dagen, of een taak bij de permanentie, of een bestelling op een van deze permanenties) en die **geen bestelling op die permanentie na de laatste opening** hebben: een lid dat al bestelde, zag het huidige aanbod al. Bij een heropening wordt de «laatste opening» opnieuw gestempeld: kopers uit de vorige cyclus geraken daarom door het filter (bestellingspoort) en ontvangen de mail om hun bestelling te kunnen wijzigen; alleen bestellingen na de heropening worden uitgesloten.

Meerdere permanenties die in hetzelfde venster (8:00 / 17:00) geopend worden, worden **samengevoegd tot één mail per lid** (één blok per permanentie). De uitgestelde verzending regelt de geplande taak `send_opening_mail_batch`.

> **Melding van een lid („ik ontvang de openingsmails niet meer“):** controleer eerst het e-maillogboek, dan de uitzonderingen van het lid (recente login, recent lidmaatschap, taak bij de permanentie) **vóór** u het mailabonnement wijzigt.

### Automatische sluiting van bestellingen en herinnering

Automatische sluiting sluit bestellingen op een geplande datum/tijd, zonder manuele tussenkomst op het laatste moment. Ze wordt geconfigureerd in **Configuratie** (automatische sluitingstijd en herinneringsvertraging).

| Instelling | Effect | Voorbeeld |
| --- | --- | --- |
| Automatische sluitingstijd | De permanence sluit automatisch op het geplande uur. | Sluiting dinsdag 20:00: na 20:00 kunnen leden niet meer bestellen. |
| Uren voor sluiting voor herinnering | Repanier kan vóór de sluiting een herinnering sturen naar betrokken leden. | Met 24 u is een herinnering gepland de dag ervoor voor leden die nog niet besteld hebben. |

**Impact op openingsmail:** wanneer automatische sluiting en herinnering actief zijn, kan de openingsmail de sluitingsdatum (`{{ closing_datetime }}`) en een herinneringslink/-knop (`{{ reminder_link }}`) bevatten. Het lid kan vragen herinnerd te worden.

**Impact op herinneringsmail:** de herinnering is nuttig maar niet opdringerig: ze wordt gestuurd naar leden die nog geen bestelling plaatsten vóór de sluiting. Een lid dat al besteld heeft, hoeft niet herinnerd te worden. Dit vermijdt onnodige e-mails en maakt herinneringen effectiever.

> **Voorbeeld:** permanence sluit dinsdag 20:00, herinnering ingesteld 24 u ervoor. Maandag 20:00 stuurt Repanier een herinnering naar leden die nog niet besteld hebben. Marie, die zondag al besteld heeft, ontvangt deze herinnering niet.

### Tags in e-mailsjablonen

E-mailsjablonen worden geconfigureerd in **Configuratie**. Tags tussen `{{ ... }}` worden automatisch door Repanier vervangen bij verzending. Je kan ze in de tekst plaatsen om het bericht te personaliseren. Voor gevorderde gevallen kan je ook voorwaarden gebruiken, bijvoorbeeld ` if payment_needed ... endif `.


<!-- email-tag-docs:begin -->
#### Openingsmail van bestellingen

| Tag | Wat het toont | Gebruiksvoorbeeld |
| --- | --- | --- |
| `{{ permanence_link }}` | Klikbare link naar de permanence / bestelling. | "Bestellingen voor {{ permanence_link }} zijn open." |
| `{{ offer_description }}` | Beschrijving/bericht van de aanbieding. | Een speciaal bericht tonen: "Opgelet, verdeling uitgesteld." |
| `{{ offer_detail }}` | Detail van aangeboden producten. | De productlijst onder het openingsbericht toevoegen. |
| `{{ offer_recent_detail }}` | Nieuwe producten of recente items. | "Nieuw: {{ offer_recent_detail }}". |
| `{{ offer_producer }}` | Lijst van producenten in de aanbieding. | "Deze week: {{ offer_producer }}." |
| `{{ closing_datetime }}` | Automatische sluitingsdatum en -tijd, indien geconfigureerd. | "Bestel vóór {{ closing_datetime }}." |
| `{{ exports_link }}` | Knop voor toegang tot de voorbereidingslijsten (xlsx). — vereist: wordt automatisch opnieuw ingevoegd als deze ontbreekt | Ga naar de voorbereidingslijsten: {{ exports_link }}. |
| `{{ reminder_link }}` | Link om een herinnering te activeren, als de herinneringsfunctie actief is. — vereist: wordt automatisch opnieuw ingevoegd als deze ontbreekt | "Herinnering nodig? {{ reminder_link }}". |
| `{{ permanence_board_reminder }}` | Herinnering aan taken/permanences waarvoor het lid ingeschreven is. — vereist: wordt automatisch opnieuw ingevoegd als deze ontbreekt | Automatisch tonen "Je bent ingeschreven voor onthaal". |
| `{{ signature }}` | Geconfigureerde team-/coördinatorhandtekening. — vereist: wordt automatisch opnieuw ingevoegd als deze ontbreekt | De mail afsluiten met {{ signature }}. |

*Vereiste tags: `{{ exports_link }}`, `{{ reminder_link }}`, `{{ permanence_board_reminder }}`, `{{ signature }}`.*

#### Bestel- / bestelannulatiemail aan lid

| Tag | Wat het toont | Gebruiksvoorbeeld |
| --- | --- | --- |
| `{{ name }}` | Naam van het lid / lange mandnaam. | "Hallo {{ name }}," |
| `{{ basket_name }}` | Korte mandnaam. | "Je mand {{ basket_name }} is geregistreerd." |
| `{{ permanence_link }}` | Link naar de betrokken permanence. | "Je bestelling voor {{ permanence_link }}." |
| `{{ last_balance_link }}` | Link naar historiek/saldo van het lid. | "Zie detail: {{ last_balance_link }}." |
| `{{ order_amount }}` | Bestelbedrag. | "Bestelbedrag: {{ order_amount }}." |
| `{{ delivery_point }}` | Leveringspunt, indien gebruikt. | "Afhaling: {{ delivery_point }}." |
| `{{ signature }}` | Teamhandtekening. — vereist: wordt automatisch opnieuw ingevoegd als deze ontbreekt | De mail afsluiten met {{ signature }}. |

*Vereiste tags: `{{ signature }}`.*

#### Mail aan producent

| Tag | Wat het toont | Gebruiksvoorbeeld |
| --- | --- | --- |
| `{{ name }}` | Naam van de producent. | "Hallo {{ name }}," |
| `{{ permanence }}` | Naam van de permanence. | "Voor {{ permanence }}..." |
| `{{ permanence_link }}` | Klikbare link naar de permanence. | "Bestelling voor {{ permanence_link }}." |
| `{{ order_empty }}` | Waar als er geen bestelling is voor deze producent. | Voorwaarde: "Geen bestelling deze week" tonen als leeg. |
| `{{ duplicate }}` | Waar als de bestelling in tweevoud wordt geleverd. | Voorwaarde: verwittigen dat een duplicaat is toegevoegd. |
| `{{ order_download_link }}` | Knop om het bestelformulier van de producent te downloaden (xlsx). — vereist: wordt automatisch opnieuw ingevoegd als deze ontbreekt | Download uw bestelformulier: {{ order_download_link }}. |
| `{{ signature }}` | Teamhandtekening. — vereist: wordt automatisch opnieuw ingevoegd als deze ontbreekt | De mail afsluiten met {{ signature }}. |

*Vereiste tags: `{{ order_download_link }}`, `{{ signature }}`.*

#### Mail aan voorbereidingsteam

| Tag | Wat het toont | Gebruiksvoorbeeld |
| --- | --- | --- |
| `{{ permanence_link }}` | Link naar de betrokken permanence. | "Voorbereiding voor {{ permanence_link }}." |
| `{{ board_composition }}` | Samenstelling van het ingeschreven team. | "Team: {{ board_composition }}." |
| `{{ permanence_board_reminder }}` | Herinnering aan taken/permanences waarvoor het lid ingeschreven is. — vereist: wordt automatisch opnieuw ingevoegd als deze ontbreekt | Automatisch tonen "Je bent ingeschreven voor onthaal". |
| `{{ signature }}` | Teamhandtekening. — vereist: wordt automatisch opnieuw ingevoegd als deze ontbreekt | De mail afsluiten met {{ signature }}. |

*Vereiste tags: `{{ permanence_board_reminder }}`, `{{ signature }}`.*

**Afgekeurde aliassen**: `{{ long_basket_name }}` → `{{ name }}`, `{{ short_basket_name }}` → `{{ basket_name }}`, `{{ board_composition_and_description }}` → `{{ board_composition }}`, `{{ long_profile_name }}` → `{{ name }}`. werken nog steeds en worden bij verzending omgezet naar de canonieke tag

**Verwijderde tags**: `{{ last_balance }}`, `{{ on_hold_movement }}`, `{{ payment_needed }}`. nog geaccepteerd in bestaande sjablonen maar leeg weergegeven; er verschijnt een waarschuwing in de admin-voorvertoning
<!-- email-tag-docs:end -->

> **Goede reflex:** na wijziging van een e-mailsjabloon, test met een kleine groep of test-permanence vóór een echte verzending.

## Peilingen / beslissingen

Menu: **Beheren > Peilingen / Beslissingen** (indien ingeschakeld). Dit hulpmiddel laat toe leden te raadplegen of een formeel spoor van een collectieve beslissing te bewaren.

### Waarvoor dient het?

- **Peiling:** mening van leden verzamelen vóór een keuze.
- **Beslissing:** een door de groep gevalideerde keuze documenteren.

### Voorbeelden

| Nood | Gebruik | Verwacht resultaat |
| --- | --- | --- |
| Een nieuw verdeeltijdslot kiezen | Een peiling maken met meerdere tijdsopties. | Snel de voorkeursoptie van leden zien. |
| Een nieuwe producent valideren | Een peiling of beslissing maken volgens je governance. | Een duidelijk spoor bewaren van de mening of keuze van de groep. |
| Beslissen over een uitzonderlijk lidgeld | De beslissing en haar modaliteiten documenteren. | Coördinatoren weten wat wanneer beslist werd. |

## Tips en best practices

- **Vóór opening:** producenten, producten, prijzen, voorraad, data, leveringspunten en mailtekst controleren.
- **Tijdens bestelling:** grote structurele wijzigingen vermijden; geef voorkeur aan een kassaanpassing of een onvoorzien item.
- **Vóór facturatie:** niet geleverd, statiegeld, lidgelden, onvoorziene items en totalen controleren.
- **Traceerbaarheid:** gebruik "Niet geleverd" of "Niet teruggebracht" in plaats van een lijn te verwijderen; zo blijft de historiek van wat besteld werd behouden.
- **Communicatie:** test e-mailsjablonen en raadpleeg het e-maillogboek bij twijfel.
- **Exports:** gebruik ze als controlemiddel vóór facturatie, niet alleen erna.

> **Hulp nodig?** Zoek hulp bij andere leden van je groep en doe aanbevelingen voor verbetering aan Patrick Colmant ([<pcolmant@repanier.be>](mailto:<pcolmant@repanier.be>)).

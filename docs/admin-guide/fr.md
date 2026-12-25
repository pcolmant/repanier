# Guide administrateur Repanier

Ce guide explique, avec des exemples concrets, comment utiliser l'interface d'administration Repanier au quotidien : configurer le groupe, gérer les membres et producteurs, préparer les offres, utiliser la caisse, facturer, exporter et communiquer.

  ## Repanier s'adresse à trois cas d'usage différents

  Dès le départ, Repanier est conçu pour s'adapter à plusieurs façons de fonctionner. Le choix du **mode comptable** (Configuration > Mode comptable) détermine les fonctionnalités activées : soldes des membres, compte bancaire, paiements aux producteurs, ou simplement gestion des commandes. Choisissez le mode qui correspond à votre réalité.

| Mode comptable | À qui il s'adresse | Ce que Repanier gère | Exemple concret |
| --- | --- | --- | --- |
| **Groupe d'achat avec caisse / compte bancaire commun** Comptabilité complète | Groupes d'achat, GASAP, AMAP, coopératives alimentaires où les membres paient dans une caisse commune et où le groupe paie les producteurs. | Soldes des membres, mouvements bancaires, paiements aux producteurs, factures, cotisations, consignes, exports comptables. | *Le GASAP du quartier* : les membres versent 50 € d'avance sur leur compte. Chaque semaine, leurs commandes sont déduites de leur solde. Le coordinateur enregistre les virements reçus et paie les producteurs sur base des factures générées par Repanier. |
| **Producteur en vente directe** Pas de caisse centrale, paiement au producteur | Producteur, ferme, boulangerie ou artisan qui vend directement à ses clients, sans caisse commune du groupe. | Catalogue, commandes, préparation, totaux par commande ; pas de compte bancaire central ni de solde membre géré par le groupe. Le paiement est encaissé directement par le producteur. | *La Ferme du Verger* : les clients commandent leurs paniers de légumes en ligne avant le jeudi. Le producteur prépare les commandes et encaisse chaque client à la livraison (cash, QR, virement direct). Repanier sert à organiser les commandes, pas à gérer une caisse commune. |
| **Commandes simples sans suivi comptable** Organisation des commandes uniquement | Groupes, écoles, associations ou collectifs qui veulent uniquement organiser des commandes ou des listes, sans suivi financier dans Repanier. | Catalogue, offres, commandes, listes de préparation, communications. Pas de soldes, pas de mouvements bancaires, pas de facturation comptable. | *L'association de parents* : organise une commande groupée de fournitures ou de fromage. Les participants commandent via Repanier, l'organisateur récupère la liste des commandes, paie le fournisseur et gère le règlement hors Repanier. |

> **Bon réflexe :** configurez le mode comptable dès la mise en place du groupe dans **Gérer > Paramètres... > Configuration**. Il influence les menus, les champs visibles et les flux de facturation. En cas de doute, demandez conseil avant de changer de mode sur un groupe existant.

## Introduction

Repanier aide un groupement d'achat à gérer son fonctionnement : catalogue producteurs, commandes des membres, préparation, distribution, consignes, facturation et communication. L'interface d'administration est accessible via le menu **Gérer** de la barre Django CMS, visible pour les personnes autorisées.

> **Exemple :** avant une distribution, l'équipe prépare l'offre, les membres commandent, puis la caisse permet de corriger les quantités réellement livrées avant facturation.

## Accès et rôles

Les actions visibles dépendent du rôle de la personne connectée (cases à cocher dans **Gérer > Équipe de gestion**). Les rôles sont cumulables sur une même personne.

| Rôle | Accès |
| --- | --- |
| **Administrateur/trice de Repanier** | Tout l'admin Repanier, y compris l'équipe de gestion et la configuration — sauf la révision des doublons de produits et les alias de produits (réservés au superutilisateur Django) et le compte bancaire (voir ci-dessous). |
| **Responsable des paiements** | Facturation, caisse, mouvements bancaires, exports comptables, configuration (sauf compte bancaire). |
| **Responsable des offres** | Préparation des offres, suivi des commandes, caisse, rapport de recherche de doublons, configuration (sauf compte bancaire). |
| **Responsable du catalogue des produits** | Uniquement producteurs, produits et leurs libellés (mode de production, rayon), plus le rapport de recherche de doublons. |

Précisions :

- **Équipe de gestion** : la liste reste visible en lecture par toute l'équipe de gestion ; seules les modifications sont réservées à l'administrateur/trice de Repanier.
- **Révision des doublons de produits** et **Alias de produits** : superutilisateur Django uniquement (fonctionnalité en cours de développement). Le rapport « recherche de doublons » reste ouvert à tous les rôles ci-dessus.
- **Compte bancaire** : affiché en lecture seule dans l'écran de configuration. Il se règle uniquement via `REPANIER_SETTINGS_BANK_ACCOUNT` dans le fichier `.ini` du site, puis redémarrage du serveur.
- Tous les membres de l'équipe de gestion disposent par ailleurs de l'accès au CMS (pages, menus et contenus du site) : aucun rôle « webmaster » séparé n'est nécessaire. Le superutilisateur Django a accès à tout.

## Tableau de bord

Le tableau de bord donne une vue rapide de la situation du groupe : alertes prioritaires, finances, membres et dynamique du groupe. Chaque carte renvoie vers une liste ou un écran ciblé.

> **Exemple :** avant une permanence, vous ouvrez le tableau de bord pour voir si des membres sont débiteurs, si des cotisations sont expirées ou si une permanence doit encore être facturée.

### Comment lire les chiffres financiers

La photo la plus fiable se prend à une **même date de coupure** : après la facturation, quand tous les mouvements bancaires jusque-là ont été encodés. Les achats non encore facturés sont « en attente » (futur) : ils ne font pas partie de cette photo.

| Indicateur | Ce qu'il signifie | À vérifier |
| --- | --- | --- |
| **Solde bancaire (ancre)** | Dernier total bancaire enregistré dans Repanier à la date de coupure. | Point de repère bancaire. Tous les mouvements bancaires doivent être encodés jusqu’à cette date. |
| **Total des soldes membres** | Somme des soldes de tous les membres (hors groupe). | Positif = le groupe doit ce montant au membre. Négatif = le membre doit ce montant au groupe. |
| **Montant groupe estimé (convention)** | Solde bancaire (ancre) − total des soldes membres. | Convention de référence du groupe, si la même règle de coupure est appliquée. Repère de gestion, pas un montant à distribuer automatiquement. |
| **Projection après facturation (prudence)** | Montant groupe estimé moins les achats consommateurs en attente de facturation. | Repère prudent : tient compte des commandes déjà passées mais pas encore facturées. |

> **Important :** utilisez toujours la même coupure (après facturation, banque encodée). Les achats non facturés restent à part. En cas d’écart, vérifiez banque, soldes membres et paiements producteurs. Ce repère indique aussi la marge du groupe (site web, local, imprévus, fêtes, etc.) et repose sur la confiance du groupe envers le trésorier et envers Repanier (décharge).

### Alertes et commandes

Le tableau de bord affiche aussi une section **Commandes** :

| Indicateur | Ce qu’il signifie | À vérifier |
| --- | --- | --- |
| **Écarts de prix à valider** | Produits actifs dont le prix catalogue diffère du dernier prix facturé. | Ouvrir la liste filtrée, vérifier le prix puis cliquer sur **Appliquer** si le nouveau prix doit devenir le prix catalogue. |
| **Produits jamais vendus** | Produits actifs jamais vendus dans une permanence envoyée/facturée/archivée. | Vérifier s’ils doivent rester à l’offre, être corrigés ou désactivés. |

## Configuration

Menu : **Gérer > Paramètres... > Configuration**. C'est le centre de réglage du groupement.

### Sections à connaître

| Section | Ce qu'on y règle | Exemple concret |
| --- | --- | --- |
| Général | Nom du groupe, email, libellé affiché, site d'accueil. | Nom : *GASAP du quartier* ; email : *<contact@gasap.be>*. |
| Mode de fonctionnement & options progressives | Mode comptable, groupes, facturation par panier, dépôts/consignes, préparation mobile. | Activer les dépôts si vous gérez des bouteilles consignées. |
| Commandes et participation | Affichage anonyme, annuaire, participation, clôture automatique, rappel, texte d'inscription. | Clôture automatique le mardi à 20:00 avec rappel 24 h avant. |
| Cotisation | Montant, durée, date de cotisation forcée. | Cotisation de 20 € pour 12 mois, forcée à partir du 01/01/2027. |
| Paiements et facturation | Compte bancaire, devise, numéro TVA. | IBAN du groupe et devise EUR. |
| Mails d'ouverture / commande | Modèles de mails envoyés aux membres, producteurs et équipe. | Ajouter un message "Pensez à rapporter vos consignes" dans le mail d'ouverture. |

> **Cotisation forcée :** à la date choisie, lors de la première facturation concernée, les membres actifs qui doivent la cotisation la voient facturée, même s'ils n'ont pas passé commande. Exemple : une cotisation annuelle forcée au 01/01/2027 sera appliquée au premier passage en caisse/facturation à partir de cette date.

## Paramètres

Menu : **Gérer > Paramètres...**. Ces listes structurent le fonctionnement quotidien.

| Élément | Utilité | Exemple |
| --- | --- | --- |
| Tâches | Rôles de permanence à répartir entre membres. | Accueil, préparation, distribution, nettoyage. |
| Labels | Modes de production ou labels visibles sur les produits. | Bio, local, commerce équitable. |
| Rayons | Classement des produits pour faciliter la commande et la préparation. | Fruits & légumes, boulangerie, épicerie sèche. |
| Points de livraison | Lieux ou groupes de retrait, selon la configuration. | Maison de quartier, école, dépôt du mardi. |
| Journal des emails | Historique technique des emails envoyés par Repanier. | Vérifier si le mail d'ouverture a bien été envoyé à un membre. |

## Équipe de gestion

Menu : **Gérer > Équipe de gestion**. Créez les comptes des coordinateurs, attribuez les droits (administrateur/trice de Repanier, responsable des paiements, responsable des offres, responsable du catalogue des produits, autre responsabilité) et indiquez qui peut être contacté. La modification de cette liste est réservée à l'administrateur/trice de Repanier.

> **Exemple :** créer un compte "Caisse mardi" avec accès à la gestion des commandes pour la personne qui accueille les membres et encode les retours de consignes.

## Clients et groupes

Menus : **Gérer > Clients** et éventuellement **Groupes**.

### Fiche membre

- **Identité et contact** : nom, email, téléphone, nom court du panier.
- **Accès aux commandes** : activer ou désactiver la possibilité de commander.
- **Participation** : suivi des tâches/permanences selon votre organisation.
- **Solde et cotisation** : visibles selon le mode comptable.

### Exemples

- **Nouveau membre :** créer la fiche, vérifier l'email, définir le nom court panier, puis activer la commande.
- **Membre inactif :** désactiver la commande plutôt que supprimer la fiche, afin de conserver l'historique.
- **Groupe :** utiliser un groupe pour une livraison commune ou une commande collective, avec le point de livraison adapté.

### Gestion des groupes

Les groupes permettent d'organiser les membres qui commandent ou se font livrer ensemble. Selon la configuration, un groupe peut aussi être lié à un point de livraison.

| Action | Pourquoi | Exemple |
| --- | --- | --- |
| Créer un groupe | Rassembler des membres ayant un fonctionnement commun. | Groupe "École du centre" pour les familles qui retirent les paniers à l'école. |
| Activer/désactiver un groupe | Garder l'historique tout en arrêtant temporairement son usage. | Désactiver un point de retrait non utilisé pendant l'été. |
| Rattacher des membres | Associer les membres au bon groupe de livraison/commande. | Marie et Paul font partie du groupe "Maison de quartier". |
| Définir le responsable / informations de livraison | Préciser qui reçoit les informations et comment la livraison est organisée. | Le responsable du groupe reçoit le récapitulatif de commande du point de retrait. |

### Gestion des points de livraison

Les points de livraison sont utilisés quand une permanence fonctionne avec des lieux de retrait ou de livraison. Ils permettent d'organiser la préparation et la distribution par endroit.

- **Activer la fonctionnalité :** dans *Configuration*, activez l'option des groupes/points de livraison si votre organisation en a besoin.
- **Créer ou vérifier les points :** menu **Gérer > Paramètres... > Points de livraison**.
- **Lier un groupe si nécessaire :** un point de livraison peut être associé à un groupe pour simplifier la gestion. Un point lié à un groupe est réservé aux membres de ce groupe.
- **Point public « À confirmer » :** quand une permanence utilise des points de livraison, Repanier garantit qu'au moins un point public (sans groupe) reste disponible pour les membres hors groupe. Si aucun point public n'est présent, le point « À confirmer » est ajouté automatiquement.
- **Utiliser en permanence :** lorsqu'une permanence utilise les points de livraison, les membres choisissent leur point selon les règles prévues (sur l'écran de commande ou dans « Mon panier »).

> **Exemple :** votre groupement distribue le mardi à la "Maison de quartier" et le jeudi à "L'école". Vous créez deux points de livraison. Lors des permanences concernées, les commandes sont préparées et suivies par point de livraison, ce qui évite les mélanges de paniers.

## Passeport Repanier

Le **Passeport Repanier** permet à un membre de la famille de sites Repanier de se connecter plus facilement sur un autre site de la même famille, sans devoir tout recréer. C'est utile lorsqu'un membre participe à plusieurs groupements utilisant Repanier.

### À quoi ça sert ?

- **Simplifier l'accès :** un membre déjà connu sur son site d'origine peut utiliser son passeport pour accéder à un autre site de la famille.
- **Éviter les doubles encodages :** le site d'accueil peut transmettre les informations de profil nécessaires, selon les règles du passeport.
- **Faciliter l'accueil de membres d'un autre groupe :** un groupement peut accepter les membres arrivant par passeport.

### Le choix "Accepte les membres arrivant par le passeport Repanier"

Ce réglage se trouve sur la fiche **Groupe**. Il détermine si un groupe accepte les membres qui arrivent via le passeport Repanier depuis un autre site de la famille.

| Choix | Effet | Exemple |
| --- | --- | --- |
| Option activée | Le groupe accepte les membres arrivant par passeport. Un membre reconnu par le passeport peut être placé dans ce groupe selon la configuration du site d'origine/groupe miroir. | Le groupe "Membres GasAth" accepte les membres venant d'un autre site Repanier de la famille. |
| Option désactivée | Le groupe n'accepte pas automatiquement ces arrivées par passeport. | Un groupe interne ou temporaire ne souhaite pas recevoir des membres via le passeport. |

### Impact à prévoir

- **Accueil des membres :** activer l'option permet à un groupe d'être une porte d'entrée pour des membres venant d'un autre site Repanier.
- **Organisation interne :** vérifiez que le groupe choisi correspond bien au public attendu (ex. groupe "Membres externes", "Visiteurs", ou groupe local adapté).
- **Suivi administratif :** comme pour tout nouveau membre, vérifiez ensuite ses coordonnées, son droit de commander et son affectation au bon groupe/point de livraison.

### Comment configurer

1. Allez dans **Gérer > Groupes** (si les groupes sont activés).
2. Ouvrez le groupe qui doit accueillir les membres arrivant par passeport.
3. Cochez **Accepte les membres arrivant par le passeport Repanier**.
4. Enregistrez.
5. Testez avec un membre concerné : la connexion via passeport doit l'orienter vers le site/groupe prévu.

> **Exemple :** un membre de "Site A" participe ponctuellement à "Site B". Si "Site B" a un groupe miroir configuré pour accepter les membres par passeport, le membre peut se connecter plus simplement et être rattaché au groupe prévu, sans recréer manuellement tout son dossier.

> **Bon réflexe :** n'activez cette option que sur les groupes destinés à recevoir ces membres. Vérifiez ensuite les droits de commande et les informations de contact du membre lors de sa première arrivée.

## Producteurs

Menu : **Gérer > Producteurs**. Chaque producteur regroupe ses produits, ses conditions et ses factures.

| Champ / option | À quoi ça sert | Exemple |
| --- | --- | --- |
| Profil et description | Présenter le producteur aux membres. | "Ferme du Verger — pommes, jus et compotes". |
| Actif / inactif | Masquer un producteur qui ne livre plus temporairement. | Désactiver le maraîcher pendant la période hivernale. |
| Facture par panier | Faciliter la préparation/facturation par membre pour certains producteurs. | Boulangerie : préparer un sac par membre plutôt que par produit. |
| Coordonnées | Contacter rapidement le producteur en cas d'ajustement. | Téléphone à appeler si la quantité livrée diffère. |

## Produits et types de produits

Menu : **Gérer > Produits**. Le catalogue produit sert de base aux offres. Dans une permanence, on propose ensuite ces produits aux membres.

### Types de produits les plus courants

| Type | Quand l'utiliser | Exemple |
| --- | --- | --- |
| Pièce | Produit vendu à l'unité. | Une baguette, un pot de confiture, un savon. |
| Kg | Produit vendu au poids. | Pommes de terre à 2,80 €/kg, fromage à la coupe. |
| Pièce au kg | Produit vendu à la pièce mais facturé selon le poids réel. | Un poulet estimé à 1,8 kg, facturé au poids réel à la livraison. |
| Litre | Produit vendu au volume. | Lait cru à 1,60 €/L. |
| Pièce affichée au kg / au litre | Le prix affiché est au kg ou au litre, mais la commande se fait par pièce. | Yaourt vendu par pot, prix affiché au kg pour comparaison. |
| Consigne / dépôt | Retour d'emballage consigné lié à un producteur. | Bouteille en verre consignée à 0,50 €. |
| Cotisation | Cotisation du groupement. | Cotisation annuelle de 20 €. |
| Frais de transport / service | Frais ajoutés à la commande selon votre organisation. | Participation transport 1,00 € par livraison. |

### Points pratiques

- **Prix et stock modifiables en liste :** dans la liste des produits, le prix producteur et le stock se modifient directement dans la ligne (enregistrement automatique à la modification). Pas de bouton « Enregistrer » global.
- **Écart de prix facturé :** si le dernier prix facturé (permanence envoyée/facturée/archivée) diffère du prix catalogue, la liste affiche l’écart et un bouton **Appliquer** pour mettre à jour le catalogue. Cette action est explicite et ne modifie pas les offres ouvertes.
- **Jamais vendu :** l’indication « Jamais vendu » apparaît quand le produit n’a pas encore été vendu dans une permanence envoyée/facturée/archivée.
- **Aperçu « Vu par les membres » :** dans la fiche produit (bloc Prix et unité), un aperçu affiche le nom du produit et les choix de quantité vus par les membres. Il se met à jour automatiquement quand vous modifiez le nom, le prix, l’unité, le min/pas, le stock, etc. Pour une consigne, la TVA n’est pas applicable (masquée).
- **Affichage de la liste :** un sélecteur permet de choisir le nombre de produits par page (25/50/100/200).
- **Décimales :** les quantités autorisées s'adaptent au type de produit. Exemple : un produit au kg peut accepter 1,250 kg ; un produit à la pièce s'exprime en unités entières.
- **Produit inactif :** désactivez un produit saisonnier plutôt que de le supprimer.
- **Consigne :** voir la section dédiée ci-dessous, car son comportement en caisse est spécifique.

> **Exemple :** pour des pommes vendues au poids, choisissez *Kg*, prix 2,80 €/kg, quantité minimale 0,500 kg. Pour une tarte vendue à l'unité, choisissez *Pièce*, prix 8,50 €, quantité par pas de 1.

## Permanences / offres

Menus : **Gérer > Offres en préparation** et **Historique des offres**. Une permanence est une période de commande/distribution.

### Cycle de vie

| Étape | Ce qui se passe | Exemple |
| --- | --- | --- |
| En préparation | On crée la permanence, on choisit les producteurs, produits, dates et messages. | Préparer la distribution du mardi 12 mai. |
| Ouverte | Les membres passent commande. | Les commandes sont ouvertes jusqu'au dimanche 20:00. |
| Clôturée / envoyée | Les commandes sont figées pour préparation ; on ajuste les quantités réelles. | Le maraîcher n'a livré que 8 salades au lieu de 10. |
| Facturée / archivée | Les factures sont générées et la permanence passe en historique. | Les soldes membres et producteurs sont mis à jour. |

### Actions fréquentes

- **Dupliquer une offre :** utile pour reprendre la structure d'une semaine à l'autre.
- **Ajouter un imprévu :** encoder un produit oublié ou une vente de dernière minute en caisse.
- **Marquer non livré :** indique qu'un produit commandé n'a pas été livré, tout en conservant la trace de la commande.

### Confirmation de commande

Quand le membre clique « Confirmer mon panier », Repanier enregistre une confirmation horodatée du panier tel qu'il était à ce moment (techniquement un « sceau » : le terme est réservé à la documentation, côté membre on parle de panier confirmé). C'est la preuve consultable dans Repanier — pas le mail. Les quantités confirmées forment un plancher : tant que les commandes sont ouvertes, le membre peut encore augmenter ses quantités, mais plus les diminuer.

Une modification du panier par le membre (quantités, point de livraison, créneau) annule la confirmation des nouvelles quantités — celles confirmées précédemment restent réservées — et le membre doit confirmer à nouveau. À la réouverture des commandes, les confirmations existantes sont conservées et re-signées au nom du responsable si le contenu a changé. Dans l'écran des achats, chaque modification d'un responsable revalide la confirmation (à la hausse comme à la baisse) ; la case « Confirmer ce panier après l'enregistrement » permet aussi de forcer la validation d'un panier pas encore confirmé.

La preuve se télécharge partout où le badge « Panier confirmé le … » apparaît : bouton « Télécharger ma confirmation (Excel) » dans la boîte de confirmation du membre et dans son historique des paniers (sur un site sans confirmation obligatoire, le bouton s'appelle « Télécharger mon panier (Excel) »). Dans l'admin, l'état de confirmation et l'empreinte du sceau sont visibles dans le fil d'Ariane de l'écran des achats ; chaque confirmation est journalisée (horodatage, auteur, sceau, contenu confirmé).

### Listes de commande (xlsx)

À la clôture des commandes, Repanier génère une fois les listes de commande Excel (xlsx) de la permanence. Elles restent disponibles :

- via le bouton « Accéder aux listes de préparation » du mail de clôture ;
- sur la page des listes de la permanence (`/repanier/permanence/<id>/exports/`), réservée aux membres qui ont une tâche sur cette permanence et à l'équipe de coordination ;
- sous le sélecteur de tâche du membre, sur la page des tâches ;
- depuis la page de préparation mobile, après la clôture.

Le lien de téléchargement est valable **30 jours** et ne demande pas de connexion. Si les commandes sont rouvertes ou la permanence annulée, la liste stockée n'est plus servie : elle est régénérée à la prochaine clôture.

### Renvoi manuel des mails producteurs

À la clôture, chaque producteur de la permanence reçoit automatiquement un mail avec un **bouton de téléchargement** de son bon de commande : plus de pièce jointe (mails plus légers, meilleure délivrabilité), et le document téléchargé est toujours à jour, régénéré à la demande. Si le service d'envoi de mails est momentanément saturé (quota du fournisseur dépassé), les mails sont conservés mais délivrés en retard. Pour ne pas attendre :

1. Ouvrez **Gérer → Rapport / listes**, sélectionnez la permanence (le bouton « Mails producteurs » n'apparaît que pendant la clôture — étape 2 — ou une fois les commandes clôturées), puis sur la carte **Commandes producteurs** cliquez sur **Mails producteurs** : la liste des mails de clôture s'ouvre, déjà filtrée sur cette permanence.
2. Chaque ligne producteur propose un **Renvoi manuel** :
   - **Ouvrir ma messagerie** : votre client de messagerie s'ouvre avec le destinataire, l'objet et le message déjà rédigés. Le texte explique au producteur que le mail lui est envoyé par avance et qu'il recevra peut-être plus tard le mail original, identique, qu'il pourra ignorer ;
   - **Télécharger le xlsx** : le bon de commande du producteur, régénéré à la demande. Le mail du producteur contient déjà ce même bouton ; le lien est valable 30 jours.

Le statut de réception de chaque mail (envoyé, délivré, erreur…) est visible dans la même liste.

### Suivi des téléchargements producteurs

Chaque téléchargement d'un bon de commande via le lien signé est enregistré :

- dans **Offres en préparation**, un **point vert** apparaît à côté du nom de chaque producteur qui a récupéré son document (survolez-le pour voir la date et l'heure). L'absence de point identifie les producteurs à relancer : le renvoi manuel ci-dessus est fait pour ça ;
- dans le **tableau de bord**, la carte « Téléchargements des commandes producteurs » montre, par jour de la semaine et par tranche de 2 h, le moment du premier téléchargement de chaque producteur (90 jours glissants). Un pic en soirée ou le week-end suggère de décaler l'heure de clôture.

## Fusion de permanences

La fusion permet de regrouper une permanence source dans une permanence cible. Elle sert surtout à **réconcilier plusieurs offres ou livraisons en une seule permanence de préparation** avant la préparation effective.

### Pourquoi l'utiliser ?

- **Regrouper des commandes :** par exemple, deux petites permanences ou deux livraisons à préparer ensemble.
- **Simplifier la préparation :** une seule liste de préparation, une seule caisse, une seule facturation.
- **Gagner du temps :** éviter de traiter deux permanences séparées quand la distribution est commune.

### Comment ça fonctionne ?

1. Ouvrir la permanence cible dans **Offres en préparation**.
2. Choisir l'action de fusion et sélectionner la permanence source à fusionner.
3. Vérifier le résumé affiché, puis confirmer.

| Situation | Résultat |
| --- | --- |
| Le même produit existe dans les deux permanences | Les quantités sont additionnées dans la permanence cible. |
| Un produit existe seulement dans la permanence source | Il est déplacé dans la permanence cible. |
| Les deux permanences ont des commandes membres | Les commandes sont regroupées dans la cible. |

### Conséquences importantes

- **La permanence source est supprimée** après fusion réussie.
- **La fusion est prévue avant la préparation effective.** Il faut l'utiliser avec prudence.
- **La fusion peut être bloquée** si les données sont incompatibles : statuts non compatibles, modes de livraison différents, permanence déjà facturée/archivée, chaîne de paiement scindée, conflits de point de livraison, etc.
- **Vérifiez toujours la cible après fusion :** producteurs, produits, quantités, points de livraison et totaux.

> **Exemple :** vous avez créé "Livraison fromage mardi" et "Livraison légumes mardi" par erreur. Vous pouvez fusionner la seconde dans la première avant préparation : les commandes et quantités sont regroupées, puis vous ne gérez plus qu'une seule permanence.

## Préparation et caisse

La caisse est l'écran de travail pour une permanence clôturée. C'est là que l'équipe encode ce qui a réellement été livré, prépare la facturation et gère les consignes.

### Prendre en main la caisse : pas à pas

1. **Ouvrir la permanence concernée.** Depuis l'historique des offres ou la caisse, sélectionnez la permanence à traiter.
2. **Choisir un producteur dans le panneau gauche.** Chaque carte producteur affiche les compteurs utiles (produits/membres et consignes).
3. **Ouvrir le bon mode.** Cliquez sur *Produits* ou *Membres* selon l'affichage, ou sur *Consignes* pour les retours de dépôt.
4. **Contrôler les quantités.** Comparez la commande et ce qui a réellement été livré.
5. **Utiliser les actions adaptées.**

 *Ajuster* : corriger une quantité ou un prix selon le cas.

6. *Non livré* : le produit n'a pas été livré ; la quantité facturée passe à zéro mais la commande reste visible pour la traçabilité.
7. *Non remise* : la consigne n'a pas été rendue ; même logique de traçabilité.
8. *Ajouter un imprévu* : encoder un produit non prévu initialement.
9. **Vérifier les totaux.** Avant facturation, contrôlez les écarts, les consignes et les commentaires.

### Comprendre l'écran

| Zone | Rôle | Exemple |
| --- | --- | --- |
| Panneau gauche | Liste des producteurs à traiter, avec compteurs et boutons. | "Fromagerie — Produits (8) — Consignes (2)". |
| Panneau droit | Détail du producteur sélectionné : produits, membres ou consignes. | Liste des membres ayant commandé du pain pour ajuster les quantités. |
| Défilement indépendant | Permet de garder la liste producteurs visible tout en faisant défiler le détail. | Parcourir 20 lignes de produits sans perdre le producteur sélectionné. |

> **Exemple complet :** à la distribution, le producteur "Maraîcher" a livré 9 bottes de carottes au lieu de 10. En caisse, vous ouvrez "Maraîcher", cliquez sur *Produits*, ajustez la quantité facturée. Si un produit n'est pas arrivé du tout, utilisez *Non livré* : le membre ne sera pas facturé pour ce produit, mais la commande initiale reste visible.

> **Modification d'une quantité ou d'un montant :** lors d'un ajustement, modifier la quantité recalcule automatiquement le montant (quantité × prix unitaire). Pour les produits au poids/volume (kg, L, pièce au kg), modifier le montant recalcule aussi la quantité. La règle de 3 est disponible uniquement lorsqu'il y a plusieurs lignes et qu'elles sont toutes au poids/volume. Tant que l'ajustement n'est pas enregistré, un message d'avertissement s'affiche et le cadre devient jaune.

## Consignes / dépôts

Les consignes permettent de gérer les retours d'emballages (bouteilles, bocaux, cagettes...) lors de la distribution. Une consigne est liée à un **producteur** et à une **valeur de consigne**.

### Comment créer une consigne

1. Créez un produit chez le producteur concerné.
2. Choisissez le type **Consigne / dépôt**.
3. Saisissez la valeur de la consigne comme un montant positif. Exemple : `0,50` € pour une bouteille.
4. Enregistrez. Ce produit sera utilisé en caisse pour encoder les retours.

### Comment fonctionne le retour en caisse

- Le retour se fait par **producteur** : on ne relie pas le retour à un produit vendu précis.
- La quantité retournée est saisie normalement. Exemple : 2 bouteilles rendues.
- Le montant de la consigne apparaît en **déduction** sur la facture du membre, pour qu'il comprenne le remboursement.
- Si la consigne n'a pas été rendue, utilisez **Non remise** : la trace est conservée, sans facturer la déduction.

### Exemples

| Situation | Encodage | Résultat |
| --- | --- | --- |
| Marie rend 2 bouteilles à 0,50 € | En caisse > producteur > Consignes > bouteille 0,50 € > quantité 2 | Déduction de 1,00 € sur la facture de Marie. |
| Paul devait rendre un bocal mais ne l'a pas rapporté | Utiliser *Non remise* | Aucune déduction, mais la situation reste tracée. |
| Un producteur n'a pas de produit consigne dans l'offre | La caisse peut ajouter le producteur/consigne nécessaire au moment du traitement | Le retour peut être encodé sans bloquer la distribution. |

> **À retenir :** les consignes ne sont pas des produits commandés comme les autres. Elles servent à enregistrer les retours et à rendre la facture claire pour le membre.

## Facturation et clôture

La facturation transforme la préparation validée en factures et mouvements comptables. Avant de facturer, prenez le temps de vérifier la caisse.

### Checklist avant facturation

- Les quantités facturées correspondent aux livraisons réelles.
- Les produits absents sont marqués **Non livré**.
- Les consignes non rendues sont marquées **Non remise**.
- Les imprévus ont été saisis au bon membre et au bon producteur.
- Les cotisations éventuelles sont correctes, y compris en cas de cotisation forcée.

> **Exemple :** si un membre a commandé 3 fromages mais n'en a reçu que 2, corrigez la quantité facturée avant de facturer. Sinon, la facture sera incorrecte et il faudra une régularisation.

## Mouvements bancaires

Menu : **Gérer > Mouvements bancaires** (visible selon le mode comptable). Cet écran sert à enregistrer les paiements, remboursements, corrections et autres mouvements liés aux comptes.

- **Paiement d'un membre :** enregistrer un versement pour augmenter son solde.
- **Remboursement :** enregistrer un mouvement sortant avec une note claire.
- **Contrôle :** vérifier qu'un paiement reçu en banque correspond bien au membre concerné.

> **Exemple :** Marie verse 50 € sur le compte du groupe. Vous enregistrez le mouvement pour que son solde reflète ce paiement.

## Exports

Menu : **Gérer > Exports**. Les exports permettent de récupérer des fichiers Excel pour préparer, contrôler, facturer ou analyser l'activité. Les exports disponibles dépendent du mode comptable et des filtres sélectionnés.

### Catalogue / Offre

| Export | À quoi il sert | Exemple |
| --- | --- | --- |
| Tarifs clients | Liste de prix clients pour un ou plusieurs producteurs, éventuellement limitée à une permanence. | Envoyer au coordinateur la liste des prix du boulanger pour la semaine. |
| Offre écran commande | Export de l'offre telle que proposée pour une permanence. | Garder une trace Excel de l'offre ouverte aux membres. |

### Préparation / Commandes

| Export | À quoi il sert | Exemple |
| --- | --- | --- |
| Commandes membres | Liste des commandes par membre pour une permanence. | Imprimer les paniers à préparer pour la distribution. |
| Commandes producteurs | Liste des commandes par producteur pour une permanence. | Envoyer au maraîcher le récapitulatif des quantités commandées. |
| Liste achats (permanence) | Liste de préparation/achats modifiable dans Excel, puis réimportable avant facturation. | Corriger en masse des quantités livrées dans Excel, puis réimporter le fichier. |

### Facturation / Comptabilité

| Export | À quoi il sert | Exemple |
| --- | --- | --- |
| Rapport membre | Historique complet d'un membre : coordonnées, solde, factures comptabilisées, détails et éléments en cours. | Répondre à un membre qui demande le détail de son solde. |
| Rapport producteur | Historique complet d'un producteur : coordonnées, solde, factures comptabilisées, ventes et éléments en cours. | Vérifier le montant dû à un producteur sur la période. |
| Rapport comptable (permanence) | Rapport combiné pour une permanence facturée : banque, factures, stock selon le cas. | Contrôler la clôture comptable d'une permanence. |

### Analyse / Contrôle

| Export | À quoi il sert | Exemple |
| --- | --- | --- |
| Achats par membre | Analyse des achats par membre, avec filtres année/permanence/producteur/groupe/statut. | Voir combien un membre a acheté sur l'année. |
| Achats par producteur | Analyse des achats par producteur, avec les mêmes filtres. | Mesurer le volume acheté chez un producteur sur un trimestre. |
| Trace de préparation | Événements de préparation et reçus de consigne, utile pour le contrôle. | Retrouver qui a encodé un retour de consigne ou un ajustement. |

> **Conseil :** commencez par sélectionner une permanence ou une année, puis affinez avec les filtres. Les exports indiquent quels filtres sont pris en compte et lesquels sont ignorés.

## Emails, modèles et journal

### Journal des emails : pourquoi et à quoi ça sert ?

Le **journal des emails** (Paramètres > Journal des emails) garde la trace technique des emails envoyés par Repanier. Il sert à :

- **Vérifier un envoi :** savoir si un mail d'ouverture, de commande ou de rappel a bien été émis.
- **Diagnostiquer un problème :** quand un membre dit "je n'ai rien reçu", le journal permet de vérifier l'envoi côté Repanier.
- **Garder une trace :** utile pour l'équipe de coordination, surtout en cas de changement de bénévoles.

> **Exemple :** un membre n'a pas reçu le mail d'ouverture. Vous consultez le journal des emails : si l'email est présent, le problème vient plutôt de la boîte mail du membre (spam, adresse incorrecte) ; s'il est absent, il faut vérifier la configuration ou le déclenchement de l'envoi.

### Mail d'ouverture : à qui est-il envoyé ?

Le mail d'ouverture d'une permanence est envoyé aux membres **abonnés** qui **peuvent commander**, qui ne représentent pas le groupe d'achat, qui passent le filtre « **lecteurs** » (au moins un mail d'ouverture ouvert dans les 180 derniers jours, ou une connexion dans les 60 derniers jours, ou une inscription dans les 90 derniers jours, ou une tâche sur la permanence, ou un achat sur l'une de ces permanences), et qui **n'ont aucune commande sur cette permanence postérieure à sa dernière ouverture** : un membre qui a déjà commandé a déjà vu l'offre en cours. Lors d'une réouverture, la « dernière ouverture » est réhorodatée : les acheteurs du cycle précédent passent donc le filtre (porte « achat ») et reçoivent le mail pour pouvoir modifier leur commande ; seuls les achats postérieurs à la réouverture sont exclus.

Plusieurs permanences ouvertes sur le même créneau (8h00 / 17h00) sont **fusionnées en un seul mail par membre** (un bloc par permanence). L'envoi différé est assuré par la tâche planifiée `send_opening_mail_batch`.

> **Retour membre (« je ne reçois plus les mails d'ouverture »)** : consultez d'abord le journal des emails, puis les portes de sortie du membre (connexion récente, inscription récente, tâche sur la permanence) **avant** de modifier son abonnement aux mails.

### Fermeture automatique des commandes et rappel

La fermeture automatique permet de clôturer les commandes à une date/heure prévue, sans intervention manuelle au dernier moment. Elle se configure dans **Configuration** (heure de clôture automatique et délai de rappel).

| Réglage | Effet | Exemple |
| --- | --- | --- |
| Heure de clôture automatique | La permanence ferme automatiquement à l'heure prévue. | Clôture le mardi à 20:00 : après 20:00, les membres ne peuvent plus commander. |
| Heures avant clôture pour le rappel | Repanier peut envoyer un rappel avant la clôture aux membres concernés. | Avec 24 h, un rappel est prévu la veille pour les membres qui n'ont pas encore commandé. |

**Impact sur le mail d'ouverture :** quand la fermeture automatique et le rappel sont actifs, le mail d'ouverture peut inclure la date de clôture (`{{ closing_datetime }}`) et un lien/bouton de rappel (`{{ reminder_link }}`). Le membre peut demander à être rappelé.

**Impact sur le mail de rappel :** le rappel est pensé pour être utile sans être intrusif : il est envoyé aux membres qui n'ont pas encore passé commande avant la clôture. Un membre qui a déjà commandé n'a pas besoin d'être relancé. Cela évite des emails inutiles et augmente l'efficacité du rappel.

> **Exemple :** la permanence ferme mardi 20:00, rappel configuré 24 h avant. Lundi 20:00, Repanier envoie un rappel aux membres qui n'ont pas encore commandé. Marie, qui a déjà commandé dimanche, ne reçoit pas ce rappel.

### Balises dans les modèles de mails

Les modèles de mails se configurent dans **Configuration**. Les balises entre `{{ ... }}` sont remplacées automatiquement par Repanier au moment de l'envoi. Vous pouvez les placer dans le texte pour personnaliser le message. Pour les cas avancés, vous pouvez aussi utiliser des conditions, par exemple ` if payment_needed ... endif `.


<!-- email-tag-docs:begin -->
#### Mail d'ouverture des commandes

| Balise | Ce qu'elle affiche | Exemple d'usage |
| --- | --- | --- |
| `{{ permanence_link }}` | Lien cliquable vers la permanence / commande. | "Les commandes de la {{ permanence_link }} sont ouvertes." |
| `{{ offer_description }}` | Description/message d'offre de la permanence. | Afficher un message spécial : "Attention, distribution décalée." |
| `{{ offer_detail }}` | Détail des produits proposés. | Ajouter la liste des produits sous le message d'ouverture. |
| `{{ offer_recent_detail }}` | Nouveaux produits ou éléments récents. | "Nouveautés : {{ offer_recent_detail }}". |
| `{{ offer_producer }}` | Liste des producteurs présents dans l'offre. | "Cette semaine : {{ offer_producer }}." |
| `{{ closing_datetime }}` | Date et heure de clôture automatique, si configurée. | "Commandez avant {{ closing_datetime }}." |
| `{{ exports_link }}` | Bouton d'accès aux listes de préparation (xlsx). — requise : réinsérée automatiquement si absente | Accéder aux listes de préparation : {{ exports_link }}. |
| `{{ reminder_link }}` | Lien pour activer un rappel, si la fonction de rappel est active. — requise : réinsérée automatiquement si absente | "Besoin d'un rappel ? {{ reminder_link }}". |
| `{{ permanence_board_reminder }}` | Rappel des tâches/permanences auxquelles le membre est inscrit. — requise : réinsérée automatiquement si absente | Afficher automatiquement "Vous êtes inscrit à l'accueil". |
| `{{ signature }}` | Signature configurée de l'équipe/coordinateur. — requise : réinsérée automatiquement si absente | Terminer le mail par {{ signature }}. |

*Balises requises: `{{ exports_link }}`, `{{ reminder_link }}`, `{{ permanence_board_reminder }}`, `{{ signature }}`.*

#### Mail de commande / annulation de commande au membre

| Balise | Ce qu'elle affiche | Exemple d'usage |
| --- | --- | --- |
| `{{ name }}` | Nom du membre / nom long du panier. | "Bonjour {{ name }}," |
| `{{ basket_name }}` | Nom court du panier. | "Votre panier {{ basket_name }} est enregistré." |
| `{{ permanence_link }}` | Lien vers la permanence concernée. | "Votre commande pour {{ permanence_link }}." |
| `{{ last_balance_link }}` | Lien vers l'historique/solde du membre. | "Voir le détail : {{ last_balance_link }}." |
| `{{ order_amount }}` | Montant de la commande. | "Montant de la commande : {{ order_amount }}." |
| `{{ delivery_point }}` | Point de livraison, si utilisé. | "Retrait : {{ delivery_point }}." |
| `{{ signature }}` | Signature de l'équipe. — requise : réinsérée automatiquement si absente | Terminer le mail par {{ signature }}. |

*Balises requises: `{{ signature }}`.*

#### Mail au producteur

| Balise | Ce qu'elle affiche | Exemple d'usage |
| --- | --- | --- |
| `{{ name }}` | Nom du producteur. | "Bonjour {{ name }}," |
| `{{ permanence }}` | Nom de la permanence. | "Pour la {{ permanence }}..." |
| `{{ permanence_link }}` | Lien cliquable vers la permanence. | "Commande pour {{ permanence_link }}." |
| `{{ order_empty }}` | Vrai si aucune commande n'a été passée à ce producteur. | Condition : afficher "Aucune commande cette semaine" si vide. |
| `{{ duplicate }}` | Vrai si la commande est fournie en double (deux exemplaires). | Condition : prévenir que le duplicata est joint. |
| `{{ order_download_link }}` | Bouton pour télécharger le bon de commande du producteur (xlsx). — requise : réinsérée automatiquement si absente | Télécharger votre bon de commande : {{ order_download_link }}. |
| `{{ signature }}` | Signature de l'équipe. — requise : réinsérée automatiquement si absente | Terminer le mail par {{ signature }}. |

*Balises requises: `{{ order_download_link }}`, `{{ signature }}`.*

#### Mail à l'équipe de préparation

| Balise | Ce qu'elle affiche | Exemple d'usage |
| --- | --- | --- |
| `{{ permanence_link }}` | Lien vers la permanence concernée. | "Préparation pour {{ permanence_link }}." |
| `{{ board_composition }}` | Composition de l'équipe inscrite. | "Équipe : {{ board_composition }}." |
| `{{ permanence_board_reminder }}` | Rappel des tâches/permanences auxquelles le membre est inscrit. — requise : réinsérée automatiquement si absente | Afficher automatiquement "Vous êtes inscrit à l'accueil". |
| `{{ signature }}` | Signature de l'équipe. — requise : réinsérée automatiquement si absente | Terminer le mail par {{ signature }}. |

*Balises requises: `{{ permanence_board_reminder }}`, `{{ signature }}`.*

**Alias dépréciés**: `{{ long_basket_name }}` → `{{ name }}`, `{{ short_basket_name }}` → `{{ basket_name }}`, `{{ board_composition_and_description }}` → `{{ board_composition }}`, `{{ long_profile_name }}` → `{{ name }}`. fonctionnent toujours et sont réécrits vers la balise canonique à l'envoi

**Balises retirées**: `{{ last_balance }}`, `{{ on_hold_movement }}`, `{{ payment_needed }}`. toujours acceptées dans les modèles existants mais rendues vides ; un avertissement s'affiche dans l'aperçu admin
<!-- email-tag-docs:end -->

> **Bon réflexe :** après modification d'un modèle de mail, faites un test avec un petit groupe ou une permanence de test avant un envoi réel.

## Sondages / décisions

Menu : **Gérer > Sondages / Décisions** (si activé). Cet outil permet de consulter les membres ou de garder une trace formelle d'une décision collective.

### À quoi ça sert ?

- **Sondage :** recueillir l'avis des membres avant de choisir.
- **Décision :** documenter un choix validé par le groupe.

### Exemples

| Besoin | Utilisation | Résultat attendu |
| --- | --- | --- |
| Choisir un nouveau créneau de distribution | Créer un sondage avec plusieurs options horaires. | Voir rapidement l'option préférée des membres. |
| Valider un nouveau producteur | Créer un sondage ou une décision selon votre gouvernance. | Garder une trace claire de l'avis ou du choix du groupe. |
| Décider d'une cotisation exceptionnelle | Documenter la décision et ses modalités. | Les coordinateurs savent ce qui a été décidé et quand. |

## Astuces et bonnes pratiques

- **Avant ouverture :** vérifier producteurs, produits, prix, stock, dates, points de livraison et texte du mail.
- **Pendant la commande :** éviter les changements structurels majeurs ; privilégier un ajustement en caisse ou un imprévu.
- **Avant facturation :** contrôler les non livrés, consignes, cotisations, imprévus et totaux.
- **Traçabilité :** utilisez "Non livré" ou "Non remise" plutôt que de supprimer une ligne ; cela garde l'historique de ce qui avait été commandé.
- **Communication :** testez les modèles d'email et consultez le journal des emails en cas de doute.
- **Exports :** utilisez-les comme outil de contrôle avant facture, pas seulement après.

> **Besoin d'aide ?** Cherchez de l'aide auprès des autres membres de votre groupe et faites des recommandations d'amélioration auprès de Patrick Colmant ([<pcolmant@repanier.be>](mailto:<pcolmant@repanier.be>)).

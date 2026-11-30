# BankAccount — statuts, justifications et règles

## Modèle conceptuel

Deux axes distincts, **à ne pas mélanger** :

| Axe | Champ | Rôle | Exemples |
|---|---|---|---|
| **Rôle comptable** | `operation_status` (`BankMovement`) | Mécanique comptable : ancrage, génération, annulation facture, soldes, rapports | `LATEST_TOTAL`, `NOT_LATEST_TOTAL`, `CALCULATED_INVOICE`, `PROFIT`, `TAX`, `MEMBERSHIP_FEE`, `COMPENSATION` |
| **Justification métier** | `business_reason` (`BankAccountBusinessReason`) | Pourquoi le mouvement manuel existe ; saisie/admin/import | `CUSTOMER_PAYMENT`, `CUSTOMER_REFUND`, `PRODUCER_WAIVER`, `GROUP_EXPENSE`, `GROUP_INCOME`, `PRODUCER_PAYMENT` |

Règles :
- Les mouvements **générés/ancrages** portent un `operation_status` comptable ; `business_reason` est normalement vide.
- Les mouvements **manuels explicites** portent un `business_reason` et un `operation_status` comptable (par défaut `NOT_LATEST_TOTAL` pour une saisie manuelle non totale).
- Les 450-490 ne sont **plus** des valeurs de `BankMovement` : ce sont des valeurs de `BankAccountBusinessReason`.

## 1. Justifications métier (`business_reason`)

Validées par `BankAccount.validate_explicit_movement()` (`repanier/models/bankaccount.py`) et exposées en admin comme “Justification”.

| Justification | Code | Sens / contrepartie | Règles principales |
|---|---:|---|---|
| `CUSTOMER_PAYMENT` | `450` | Client, entrée | Client obligatoire, pas de producteur ; `bank_amount_in > 0`, `bank_amount_out == 0` ; pas de facture producteur ; si facture client liée, facture non nulle. |
| `CUSTOMER_REFUND` | `455` | Client, sortie | Client obligatoire, pas de producteur ; `bank_amount_out > 0`, `bank_amount_in == 0` ; pas de facture producteur ; si facture client liée, facture non nulle. Cas d’usage : trop-perçu remboursé, frais divers remboursés au membre. |
| `PRODUCER_WAIVER` | `460` | Producteur, sortie normale / entrée inhabituelle | Producteur obligatoire, pas de client ; montant non nul. Sortie = normal ; entrée = inhabituelle, nécessite `confirm_unusual_direction` + commentaire avec marqueur `UNUSUAL_DIRECTION_CONFIRMED`. |
| `GROUP_EXPENSE` | `480` | Groupe, sortie | Ni client ni producteur ; `bank_amount_out > 0`, `bank_amount_in == 0` ; pas de facture métier. |
| `GROUP_INCOME` | `485` | Groupe, entrée | Ni client ni producteur ; `bank_amount_in > 0`, `bank_amount_out == 0` ; pas de facture métier. |
| `PRODUCER_PAYMENT` | `465` | Producteur, sortie normale / entrée inhabituelle | Producteur obligatoire, pas de client ; montant non nul. Sortie = normal (paiement/régularisation au producteur) ; entrée = inhabituelle avec confirmation. Fusionne l’ancien `PRODUCER_DRAW` et `PRODUCER_CLAIMED_AMOUNT`. |

## 2. Rôles comptables (`operation_status`)

### Ancrage / total

| Statut | Code | Rôle | Usage code |
|---|---:|---|---|
| `NOT_LATEST_TOTAL` | `100` | Défaut / non dernier total | Défaut du modèle. Ancien `LATEST_TOTAL` rétrogradé lors de la création d’un nouveau dernier total (`models/permanence.py`). Peut aussi représenter des mouvements historiques non qualifiés. |
| `LATEST_TOTAL` | `400` | Dernier total / point d’ancrage | Créé à l’ouverture compte (`BankAccount.open_account`) et lors des clôtures/facturations. `get_latest_total()` le recherche. Les dates de mouvements doivent être >= date du dernier total. Un seul actif attendu. |

### Générés comptablement

Ces statuts ne sont pas destinés à la saisie manuelle normale.

| Statut | Code | Rôle | Usage code |
|---|---:|---|---|
| `MEMBERSHIP_FEE` | `150` | Cotisation | Inclus dans `INVOICE_CANCEL_OPERATION_STATUSES`. Rare dans les scans. |
| `COMPENSATION` | `200` | Compensation | Inclus dans `INVOICE_CANCEL_OPERATION_STATUSES`. Rare. |
| `PROFIT` | `210` | Profit/perte généré | Créé en clôture (`generate_bank_account_movement`) pour le groupe d’achat. Filtre “Losses and profits” ; affichage italique ; inclus annulation facture. |
| `TAX` | `220` | Taxe générée (legacy) | Plus de création en code courant trouvée ; toujours reconnu dans filtres, affichage italique, et `INVOICE_CANCEL_OPERATION_STATUSES`. Conserver pour compatibilité des données existantes. |
| `CALCULATED_INVOICE` | `250` | Mouvement calculé de facture | Créé lors des traitements de facturation/clôture. Inclus dans `INVOICE_CANCEL_OPERATION_STATUSES`. |

## 3. Statuts legacy / absents

| Statut | Code | État |
|---|---:|---|
| `NEXT_LATEST_TOTAL` | `300` | Absent du code et des scans (0 occurrence). Ne pas réintroduire sans décision explicite. |
| `PAYMENT_RECEIVED` (ancien) | `450` | Remplacé par `BankAccountBusinessReason.CUSTOMER_PAYMENT` (même code 450, axe justification). Ne plus utiliser comme `operation_status`. |

## 4. Synthèse scan 10 sites

| Statut | Libellé | Total | Présence |
|---|---|---:|---|
| `100` | `NOT_LATEST_TOTAL` | 24903 | Tous les sites |
| `150` | `MEMBERSHIP_FEE` | 1 | 1 site |
| `200` | `COMPENSATION` | 35 | 2 sites |
| `210` | `PROFIT` | 1196 | 8 sites |
| `220` | `TAX` | 39 | 2 sites |
| `250` | `CALCULATED_INVOICE` | 14013 | 8 sites |
| `400` | `LATEST_TOTAL` | 10 | Tous les sites (1 par site, ancre normale) |

Absents : `300`, `450-490` en tant que données historiques business reason/ancien statut explicite. Les justifications 450-490 sont désormais introduites pour les nouveaux flux manuels.

## 5. Règles par mode comptable

| Mode | Attendu | Anomalie / prudence |
|---|---|---|
| `INTERNAL_BANK` | Rôles comptables 100/150/200/210/220/250/400 + justifications manuelles (`450,455,460,465,480,485`) selon besoin | Statuts invalides, totaux incohérents, justification incompatible avec le contenu. |
| `PRODUCER_SELLER` | Principalement ancrages/technique ; pas de caisse centrale de groupe | Justifications de caisse centrale (draw/refund/payment group) à éviter sauf cas métier très explicite. |
| `SIMPLE_ORDERS` | `LATEST_TOTAL` d’initialisation attendu | Tout autre mouvement bancaire hors initialisation/legacy contrôlé = anomalie à auditer, pas à corriger silencieusement. |

## 6. Facturation / rattachement

Dans `Permanence.invoice(payment_date)` (`repanier/models/permanence.py`) :

- Les mouvements `PROFIT/TAX` du groupe d’achat non facturés (`customer_invoice__isnull=True, producer_invoice__isnull=True, operation_status__in=[PROFIT,TAX], customer_id=buyinggroup, operation_date__lte=payment_date`) sont rattachés à la facture client du groupe.
- Les mouvements client non facturés (`customer_invoice__isnull=True, producer_invoice__isnull=True, customer__isnull=False, operation_date__lte=payment_date`) sont rattachés à la `CustomerInvoice` du client pour la permanence (créée si absente), avec mise à jour soldes/facture.
- Les mouvements producteur non facturés (`producer__isnull=False`) suivent le même principe vers `ProducerInvoice`.

Le rattachement est matérialisé par `BankAccount.customer_invoice_id` / `producer_invoice_id` (et souvent `permanence_id`).

## 7. Table de décision (contenu + statut actuel)

Objectif : proposer le statut/rôle cible le plus sûr, sans casser l’historique.

| Priorité | Règle | Effet |
|---:|---|---|
| 1 | Protéger ancrages/totaux | `LATEST_TOTAL` / `NOT_LATEST_TOTAL` ne sont pas des justifications métier. |
| 2 | Protéger générés | `CALCULATED_INVOICE`, `PROFIT`, `TAX`, `MEMBERSHIP_FEE`, `COMPENSATION` : conserver sauf preuve comptable forte. |
| 3 | Valider les justifications explicites | `CUSTOMER_PAYMENT/REFUND`, `PRODUCER_WAIVER/PAYMENT`, `GROUP_EXPENSE/INCOME` doivent respecter `validate_explicit_movement()`. |
| 4 | Déduire du contenu | Client/producteur/facture/sens du montant. |
| 5 | Ambiguïté | Ne pas changer automatiquement ; revue comptable. |

### Matrice rapide

| Contenu observé | Candidat `business_reason` | Si `operation_status` est généré | Si ancrage total | Si manuel/ambigu |
|---|---|---|---|---|
| Client seul, entrée | `CUSTOMER_PAYMENT` | Ne pas changer auto ; revue | Revue | Appliquer si preuve claire |
| Client seul, sortie | `CUSTOMER_REFUND` | Revue | Revue | Appliquer si preuve claire |
| Producteur seul, paiement/régularisation | `PRODUCER_PAYMENT` | Revue | Revue | Appliquer si preuve claire ; entrée inhabituelle = confirmation requise |
| Producteur seul, abandon/remise | `PRODUCER_WAIVER` | Revue | Revue | Appliquer si preuve claire ; entrée inhabituelle = confirmation requise |
| Ni client ni producteur, sortie | `GROUP_EXPENSE` | Revue | Revue | Appliquer si preuve claire |
| Ni client ni producteur, entrée | `GROUP_INCOME` | Revue | Revue | Appliquer si preuve claire |
| Ligne sans client/producteur servant d’ancrage | aucun (rôle total) | Revue | `LATEST_TOTAL` / `NOT_LATEST_TOTAL` | Revue |

## 8. Notes d’implémentation

- `BankAccount.validate_explicit_movement()` accepte `business_reason` (canonique) et garde un fallback compat si un ancien code 450-490 arrive en `operation_status`.
- `get_closest_to()` ne sélectionne que les lignes sans client/producteur avec `operation_status` dans `LATEST_TOTAL/NOT_LATEST_TOTAL`, pour éviter qu’un mouvement groupe (ex. `GROUP_EXPENSE/INCOME`) soit pris comme ancrage.
- L’admin utilise `business_reason` comme “Justification” ; `get_justification` affiche `business_reason` si présent, sinon `operation_status`.
- `migrate_product_reference.py` contient des helpers de nettoyage/migration (sentinelles initiales, qualification buying group) à exécuter avec prudence (`--dry-run`).

## 9. Emplacements exports (repères)

- **Déclenchement** : `repanier/views/accounting_exports_view.py`.
- **Génération Excel** : `repanier/xlsx/xlsx_accounting_exports.py` (`export_member_accounts_response`, `export_producer_accounts_response`, etc.).

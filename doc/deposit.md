## Modèles

- **`DepositContainerType`** (`repanier/models/preparation.py`) : type de contenant consigné. Champs : `code` (unique), `label`, `unit_credit` (`ModelRepanierMoneyField`, crédit par contenant retourné net), `is_active`, `sort_order`. Tri par `sort_order, label`.
- **`DepositReceipt`** (`repanier/models/preparation.py`) : reçu de retour/manque de consigne. Champs : `uuid`, `permanence`, `customer` (nullable), `container_type`, `returned_count`, `missing_count`, `credit_amount`, `status` (`PreparationSyncEvent.STATUS_CHOICES`: created/applied/conflict/rejected), `client_timestamp`, `server_timestamp`, `accounting_applied_at`, `accounting_status`. Contraintes/index : unique `(permanence, uuid)`, index `(permanence, customer, container_type)`. Plusieurs reçus possibles pour le même client/type/permanence.

## Saisie terrain (préparation hors-ligne)

- UI : modal “Retour / manque de consigne” dans `repanier/templates/repanier/preparation/preparation_page.html` (client, type de contenant, `Returned`, `Missing`).
- JS : `queueDepositReceipt` dans `repanier/static/repanier/js/preparation-offline.js` enfile un événement `operation: "deposit_receipt"` avec `container_type_id`, `customer_id`, `returned_count`, `missing_count`, puis lance la synchro de file (`synchronizeQueue`).

## Traitement sync (`repanier/preparation_sync.py`)

Pour `operation == "deposit_receipt"` :

1. **Flag consignes** : si `AccountingPolicy.use_deposits()` est faux, événement rejeté (`deposits_disabled`).
2. **Validation** : `container_type_id` requis ; type doit exister et être `is_active=True` ; `customer_id` optionnel (si présent, client chargé) ; `returned_count`/`missing_count` entiers >= 0 sinon rejet `invalid_deposit_count`.
3. **Calcul crédit** : `net = returned_count - missing_count`.  
   `credit_amount = (container_type.unit_credit.amount * Decimal(net)).quantize(0.01)`.  
   Le net peut être négatif si `missing > returned` (pénalité/débit de consigne).
4. **Création** : crée un `DepositReceipt` avec `status=APPLIED`, `client_timestamp`, `credit_amount`. Marque l’événement sync `APPLIED`. Retourne `receipt_id` et `credit_amount`.

## Clôture préparation / application comptable (`repanier/preparation_closure.py`)

Lors de la clôture de préparation :
- sélectionne les `DepositReceipt` `status=APPLIED`, `accounting_status=""` pour la permanence ;
- les marque `accounting_status="applied"` et renseigne `accounting_applied_at` ;
- recalcule ensuite `permanence.calculate_order_amount()`.

Les reçus ne créent pas de `BankAccount` direct ; leur effet passe par le recalcul de facture.

## Impact facture client (`repanier/models/invoice.py`)

Dans le calcul de facture client, après calcul des totaux/TVA/dépôt :

- agrège les `DepositReceipt` appliqués pour `permanence_id`, `customer_id`, `accounting_status="applied"` : `Sum(credit_amount)`.
- applique le crédit en réduisant le delta prix TTC :  
  `delta_price_with_tax = (delta_price_with_tax - applied_deposit_credit).quantize(0.01)`.
- puis calcule transport/arrondi.

Effet : un crédit positif diminue le montant dû ; un crédit négatif (net manquant) l’augmente, via `delta_price_with_tax`.

## À distinguer de la consigne produit

La “consigne produit” (`Item.unit_deposit`, `Purchase.deposit`, `CustomerInvoice.total_deposit`, contrôlée par `REPANIER_SETTINGS_USE_DEPOSITS`) est la consigne facturée à l’achat. Les “retours vidanges” (`DepositReceipt`) sont les retours/manques enregistrés en préparation et appliqués comme crédit/delta sur la facture.

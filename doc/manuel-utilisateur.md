# Manuel utilisateur Repanier

Ce manuel s’adresse aux utilisateurs occasionnels de Repanier : membres qui passent commande de temps en temps, et gestionnaires qui utilisent ponctuellement la caisse ou les exports.

> Ce document décrit les fonctions principales connues du projet. Il ne remplace pas la formation locale de votre groupe.

## 1. Connexion

- Connectez-vous avec votre **adresse e-mail** et votre mot de passe.
- Si vous oubliez votre mot de passe, utilisez la procédure de réinitialisation proposée par l’écran de connexion.
- Après plusieurs tentatives incorrectes, le compte peut être temporairement verrouillé. Attendez la fin du délai indiqué ou réinitialisez votre mot de passe.

## 2. Commander

- Depuis le menu, ouvrez la permanence/livraison ouverte.
- Choisissez les produits et quantités souhaités.
- Vérifiez votre panier avant la fermeture des commandes.
- Selon la configuration du groupe, un point de livraison peut être demandé.

**Bon à savoir**
- Une commande peut être modifiée tant que la permanence est ouverte.
- Une fois la commande fermée, les quantités sont préparées/facturées selon l’organisation du groupe.

## 3. S’inscrire à une tâche

- Ouvrez l’écran **Inscription aux tâches**.
- Sélectionnez la tâche/permanence proposée.
- Validez votre inscription.

Si un message d’erreur apparaît, rechargez la page et réessayez. Si le problème persiste, contactez un coordinateur.

## 4. Caisse (gestionnaires)

La Caisse sert à contrôler et facturer une permanence clôturée (`SEND`).

### Accès
- Disponible en mode comptable avec banque interne.
- Accessible aux gestionnaires de facturation, gestionnaires de commande et superutilisateurs.
- La caisse n’affiche que les permanences à facturer (`SEND`).

### Utilisation
- **Sélection de la permanence** : choisissez la permanence dans la liste en haut.
- **Producteurs** : vérifiez le montant calculé par Repanier et le montant réclamé par le producteur. Saisissez la référence comptable si nécessaire.
- **Produits** : cliquez sur “Produits” pour voir le détail. Le bouton “Ajuster” permet de corriger une quantité, un prix, ou d’appliquer une règle de 3 (selon le cas).
- **Imprévus** : ajoutez un achat imprévu via le panneau “Imprévus”.
- **Quantités à zéro** : si une ligne commandée n’a pas de quantité facturée, indiquez “Livré” ou “Non livré”.

### Rôles
- **Gestionnaire de facturation** : peut confirmer la facturation.
- **Gestionnaire de commande** : peut préparer/vérifier la caisse, mais ne peut pas confirmer la facturation.

### Après facturation
- L’écran de confirmation affiche les paiements à effectuer.
- Cliquez sur “Retour à la caisse” pour passer à la permanence suivante. S’il n’y en a plus, Repanier indique qu’il n’y a aucune permanence à traiter.

## 5. Exports (gestionnaires)

L’écran Exports permet de prévisualiser et télécharger des fichiers XLSX.

- Choisissez les filtres (année, permanence, producteur, membre, etc.).
- Utilisez **Aperçu** pour vérifier les premières lignes.
- Utilisez **Télécharger** pour obtenir le fichier.

Les rapports visibles dépendent du mode comptable :
- La section **Facturation / Comptabilité** n’est visible qu’en mode banque interne.
- En mode **Commandes simples**, les rapports “Liste des achats (permanence)” et “Trace de préparation” sont masqués.

## 6. Bonnes pratiques

- Vérifiez toujours la permanence sélectionnée avant de valider.
- En caisse, utilisez “Aperçu de la répartition” avant d’enregistrer une règle de 3.
- En cas de doute sur un montant, comparez le montant calculé par Repanier et la facture fournisseur avant confirmation.
- Rechargez la page (Ctrl+F5) après une mise à jour si l’affichage semble ancien.

## 7. Besoin d’aide

Contactez un coordinateur ou le gestionnaire du groupe en indiquant :
- la page concernée,
- la permanence,
- le message d’erreur éventuel,
- ce que vous attendiez.

# Bot Vinted : alertes de bonnes affaires

Le bot lit les nouvelles annonces Vinted pour chaque recherche de `config.json`. Il compare leur prix au prix médian des annonces similaires et t'envoie une notification sur ton téléphone (appli **ntfy**) quand il trouve une affaire.

- **Mode « revente »** : le prix est entre 40 et 150 €, et le bénéfice net estimé dépasse 20 € une fois déduits les frais de protection acheteur, l'envoi et l'emballage.
- **Mode « perso »** (Alo Yoga, On Cloud) : article neuf, en taille L ou XL, moins cher que la médiane.

Chaque alerte contient une **offre conseillée** (prix − 10 €, ou 80 % du prix pour les petits prix) et un message à copier pour le vendeur. Le bot ne se connecte jamais à ton compte Vinted et n'achète rien.

---

## 1. Installer ntfy sur ton téléphone (2 min)

1. Installe l'appli **ntfy** (App Store ou Google Play).
2. Appuie sur **+** et abonne-toi à un sujet au nom unique et difficile à deviner, par exemple `vinted-tonprenom-<lettres et chiffres au hasard>`.
   ⚠️ Toute personne qui connaît ce nom peut lire tes alertes : ne le partage pas.

## 2. Faire tourner le bot gratuitement 24 h/24 avec GitHub (10 min)

1. Crée un compte gratuit sur **github.com**.
2. Clique sur **New repository**. Donne-lui un nom, par exemple `bot-vinted`, choisis **Public** (les minutes sont illimitées en public), puis **Create**.
3. Clique sur **uploading an existing file** et dépose **tout le contenu** du dossier `vinted-bot`, y compris le dossier `.github`. Valide avec **Commit changes**.
   Si le dossier `.github` ne passe pas par glisser-déposer : clique sur **Add file → Create new file**, tape `.github/workflows/vinted-bot.yml` comme nom, puis colle le contenu du fichier.
4. Va dans **Settings → Secrets and variables → Actions → New repository secret**. Mets `NTFY_TOPIC` comme nom et ton sujet ntfy (ex. `vinted-tonprenom-<lettres et chiffres au hasard>`) comme valeur.
5. Va dans l'onglet **Actions**, active les workflows si GitHub le demande, puis ouvre **Bot Vinted → Run workflow** pour faire un premier essai.

Ensuite, le bot tourne tout seul toutes les 15 minutes environ.

> GitHub met en pause les tâches planifiées d'un dépôt public après 60 jours sans activité. Il suffit de modifier un fichier (ou de cliquer sur « Enable workflow ») pour le relancer.

### Si Vinted bloque GitHub

Vinted bloque parfois les serveurs. Si l'onglet Actions affiche des erreurs `403` à chaque passage, lance plutôt le bot sur ton ordinateur (voir ci-dessous).

## 3. (Option) Le faire tourner sur ton ordinateur

Installe Python 3 (python.org), puis, dans le dossier du bot :

```
python vinted_bot.py --test-notif   # vérifie que la notification arrive
python vinted_bot.py --dry-run      # affiche les affaires sans notifier
python vinted_bot.py --loop         # tourne en continu (toutes les 15 min)
```

Mets ton sujet ntfy dans `"ntfy_topic"` de `config.json` pour cet usage.

---

## Personnaliser `config.json`

| Réglage | Rôle |
|---|---|
| `watches` | La liste des recherches. Copie un bloc pour en ajouter une. |
| `search` | Le texte tapé dans la recherche Vinted. |
| `brands` | Les marques acceptées, écrites comme sur Vinted. Laisse `[]` pour toutes. |
| `sizes` | Les tailles acceptées (`["L","XL"]`). Laisse `[]` ou supprime la ligne pour toutes. |
| `conditions` | `neuf_avec_etiquette`, `neuf_sans_etiquette`, `tres_bon_etat`, `bon_etat`, `satisfaisant` |
| `price_min` / `price_max` / `min_profit` | Ton budget et le bénéfice minimum (mode revente). |
| `resale_discount` | Prudence : 0.85 veut dire que tu revends à 85 % de la médiane des annonces en ligne. |
| `costs` | Protection acheteur (0,70 € + 5 %), envoi et emballage. Ajuste-les selon tes vrais frais. |
| `"enabled": false` | Ajoute cette ligne dans un bloc pour couper une recherche sans la supprimer. |

## À savoir

- Les prix de référence viennent des **annonces en ligne**, pas des ventes réelles. C'est une estimation.
- Le bot **n'authentifie pas** les articles. Méfie-toi des prix trop bas sur Stone Island, Arc'teryx ou The North Face : demande des photos de l'étiquette et utilise toujours le paiement Vinted.
- Le bot utilise l'API interne du site Vinted, qui n'est pas officielle. Il l'interroge lentement, mais Vinted peut changer son site ou bloquer les requêtes à tout moment.

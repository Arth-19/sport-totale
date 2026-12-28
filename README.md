# Sport sur La Totale

Guide TV sport personnel et non officiel : ce qui passe en ce moment, et le programme à venir, sur les chaînes CANAL+, beIN SPORTS et Eurosport.

## Installation (une seule fois)

1. Sur github.com, crée un dépôt **public** nommé `sport-totale` (bouton **New**), sans cocher de fichier à ajouter.
2. Dans le dépôt : **Settings > Pages > Build and deployment > Source** : choisis **GitHub Actions**.
3. Reviens sur l'accueil du dépôt, clique sur **uploading an existing file** et glisse **tout le contenu** du dossier décompressé, y compris le dossier `.github`. Valide avec **Commit changes**.
4. Onglet **Actions** : la mise à jour démarre seule. Une coche verte apparaît au bout de quelques minutes.
5. L'app est à l'adresse `https://TON-PSEUDO.github.io/sport-totale/`.

**Si rien n'apparaît dans Actions**, le dossier `.github` n'a pas été envoyé : **Add file > Create new file**, nomme le fichier `.github/workflows/maj.yml`, colle le contenu du fichier du même nom, puis valide.

**Si la première exécution échoue sur Pages**, vérifie l'étape 2, puis **Actions > Mise à jour du guide > Run workflow**.

## Ensuite

- Mise à jour deux fois par jour, vers 6h et 17h (une heure plus tard en été). GitHub peut avoir un peu de retard.
- Pour forcer une mise à jour : **Actions > Mise à jour du guide > Run workflow**.
- Pour arrêter : **Actions > Mise à jour du guide > ⋯ > Disable workflow**.
- Si GitHub suspend la tâche après une longue inactivité, un bouton dans **Actions** permet de la réactiver.

## Contenu

| Fichier | Rôle |
|---|---|
| `site/index.html` | la page |
| `maj.py` | lit les guides TV et classe les programmes |
| `historique.json` | mémoire des diffusions, pour dater les rediffusions |
| `.github/workflows/maj.yml` | la mise à jour automatique |

Sources : guides XMLTV publics (riverpso/epg, la-dolce-data/calcio-epg, waastudios/Cathy-epg, hectorzin/epg, xmltvfr.fr) et calendriers openfootball.
Le statut direct ou rediffusion est déduit, il peut se tromper.

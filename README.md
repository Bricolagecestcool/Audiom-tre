# Audiometre Bouchons

Audiometre Bouchons est un outil experimental pour comparer l'attenuation de bouchons d'oreille et visualiser des mesures de seuils auditifs dans le navigateur.

Le projet contient :

- un plugin WordPress public, utilisable avec le shortcode `[audiometre_bouchons]` ;
- une version web autonome dans `web-app/` ;
- une ancienne version locale Python dans `audiometre_bouchons.py`.

## Avertissement

Cet outil n'est pas un dispositif medical et ne remplace pas un audiogramme realise par un professionnel de sante avec du materiel calibre.

Les valeurs mesurees dependent du casque, du volume systeme, du navigateur, de l'environnement sonore et de la methode de calibration. Ne pas utiliser l'outil sur une oreille douloureuse, fragile ou hyperacousique.

## Fonctionnalites

- Mesure d'attenuation sonore par bouchon d'oreille.
- Mode "test type ORL" avec davantage de frequences.
- Ordre des frequences randomise a chaque serie.
- Reglage des seuils de depart en dBFS par frequence.
- Import d'une courbe de reponse casque.
- Import/export Excel.
- Visualisation interactive des courbes.
- Filtres par sujet, oreille, mode et bouchon.
- Moyenne de reduction reelle, min/max, intervalle de confiance et bande moyenne optionnelle.

## Installation WordPress

1. Creer le fichier ZIP du plugin depuis le dossier `wordpress-plugin/audiometre-bouchons`.
2. Dans WordPress, aller dans `Extensions > Ajouter une extension`.
3. Cliquer sur `Televerser une extension`.
4. Envoyer le ZIP du plugin.
5. Activer l'extension `Audiometre Bouchons`.
6. Creer une page WordPress.
7. Ajouter un bloc `Code court` ou `Shortcode`.
8. Coller :

```text
[audiometre_bouchons]
```

La page doit etre servie en HTTPS pour un fonctionnement fiable de l'audio dans les navigateurs modernes.

## Donnees et confidentialite

Dans la version actuelle, les mesures restent dans le navigateur du visiteur. L'application ne transmet pas les donnees au serveur.

L'import/export Excel se fait localement dans le navigateur.

## Dependances web

La version WordPress charge actuellement ces bibliotheques depuis CDN :

- Plotly pour les graphiques ;
- ExcelJS pour l'export XLSX avance ;
- SheetJS pour certains imports/exports XLSX.

Une version future pourra embarquer ces dependances directement dans le plugin pour limiter les appels externes.

## Version locale Python

La version historique locale peut etre lancee avec Python 3.10 ou plus recent :

```bash
python -m pip install -r requirements.txt
python audiometre_bouchons.py
```

Sur Windows, le projet contenait aussi un lanceur local, mais les executables generes ne sont pas destines a etre suivis dans Git.

## Structure du projet

```text
.
├── wordpress-plugin/
│   └── audiometre-bouchons/
│       ├── audiometre-bouchons.php
│       ├── assets/
│       │   ├── app.css
│       │   └── app.js
│       └── templates/
│           └── app.php
├── web-app/
│   ├── index.html
│   ├── app.css
│   └── app.js
├── audiometre_bouchons.py
├── requirements.txt
├── LICENSE
└── README.md
```

## Publier sur GitHub

Creer un depot vide sur GitHub, puis lancer :

```bash
git init
git add .
git commit -m "Initial open source release"
git branch -M main
git remote add origin https://github.com/TON-COMPTE/audiometre-bouchons.git
git push -u origin main
```

Remplacer `TON-COMPTE` par le nom du compte ou de l'organisation GitHub.

## Licence

Ce projet est publie sous licence MIT. Voir le fichier `LICENSE`.

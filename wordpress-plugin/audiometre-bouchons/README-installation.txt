Installation WordPress
======================

1. Dans WordPress, aller dans Extensions > Ajouter une extension.
2. Cliquer sur Televerser une extension.
3. Envoyer le fichier audiometre-bouchons.zip.
4. Activer l'extension "Audiometre Bouchons".
5. Creer une page WordPress non liee au menu.
6. Ajouter un bloc "Code court" ou "Shortcode".
7. Coller :

[audiometre_bouchons]

8. Enregistrer la page, puis la tester en HTTPS.

Notes importantes
=================

- Le navigateur demandera parfois l'autorisation audio au premier lancement.
- L'outil reste local au navigateur du visiteur : les mesures ne sont pas envoyees au serveur.
- L'import/export Excel se fait directement dans le navigateur.
- Les dependances Plotly, ExcelJS et SheetJS sont chargees depuis CDN pour cette premiere version.
- Pour une version finale 100% autonome, on pourra embarquer ces librairies dans le plugin.


# Atlas Aqua10

Ouvrez **[index.html](index.html)** depuis le disque dans un navigateur récent. Le fichier est autonome. Aucun serveur, compte ou paquet à installer. Le bouton **Démo** affiche un musée imaginaire entièrement généré par le code.

## Ouvrir ses propres cartes

1. Repérez l’identifiant de la carte avec `get_plans`.
2. Pour le plan, appelez `get_geometrie(carte_id=…)` et récupérez le fichier désigné par `grilles_json`. Pour une sauvegarde, utilisez `get_laser(carte_id=…, source="archive")` et le fichier désigné par `couches_json`. Pour une autre version, ajoutez un `horodatage` de la liste `versions`.
3. Si le serveur MCP se trouve sur une autre machine, copiez le fichier JSON sur l’appareil de consultation. Dans Atlas, cliquez sur **Ouvrir JSON** ou glissez le fichier sur la page. La réponse de l’outil contient un chemin vers le fichier et ne suffit pas à le remplacer.

L’atlas reste hors ligne. Il ne commande jamais le robot et ne conserve rien dans le stockage du navigateur. Les fichiers lus peuvent décrire un logement en détail. Conservez-les en dehors du dépôt public.

## Explorer et mesurer

- Déplacez le plan en faisant glisser la carte. Utilisez deux doigts, la molette ou les boutons **+** et **−** pour zoomer. **Cadrer** rétablit la vue entière.
- Cochez les calques voulus. Les nombres dans la légende indiquent le nombre d’éléments quand il est disponible. Touchez une case pour consulter ses coordonnées et ses codes.
- Activez **Mesurer** et touchez deux points. La distance droite est calculée en mètres dans le plan XY. Une autre paire de points remplace la mesure. La précision dépend de la grille, du plan et du pointage.
- Au clavier, placez le focus sur le plan. Les flèches déplacent la vue, **+** et **−** changent le zoom, **Début** recadre, **M** active la mesure et **Échap** la quitte.

## Comparer deux sauvegardes

Sélectionnez deux archives en une fois ou choisissez **Comparer avec une archive** après avoir ouvert la première. L’atlas les ordonne par horodatage. **A** est la plus ancienne. **B** est la plus récente.

La vue **Écarts** superpose aux pièces de B les cases d’obstacles inchangées, ajoutées, retirées ou dont le code a changé. Elle compare les coordonnées absolues en millimètres des centres de cases de 50 mm, dans la seule intersection des fenêtres. Un doublon identique compte une fois. Une couche absente, deux cartes différentes, deux dates identiques ou des fenêtres incompatibles empêchent la comparaison. Une archive sans fenêtre peut être consultée seule si elle contient des points.

Les variations de cartographie peuvent aussi résulter d’une différence de couverture ou d’un recalage. Une modification ne prouve ni un déplacement réel ni la présence d’une personne.

## Ce que l’atlas représente

- Le plan utilise les matrices `pixel[x][y]`, leur `origine_mm` et leur `pas_mm`. X croît vers la droite et Y vers le haut. Les couleurs des pièces sont conventionnelles. Les contours de meubles et les centres de pièces sont indicatifs.
- Les archives affichent les grilles disponibles, les obstacles, les points `rlaser`, les bordures de tapis, les seuils, les codes LDS et des couches historiques. Les points hors fenêtre sont exclus. Certaines positions peuvent appartenir à une autre carte.
- **Aucune hauteur n’est mesurée.** Les codes LDS, SLAM et Wi-Fi sont des valeurs brutes. La page n’interprète ni le fichier NPY de la grille fine, ni le PLY, ni les hypothèses de mobilier LDS dans leur repère local. Les archives ne décrivent pas une observation en direct.

## Vérifier hors ligne

Depuis la racine du dépôt, avec Node.js récent et sans installer de dépendances, exécutez `node --test atlas/test_atlas.cjs`. Les tests extraient le code de lecture du HTML et utilisent uniquement des données synthétiques.

Pour un contrôle visuel, ouvrez le HTML hors connexion. Dans la démo, passez de **Plan** à **Écarts**. La comparaison doit donner cinq ajouts, trois retraits et un changement de code. Essayez ensuite deux points de mesure et le retour par **Cadrer**.

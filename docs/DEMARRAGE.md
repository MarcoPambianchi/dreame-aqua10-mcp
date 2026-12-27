# Du téléchargement à la première pièce

[Accueil](../README.md) · [Configuration complète](INSTALLATION.md) · [Guide des outils](OUTILS.md) · [English](ENGLISH.md)

Ce parcours utilise le terminal du PC qui hébergera le serveur. Aucun agent IA ni logiciel domotique n’est requis. Pour les fonctions connectées, il faut un **Dreame Aqua10 Ultra Roller Complete** déjà associé à votre compte Dreamehome. Le seul modèle validé porte la référence `dreame.vacuum.r9547a`, région Europe. L’application du fabricant reste utile pour vérifier les résultats.

## 1. Préparer Linux

La cible testée est Linux x86-64, Ubuntu 24.04. Le robot et l’ordinateur doivent pouvoir accéder à Internet. Sur Ubuntu, vous pouvez préparer les dépendances système avec les commandes suivantes si elles manquent.

```bash
sudo apt-get update
sudo apt-get install git build-essential unzip ffmpeg gnome-keyring dbus-daemon
```

Installez [uv avec la méthode officielle](https://docs.astral.sh/uv/getting-started/installation/) et ouvrez un nouveau terminal. Vérifiez `uv --version`. Le projet demandera lui-même Python 3.13 à uv. Exécutez toute la suite comme utilisateur normal.

## 2. Décompresser et installer

[Télécharger le ZIP de la dernière version](https://github.com/MarcoPambianchi/dreame-aqua10-mcp/releases/latest/download/Dreame-Aqua10-MCP.zip). Ouvrez le terminal dans le dossier où vous l’avez enregistré. Choisissez un répertoire neuf pour chaque mise à jour.

```bash
unzip Dreame-Aqua10-MCP.zip
cd dreame-aqua10-mcp
./installer.sh
./dreame-mcp verifier
./dreame-mcp appel regarder
```

Si votre gestionnaire de fichiers a retiré les droits d’exécution, lancez `chmod +x dreame-mcp *.sh examples/*.sh examples/objets examples/analyse-lumiere examples/presence_klex.py` depuis la racine du projet. Si ce dossier interdit les exécutables, décompressez l’archive dans votre espace personnel.

Le diagnostic doit annoncer **61 outils**. La dernière commande affiche `{"simulation": true}` sans ouvrir la caméra. L’installation télécharge des dépendances publiques. Elle ne demande ni compte GitHub ni accès à une maison de démonstration. Les extensions non configurées sont facultatives.

## 3. Vérifier le coffre et connecter le robot

```bash
./dreame-mcp verifier --coffre
./dreame-mcp compte eu
./dreame-mcp appel get_etat
./dreame-mcp appel get_coordination
./dreame-mcp appel get_pieces '{"profils":true}'
./dreame-mcp appel get_programmes
```

Le premier contrôle utilise une entrée temporaire indépendante. En cas d’erreur, commencez par [configurer le coffre](INSTALLATION.md#accès). Un serveur sans écran peut utiliser une [session D-Bus dédiée](INSTALLATION.md#sans-bureau). Saisissez le mot de passe uniquement à l’invite du terminal. La première lecture vérifie que le compte donne bien accès à un seul robot compatible. Vous devriez voir l’état, la batterie et les cartes disponibles. Les pièces nécessitent une cartographie déjà réalisée. Une liste vide de programmes est normale si vous n’avez pas encore créé d’horaire.

Si le modèle est absent ou ambigu, vérifiez la région et le compte dans Dreamehome. Ne contournez pas le sélecteur. Ce projet ne valide pas les autres modèles. Ne copiez jamais les résultats privés dans un ticket public.

## 4. Préparer une action

```bash
./dreame-mcp outils
./dreame-mcp outils nettoyer
./dreame-mcp appel nettoyer '{"carte":"Démo","pieces":["Atelier"],"profil_dreame":true}'
```

Remplacez les noms fictifs par ceux de `get_pieces`. Cet exemple concerne une carte en mode personnalisé. Utilisez les [scénarios détaillés](USAGES.md) pour les autres modes. Une simulation peut relire les réglages du robot. Si elle est refusée, corrigez la cause indiquée avant tout envoi.

Après vérification de la pièce, des réglages et de la disponibilité, ajoutez le drapeau **`--appliquer`** à la fin de la commande pour lancer réellement le nettoyage. Dans le terminal, ne mettez jamais `"appliquer":true` dans le JSON. Avec un agent MCP, utilisez le paramètre `appliquer` après accord. Pour une édition protégée, reprenez aussi la `version` de la simulation. Une commande acquittée doit être vérifiée avec `get_etat` ou l’outil de lecture correspondant.

## 5. Ajouter la perception si souhaité

L’option **`--ia`** installe en plus la voix française Piper, la transcription française Vosk et le détecteur NanoDet. Elle fonctionne sur le processeur. Les poids restent sur votre machine. Lisez les [conditions des tiers](DEPENDANCES.md) avant de télécharger les modèles.

```bash
./installer.sh --ia
./dreame-mcp --ia verifier
```

Le test vocal synthétise une phrase, puis la retranscrit en mémoire. Le détecteur traite une image artificielle. Vous pouvez [essayer une image de démonstration](OBJETS.md#essayer-sans-robot). Pour ce dernier exemple lancé directement avec Python, définissez `DREAME_ANALYSE` comme indiqué dans le guide.

Pour utiliser ensuite la caméra et l’interphone, installez Docker avec les droits appropriés, consultez les [prérequis XP2P](MEDIAS.md) et lancez les commandes suivantes.

```bash
./preparer-xp2p.sh
./dreame-mcp camera
./dreame-mcp --ia verifier
./dreame-mcp --ia appel dialoguer '{"texte":"Bonjour","secondes":6}'
```

Le dernier appel reste une simulation. Pour une photo réelle, consultez d’abord les [consignes de confidentialité](../SECURITY.md). Après accord des personnes présentes, la commande `regarder` avec `--appliquer` produit un JPEG privé. Pour l’analyser, utilisez `./dreame-mcp --ia appel get_analyse '{"fichier":"NOM_RETOURNE.jpg"}'` avec le nom effectivement obtenu. Les détections ne constituent pas des identifications.

## 6. Utiliser un agent

Le programme à déclarer dans votre client MCP est le chemin absolu retourné par `realpath ./dreame-mcp`. Pour le serveur standard, laissez les arguments vides. Pour les trois moteurs locaux installés, fournissez `["--ia"]`. Le serveur communique par stdio et attend les requêtes du client. Un terminal silencieux sans argument est donc normal. Voir les [configurations par client](INSTALLATION.md#clients-mcp).

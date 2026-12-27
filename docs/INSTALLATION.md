# Installer et raccorder le serveur

[Accueil](../README.md) · [Utilisation](USAGES.md) · [Diagnostic](#diagnostic)

## Prérequis

La cible de référence est Linux x86-64. Le serveur utilise les verrous POSIX, les tubes nommés et les permissions Unix. Le support de Windows natif, de macOS et d’autres architectures n’a pas été validé.

- Git, Bash, un compilateur C et les en-têtes standard pour les dépendances natives. Sous Debian ou Ubuntu, les paquets habituels sont `git` et `build-essential`.
- [uv](https://docs.astral.sh/uv/getting-started/installation/), testé en version 0.10.0. Il peut installer automatiquement Python 3.13. Le pilote amont exige une version de la série 3.13.
- Pour l’accès au robot, compte dans l’application **Dreamehome** et trousseau pris en charge. Un code Matter ne suffit pas.
- Pour les tests multimédias, `ffmpeg` et `ffprobe`. Pour la compilation des clients XP2P, Docker. L’atlas seul nécessite un navigateur récent.

## Installer depuis GitHub

```bash
git clone https://github.com/MarcoPambianchi/dreame-aqua10-mcp.git
cd dreame-aqua10-mcp
./installer.sh
./dreame-mcp verifier
```

Le projet est public. Vous pouvez aussi [décompresser le ZIP](DEMARRAGE.md) et lancer l’installation depuis le dossier extrait. Git reste requis pour récupérer les pilotes. Une fois l’installation terminée, ne déplacez pas ce dossier. Pour installer les trois modèles sur processeur en plus, utilisez `./installer.sh --ia`. Les clients XP2P ont leur [procédure distincte](MEDIAS.md).

Le script récupère deux révisions Git précises dans `.deps/`, applique [le correctif](../patches/dreame-cli.patch) puis installe le pilote avec son verrou `uv.lock` dans `.venv/`. Gardez les deux dossiers à leur place. Le catalogue est lu à partir des sources des entités Home Assistant du pilote. Le serveur n’utilise aucune instance Home Assistant.

Le diagnostic réussit quand il trouve **61 outils, 34 lectures et 27 commandes**. Il fait deux simulations et contrôle la réception d’un PNG généré localement. Les mentions « option non configurée » sont normales. La présence d’un composant optionnel sur disque ne valide pas son service.

## Accès

Utilisez un dossier privé dédié à **un compte et un robot**. Par défaut, il s’agit de `~/.local/share/dreame-aqua10-mcp`. Pour le déplacer, choisissez un chemin absolu hors du dépôt, par exemple avant la première connexion.

```bash
export DREAME_HOME="$HOME/.local/share/mon-aqua10"
./dreame-mcp verifier
./dreame-mcp compte eu
```

Le lanceur crée le dossier en mode `0700`. Un dossier existant ouvert à d’autres comptes sera refusé. Le processus de connexion demande l’adresse et le mot de passe au terminal. Il ne conserve que les données de session nécessaires au pilote, dont le nom de compte, la région et le jeton renouvelable. Après une expiration, relancez la commande de connexion.

- **Bureau Linux** — par défaut `DREAME_COFFRE=secret-service`. Une session D-Bus et un [trousseau Secret Service](https://keyring.readthedocs.io/en/latest/) déverrouillé sont nécessaires. Le nom de service inclut une empreinte du répertoire de données. Un changement de répertoire nécessite une nouvelle connexion.
- **Sans bureau** — option `export DREAME_COFFRE=systemd-user` si votre système accepte [`systemd-creds --user`](https://www.man7.org/linux/man-pages/man1/systemd-creds.1.html) pour votre session utilisateur, depuis systemd 256. Les fichiers `.cred` sont alors chiffrés. En cas de refus, le serveur s’arrête sur une erreur de coffre. Aucun repli en clair. Aucun accès administrateur requis par le lanceur.

Pour la caméra, `./dreame-mcp camera` demande deux fois le code à quatre chiffres et le stocke séparément. Cette opération n’ouvre aucun appel et ne teste pas le code sur le robot. Commencez par [installer les extensions](MEDIAS.md).

La région est `eu` par défaut. D’autres codes régionaux à deux lettres peuvent être transmis au pilote. Seule la région EU a été testée. L’accès est refusé si le compte ne contient pas exactement un robot de modèle `dreame.vacuum.r9547a`. Ne modifiez pas ce filtre sans vérifier les propriétés et les commandes sur le modèle concerné.

### Sans bureau

Pour les systèmes sans `systemd-creds --user`, le trousseau fonctionne aussi dans une session D-Bus dédiée, selon le [guide de Keyring](https://keyring.readthedocs.io/en/latest/#using-keyring-on-headless-linux-systems). Installez `gnome-keyring` et `dbus-daemon` puis ouvrez `dbus-run-session -- bash`. Dans ce nouveau terminal, utilisez le mot de passe du trousseau local. Ne donnez pas le mot de passe Dreamehome à cette étape.

```bash
export DREAME_COFFRE=secret-service
read -rsp 'Mot de passe du trousseau local > ' cle && printf '\n'
if [[ -n "$cle" ]]; then
    printf '%s' "$cle" | gnome-keyring-daemon --unlock --components=secrets
fi
unset cle
gnome-keyring-daemon --start --components=secrets
./dreame-mcp verifier --coffre
```

Gardez cette session ouverte et lancez le client depuis ce terminal. Après la fermeture, il faudra rouvrir une session et déverrouiller le trousseau. Un service démarré depuis une autre session ne partage pas automatiquement ce bus. Le diagnostic écrit puis relit un témoin aléatoire séparé et le retire. Il ne change aucun accès au robot.

## Terminal

Le [client intégré](../terminal.py) interroge le serveur stdio. Vous pouvez utiliser les exemples de [scénarios](USAGES.md) en remplaçant `mcporter call dreame.regarder --args '{"luminosite":80}'` par `./dreame-mcp appel regarder '{"luminosite":80}'`, sans les options propres à MCPorter.

```bash
./dreame-mcp outils
./dreame-mcp outils regarder
./dreame-mcp appel regarder '{"luminosite":80}'
printf '%s' '{"luminosite":80}' | ./dreame-mcp appel regarder -
```

Les deux derniers exemples simulent une photo. En mode terminal, seul le drapeau complet `--appliquer` autorise un ordre réel. Les champs en double, les clés inconnues et `"appliquer":true` dans le JSON sont refusés. L’argument `-` lit l’entrée standard. Utilisez-le avec un fichier privé ou une saisie interactive pour éviter d’exposer une phrase ou une clé de visite dans la ligne de commande. Les images MCP sont représentées en JSON avec leurs données encodées. Protégez aussi les sorties de vos commandes.

## Clients MCP

Le serveur parle **stdio**. Utilisez le chemin absolu du lanceur fourni dans ce dépôt. Le binaire homonyme installé dans `.venv/bin` appartient au pilote amont et possède un catalogue différent. Le serveur n’ouvre aucun port MCP réseau.

Les clients qui filtrent les variables doivent recevoir explicitement `DREAME_HOME`, `DREAME_COFFRE` et les éventuelles variables des [extensions](MEDIAS.md). La session utilisateur, le trousseau et le répertoire doivent être les mêmes pour la connexion et les outils. Ne passez ni le mot de passe ni le code caméra dans la configuration du client.

Pour utiliser les trois modèles locaux après `./installer.sh --ia`, donnez `--ia` comme premier argument du lanceur. Par exemple dans le JSON de connexion directe ci-dessous, remplacez `"args": []` par `"args": ["--ia"]`. Sans cet argument, les services externes restent disponibles par leurs [variables de configuration](MEDIAS.md). Les clients qui filtrent l’environnement peuvent nécessiter `DBUS_SESSION_BUS_ADDRESS` et `XDG_RUNTIME_DIR` de la session courante pour le trousseau.

### À la demande avec MCPorter

Depuis le dépôt, avec [MCPorter](https://github.com/openclaw/mcporter) installé. Choisissez un autre nom si vous avez déjà un serveur `dreame` dans cette configuration.

```bash
mcporter config add dreame --command "$PWD/dreame-mcp" --scope project
mcporter list dreame --schema --json
mcporter call dreame.regarder --args '{"appliquer":false}' --output json
```

La dernière commande doit renvoyer `{"simulation":true}` sans compte et sans prise de vue. Cette méthode convient aux agents qui veulent interroger ponctuellement le robot sans charger les définitions des 61 outils à chaque session.

### Connexion directe

Exemples facultatifs, à exécuter séparément selon le client choisi depuis la racine du projet.

```bash
codex mcp add dreame -- "$PWD/dreame-mcp"
codex mcp get dreame
```

```bash
claude mcp add --transport stdio --scope local dreame -- "$PWD/dreame-mcp"
claude mcp get dreame
```

Consultez les guides [Codex](https://developers.openai.com/codex/mcp/) et [Claude Code](https://code.claude.com/docs/en/mcp) pour le périmètre et les autorisations. Pour les autres clients, adaptez la syntaxe suivante.

```json
{
  "mcpServers": {
    "dreame": {
      "command": "/chemin/absolu/dreame-aqua10-mcp/dreame-mcp",
      "args": [],
      "env": {"DREAME_COFFRE": "secret-service"}
    }
  }
}
```

Pour une session déjà connectée, une première lecture réelle est `mcporter call dreame.get_etat --output json`. Les appels de navigation et de vidéo peuvent durer plusieurs minutes. Réglez le délai du client avant de démarrer, par exemple `--timeout 240000` pour MCPorter. Un délai expiré ne prouve pas que l’action s’est arrêtée.

## Configuration des sols

1. Appelez `get_pieces` avec `profils=true`. Relevez le numéro et le nom de la carte et de chaque pièce.
2. Créez le fichier `maison.toml` dans le répertoire privé. Inspirez-vous de [l’exemple fictif](../examples/maison.example.toml) et ne retenez que les sections utiles. Vérifiez physiquement le matériau. Ne validez jamais un carrelage sur la seule base du nom d’une pièce.
3. Redémarrez le processus MCP pour recharger le fichier. Relancez `./dreame-mcp verifier`, puis contrôlez les champs `sol_klex` et `eau_klex` dans `get_pieces`. Ces noms sont conservés pour les clients existants.
4. Si une pièce est divisée, fusionnée, renommée ou si sa carte est remplacée, vérifiez à nouveau les références locales avant tout lavage.

Les sections `[[plans]]` et `[destinations.…]` sont facultatives. Un plan utilise les coordonnées millimétriques du dessin local, projetées par `x = origine_x - u`, `y = origine_y + v`. Les segments de portes doivent correspondre à ceux de `get_geometrie`. Cette superposition aide à lire le plan sans participer à la navigation.

## Diagnostic

- **Aucun outil** — vérifiez le chemin absolu, les droits d’exécution et `./dreame-mcp verifier`. Ne lancez pas le serveur avec le Python système.
- **Fichier const.py absent** — le pilote doit garder son arborescence source. Utilisez le script d’installation du dépôt et conservez `.deps/`.
- **Coffre inaccessible** — contrôlez le compte Linux, D-Bus ou la prise en charge de `--user`. Évitez de publier des journaux bruts.
- **Écriture refusée ou robot occupé** — relisez `get_coordination`, vérifiez l’application et la carte active. La priorité revient à l’utilisateur.
- **Mise à jour** — arrêtez vos processus MCP au repos, pour un clone Git faites `git pull --ff-only` ou décompressez le nouveau ZIP dans un répertoire neuf, puis `./installer.sh` et `./dreame-mcp verifier`. Si les révisions des dépendances ont changé, archivez `.deps/` et `.venv/` hors du dépôt avant de réinstaller. Gardez votre répertoire privé intact.
- **Retrait** — retirez l’entrée du client, fermez les processus, puis archivez le répertoire du logiciel séparément des données privées. Pour retirer les accès, révoquez la session auprès de Dreamehome et retirez les entrées de votre coffre selon votre politique de conservation.

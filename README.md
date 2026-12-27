# Dreame Aqua10 MCP

Un serveur [Model Context Protocol](https://modelcontextprotocol.io/) pour l’**Aqua10 Ultra Roller Complete**. Il permet à un assistant de préparer un nettoyage, de relire ce que le robot a fait, de modifier des horaires Dreamehome et de consulter ses cartes. La caméra, l’interphone et les analyses locales sont des extensions facultatives.

**61 outils** · 34 lectures · 27 commandes en simulation par défaut · Linux · Python 3.13 · transport local `stdio`

**[Télécharger le ZIP pour Linux](https://github.com/MarcoPambianchi/dreame-aqua10-mcp/releases/latest/download/Dreame-Aqua10-MCP.zip)** · **[Guide de démarrage](docs/DEMARRAGE.md)** · [Fichiers et empreintes](https://github.com/MarcoPambianchi/dreame-aqua10-mcp/releases/latest)

[Installation](docs/INSTALLATION.md) · [Exemples guidés](docs/USAGES.md) · [61 outils et arguments](docs/OUTILS.md) · [Caméra et audio](docs/MEDIAS.md) · [Atlas](atlas/README.md) · [État des validations](docs/VALIDATION.md) · [English](docs/ENGLISH.md)

> Projet communautaire indépendant. Le serveur communique avec le cloud Dreamehome et avec le robot via les pilotes référencés. Il ne nécessite ni installation de Home Assistant ni modification du micrologiciel. Le compte et ses appareils restent sous votre responsabilité.

## Essayer sans compte ni robot

```bash
git clone https://github.com/MarcoPambianchi/dreame-aqua10-mcp.git
cd dreame-aqua10-mcp
./installer.sh
./dreame-mcp verifier
./dreame-mcp appel regarder
```

Prérequis de cette étape sur Linux x86-64, **Git**, **[uv](https://docs.astral.sh/uv/getting-started/installation/)** et un compilateur C avec les en-têtes système. L’installation télécharge les dépendances. La vérification fonctionne ensuite hors ligne. Elle ouvre une session MCP isolée, contrôle le catalogue, simule une photo et un dialogue, puis transfère une image de test.

La commande `appel regarder` doit répondre `{"simulation": true}`. Pour utiliser le terminal seul, `./dreame-mcp outils` donne les 61 noms et `./dreame-mcp outils nettoyer` décrit les arguments. Après connexion, essayez `./dreame-mcp appel get_etat`. La [commande directe](docs/INSTALLATION.md#terminal) passe par le même serveur que les agents.

Pour voir le résultat des relevés sans installation, téléchargez [atlas/index.html](atlas/index.html) et ouvrez le fichier dans votre navigateur. La démonstration représente un **musée imaginaire**. Vous pouvez déplacer le plan, le mesurer, masquer des calques et comparer deux archives.

![Démonstration de l’atlas avec les zones, portes et obstacles d’un musée fictif](docs/atlas-demo.png)

## Avec son aspirateur

Dans un terminal personnel, vérifiez le trousseau avec `./dreame-mcp verifier --coffre`, puis utilisez `./dreame-mcp compte` pour la région européenne. Le mot de passe est saisi sans écho. La session renouvelable est enregistrée dans votre coffre. Lisez [la configuration des accès](docs/INSTALLATION.md#accès) pour les systèmes sans bureau.

Indiquez à votre client MCP la commande absolue du lanceur `dreame-mcp`, sans argument. Avec [MCPorter](https://github.com/openclaw/mcporter), vous pouvez interroger le serveur à la demande.

```bash
mcporter config add dreame --command "$PWD/dreame-mcp" --scope project
mcporter call dreame.get_coordination --output json
mcporter call dreame.get_pieces --args '{"profils":true}' --output json
```

Les deux lectures sollicitent Dreamehome. Elles ne déplacent pas le robot. [Codex, Claude Code et autres clients](docs/INSTALLATION.md#clients-mcp) peuvent aussi lancer directement le serveur.

## Ce qu’un agent peut faire

- **Ménage** — reprendre les cycles et réglages de l’application, préparer un lavage intensif pièce par pièce, nettoyer un rectangle et comparer le profil demandé à l’historique. L’eau élevée exige un sol carrelé confirmé dans la [configuration locale](examples/maison.example.toml).
- **Programmation** — lire la liste native, simuler un ajout, décaler un passage, changer les paramètres d’une pièce, activer, désactiver ou supprimer un horaire. L’écriture des horaires reste expérimentale.
- **Cartes** — lire les matériaux, meubles, obstacles et passages. Modifier l’ordre, le nom ou les contours des pièces, les étages, sept types de zones et les profils permanents.
- **Relevés** — comparer des grilles et des archives XY, exporter JSON, PLY, PNG et certaines données NumPy. Les hauteurs ne sont pas mesurées. Aucun balayage LiDAR brut par angle n’a été observé.
- **Déplacement** — préparer un trajet sans nettoyage, choisir un point déjà parcouru, suivre l’arrivée et le retour en charge. Plusieurs clients sur la même machine partagent une réservation.
- **Médias** — obtenir un JPEG ou un MP4, consulter un direct temporaire, régler la LED pendant une prise de vue, parler et traiter une réponse. Les traitements avancés utilisent les services configurés par l’utilisateur.
- **Station et entretien** — consulter réservoirs et compteurs, commander l’entretien, régler les plages horaires et contrôler une remise à zéro.

## Options sans infrastructure domotique

`./installer.sh --ia` installe aussi [Piper et Vosk en français](docs/MEDIAS.md#voix-française-sur-processeur) et [NanoDet](docs/OBJETS.md) pour détecter personnes et objets. Lancez `./dreame-mcp --ia verifier`, puis déclarez `--ia` comme argument dans votre client MCP. L’installation de ces modèles nécessite Internet et FFmpeg. L’analyse s’exécute sur le processeur sans envoyer le média à un service d’IA distant.

La [caméra et l’interphone](docs/MEDIAS.md) nécessitent séparément Docker pour compiler les clients, FFmpeg, les composants tiers et le code caméra du propriétaire. Pour rejoindre une personne en fonction de capteurs domestiques, il faut une source de présence. La navigation par pièce peut fonctionner sans ce service.

## Règles à transmettre à l’assistant

1. Lire `get_coordination` avant d’agir. Respecter toute reprise en main dans l’application.
2. Préparer l’action et présenter sa portée. N’envoyer `appliquer=true` que sur demande explicite. Pour une édition, reprendre la version de l’aperçu lorsqu’elle est requise.
3. Vérifier le résultat par une nouvelle lecture. Si la réponse manque, éviter de répéter un ordre qui a peut-être déjà été exécuté.
4. Demander l’accord des personnes concernées avant d’utiliser la caméra ou l’interphone. Le client MCP peut transmettre les réponses à son fournisseur de modèle.

Voir [la politique de confidentialité et de sécurité](SECURITY.md), [les scénarios complets](docs/USAGES.md) et [la provenance des composants](docs/DEPENDANCES.md).

## Compatibilité et contribution

La référence testée est `dreame.vacuum.r9547a`, firmware `4.3.9_3955`, région EU. Des fonctions ont été essayées sur le robot et d’autres uniquement sur des doubles de test. [La fiche de validation](docs/VALIDATION.md) précise les distinctions. Le nombre de réglages disponibles varie selon le matériel et son état.

Pour reproduire les tests, faire évoluer le serveur ou vérifier que la documentation correspond au code, voir [CONTRIBUTING.md](CONTRIBUTING.md). Les composants tiers conservent [leurs licences respectives](docs/DEPENDANCES.md). Le [droit d’utilisation](LICENSE) permet de télécharger, installer et utiliser le projet sur ses équipements. Il ne comprend pas de licence générale de redistribution.

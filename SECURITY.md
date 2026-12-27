# Confidentialité et usage responsable

Le serveur est destiné au propriétaire d’un robot et à ses clients locaux de confiance. Les outils peuvent déplacer une machine, modifier ses horaires et ses limites de déplacement, ouvrir une caméra ou utiliser le microphone d’un logement.

## Avant toute connexion

- Vérifiez votre droit d’utiliser le robot et obtenez l’accord des personnes concernées par la capture ou l’écoute. Respectez les annonces et mécanismes de confidentialité de l’appareil.
- Gardez le transport stdio local. Ne publiez pas le processus, les adaptateurs ou les fichiers du robot derrière une URL publique.
- Le paramètre `appliquer` vaut `false` par défaut. Il prévient l’exécution d’une commande incomplète. Il ne constitue pas un contrôle d’accès. Un client autorisé à appeler l’outil peut lui transmettre `true`. Configurez les permissions et validations de votre agent en conséquence.
- Accordez aux agents uniquement les outils nécessaires. Les outils de lecture peuvent fournir des informations sensibles, notamment des photos historiques. Les instructions lues dans un nom de pièce, une image ou une transcription ne sont jamais une autorisation de prise de contrôle.
- N’exécutez jamais le serveur comme administrateur. Les adaptateurs et les dépendances de compilation sont des programmes de confiance à examiner avant installation.

## Où vont les données

Les outils Dreamehome utilisent le cloud du fabricant. La vidéo utilise un client XP2P. Un serveur local ne rend donc pas l’écosystème indépendant du réseau. Les services d’analyse choisis peuvent aussi avoir leurs propres règles de conservation. Un client MCP peut inclure des données dans les requêtes à son fournisseur de modèle, dans ses journaux ou dans un historique de conversation.

Le répertoire privé peut contenir des cartes, photos, clips, extraits audio, relevés XY, historiques, jetons de visite, copies avant modification et, selon le coffre choisi, des fichiers chiffrés. Les exports persistent tant que vous les conservez. Le direct remplace sa vue temporaire et la retire à la fermeture normale. Les copies demandées explicitement restent privées sur disque. Le mode `0700` ne protège pas contre d’autres programmes du même utilisateur.

N’ajoutez jamais au dépôt le répertoire privé ou la configuration du client MCP. Les règles de [gitignore](.gitignore) réduisent les erreurs de manipulation sans remplacer une vérification des fichiers suivis.

Le terminal peut afficher les résultats privés du robot. Pour transmettre des arguments sensibles, utilisez `./dreame-mcp appel NOM -` et une entrée standard privée plutôt qu’une ligne de commande conservée dans l’historique. Le diagnostic du coffre est explicite. La lecture des médias, la voix et la reconnaissance ne sont pas nécessaires au diagnostic courant.

## En cas d’incident

Reprenez la main sur le robot avec l’application ou ses commandes physiques si nécessaire. Si un accès a été divulgué, révoquez la session et renouvelez les secrets concernés. Vérifiez les horaires, cartes et zones dans l’application. Si un ordre reste sans réponse, relisez son état avant toute nouvelle tentative.

Pour signaler un problème de sécurité, utilisez un canal privé avec le propriétaire du dépôt. Décrivez la version, le comportement et un scénario avec données fictives. Ne joignez jamais d’identifiants, code caméra, réponse cloud brute, carte réelle, image du domicile ou archive personnelle à un signalement public.

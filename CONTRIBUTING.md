# Travailler sur le connecteur

## Vérifier un changement

Utilisez un compte Linux ordinaire et une copie de travail dédiée. Les tests utilisent des doubles de transport, des données de démonstration et un serveur HTTP temporaire sur la boucle locale pour tester FFmpeg. Ils n’ont besoin ni d’un compte Dreamehome ni de modèles sur GPU.

```bash
./installer.sh --tests
./dreame-mcp verifier
.venv/bin/python -m pytest -q
.venv/bin/python scripts/reference.py --check
node --test atlas/test_atlas.cjs
```

Git, uv et les prérequis de [l’installation](docs/INSTALLATION.md) sont nécessaires. Prévoyez aussi FFmpeg et ffprobe et une version de Node.js avec `node --test`. La compilation des clients facultatifs n’est pas requise pour ce parcours. Les [tests des installateurs](tests/test_installation.py) réutilisent les deux dépôts Git de `.deps/` en lecture. Ils interdisent le transport Git réseau et remplacent les commandes uv et Docker dans un répertoire temporaire. Ils vérifient aussi le JSON de présence et les schémas MCP publiés.

Pour tester sur une machine vierge les composants sur processeur, exécutez `./installer.sh --tests --ia` puis `./dreame-mcp --ia verifier`. Les tests Python ordinaires ne chargent aucun modèle. Les installateurs des options vérifient les poids et utilisent des données synthétiques. L’archive de diffusion provient de `git archive --format=zip --prefix=dreame-aqua10-mcp/ HEAD`. Vérifiez-la dans un dossier séparé, sans données d’appareil. La racine doit contenir le code, les guides, les tests et les avis de licence. Aucun dossier de dépendances, journal ou média personnel.

Lors d’une évolution du catalogue, mettez à jour les groupes de [scripts/reference.py](scripts/reference.py), les attentes de [verifier.py](verifier.py) et leurs tests. Lancez `.venv/bin/python scripts/reference.py` pour régénérer la page. L’option `--json` écrit les schémas complets sur stdout.

## Conserver les garanties

- Reproduire un défaut avec une trame fictive ou une petite grille créée pour le test. Inclure la réponse ambiguë, la panne et la reprise par l’utilisateur.
- Pour une commande, garantir la simulation par défaut, refuser les types ambigus et empêcher un deuxième envoi automatique après une réponse perdue.
- Pour une édition, vérifier la portée de la modification, les champs inconnus, l’obsolescence de l’aperçu et la relecture. Ne pas déclarer un effet confirmé sur la seule foi d’un acquittement réseau.
- Pour une nouvelle mesure, indiquer l’unité, le repère, la date, ce qui est calculé et les données manquantes. Éviter de transformer une valeur absente en zéro.
- Si le pilote évolue, conserver les révisions vérifiables et les avis des auteurs. Recalculer les empreintes des deux fichiers modifiés de l’amont seulement après relecture du nouveau correctif. Reproduire l’installation dans un clone vierge.
- Un essai physique doit être demandé au propriétaire, localement et dans une zone dégagée. Ne déclenchez aucun mouvement depuis un test automatique.

Avant de proposer une modification, inspectez `git diff --cached --stat` et `git diff --cached --check`. Utilisez des noms et des repères entièrement inventés. Consultez [SECURITY.md](SECURITY.md) et [les droits applicables](docs/DEPENDANCES.md#droits).

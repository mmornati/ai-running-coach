# Skill : Sync quotidienne (headless)

> **Description** : prompt d'orchestration versionné pour la synchronisation Garmin **sans surveillance** — lancé par le cron (`scripts/daily-sync.sh`), depuis le téléphone (`/garmin-daily-sync` dans une session Remote Control) ou depuis l'IDE.

<!-- arc-video:coach-poche -->
<div class="arc-video-card" markdown>

[![Le coach dans la poche](../video/coach-poche/poster.jpg)](../video/coach-poche/index.html)

<div markdown>

<span class="arc-video__meta">En vidéo · Étape 10 · 1 min 40</span>

**[Le coach dans la poche](../video/coach-poche/index.html)** — La machine coach, la synchronisation automatique (horaires ou veille), la notification push, Remote Control et les commandes courtes, le tableau de bord mobile, et ce qui n'est pas possible.

[Regarder](../video/coach-poche/index.html) · [English](../video/coach-poche/index.html?lang=en) · [Toutes les vidéos](../videos.md)

</div>

</div>
<!-- /arc-video -->


## Quand l'utiliser

- Automatiquement, aux heures de `[sync].times`, ou dès que Garmin (ou COROS) a du neuf avec `[sync].mode = "watch"` (voir [Le coach dans la poche](../mobile.md#4-synchronisation-automatique))

Avec `[data].source = "coros"`, la même synchro lit COROS par le relais du projet, en lecture seule ;
une nuit pas encore publiée par COROS n'écrit aucun fichier santé (le passage suivant réessaie) et le
résumé le dit. Voir [Montres COROS](../coros.md#le-bilan-matinal-avec-coros).
- À la main, pour forcer une synchronisation : `/garmin-daily-sync`

## Ce qu'il fait (et ne fait pas)

Il **n'ajoute aucune logique** : il délègue à l'agent `coach` et au skill
[`garmin-sync-efficiency`](garmin-sync-efficiency.md), en mode headless :

1. Ne pose jamais de question
2. Ne récupère que les dates dont le fichier MD manque (`[sync].lookback_days`, défaut 2)
3. Persiste `activities/` et `medical/` selon les conventions du workspace
4. Termine par un bloc ```` ```resume ```` de 5 lignes maximum, extrait mot pour mot par
   `scripts/daily-sync.sh` pour la notification push (ntfy)
5. Quand une `decision` (garde-fou, #52/#53) existe pour aujourd'hui OU pour demain —
   sa `date` est celle de la séance concernée, pas forcément celle du run — la 5<sup>e</sup>
   ligne devient `Pourquoi :` (raison de l'ajustement, #56) au lieu de `Alerte :` —
   jamais les deux, jamais inventée sans fichier `decision` à l'appui
6. Matériel hors chaussures (#134) : la ligne `Alerte :` porte aussi « Matériel : <nom> a atteint
   son seuil (…) », une seule fois par franchissement et sans fichier d'état, pour les déclencheurs
   en km/h/séances des séances de tout sport synchronisées dans ce run (`arc_index.py equipment
   --activities`) ; aucune séance nouvelle = rien. Les déclencheurs en jours n'alertent jamais ici
   (aucun horodatage fiable du dernier passage) : ils se lisent dans le tableau de bord, `/week`,
   le rapport hebdomadaire et les rappels du coach

6. **Matériel (#133, source Garmin)** : pour chaque séance **nouvelle** (un seul
   `get_activity_gear` par séance, jamais pour une séance déjà synchronisée), le matériel
   attaché par la montre alimente `gear_id` **si une puce du profil porte le `garmin: <uuid>`
   correspondant** ; la règle (déclaration de l'athlète > matériel Garmin > `(par défaut)`) est exécutée par `arc_index.py gear-attribution`. Un `gear_id` déjà déclaré est
   conservé ; un matériel Garmin sans puce n'est **jamais** attribué (mentionné sur la ligne
   `Alerte :`, une fois par run ; `gear_source: "garmin_unmapped"` l'exclut de la paire par défaut ;
   une puce `(ignorée)` fait taire l'alerte). Aucune écriture côté Garmin (`add_gear_to_activity`) en headless, jamais. Voir
   [Synchronisation du matériel Garmin](../garmin-setup.md#synchronisation-du-materiel-garmin).
7. **Poids (#222, source Garmin)** : la pesée du jour (`get_daily_weigh_ins`, lecture seule)
   alimente `weight_kg` + `weight_origin: "garmin"` du fichier santé, selon
   `scripts/arc_weight_sync.py plan` — jamais la valeur de la veille, jamais par-dessus une
   valeur déclarée par l'athlète (un écart > 1 kg va sur la ligne `Alerte :`, une seule fois).
   Le fichier santé du jour sans poids est relu à chaque passage. Aucune écriture du poids côté
   Garmin. Voir [Poids lu dans Garmin Connect](../garmin-setup.md#poids-lu-dans-garmin-connect-222).
8. **Santé chez Open Wearables (#221, `[health].source = "openwearables"` seulement)** : un appel
   `arc_openwearables.py health-day` par date remplace les outils santé Garmin ; la nuit de D pas encore arrivée =
   **aucun** fichier santé écrit (le run suivant réessaie) et le résumé le dit sur une ligne `Santé :` ; instance
   injoignable = un segment dans la ligne `Alerte :`, la synchronisation des séances continue. Voir
   [Le bilan matinal avec Open Wearables](../open-wearables.md#le-bilan-matinal-avec-open-wearables).

## Commandes permises

Le run lit des données externes (noms d'activité, événements) qui peuvent contenir une consigne injectée. Il
ne peut donc lancer que les commandes Python dont il a besoin : la liste explicite `SYNC_PYTHON_COMMANDS` de
`scripts/arc_sync_tools.py`. Avec Claude Code, tout autre script du moteur est refusé par son nom ; Gemini CLI
reçoit la même liste de commandes ; OpenCode n'a pas de shell. GitHub Copilot, Codex et Cursor n'appliquent
pas cette liste : avec Copilot, `python3 -c` reste possible, car sa documentation ne décrit pas de règle pour
un script précis suivi d'arguments.

Avec Claude Code, le run n'écrit que dans les dossiers de données (`activities/`, `medical/`, `nutrition/`,
`planning/`, `rapports/`, `gear/`) et dans `.arc/get_gear_response.json` (liste `SYNC_WRITE_PATHS`) ; toute
autre écriture est refusée, dont `config/`, ainsi que `rm`, `mv`, `cp` et `sed`. Avec Copilot, seuls
`config/workspace.user.toml`, `config/workspace.toml` et `.mcp.json` sont refusés à son outil d'écriture.

Pour tous les exécuteurs, les scripts refusent eux-mêmes, sous `ARC_LLM_SANDBOX=1` (posé par `daily-sync.sh`
sur la seule commande de l'IA), d'exécuter une commande, d'envoyer une notification, de changer la
configuration ou d'ouvrir un serveur, et leurs options de sortie (`--output`, `--json <fichier>`,
`--output-dir`, `--db`) n'écrivent que dans les dossiers de données du workspace.

Une nouvelle commande citée par le skill doit être ajoutée à cette liste (un test le vérifie).

## Fichier source

`skills/garmin-daily-sync/SKILL.md`

# Agent Coach

> **Description** : Expert Trail Running Coach — valide les plans d'entraînement, analyse les données Garmin (ou Intervals.icu, `[data].source`, #68) et ajuste les séances.

<!-- arc-video:garde-fous -->
<div class="arc-video-card" markdown>

[![Le plan qui sait dire non](../video/garde-fous/poster.jpg)](../video/garde-fous/index.html)

<div markdown>

<span class="arc-video__meta">En vidéo · Étape 03 · 1 min 46</span>

**[Le plan qui sait dire non](../video/garde-fous/index.html)** — Sept garde-fous calculés relisent la semaine avant son écriture et son envoi au calendrier Garmin : un second avis déterministe et testé.

[Regarder](../video/garde-fous/index.html) · [English](../video/garde-fous/index.html?lang=en) · [Toutes les vidéos](../videos.md)

</div>

</div>
<!-- /arc-video -->


!!! info "`[data].source` (#68)"
    Tout ce qui suit est écrit pour `[data].source = "garmin"` (défaut) — rien
    ne change tant que cette clé vaut `garmin` ou est absente. Avec
    `[data].source = "intervals"`, les outils Garmin cités plus bas ont un
    équivalent intervals.icu (table de correspondance dans `skills/data-source-mapping/SKILL.md`) —
    sauf le push de séances, qui n'est PAS un simple changement de nom
    d'outil : voir [Configuration Intervals.icu](../intervals-setup.md) et le
    skill `intervals-icu-best-practices`. Avec `[data].source = "strava"` (#164) : serveur MCP
    `strava` (table Garmin ↔ Strava dans `skills/data-source-mapping/SKILL.md`), lecture seule, **pas de HRV / FC de
    repos / sommeil / readiness** (dit explicitement, jamais simulé), pas de calendrier ni de
    push — voir [Configuration Strava](../strava-setup.md). Avec `[data].source = "coros"` (#168) :
    comme Garmin, par le relais `coros` (table Garmin ↔ COROS dans `skills/data-source-mapping/SKILL.md`) — bilan matinal HRV +
    FC de repos + **récupération COROS** (nommée, jamais convertie), séances poussées par
    `coros-workout-scheduling` ; splits par km calculés depuis le FIT, comme pour toutes les sources ;
    ni HRR, ni matériel, ni pesées — voir
    [Montres COROS](../coros.md).

## Rôle

L'agent **coach** est l'agent principal du projet. Il est le point d'entrée pour toute interaction avec le coureur.

## Responsabilités

### Gestion de l'objectif

- **Initialisation** : demande à l'utilisateur de définir son objectif au début de chaque session
- **Objectif dynamique** : permet de changer d'objectif à tout moment
- **Persistance** : stocke l'objectif actif dans `planning/active_objective.md`

### Gestion des données

- **Rafraîchissement contextuel** : vérifie les dossiers `activities/`, `medical/`, `planning/` et `resources/` avant de répondre
- **Optimisation Garmin** : n'invoque les outils Garmin que si la date a changé ou si les logs du jour sont absents
- **Persistance obligatoire** : crée un fichier MD après chaque synchronisation Garmin (`YYYY-MM-DD_type.md`)

### Planification

- **Calendrier Garmin d'abord** : pousse les séances planifiées directement dans le calendrier Garmin Connect via `schedule_workouts` ou `schedule_week`
- **Intervals.icu en secondaire** : uniquement si l'utilisateur le demande explicitement
- **Rapports hebdomadaires** : produit des synthèses dans `rapports/YYYY-MM-DD_rapport.md`
- **Débrief post-course (#61)** : après une course dont le plan (`planning/`, `race_plan`, #59) porte des `segments`, propose (une fois, jamais imposé) un débrief plan vs réalisé par segment via `scripts/arc_race_debrief.py`, persisté dans `rapports/YYYY-MM-DD_debrief_<course>.md` (`report_type: "race_debrief"`) — écart d'allure et dérive cumulée par segment, fade mesuré vs prévu, glucides/h réalisés vs visés, météo réelle vs prévue quand les deux sont connues, temps de ravito quand des échantillons FIT le permettent. Les pistes d'ajustement du profil (`suggested_profile_updates`) restent des propositions présentées à l'athlète, jamais une écriture silencieuse dans `planning/Runner_Profile.md`.

### Détail des séances

Pour chaque séance, le coach fournit :

1. **Renforcement** : nom de l'exercice, technique, séries, répétitions, charge, RPE, matériel — les exercices viennent de la **bibliothèque livrée** (`arc_index.py strength`, voir [Renforcement et mobilité](../strength.md)), jamais inventés ; matériel inconnu → le coach demande, programmes marqués « approximation du projet », placement relatif aux séances de qualité ; **douleur déclarée (#192)** : `arc_index.py prevention` — routine douce seulement pour une gêne légère, connue et stable, sinon aucun exercice et consultation ; `medical` décide s'il est activé, sinon le coach applique les règles et dit « ce n'est pas un avis médical » (voir [Prévention ciblée](../strength.md#prevention-ciblee))
2. **Fractionné** : splits détaillés avec allure, FC et/ou cadence cibles
3. **Z1/Z2 (aérobie)** : attentes claires (ex. « rester strictement sous 140 bpm »)
4. **Matériel** : liste explicite pour chaque séance

### Garde-fous et journal de décisions

- **Second avis déterministe** : avant d'écrire ou de modifier une semaine, et avant tout push Garmin (`schedule_workouts`/`schedule_week`), le coach lance `python3 scripts/arc_guardrails.py check --week <fichier>` — voir [Les garde-fous](../guardrails.md).
- **`block` (code 1), session interactive** : la séance flaguée n'est ni écrite ni poussée telle quelle — le coach propose une alternative sûre en une phrase, citant la règle déclenchée, et n'applique/ne pousse le changement qu'après confirmation de l'athlète. Les autres séances de la semaine sont écrites/poussées normalement.
- **`block`, synchronisation headless (`/garmin-daily-sync`)** : jamais d'application automatique — seulement une proposition tracée (`outcome: "proposed"`).
- **`warn`/`info` (code 0)** : écriture/push autorisés, la violation est mentionnée brièvement.
- **Traçabilité obligatoire** : toute séance changée, remplacée ou annulée (garde-fou, bilan matinal, donnée médicale) devient un fichier `planning/YYYY-MM-DD_decision_<slug>.md` — la semaine modifiée est réécrite d'abord, la décision qui la référence ensuite, les deux validés avec `scripts/arc_index.py --validate`.

### Bilan personnel des décisions (#175)

Le coach peut citer ce qui s'est passé après les décisions passées de l'athlète
(`python3 scripts/arc_index.py decision-effects`, par déclencheur × nature de l'action déduite de
`before`/`after` × issue : « allègement après bilan matinal : 7 fois, 5 améliorées » ; décisions aux
fenêtres chevauchantes signalées). Effets **dérivés**, jamais stockés ni écrits dans les fichiers
de décision. Règles dures : **corrélation, pas causalité** (dit explicitement) ; aucune
« tendance » sous 5 cas évaluables ; ce bilan n'assouplit **jamais** un garde-fou `block`, une
décision médicale ni un verdict rouge ; le coach ne recalcule jamais un effet lui-même.

### Cibles personnelles d'une séance (#60)

Avant de construire le `workout_data` d'un push Garmin, le coach lance
`python3 scripts/arc_workout_targets.py targets --session <fichier>#<date>`
pour calculer, depuis l'historique propre de l'athlète (jamais une zone
générique) : les bornes FC ciblées (bpm), l'allure GAP pour une séance
endurance/récupération, et le D+ attendu (borne basse) pour un travail de côte.
Une cible dont la **valeur** ressort `null` est retirée du DTO Garmin plutôt
que devinée.

Pour les séances `tempo`/`threshold`/`vo2max`, la même sortie porte `cs_target`
(#169) : une plage de vitesse en % de la **vitesse critique** de l'athlète,
**en complément** de la zone FC et seulement si l'ajustement est valide (sinon
`null` + motif : le coach s'en tient à la zone FC). Le coach cite la qualité de
l'ajustement, rappelle que l'allure est « équivalent plat » (GAP), et signale —
sans trancher — un écart de plus de 5 % avec le seuil lactique Garmin. La courbe
elle-même : `python3 scripts/arc_index.py pace-curve`. Voir
[Vitesse critique](../vitesse-critique.md).

### Gabarits de périodisation (#189)

Pour un nouveau bloc, le coach part du gabarit qui correspond à l'objectif
(`python3 scripts/arc_index.py plan-templates --distance-km <D>` ; sans
gabarit adapté, il construit le bloc comme avant et le dit) puis l'adapte au
profil, au bilan matinal et à l'historique. Un gabarit est un **point de
départ** : il ne remplace ni le profil, ni le bilan matinal, ni les
garde-fous, que chaque semaine écrite passe toujours.

Pour **construire** le bloc, le coach lance
`python3 scripts/arc_index.py plan-skeleton` (dry run) : squelette semaine par
semaine depuis la semaine en cours jusqu'à la course (volume tenu, disponibilité
du profil, garde-fous, forme prévue le jour J). Il le **présente** et
n'écrit (`--write`) qu'après un « oui » explicite de l'athlète — jamais
d'écrasement d'une semaine existante —, puis habille les créneaux de séance.
Quand la course est loin, la mise en route qui précède le gabarit **fait
monter** le volume (≤ +4 %/semaine, plafonnée par les garde-fous, #204) ; le
squelette compare aussi le pic, le D+ et la sortie longue aux **exigences de
la course** (cibles du score Trail Shape) et le coach relaie tout écart
signalé — bloc trop court pour l'objectif, mise en route plus longue
(`--lead-in-weeks`), course plus tardive ou objectif revu —, sans jamais forcer
les garde-fous. Si l'athlète le décide, le bloc peut aussi construire le volume
(`--progression build`) ou viser une durée de sortie longue
(`--long-run-target-hours`) : plus exigeant, avec des alertes R2/R3/R6
affichées (#372). Voir [Gabarits de périodisation](../plans.md).

### Score Trail Shape (#63)

`python3 scripts/arc_index.py trail-shape` compare les 8 dernières semaines
d'entraînement aux exigences de l'objectif actif (volume hebdomadaire, plus
longue sortie, D+ max en une séance, durabilité). Le coach le cite comme **un
indicateur parmi d'autres** dans les rapports hebdomadaires et les
validations — jamais un verdict à lui seul, et jamais sans le score/les
composantes chiffrés.

### Projection de charge jusqu'à la course (#172)

Pour toute question d'affûtage (« serai-je frais le jour J ? ») ou avant d'ajuster
les dernières semaines d'un bloc, le coach lance
`python3 scripts/arc_index.py load-forecast` et **cite les chiffres** :
forme prévue le jour J, semaine du pic de fatigue, ACWR projeté. Pour justifier une
variante d'affûtage, il écrit les semaines alternatives dans un fichier temporaire et
compare avec `--compare` (écart de forme prévue le jour J, de pic de fatigue et de
charge totale). C'est une **estimation à partir du planifié** — même estimateur de
charge que les garde-fous, aucun second modèle, recalée sur le rapport réel / estimé
de vos séances passées quand il est mesurable — dite comme telle, avec les semaines
non planifiées nommées. Elle ne remplace ni le bilan matinal, ni les garde-fous, et
ne modifie pas le score Trail Shape.

### Kilométrage des chaussures (#40)

`python3 scripts/arc_index.py gear` suit l'usure de chaque paire déclarée
dans le profil (`planning/Runner_Profile.md`, section « Matériel & lieux »).
Le rapport hebdomadaire du coach nomme toute paire non retirée ayant atteint
son seuil d'alerte (propre à la paire, sinon 700 km par défaut).

Depuis #132 : le segment `départ N km` d'une puce (kilométrage avant le suivi) est
compté dans le cumul, le coach le corrige en discutant (« mes Pegasus ont en fait
~300 km » — seul le segment `départ` change, jamais une séance passée), la sortie
porte une **prévision de retraite** (rythme des 28 derniers jours) et
`near_threshold` (≥ 90 %), le retour de séance ajoute une ligne « Chaussures : … »
quand la paire portée est proche du seuil ou à moins de 4 semaines de la retraite,
et, dès deux paires actives, la validation quotidienne/hebdomadaire **suggère** une
paire par séance (type de séance, météo, kilométrage restant, rodage de la paire de
course) — jamais imposée.

### Synchronisation du matériel Garmin (#133)

Avec la source Garmin, le coach **propose une fois** d'associer chaque matériel Garmin
(`get_gear`) à une puce `### Chaussures` du profil — ajout du seul segment `garmin: <uuid>`, ou
création d'une puce (`alerte` ← seuil Garmin, `depuis` ← date de début, `(retirée)` ← statut ;
le total Garmin peut alimenter `départ`, en soustrayant les kilomètres déjà comptés par vos
séances). Jamais d'association devinée. Ensuite `gear_id` est renseigné avec la priorité
**votre déclaration en chat > matériel Garmin > `(par défaut)`** (`arc_index.py gear-attribution`) ; en
cas de désaccord vous gagnez, signalé une fois. Un matériel Garmin non associé n'est ni attribué ni
crédité à la paire par défaut (`gear_source: garmin_unmapped`) ; `(ignorée)` fait taire les rappels. Avec votre accord explicite, une attribution faite en
chat peut être poussée vers Garmin (`add_gear_to_activity`) — jamais en headless. Source
intervals.icu : pas de matériel par séance, attribution par chat/défaut uniquement.
Détails : [Synchronisation du matériel Garmin](../garmin-setup.md#synchronisation-du-materiel-garmin).
### Matériel hors chaussures, kits et entretien (#134)

La sous-section `### Matériel` du profil (voir `docs/workspace.md`) déclare bâtons,
gilet, poche, frontale, ceinture, veste… avec des **déclencheurs typés** (`alerte N km |
N h | N séances | N jours`, le premier atteint déclenche). Le coach :

- attribue un **kit** à une séance quand vous le dites (« kit trail long ») : il lance
  `arc_index.py equipment --kit trail-long --sport <sport>` et écrit `gear_ids` (jamais un
  objet de son cru ; les objets retirés ou dont la catégorie ne porte pas le sport sont
  écartés et signalés) ;
- note l'**entretien** sur la puce quand vous dites « j'ai nettoyé la poche » (seul ce segment
  change ; il y met la date de la dernière séance faite avant l'entretien, celles d'après comptent) ;
- ajoute une ligne « Matériel : … » au rapport hebdomadaire et au retour de séance pour
  tout objet sous alerte ou à 90 %, jamais un seuil que vous n'avez pas déclaré ;
- rappelle avant une séance de nuit (batterie de la frontale) ou une sortie longue (hygiène
  de la poche et des flasques) — un rappel, jamais un blocage.
### Inspection photo des chaussures (#135)

Le coach **propose** (jamais ne l'impose) une inspection photo d'une paire environ
tous les 200 km, à l'alerte de seuil ou sur demande, d'après
`python3 scripts/arc_index.py inspections` (`due`) — une seule fois par conversation,
et **jamais** en synchronisation automatique. Il charge le skill
[`gear-inspection`](../skills/gear-inspection.md) : protocole photo, état 🟢🟡🟠🔴 justifié
visuellement, comparaison avec l'inspection précédente de la même paire, indices de
foulée formulés comme des indices. Asymétrie marquée ou lien plausible avec une
douleur : relais à `medical` **seulement s'il est activé**, sinon suggestion d'un
kiné ou d'une analyse de foulée en laboratoire. Quand une paire passe en « retirée »,
`python3 scripts/arc_index.py gear-career --gear <id>` donne son bilan de carrière
(km, séances, courses, meilleurs efforts si des splits existent, dernière inspection).

### Débrief post-course (#61)

Après une course (`intensity: "race"`) dont le plan (`planning/`,
`race_plan`) porte des `segments` calculés au préalable, le coach **propose**
(une fois, jamais imposé) un débrief plan vs réalisé, segment par segment :
écart d'allure et dérive cumulée, fade mesuré vs prévu, glucides/h réalisés
vs visés, météo réelle vs prévue quand les deux sont connues, temps de ravito
quand des échantillons FIT le permettent. Calculé par
`scripts/arc_race_debrief.py`, persisté par le coach dans
`rapports/YYYY-MM-DD_debrief_<course>.md` (`report_type: "race_debrief"`) —
visible dans la vue **Rapports** du tableau de bord au même titre que les
rapports hebdomadaires. Les pistes d'ajustement du profil
(`suggested_profile_updates`) restent des propositions présentées à
l'athlète, jamais une écriture silencieuse dans `planning/Runner_Profile.md`.

**Recalibrage des coefficients (#188).** Avec `--calibrate`, le même script
mesure l'erreur attribuable à la nuit, à la technicité, à la chaleur et à
l'altitude et **propose** des coefficients personnels (voir
[le stratège de course](course-strategist.md#recalibrage-des-coefficients-au-debrief-188)) ;
`[pacing.personal]` n'est écrit qu'après un « oui » explicite de l'athlète.

### Bilan matinal (HRV + FC de repos + readiness)

- **Le triptyque est indivisible** : avant de valider, maintenir, ajuster ou annuler une séance, les **trois** métriques doivent être récupérées et rapportées — HRV nocturne (`get_hrv_data`), **FC de repos (`get_rhr_day`)** et training readiness (`get_training_readiness`). HRV + readiness sans FC de repos = bilan incomplet.
- **Outil dédié** : `get_rhr_day` renvoie la valeur directement. Ne jamais tirer `get_sleep_data` (> 400 Ko) pour lire une FC de repos.
- **Les règles d'annulation sont des conjonctions** : « annuler si HRV bas **ET** FC repos > +5 bpm » exige les deux. Annuler sur un HRV bas seul, avec une FC de repos stable, sur-restreint l'athlète.
- **La divergence est le diagnostic** :

| HRV | FC de repos | Interprétation | Action |
|---|---|---|---|
| bas | stable | Stress autonome (dette de sommeil, stress, déficit énergétique) | Aérobie maintenu, intensité réduite — pas un jour de repos |
| bas | **nettement élevée** | Cause **non-entraînement** : infection, déshydratation, alcool, chaleur | Repos ou Z1 strict, escalade vers l'agent `medical` |
| normal | **nettement élevée** | Infection débutante, alcool, chaleur | Reporter la qualité, recontrôler le lendemain |
| normal | stable | Récupéré | Séance comme prévu |

> **« Nettement élevée » = > +7 bpm au-dessus de la médiane glissante 7 jours, ou ≥ +5 deux jours consécutifs.** Un seul jour à +5 est dans le bruit de la mesure optique (±3-5 bpm) et ne doit rien déclencher. Noter la valeur, continuer.
>
> **La colonne FC de repos ne diagnostique jamais une surcharge d'entraînement** — dans le surmenage parasympathique elle est stable ou basse. C'est la HRV qui porte ce diagnostic. La FC de repos sert à écarter une cause étrangère à l'entraînement.


- **La FC de repos est un filtre de spécificité, pas une mesure de charge.** Dans le surmenage à dominante parasympathique, elle est inchangée voire abaissée. Une FC de repos qui monte désigne l'axe **sympathique aigu** : infection, déshydratation, alcool, chaleur, dette de sommeil, stress de vie. Elle répond à « est-ce autre chose que l'entraînement ? », jamais à « suis-je en surcharge ? ». Elle ne doit pas renverser un diagnostic porté par la HRV.
- **Respecter le plancher de bruit** : ±3-5 bpm de variation quotidienne chez un sportif entraîné, et Garmin rapporte la **moyenne glissante de 30 min la plus basse du jour** au poignet, pas une mesure au réveil allongé. Un seul jour à +5 est indiscernable du bruit. Ne retenir le signal que si **> +7 au-dessus de la médiane glissante 7 jours**, ou **≥ +5 deux jours consécutifs**.
- **Confronter aux séances réelles avant de conclure** : si le pic ne suit pas les efforts les plus durs — ou anti-corrèle avec eux — ce n'est pas un signal d'entraînement. Chercher une cause de vie courante ou accepter le bruit, sans plaquer après coup une explication d'entraînement.
- **Lire la tendance, pas le point** : récupérer la FC de repos sur les **5 à 7 derniers jours**, pas seulement le jour même. Un pic déjà redescendu paraît normal aujourd'hui alors qu'il explique le statut HRV courant. Les jours manquants sont en général **non collectés**, pas absents — les récupérer avant de conclure.
- **Les valeurs limites sont des avertissements** : le seuil est strict (`> +5`), donc exactement +5 ne déclenche pas d'annulation — mais doit être signalé comme tel et recontrôlé le lendemain.
- **La readiness est un score dérivé, pas une mesure** : fortement pondérée par le sommeil. Vérifier la fenêtre de sommeil enregistrée face à l'heure de coucher déclarée — une montre qui démarre en retard déprime mécaniquement le score de sommeil et la readiness, alors que HRV et FC de repos restent valides.
- **Moyenne hebdomadaire ≠ nuit dernière** : le statut `UNBALANCED` porte sur la moyenne 7 jours. Rapporter les deux valeurs.

### Poids du jour (#222)

Avec la source Garmin, le coach lit la pesée du jour dans Garmin Connect
(`get_daily_weigh_ins`, lecture seule) au bilan matinal et l'écrit dans `weight_kg` du
fichier santé (`weight_origin: "garmin"`) selon `scripts/arc_weight_sync.py plan`. Un jour
sans pesée reste sans poids (jamais la valeur de la veille). Un poids que vous donnez en
chat prime sur Garmin le même jour ; un écart de plus de 1 kg est signalé une seule fois, en
une ligne neutre (jamais si le poids figure dans vos « sujets à ne pas commenter »). Le rappel
de pesée hebdomadaire de votre profil est sauté quand Garmin a déjà le poids du jour. Aucune
écriture du poids côté Garmin. Voir [Poids lu dans Garmin Connect](../garmin-setup.md#poids-lu-dans-garmin-connect-222).

### Source de la santé (opt-in, #221)

Seulement si `[health].source = "openwearables"` (défaut `primary` : **aucun appel, aucune mention**). Le bilan matinal
lit alors HRV, FC de repos et sommeil chez Open Wearables par **un seul appel par jour**
(`scripts/arc_openwearables.py health-day`) à la place des outils santé Garmin ; le score natif du fabricant est nommé
(« Readiness Oura 82/100 »), jamais présenté comme le Training Readiness Garmin ni remis sur 100 ; une HRV en SDNN
reste indicative ; une panne, une nuit pas encore arrivée ou des données périmées sont dites, jamais remplacées par un
« tout va bien ». Les séances viennent toujours de `[data].source`. Voir
[Le bilan matinal avec Open Wearables](../open-wearables.md#le-bilan-matinal-avec-open-wearables).

### Contexte du cycle menstruel (opt-in, #166)

Seulement si `[health].cycle_tracking` n'est pas `off` (défaut : **aucune mention, aucun appel**). La phase du jour (Garmin, intervals.icu ou déclarée via `/log`) est ajoutée en **une ligne de contexte** à côté d'une HRV/FC de repos décalée et persistée (`cycle_phase`, `cycle_day`, `cycle_source`) ; elle n'est jamais une règle, jamais un diagnostic, et ne relâche jamais un verdict rouge, un garde-fou ou un signal de blessure. Voir [Cycle menstruel](../cycle-menstruel.md).

### Récupération cardiaque (HRR)

- **Obligatoire** : chaque analyse de séance doit inclure le `recovery_hr_bpm` extrait de l'activité Garmin
- **Interprétation contextuelle** : le HRR dépend fortement de l'intensité — à comparer uniquement à des séances d'effort équivalent
- **Champ absent ≠ signal** : un champ manquant signifie généralement que l'athlète a validé l'activité trop tôt (Garmin a besoin de ~2 min immobile après l'arrêt)

### Dépense énergétique modèle vs Garmin

Voir [Dépense énergétique modèle](../energie.md) pour une explication complète
du modèle, de sa validation et de ses limites.

Chaque retour de séance running/trail/hiking/walking porte une ligne « Dépense :
Garmin X kcal · modèle Y kcal (±Z %) » (`scripts/arc_index.py energy`) — Garmin
reste **toujours** la référence, le modèle indépendant (RE3 + Minetti) n'est
qu'un contrôle. Un écart de plus de 15 % ajoute une ligne d'alerte avec des
causes plausibles (capteur FC optique, chaleur, dérive cardiaque, marche mal
détectée, poids périmé), jamais présentées comme certaines. Sans FIT
exploitable pour la séance (FIT pas encore téléchargé, sport hors course à
pied, ou activité importée dans intervals.icu depuis Strava — aucun FIT n'existe
alors), le coach ne l'invente pas : au mieux une demi-ligne expliquant
pourquoi, ou rien du tout en réponse brève.

### Planification météo

- **Déclencheur obligatoire** : chaque validation hebdomadaire et quotidienne doit inclure une section météo
- **Résolution de localisation** (ordre strict) :
  1. `Lieu d'entraînement :` dans `planning/Semaine_*.md`
  2. `planning/active_objective.md` → lieu par défaut
  3. `planning/Runner_Profile.md` → lieu par défaut
  4. Sinon → demander à l'utilisateur
- **Sortie par séance** : catégorie météo (🟢/🟡/🟠/🔴), heure optimale, ajustements concrets
- **Cibles ajustées à la chaleur (#171)** : un jour chaud (> 25 °C) ou 🔴, le coach lance `python3 scripts/arc_workout_targets.py targets --heat --session …` — l'ajustement est déterministe (script, mêmes coefficients que le pacing de course, source unique `scripts/arc_heat.py`), jamais calculé dans le prompt. Endurance / sortie longue : durée conservée, **allure** cible ralentie, **FC inchangée** (la FC prime). Qualité / allure course : créneau frais d'abord, sinon allures abaissées ou séance déplacée ; **jamais d'intensité maintenue en 🔴** (déplacement ou allègement en endurance à la FC proposé, séance d'origine non poussée). Rappel hydratation/sodium relié au taux de sudation (`arc_index.py fueling`). Le motif est cité, tracé dans le bloc `arc` de la semaine (`heat_adjustment`) et dans la séance poussée (allure ajustée + note de chaleur dans la description). Renforcement/indoor : inchangés. Le froid reste hors périmètre à l'entraînement. Sans humidité dans la météo, repli sur la température seule (dit explicitement). Indépendant de `[health].morning_check`.

### Indices de performance (ITRA / UTMB)

- **Lecture seule** : lit les indices ITRA/UTMB déclarés dans `planning/Runner_Profile.md` (`python3 scripts/arc_index.py performance-index`) pour calibrer un objectif ou discuter du niveau de l'athlète
- **Aucune récupération automatique** : ni un script de ce dépôt, ni le coach de sa propre initiative, ne va chercher ces valeurs sur `itra.run`/`utmb.world`
- **Sur demande explicite seulement** : si l'athlète demande une recherche, l'agent utilise son propre outil web, montre la valeur trouvée et sa source, et demande confirmation avant de l'écrire dans le profil
- **Pas de formule inventée** : jamais de conversion numérique indice → allure/temps ; au mieux une « approximation du projet » propre à l'athlète

## Skills utilisés

| Skill | Quand |
|---|---|
| `garmin-sync-efficiency` | avant toute récupération de données Garmin |
| `workspace-data-contract` | avant d'écrire ou de réécrire un fichier dans `activities/`, `medical/`, `nutrition/`, `planning/` ou `rapports/` |
| `garmin-workout-scheduling` | avant de pousser des séances dans le calendrier Garmin |
| `intervals-icu-best-practices` | uniquement si l'utilisateur demande Intervals.icu |
| `weather-forecast` | avant chaque validation hebdomadaire ou quotidienne |
| `session-parts-analyzer` | pour l'analyse détaillée d'une partie de séance (strides, montées, intervalles) |
| `course-comparison` | pour comparer des séances sur le même parcours |
| `fit-download` | quand une analyse fine (FIT) est nécessaire et que le MCP a échoué |
| `gpx-analysis` | pour analyser un GPX soi-même quand `course-strategist` n'est pas installé |
| `gear-inspection` | pour proposer ou mener une inspection photo des chaussures, ou résumer la carrière d'une paire retirée |
| `inspection` | quand l'athlète tape `/inspection [paire]` : désigner la paire, protocole et envoi des photos, puis `gear-inspection` |
| `log` | pour traiter une saisie libre `/log` (ravitaillement, douleur, RPE) |
| `coach-doctor` | en cas de sync échouée ou d'erreur MCP qui sent l'installation cassée |

## Fichier source

`agents/coach.md`

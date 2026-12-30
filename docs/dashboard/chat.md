# Le chat avec le coach

La page **Coach** du tableau de bord : vous écrivez au coach depuis le navigateur — ordinateur
ou téléphone —, avec la même connexion que le reste du tableau de bord. Derrière, ce sont les
mêmes agents, les mêmes skills, le même serveur MCP Garmin et les mêmes fichiers Markdown
qu'en session dans votre IDE : le chat n'invente aucune source de vérité.

<!-- arc-video:chat-coach -->
<div class="arc-video-card" markdown>

[![Parler à son coach](../video/chat-coach/poster.jpg)](../video/chat-coach/index.html)

<div markdown>

<span class="arc-video__meta">En vidéo · Étape 04 · 1 min 33</span>

**[Parler à son coach](../video/chat-coach/index.html)** — Le chat du tableau de bord : trace des outils, carte d'approbation, politique de permissions, budget et fournisseurs.

[Regarder](../video/chat-coach/index.html) · [English](../video/chat-coach/index.html?lang=en) · [Toutes les vidéos](../videos.md)

</div>

</div>
<!-- /arc-video -->


- chaque étape (fichier lu, outil appelé) apparaît dans une trace repliable, avec ce que le
  coach en dit en travaillant — seule la réponse finale reste affichée ;
- les réponses arrivent au fil de l'eau ; si le fournisseur est saturé, une ligne l'indique
  pendant les nouvelles tentatives au lieu d'une page muette ;
- les blocs de données (` ```arc `, JSON) sont repliés, les tableaux mis en forme ;
- **toute écriture vers Garmin ou Intervals.icu attend votre accord** : une carte montre
  l'avant/après, vous appliquez ou refusez — depuis la page ou depuis la notification ;
- un compteur affiche le coût de la conversation et le budget du jour.

![Coach : question de l'athlète, trace repliée, bilan du matin en tableau, proposition de séance avec carte d'approbation, et à droite ce que voit le coach](../assets/dashboard/coach.webp)

*Workspace de démonstration (athlète fictive, `scripts/video_demo_workspace.py`) et réponse
scriptée du backend `mock` : aucune donnée personnelle. L'athlète se dit vidée avant son seuil ;
le coach fait le bilan du matin, propose de le remplacer par 45 minutes d'endurance et attend
son accord avant de toucher au calendrier Garmin. À droite, ce que voit le coach : la séance du jour,
la semaine, le staff actif et ses permissions.*

Pour une écriture au calendrier Garmin (planifier, retirer, supprimer une séance), la carte
liste les séances concernées par leur date et leur nom (« − mar. 13/10 · Footing Z2 10km »),
pas par leurs identifiants. Ces noms viennent de ce que Garmin a renvoyé aux lectures de la
conversation (`get_scheduled_workouts`, `get_workouts`, envoi d'une séance), jamais du texte
du coach. Un identifiant que Garmin n'a pas montré dans la conversation est marqué « non
identifiée » avec un avertissement : dans ce cas, demandez au coach de relire le calendrier
avant d'appliquer.

La trace se déplie d'un clic : chaque appel d'outil, numéroté, avec ce que le coach en dit
en travaillant (chez certains modèles, tout leur raisonnement — rangé là plutôt que dans la
réponse).

![Trace dépliée : les commentaires du coach entre les étapes numérotées (compétence, lecture du plan, HRV, FC de repos, readiness, météo)](../assets/dashboard/coach-trace.webp)

<div class="grid" markdown>

![Coach sur téléphone : la carte d'approbation et sa proposition, prête à appliquer](../assets/dashboard/mobile-coach.webp){ width="260" }

Sur téléphone, la page se réduit à la conversation : la carte d'approbation reste au premier
plan, les boutons à portée de pouce. Le panneau « Ce que voit le coach » disparaît sous
1120 px de large.

</div>

!!! warning "Une clé API, pas votre abonnement"
    Un front maison **ne peut pas** utiliser un abonnement Claude Pro/Max ou ChatGPT
    (voir [Le coach dans la poche](../mobile.md#ce-qui-nest-pas-possible-et-pourquoi)). Le chat
    appelle le modèle avec une **clé API facturée au token** — Anthropic, OpenRouter ou toute
    API compatible OpenAI. Un plafond quotidien l'encadre. Pour parler au coach sans clé API,
    gardez [Remote Control](../mobile.md#5-le-coach-sur-le-telephone-remote-control).

```mermaid
flowchart LR
    N[📱 navigateur] -->|HTTPS| P[Traefik + SSO]
    P -->|/| D[tableau de bord<br/>lecture seule]
    P -->|/api/chat| C[service de chat<br/>machine coach]
    C --> B{backend}
    B -->|claude| S[Claude Agent SDK]
    B -->|opencode| O[serveur OpenCode<br/>OpenRouter, DeepSeek…]
    B -->|crush| K[serveur Crush<br/>OpenRouter, moins de mémoire]
    C --> W[(workspace)]
    C --> G[garmin-mcp]
    C -.->|approbation| T[ntfy → téléphone]
```

Le tableau de bord reste **en lecture seule** et ne voit jamais la clé API : c'est un service
à part (`scripts/arc_chat.py`), sur la machine coach, qui écrit dans le workspace.

## Choisir un fournisseur

!!! tip "Vous payez déjà ChatGPT Plus/Pro ou GitHub Copilot ?"
    Le chat peut utiliser votre abonnement, sans clé API ni facturation au jeton :
    `./install.sh --llm chatgpt --chat --connect` (ou `copilot`). Voir
    [Choisir son IA](../choisir-son-ia.md#chatgpt-plus-ou-pro) : forfaits acceptés, limites, modèles par défaut
    (non évalués sur un vrai forfait).

| | Claude (API Anthropic) | OpenRouter (ou API compatible OpenAI) |
|---|---|---|
| Harnais | Claude Agent SDK — le moteur de Claude Code | serveur OpenCode |
| Modèle par défaut | `claude-sonnet-5-5` | `openrouter/deepseek/deepseek-v4.1-flash` |
| Fidélité aux agents/skills | identique à Claude Code | bonne ; dépend beaucoup du modèle |
| Prérequis | `pip install -U 'claude-agent-sdk>=0.2.121'` (Python ≥ 3.10) | binaire `opencode` |
| Coût indicatif (mois type, ci-dessous) | ~30 € (Sonnet, estimation) | **< 1 €** (DeepSeek v4.1 Flash, mesuré) |

Pourquoi Sonnet et pas Haiku côté Claude : c'est dans le chat que se prennent les décisions
délicates (garde-fous médicaux, modification du plan, écriture Garmin). Haiku 5.5 est le
défaut de la [synchronisation automatique](../mobile.md#modeles-par-defaut), tâche
répétitive et très cadrée.

### Quel modèle sur OpenRouter ?

Huit modèles ont été essayés en conditions réelles (workspace d'un athlète, Garmin en lecture
seule, octobre 2026) sur trois demandes, avec des vérifications automatiques :

- **`/log`** « 2 gels Aptonia + 500 ml au km 15, genou 2/10, RPE 6 » — `arc_log.py` appelé,
  deux fichiers écrits et valides au contrat, 46 g de glucides tirés du catalogue, incohérence
  « km 15 » sur une sortie de 11,3 km relevée ;
- **bilan** « je me sens fatigué, je garde la séance ? » — HRV, FC de repos et readiness
  consultées, verdict ;
- **`/week`** — garde-fous lancés, tableau de la semaine.

Plus un critère commun : réponse propre (pas de raisonnement en anglais mêlé à la réponse) et
tour terminé.

| Modèle | Score | Coût des 3 demandes | Durée moyenne | Verdict |
|---|---|---|---|---|
| `deepseek/deepseek-v4.1-flash` | **14/17** | **0,013 €** | 54 s | **défaut** : le plus fiable et le moins cher ; commente parfois son travail en anglais (rangé dans la trace) |
| `deepseek/deepseek-v4-pro` | 12/17 | 0,10 € | 77 s | solide, plus lent, ~8× plus cher |
| `minimax/minimax-m2.7` | 12/17 | 0,04 € | 69 s | bon bilan matinal, fichiers `/log` hors contrat |
| `qwen/qwen3.8-flash` | 12/17 | 0,05 € | 253 s | `/log` bloqué jusqu'au délai maximal |
| `z-ai/glm-5.3-flash` | 11/17 | 0,04 € | 207 s | idem |
| `anthropic/claude-haiku-4.5` | 10/17 | 0,21 € | 28 s | français impeccable, mais demande la séance à l'athlète au lieu de la lire dans Garmin |
| `google/gemini-3.1-flash-lite` | 9/17 | 0,04 € | 15 s | très rapide, même défaut que Haiku, garde-fous de `/week` sautés |
| `deepseek/deepseek-v4-flash` | 6/17 | — | 364 s | à éviter : délais dépassés, bilan matinal sauté |

Un seul passage par modèle : les écarts de un ou deux points ne sont pas significatifs (le même
modèle a varié de 3/7 à 5/7 sur `/log` d'un essai à l'autre). Coûts tels que rapportés par
OpenCode.

!!! warning "Pas `deepseek/deepseek-chat`"
    C'est l'ancien DeepSeek V3. Essayé avec le chat, il annonçait avoir enregistré un `/log`
    sans rien écrire, s'arrêtait sur « je reviens avec le bilan » et mélangeait les langues.

!!! note "Changer de modèle"
    Un modèle peu fiable en appel d'outils peut casser le contrat ```` ```arc ````, sauter le
    bilan matinal ou adoucir un garde-fou. Essayez-le d'abord dans le
    [bac à sable](#essayer-sans-risque), et gardez un œil sur la trace des étapes.

#### Et les modèles gratuits (`:free`) ?

`./install.sh --llm openrouter-free` branche le chat sur un modèle gratuit d'OpenRouter : 0 €, mais
**50 requêtes par jour sans achat de crédits** (1 000 après 10 $ achetés au total, 20 par minute). Un
`/log` en consomme 17 à 48, un `/week` 6 à 12, un bilan 4 à 9 : environ un `/log` et quelques questions par
jour sans achat. Essai du 15 octobre 2026, même méthode (trois demandes, vérifications automatiques) mais
**sur un workspace synthétique et sans Garmin** — ses scores ne se comparent donc pas à ceux du tableau
ci-dessus :

| Modèle gratuit | Score | Requêtes LLM | Verdict |
|---|---|---|---|
| `nvidia/nemotron-3-ultra-550b-a55b:free` | **19/19** | 31 | **défaut** ; lent sur `/log` |
| `nvidia/nemotron-3.5-lightning:free` | 17/19 | 35 | anglais mêlé aux réponses |
| `cohere/north-mini-code:free` | 17/19 | 42 | fichiers du `/log` datés à tort |
| `nvidia/nemotron-3-super-120b-a12b:free` | 13/19 | 57 | trop lent (délai de 6 min dépassé) |

Un seul passage par modèle. **Ces modèles peuvent conserver les prompts (selon les pages d'OpenRouter, à vérifier) et NVIDIA déclare s'entraîner dessus** :
pas de données de santé sensibles ([détail, sources et limites](../choisir-son-ia.md#essai-gratuit)). Le
chat traduit le quota atteint (« Quota gratuit du jour atteint … »), la limite par minute, un fournisseur
saturé et un réglage de confidentialité qui exclut tous les fournisseurs (404, « … réglage de confidentialité … ») en messages clairs, et l'en-tête de la page indique
« essai gratuit » au lieu d'un budget en euros.

### Ce que coûte le coach

Un mois type pour un athlète : 60 questions (bilan du jour, « je garde ma séance ? »), 12
`/log`, 4 `/week`, 4 plans de semaine (comptés comme 5 questions chacun) et 60
synchronisations automatiques (2 par jour, comptées comme un `/log` — le mode `watch` en lance
moins).

| Modèle | Mois type | Dont synchronisation |
|---|---|---|
| `deepseek/deepseek-v4.1-flash` | **≈ 0,80 €** | ≈ 0,45 € |
| `deepseek/deepseek-v4-pro` | ≈ 6 € | ≈ 1,60 € |
| `anthropic/claude-haiku-4.5` (via OpenRouter) | ≈ 15 € | ≈ 4,80 € |
| `claude-sonnet-5-5` (API Anthropic) | ≈ 30 € — estimation | sync sur Haiku 5.5 conseillée |

Estimations à partir des coûts mesurés, à ± 50 % selon la longueur des échanges ; Sonnet n'a
pas été mesuré (environ deux fois le prix de Haiku par jeton). Les plafonds par défaut — 2 €/jour
pour le chat, 0,50 €/jour pour la synchronisation, 1 € par tour — laissent une large marge avec
DeepSeek v4.1 Flash. Fixez aussi une limite de crédit chez OpenRouter : quand elle est atteinte,
le chat le dit (« Crédit du fournisseur insuffisant (402) ») et s'arrête proprement.

## Machine à la mémoire limitée : le backend `crush`

Avec OpenRouter, c'est OpenCode qui pilote le modèle. Il est gourmand : comptez
**800 Mo au pic, puis environ 700 Mo tant qu'il est ouvert**, par service de chat (le chat l'arrête après
10 minutes sans message, puis le relance au suivant). Sur un serveur domestique
partagé avec d'autres services, c'est beaucoup, et plusieurs serveurs OpenCode ouverts en même temps
peuvent saturer la mémoire et figer la machine.

[Crush](https://github.com/charmbracelet/crush) fait le même travail dans un programme Go bien plus petit.
Mesures du 29 décembre 2026 sur un mini-PC Intel N100, dans des conteneurs jetables, avec un faux modèle et le même
scénario (9 messages, 180 lectures de fichiers) :

| | OpenCode 1.18.35 | Crush 1.2.1 |
|---|---|---|
| Mémoire au pic | 830 à 838 Mo | **148 à 151 Mo** |
| Mémoire entre deux messages | 674 à 728 Mo | 144 à 150 Mo |
| Processeur consommé | 50 à 51 s | 9 à 10 s |
| Tient dans un conteneur limité à 256 Mo | non | oui |

Crush, lui, reste ouvert entre les conversations. `garmin-mcp` s'y ajoute dans les deux cas (environ 75 Mo), ainsi que le service de chat (environ 40 Mo).

!!! warning "Option expérimentale"
    OpenCode reste le choix par défaut. Crush a été essayé avec un seul modèle (DeepSeek v4.1 Flash), sur des données
    fictives : 13 scénarios réussis sur 16 à travers ce backend. OpenCode en avait réussi 14 sur 16, mais lancé
    directement, sans la politique de permissions du chat : la comparaison n'est qu'indicative.

Pour l'activer, installez Crush **1.2.1** (`brew install charmbracelet/tap/crush`, ou l'archive de la
[page des versions](https://github.com/charmbracelet/crush/releases)), puis dans
`config/workspace.user.toml` :

```toml
[chat]
backend = "crush"          # revenir en arrière : "opencode"
```

Le modèle, la clé et les budgets ne changent pas. Redémarrez le chat : `scripts/coach-chat.sh restart`. En
conteneur, rien à installer : mettez `ARC_CHAT_BACKEND=crush` dans `deploy/dashboard/.env`, puis
`scripts/update-docker.sh` construit la bonne variante de l'image.

**Ce qui ne change pas** : la politique de permissions, les cartes d'approbation, l'arrêt d'un tour, les plafonds de
dépense, et les préférences de confidentialité OpenRouter (`zdr`, `data_collection`) du modèle dans le
`opencode.json` du workspace, reprises à chaque requête.

**Ce qui change** :

- **pas de sous-agents** : le coach lit la fiche de l'agent (`agents/medical.md`…) et tient ce rôle lui-même ;
- **OpenRouter ou un modèle local seulement** : ni abonnement ChatGPT ou Copilot, ni autre API (Crush n'en
  connaîtrait pas le coût, et les plafonds de dépense ne protégeraient rien) ;
- **les conversations ouvertes avec OpenCode restent lisibles**, mais le modèle n'en a plus le contexte : commencez
  une nouvelle conversation (idem au retour) ;
- **au-delà d'environ 200 000 jetons**, Crush résume le début de la conversation ;
- le chat **refuse de démarrer** si le workspace ou son dépôt git contient une configuration Crush
  (`crush.json`, `.crush.json`, `crushrc`, `.crushrc`, `.crush/plugins`) : Crush la fusionnerait avec celle du coach, et
  pourrait contourner les permissions ;
- la synchronisation automatique (`[sync]`) n'est pas concernée : elle garde son propre exécuteur ;
- Crush est publié sous licence FSL-1.1-MIT (code source disponible, MIT après deux ans), pas sous une licence libre.

Journal du serveur : `.arc/chat/crush/server.log` dans le workspace.

## Installer

Sur la machine coach :

```bash
./install.sh --llm anthropic --chat
```

ou, pour OpenRouter :

```bash
./install.sh --llm openrouter --chat
```

ou, avec votre abonnement ChatGPT Plus/Pro ou GitHub Copilot (aucune clé, aucun plafond en euros) :

```bash
./install.sh --llm chatgpt --chat --connect     # ou --llm copilot
```

`--llm` règle **à la fois** le chat (`[chat]`) et la synchronisation automatique (`[sync]`) :
un seul fournisseur pour tout. Si un exécuteur était déjà configuré autrement, il est remplacé
**avec un avertissement** qui indique l'ancienne valeur et comment revenir en arrière. Les deux
sections restent indépendantes : vous pouvez ensuite remettre la synchronisation sur
l'abonnement (`[sync].runner = "claude"`) et garder le chat sur l'API.

Pas encore de clé ? Avec OpenRouter, `./install.sh --llm openrouter --connect` ouvre le navigateur et
écrit la clé à votre place (aucune copie). Voir [Choisir son IA](../choisir-son-ia.md).

Options utiles :

| Option | Effet |
|---|---|
| `--connect` | avec `--llm openrouter` : connexion OpenRouter en un clic (interactif) |
| `--model ID` | autre modèle (ex. `--model anthropic/claude-sonnet-5.5` sur OpenRouter) |
| `--base-url URL` | avec `--llm openai` : Mistral, Ollama, vLLM… |
| `--chat-budget EUR` | plafond quotidien du chat (défaut 2 €) |
| `--sync-budget EUR` | plafond quotidien de la synchronisation (défaut 0,50 €) |

Puis la clé, dans `~/.config/ai-running-coach/llm.env` (créé en mode 600, jamais versionné) :

```bash
ANTHROPIC_API_KEY=sk-ant-...        # ou OPENROUTER_API_KEY=sk-or-...
```

!!! danger "N'exportez pas `ANTHROPIC_API_KEY` dans votre shell"
    Cette variable fait basculer Claude Code sur la clé API et **casse Remote Control**, qui
    exige l'abonnement. Le fichier `llm.env` n'est lu que par le service de chat et la
    synchronisation.

Le service tourne en tâche de fond (systemd `--user` sur Linux, LaunchAgent sur macOS) :

```bash
scripts/coach-chat.sh status
```

Journal : `logs/chat.log` dans le workspace. Diagnostic :

```bash
python3 scripts/coach_doctor.py --check chat_service
```

## Essayer sans risque

### Sans clé : le backend `mock`

```toml
[chat]
enabled = true
backend = "mock"
```

Réponses scriptées, aucun modèle, aucun coût : de quoi voir la page, la trace et la carte
d'approbation. Un message contenant « fatigué » joue la démonstration des captures ci-dessus.

Pour rejouer **votre propre scénario** (démonstration, vidéo, captures reproductibles), ajoutez
`mock_scenario = "chemin/scenario.json"` (absolu, relatif au workspace ou à la racine du dépôt) :
chaque tour est un message reconnu par une expression régulière, suivi d'étapes — texte « tapé »
morceau par morceau (`chunk_delay_s`), appels d'outils avec leur trace, fichiers écrits, pauses, et
une carte d'approbation avec ses issues `allow` / `deny` / `pending`. Le fichier est validé au
démarrage (erreur nommant le fichier et l'étape). `mock_scenario_speed` accélère les délais et
`mock_scenario_hold = "<marqueur>"` fige le tour à un point nommé, pour capturer une réponse à
mi-parcours. Le format complet est décrit en tête de `scripts/arc_chat_mock.py` ; un exemple est
livré dans `docs/video/data/chat-scenario.fr.json`.

### Avec une clé, sur une copie : le bac à sable

Avant de brancher le chat sur votre vrai workspace, essayez-le sur une **copie** : ce que le
coach écrit reste dans la copie, et Garmin peut y être en **lecture seule**. C'est ainsi que
ce chat a été mis au point.

```bash
rsync -a --exclude .git --exclude .arc ~/mon-workspace/ ~/coach-bac-a-sable/
```

Puis, dans la copie :

1. `config/workspace.user.toml` — d'autres ports que le vrai tableau de bord, et pas de
   notification :
   ```toml
   [notifications]
   provider = "none"
   [dashboard]
   port = 8865
   [chat]
   enabled = true
   backend = "opencode"
   model = "openrouter/deepseek/deepseek-v4.1-flash"
   api_key_env = "OPENROUTER_API_KEY"
   port = 8866
   ```
2. `.mcp.json` — Garmin en lecture seule : retirez de `GARMIN_ENABLED_TOOLS` les outils
   d'écriture (`schedule_*`, `unschedule_*`, `upload_*`, `delete_*`, `create_*`, `add_*`).
3. Une clé à part, dans un fichier privé (`chmod 600`), lu grâce à `ARC_LLM_ENV` :
   ```bash
   ARC_LLM_ENV=~/coach-bac-a-sable.env python3 scripts/arc_chat.py --workspace ~/coach-bac-a-sable &
   python3 scripts/arc_serve.py --workspace ~/coach-bac-a-sable
   ```

Ouvrez `http://127.0.0.1:8865/chat.html`. Pour tout effacer : arrêtez les deux processus et
supprimez la copie **et** le fichier de clé (ils contiennent vos données de santé et la clé).

## En local

Sans reverse proxy, ouvrez le tableau de bord (`scripts/dashboard.sh`) : l'entrée **Coach**
apparaît dans la navigation dès que `[chat].enabled = true`. Le tableau de bord, qui écoute sur
`127.0.0.1`, relaie `/api/chat/*` vers le service de chat (port `[chat].port`, 8766). Rien
n'écoute hors de la machine.

## Derrière Traefik et un SSO

La page est servie par le même hôte que le tableau de bord ; Traefik envoie `/api/chat/*` au
service de chat, **avec le même middleware d'authentification**. Exemple complet de
configuration dynamique : `deploy/chat/traefik/dynamic.yml` et son `README.md`.

Côté machine coach, dans `config/workspace.user.toml` :

```toml
[chat]
auth = "proxy"
listen = "192.168.1.20"              # interface joignable par Traefik
trusted_proxies = ["192.168.1.10"]   # l'adresse de Traefik, et elle seule
auth_header = "X-authentik-username" # Authelia : "Remote-User"
public_url = "https://coach.example.org"
allowed_users = ["vous"]             # optionnel
```

Ce que le service vérifie à chaque requête, en plus du SSO :

- l'adresse de l'appelant est celle de Traefik (`trusted_proxies`) ;
- l'en-tête d'identité posé par le SSO est présent (et autorisé, si `allowed_users`) ;
- le nom d'hôte est attendu (`allowed_hosts`, à défaut celui de `public_url`) ;
- toute requête qui modifie quelque chose porte l'en-tête `X-ARC-Chat` et vient de la même
  origine : un autre site ne peut pas agir à votre place avec votre cookie de session ;
- un nombre de tours limité par minute (`rate_limit_per_min`) et le budget du jour.

### En conteneur, à côté du tableau de bord

Si le tableau de bord tourne déjà en conteneur derrière Traefik
([Derrière un reverse proxy](docker.md)), le chat peut l'y rejoindre : même projet compose,
même réseau Traefik, routes déclarées par **labels** — plus de service systemd sur l'hôte ni
de fichier de configuration dynamique. Backends `opencode` et `crush` uniquement (OpenRouter ou API
compatible OpenAI). L'image existe en deux variantes, chacune avec garmin-mcp : `ARC_CHAT_BACKEND` choisit la
bonne, et doit valoir la même chose que `[chat].backend`.

Dans `deploy/dashboard/.env`, en plus des variables du tableau de bord :

```bash
COMPOSE_FILE=compose.yaml:compose.authentik.yaml:compose.chat.yaml
ARC_ENGINE_HOST=/home/vous/ai-running-coach          # ce dépôt
ARC_HOME=/home/vous                                  # votre dossier personnel
ARC_LLM_ENV_FILE=/home/vous/.config/ai-running-coach/llm.env
ARC_CHAT_BACKEND=opencode                            # ou crush, comme [chat].backend
ARC_CHAT_MEMORY=2g                                   # 512m suffit à crush pour un athlète
```

Le conteneur ne dépasse jamais `ARC_CHAT_MEMORY` (2 Go par défaut, sans swap) : en cas d'excès, c'est lui qui
s'arrête, pas la machine qui se fige. En mode famille, relevez cette limite : chaque membre actif a son serveur.

Vous aviez déjà le chat en conteneur ? Le volume `chat-opencode` ne sert plus : les conversations sont dans le
workspace (`.arc/chat/`). Vous pouvez le supprimer avec `docker volume rm`.

Le dépôt, le workspace, `~/.garminconnect` et `~/.config/ai-running-coach` sont montés **aux
mêmes chemins que sur l'hôte** : le workspace pointe vers le moteur par liens symboliques
absolus. Contrairement au tableau de bord, le workspace est monté en **écriture**.

Côté `config/workspace.user.toml`, Traefik est désigné par son **nom de conteneur** — son
adresse change à chaque recréation, le nom est résolu par le DNS de Docker :

```toml
[chat]
enabled = true
backend = "opencode"
model = "openrouter/deepseek/deepseek-v4.1-flash"
api_key_env = "OPENROUTER_API_KEY"
auth = "proxy"
trusted_proxies = ["traefik"]        # nom du conteneur Traefik sur le réseau partagé
auth_header = "X-authentik-username"
public_url = "https://coach.example.org"
```

`listen` et `port` sont fixés par le compose (`0.0.0.0:8766`, dans le réseau Docker
seulement : aucun port publié). Puis :

```bash
scripts/update-docker.sh
```

Si le service systemd du chat était installé, retirez-le (`scripts/coach-chat.sh uninstall`)
et supprimez une éventuelle copie de `deploy/chat/traefik/dynamic.yml` : les labels la
remplacent. Journal : `docker logs ai-running-coach-chat`.

### Synchronisation dans le même conteneur

Avec le backend `crush`, ce conteneur peut aussi faire la synchronisation planifiée : un seul moteur, un seul
garmin-mcp, et ni cron ni Claude Code sur l'hôte. Les droits restent ceux d'une exécution sans surveillance :
tout ce qui demanderait votre accord est refusé.

1. Choisir Crush pour la synchronisation, sur l'hôte :

    ```bash
    python3 scripts/arc_llm.py sync openrouter --runner crush --model deepseek/deepseek-v4.1-flash-1214
    ```

2. Retirer la synchronisation de l'hôte : `crontab -e`, puis supprimer la ligne marquée
   `# ai-running-coach daily-sync` (ou le LaunchAgent sur macOS). Retirez aussi `--daily-sync` (ou `--preset coach-server`) de
   `~/.config/ai-running-coach/install-args` s'il y figure : sinon, la prochaine mise à jour la remettrait.
3. Dans `deploy/dashboard/.env` : `ARC_CHAT_BACKEND=crush` et `ARC_SYNC_SCHEDULER=1`, puis
   `scripts/update-docker.sh`.

Vérifier : `docker logs` du conteneur annonce le planificateur, puis `logs/sync-AAAA-MM-JJ.log` montre un passage avec
l'exécuteur `crush`. Si les deux planificateurs restent actifs, un verrou empêche deux synchronisations simultanées.

Revenir au cron : `ARC_SYNC_SCHEDULER=0`, `scripts/update-docker.sh`, l'ancien exécuteur
([`arc_llm.py sync …`](../choisir-son-ia.md#changer-lia-de-la-synchronisation)), puis `./install.sh --daily-sync`.

Le conteneur suit `[sync].mode` (`watch` ou `schedule`), `watch_interval_min` et `times`, relus à chaque passage. En
mode `schedule`, une heure passée pendant que le conteneur était arrêté n'est pas rattrapée. Les journaux restent dans
`logs/`. Le mode famille n'est pas pris en charge : gardez-y le planificateur de l'hôte.

**Push git** (`[sync].git_autocommit = true`, dépôt distant en SSH) : le conteneur ne voit pas `~/.ssh`. Donnez-lui une
clé limitée au dépôt de votre workspace, à côté de `llm.env` :

```bash
ssh-keygen -t ed25519 -N "" -f ~/.config/ai-running-coach/git_deploy_key
```

```bash
ssh-keyscan github.com > ~/.config/ai-running-coach/known_hosts
```

Comparez l'empreinte obtenue à celle que publie votre hébergeur, puis ajoutez `git_deploy_key.pub` au dépôt comme clé
de déploiement **avec droit d'écriture** (GitHub : *Settings → Deploy keys*). Sans elle, la synchronisation se fait
quand même, et la notification signale l'échec du push.

## Approuver depuis le téléphone

Quand une carte d'approbation reste sans réponse (`ntfy_delay_s`, 60 s par défaut — ou tout de
suite si aucune page n'est ouverte), une notification part sur votre téléphone via
[ntfy](../mobile.md#3-notifications-push-ntfy). Elle ne contient que le résumé du changement
(« Jeudi : fractionné → EF 45 min »), jamais vos données de santé.

- **Ouvrir** ouvre la carte dans le navigateur, derrière votre connexion habituelle.
- **Appliquer / Refuser** (si `ntfy_quick_approve = true`, défaut) agit directement depuis la
  notification. L'appli ntfy ne porte pas votre cookie de session : ces deux boutons passent
  par une route dédiée, **sans SSO**, protégée autrement — lien à usage unique, valable
  30 minutes (`ntfy_token_ttl_s`), lié à ce changement précis (un lien ne peut rien approuver
  d'autre), débit limité par adresse. Mettez `ntfy_quick_approve = false` pour ne garder que « Ouvrir ».

!!! warning "Les boutons rapides exigent un sujet ntfy protégé"
    Le lien à usage unique est **dans la notification** : quiconque est abonné au sujet peut
    l'utiliser. Le service n'envoie donc « Appliquer / Refuser » que si
    `[notifications].ntfy_token_file` est renseigné (sujet à accès contrôlé, jeton d'accès ntfy).
    Sans ce fichier, seul « Ouvrir » part et un avertissement est journalisé une fois.
    Voir [Notifications](../mobile.md#3-notifications-push-ntfy).

    **Un `ntfy_token_file` renseigné ne suffit pas** : le service ne peut pas vérifier que le
    sujet est réellement protégé en lecture. Le sujet doit avoir des ACL de lecture — côté
    serveur ntfy, `auth-default-access: deny-all` et un utilisateur disposant des droits de
    lecture/écriture sur ce sujet (celui du jeton). Sinon, tout abonné anonyme du sujet reçoit
    les liens : mettez alors `ntfy_quick_approve = false`.

`public_url` doit être renseigné pour que les boutons pointent au bon endroit.

Le coach attend votre réponse une dizaine de minutes (`approval_wait_s`). Passé ce délai, la
proposition reste **en attente** (`approval_ttl_s`, 24 h) : si vous l'appliquez plus tard, la
conversation reprend et le coach exécute exactement ce qui a été approuvé — rien d'autre. Si
la session est occupée à ce moment-là, la reprise attend la fin du tour en cours (et repart au
redémarrage du service si celui-ci s'arrête entre-temps). Si elle est impossible (budget du jour
atteint, erreur du fournisseur, le modèle n'a pas refait l'appel), la carte passe à « Approuvée
mais non exécutée », une erreur est écrite dans la conversation et une notification vous le dit.
Interrompre un tour pendant qu'une carte attend la marque « Annulée (tour interrompu) » — pas
« refusée ».

## Ce que le coach peut faire

La politique est dans `config/chat-policy.toml` (versionné) et s'applique quel que soit le
fournisseur :

| Action | Règle |
|---|---|
| Lire le workspace, lire Garmin / Intervals.icu | autorisé (jamais les fichiers de secrets) |
| Écrire dans `activities/ medical/ nutrition/ planning/ rapports/ gear/` | autorisé, sauf code exécutable et fichiers de contrôle git (`.git`, `.gitmodules`, `.gitattributes`) |
| Écrire vers Garmin / Intervals.icu (planifier, supprimer, téléverser…) | **votre accord à chaque fois** |
| Scripts du projet (`arc_index.py`, `arc_log.py`…) | autorisé, liste fermée **et options fermées** : chaque script n'accepte que ses options déclarées dans `config/chat-policy.toml`, et tout chemin doit rester dans le workspace (jamais absolu, `~`, `..`, secret ni `.arc/` — sauf en lecture sous `.arc/fit/`, `[shell].arc_read_dirs`) ; les sorties ne s'écrivent que sous `activities/ medical/ nutrition/ planning/ rapports/ gear/` |
| Rattrapage du matériel Garmin (`garmin_gear_backfill.py`) | simulation autorisée ; `--apply` (qui écrit dans vos séances et votre profil) passe par la carte d'approbation |
| Shell libre, autre dossier, autre site | refusé |
| Météo (`wttr.in`), points d'eau (OpenStreetMap) | autorisé |

Les conversations sont gardées dans `.arc/chat/` (jetable, hors versionnement). Ce que le coach
décide est écrit comme d'habitude dans les fichiers Markdown, avec leur bloc ```` ```arc ````.

## Pièces jointes

Le bouton **📎** (ou un glisser-déposer sur la zone de saisie) envoie un fichier au service de chat,
qui le range dans le workspace puis le signale au coach : « analyse ce GPX », « inspecte ces
chaussures » n'exigent plus de copier le fichier à la main sur le serveur.

| Fichier | Rangé dans | Utilisé par |
|---|---|---|
| `.gpx`, `.tcx`, `.fit` (traces) | `planning/inbox/` | `course-strategist`, `analyze_gpx.py`, `arc_race_pacing.py` |
| `.jpg`, `.jpeg`, `.png`, `.webp` (photos) | `gear/photos/` | `/inspection` (boîte de dépôt, `arc_index.py inspections --unreferenced-photos`) |

- **Contrôle du contenu, pas seulement du nom** : un `.gpx` doit être un XML GPX valide, un `.fit`
  doit porter un en-tête FIT, une image doit commencer par les octets magiques de son format. Un
  fichier dont le contenu ne correspond pas à l'extension est refusé (415).
- Les GPX et TCX qui déclarent un `DOCTYPE` ou une `ENTITY` sont refusés (sécurité XML).
- **HEIC / HEIF (iPhone) refusés** avec un message clair : exportez la photo en JPEG
  (Réglages > Appareil photo > Formats > « Le plus compatible »).
- Le fichier est renommé par le service (`AAAA-MM-JJ_HHMMSS_<nom>.<ext>`), sans jamais écraser un
  fichier existant ; le nom d'origine n'est utilisé que pour l'extension et un court identifiant.
- Taille maximale : `[chat].upload_max_bytes` (20 Mo par défaut). Les messages texte restent à 64 Ko.
- Au message suivant, le service ajoute une ligne `Pièce jointe : <chemin> (<type>)` par fichier à ce
  que reçoit le coach, et n'accepte que des fichiers qu'il a lui-même reçus dans **cette**
  conversation. Les images ne sont pas passées au modèle comme image : le coach les lit avec ses
  outils habituels. Elles restent dans `gear/photos/` (privé, hors dépôt public).
- Les fichiers envoyés mais jamais utilisés restent dans leur dossier : le service ne les purge pas, et il
  n'existe **aucun quota disque total** (seuls la taille par fichier et le débit — 20 envois par minute —
  sont limités). Surveillez `planning/inbox/` et `gear/photos/` si le chat est ouvert à plusieurs personnes.
- Derrière le tableau de bord local (`arc_serve.py`), le plafond relayé est `upload_max_bytes` ; **en mode famille**
  il vaut 64 Mio fixes côté proxy (le service applique ensuite la limite de chaque membre).

## Budget

`[chat].daily_budget_eur` (2 € par défaut) plafonne la dépense du jour ; une fois atteint, le
chat le dit et n'appelle plus le modèle jusqu'au lendemain. Modifiez-le dans
`config/workspace.user.toml` ou avec `./install.sh --chat-budget 5`. Les fournisseurs facturent
en dollars : `usd_eur_rate` (0,92) sert à la conversion.

Chaque tour **réserve** au plus `turn_budget_max_eur` (1 € par défaut) sur le budget restant du
jour : un échange qui s'emballe s'arrête là, et le reste demeure disponible pour une autre
conversation ou une approbation tardive. Avec `0`, un tour réserve tout le reste du jour et une
seconde conversation simultanée est refusée (« budget réservé par une autre conversation »).

!!! note "Abonnement ChatGPT ou Copilot"
    Sur un abonnement, rien n'est facturé au jeton : le compteur du chat affiche « inclus dans votre forfait
    ChatGPT » (ou « GitHub Copilot ») au lieu d'un montant, et le plafond en euros ne compte rien. ChatGPT
    rapporte un coût nul ; Copilot rapporte des dollars fictifs tirés des crédits du forfait, ignorés ici. Ce sont
    les limites de votre forfait qui s'appliquent : quand elles sont atteintes, le chat l'explique et vous
    invite à réessayer plus tard.

!!! note "Coût inconnu"
    Avec OpenCode, un modèle absent de son catalogue de prix remonte un coût nul : le plafond ne
    peut alors rien compter. Surveillez la dépense côté fournisseur (OpenRouter affiche la
    consommation par clé) et fixez-y aussi une limite.

## Vos données de santé

Le chat envoie au fournisseur de modèle vos données d'entraînement et de santé (HRV, sommeil,
blessures). Choisissez-le en conséquence : chez OpenRouter, limitez le routage aux fournisseurs
qui ne conservent pas les données et ne s'en servent pas pour l'entraînement (réglages de
confidentialité du compte). Voir aussi
[Le coach dans la poche](../mobile.md#vos-donnees-de-sante-et-le-fournisseur).

## Réglages

Toutes les clés : [Configuration — `[chat]`](../configuration.md#le-chat-avec-le-coach-chat).
Variables d'environnement utiles au dépannage : `ARC_LLM_ENV` (autre chemin que `llm.env`),
`ARC_CHAT_PING_S` (intervalle des pings du flux, 15 s), `ARC_OPENCODE_TRACE` (évènements bruts
d'OpenCode recopiés dans un fichier — échanges compris, à supprimer après le diagnostic).

## Dépannage

| Symptôme | Cause probable |
|---|---|
| « Service de chat injoignable » | service arrêté : `scripts/coach-chat.sh start`, puis `logs/chat.log` |
| « Authentification requise » | en-tête d'identité absent : vérifier `auth_header` et le middleware Traefik |
| « Hôte non autorisé » | `allowed_hosts` / `public_url` ne correspondent pas à l'adresse utilisée |
| Pas de notification d'approbation | `[notifications]` non configuré, ou `public_url` vide (pas de boutons) |
| « paquet claude-agent-sdk absent » ou « claude-agent-sdk X < 0.2.121 » (avis GHSA-h4mw-j7qp-8mwm : injection d'arguments par `resume`, corrigé en 0.2.121) | `pip install -U 'claude-agent-sdk>=0.2.121'` dans le Python du service |
| « binaire crush absent » ou « … modifierait les permissions du chat » | voir [le backend `crush`](#machine-a-la-memoire-limitee-le-backend-crush) |
| Budget atteint dès le matin | augmenter `daily_budget_eur`, ou passer à un modèle moins cher |
| « Connexion ChatGPT absente » / « expirée ou refusée » (ou GitHub Copilot) | `python3 scripts/arc_llm.py login chatgpt` (ou `copilot`), dans un terminal : le chat ne lance jamais de connexion |
| « Votre offre ChatGPT n'inclut pas cet usage (usage_not_included) » | l'offre Free n'est pas acceptée : ChatGPT Plus ou Pro |
| « Les limites de votre forfait … sont atteintes » | attendre le renouvellement du forfait, ou changer de fournisseur ([Choisir son IA](../choisir-son-ia.md)) |
| « La synchronisation du coach utilise la connexion ChatGPT » | la synchronisation tient le verrou du magasin : réessayez dans quelques minutes |
| Une erreur du fournisseur (401, 402, 429, jeton expiré) | le message se termine par « Lancez le diagnostic : `python3 scripts/arc_llm.py check --probe` », ou bouton **Tester la connexion** sous la zone de saisie (`POST /api/chat/llm-check`, mêmes garde-fous que les autres POST : `X-ARC-Chat`, identité) ; [Dépannage — La connexion IA](../troubleshooting.md#la-connexion-ia) |

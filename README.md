# 🎙️ dictee.py — Dictée vocale locale avec Rumble-2-Flash

> **FR :** Dictée vocale interactive « à la Dragon », 100 % locale, sous Windows.
> **EN :** Interactive Dragon-style voice dictation, 100 % local, on Windows.

Dictée vocale hors ligne pilotée au clavier, basée sur le modèle de reconnaissance vocale [Reson8/Rumble-2-Flash](https://huggingface.co/Reson8/Rumble-2-Flash) (0,5 Md de paramètres, Apache-2.0). Fonctionne entièrement sur CPU : aucun GPU, aucun compte en ligne, aucune donnée envoyée sur le réseau après le téléchargement initial du modèle.

---

## 📑 Sommaire

1. [Fonctionnalités](#fonctionnalités--features)
2. [Prérequis](#prérequis--requirements)
3. [Installation](#installation)
4. [Configuration](#configuration)
5. [Contrôles clavier](#contrôles-clavier--controls)
6. [Flux d'exécution](#flux-dexécution--execution-flow)
7. [Confidentialité et sécurité](#confidentialité-et-sécurité--privacy)
8. [Limitations connues](#limitations-connues)
9. [Licence](#licence--license)

---

## Fonctionnalités / Features

- **Dictée interactive** : enregistrement micro par segments, transcription immédiate, sauvegarde incrémentale en Markdown.
- **100 % local et hors ligne** : le modèle est chargé depuis un dossier local ; le script force le mode hors-ligne (`HF_HUB_OFFLINE=1` et `local_files_only=True`).
- **Zone d'échange confinée** : tous les fichiers lus et écrits (transcriptions et sources `.amr`) sont strictement limités à la racine d'un disque dédié (`R:\` par défaut, configurable).
- **Commandes vocales** personnalisables (« nouvelle ligne », « virgule »…).
- **Bascule de langue** : français ↔ anglais à la volée.
- **Transcription de fichiers AMR** (magnétophone de téléphone mobile) via décodage PyAV/FFmpeg.
- **Statut visuel permanent** : enregistrement en cours/débrayé, fichier de sortie alimenté, langue active.

## Prérequis / Requirements

- Windows 10/11, terminal classique (conhost recommandé)
- Python **3.12** (3.11 minimum — requis par `transformers` 5.x)
- Un disque dédié pour la zone d'échange (par défaut `R:\`)
- Micro, et de préférence un CPU multi-cœurs (le modèle 0,5 Md tourne en `float32` sur CPU)

## Installation

```powershell
# 1. Venv Python 3.12
py -3.12 -m venv venv
.\venv\Scripts\Activate.ps1

# 2. Dépendances (CPU)
pip install --upgrade pip
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install "transformers>=5.20.0" accelerate sounddevice av
pip install huggingface_hub[cli]

# 3. Téléchargement du modèle (une seule fois, ~1,4 Go)
hf download Reson8/Rumble-2-Flash --local-dir models/rumble

# 4. Lancement
python dictee.py
```

## Configuration

| Paramètre | Position | Défaut | Rôle |
|---|---|---|---|
| `MODELE_LOCAL` | Bloc config du script | `models/rumble` à côté du script | Chemin des poids du modèle |
| `DICTEE_RACINE` | Variable d'environnement | `R:\` | Racine unique d'échange (lecture et écriture) |
| `LANGUE` | Bloc config du script | `"French"` | Langue de transcription au démarrage (`"French"`/`"English"`) |
| `COMMANDES_VOCALES` | Bloc config du script | jeux français | Substitutions post-transcription |
| `DUREE_MAX` | Bloc config du script | 120 s | Durée maximale d'un segment |

Exemple de changement de racine :

```powershell
set DICTEE_RACINE=S:\
python dictee.py
```

## Contrôles clavier / Controls

| Touche | Action | Disponible |
|---|---|---|
| `ENTRÉE` | Démarrer / arrêter l'enregistrement du segment | Toujours |
| `N` | Basculer vers un **nouveau fichier** de sortie horodaté | Micro débrayé |
| `O` | **Transcrire un fichier `.amr`** placé à la racine → `nom.amr.md` | Micro débrayé |
| `ESPACE` | **Bascule de langue** French ↔ English | Micro débrayé |
| `ÉCHAP` | Quitter proprement (fichier sauvegardé en continu) | Toujours |

## Flux d'exécution / Execution flow

### Démarrage

```text
┌────────────────────────────────────────────────────────────────┐
│ 1. HF_HUB_OFFLINE=1 (aucune requête réseau possible)           │
│ 2. Chargement du modèle depuis models/rumble (CPU, float32)   │
│ 3. Création du fichier de sortie dictee_YYYYMMDD_HHMMSS.md     │
│    à la racine de la zone d'échange (R:\ par défaut)           │
│ 4. Affichage de la ligne de statut + boucle d'écoute clavier   │
└────────────────────────────────────────────────────────────────┘
```

### Boucle interactive (le cœur du script)

```text
                    ┌──────────────────────────────┐
                    │  Boucle d'écoute du clavier  │
                    └──────────────┬───────────────┘
        ┌──────────────┬───────────┼──────────────┬─────────────┐
        ▼              ▼           ▼              ▼             ▼
    [ENTRÉE]        [N]          [O]         [ESPACE]       [ÉCHAP]
        │              │           │              │             │
        │              │           │              │             ▼
        │              │           │              │      Clôture du .md
        │              │           │              │      (séparateur ---)
        │              │           │              │      et sortie propre
        │              │           │              │
        ▼              ▼           ▼              ▼
  ┌──────────┐   Nouveau      Décodage AMR   LANGUE =
  │ ENTRÉE   │   fichier      (PyAV/FFmpeg,  French↔English,
  │ (bascule)│   horodaté     8→16 kHz, en    message + statut
  └────┬─────┘   .md ; ancien  RAM) puis       mis à jour
       │         conservé     transcription
       │                       → nom.amr.md
   ┌───┴─────────────────────────────────────────────┐
   │ Micro DÉBRAYÉ                Micro ENREGISTRANT  │
   │ → sd.InputStream démarre      (tampon NumPy     │
   │   (16 kHz, mono, RAM)          en RAM, 16 kHz)  │
   │ → statut : ● REC (rouge)                         │
   └───┬─────────────────────────────────────────────┘
       │ ENTRÉE (arrêt)
       ▼
  ┌──────────────────────────────────────────────────┐
  │ TRANSCRIPTION du segment                          │
  │  1. apply_transcription_request(langue active)   │
  │  2. model.generate() sur CPU (float32)            │
  │  3. Post-traitement : commandes vocales           │
  │  4. AFFICHAGE du texte dans le terminal           │
  │  5. ÉCRITURE incrémentale dans le .md de sortie   │
  │     (append, validé : racine de la zone seulement)│
  │  6. Retour à la boucle, statut : ○ ATTENTE        │
  └──────────────────────────────────────────────────┘
```

**Résumé en une phrase :** au démarrage le modèle est chargé en local une fois pour toutes, puis le script boucle sur l'écoute du clavier ; chaque touche déclenche une action immédiate (enregistrer/transcrire/écrire, changer de fichier, transcrire un AMR, changer de langue, quitter), et chaque segment transcrit est affiché **puis** ajouté au fichier Markdown courant, sans jamais quitter la zone d'échange ni le réseau.

*One-sentence summary: at startup the model is loaded locally once and for all; the script then loops on keyboard input, where each key triggers an immediate action (record/transcribe/write, new file, transcribe an AMR file, switch language, quit), and each transcribed segment is displayed **then** appended to the current Markdown file, never leaving the exchange zone or the network.*

### Détail des chemins de fichiers

- Dictée : sortie = `<racine>\dictee_AAAA-MM-JJ_HHMMSS.md` (append par segment).
- Touche `N` : nouveau fichier horodaté, l'ancien est conservé tel quel.
- Touche `O` : source = `<racine>\fichier.amr` → sortie = `<racine>\fichier.amr.md` (écrasé si existant).
- Aucun fichier temporaire : l'audio transite intégralement en RAM (tableaux NumPy).

## Confidentialité et sécurité / Privacy

- **Hors ligne garanti** : `HF_HUB_OFFLINE=1` posé par le script lui-même et `local_files_only=True` sur chaque chargement. Une fois le modèle téléchargé, aucune requête réseau ne peut partir.
- **Confinement des fichiers** : une fonction de validation refuse, à chaque lecture comme à chaque écriture, tout chemin situé hors de la racine de la zone d'échange (sous-dossiers compris).
- **Aucune trace audio** : le micro n'écrit jamais de fichier ; l'audio reste en RAM.
- **Aucun port réseau**, aucun service : le script n'ouvre rien d'autre que le micro et les fichiers Markdown.

## Limitations connues

- Latence CPU : comptez quelques secondes par segment court ; la transcription d'un AMR long prend son temps (message affiché).
- Pas de streaming : la transcription se fait par segments complets (pas de dictée en continu temps réel).
- Les commandes vocales sont des mots français dans les deux langues de transcription.
- Les touches actives ne sont captées que lorsque le terminal a le focus.

## Licence / License

Ce logiciel est distribué sous **licence CeCILL-B** (CEA — CNRS — INRIA).

- Texte officiel (à copier dans un fichier `LICENSE` du dépôt) : https://cecill.info/licences/Licence_CeCILL-B_V1-fr.txt
- Version anglaise : https://cecill.info/licences/Licence_CeCILL-B_V1-en.txt

Obligation principale : conserver, dans toute redistribution (y compris binaire), le nom du logiciel, du/des titulaires des droits et des auteurs. Licence permissive (équivalent BSD) : réutilisation commerciale et intégration dans des logiciels propriétaires autorisées.

*This software is distributed under the **CeCILL-B license** (CEA — CNRS — INRIA), a French BSD-style license. Main obligation: keep the software's name and the names of rights holders and authors in any redistribution, including binaries. Commercial use and inclusion in proprietary software are permitted.*

Le modèle [Reson8/Rumble-2-Flash](https://huggingface.co/Reson8/Rumble-2-Flash) est sous licence **Apache-2.0** et n'est **pas redistribué** par ce dépôt : il est téléchargé par l'utilisateur final depuis Hugging Face.

**Avertissement :** projet indépendant, sans lien avec Reson8 ni avec les organismes porteurs de la licence CeCILL.
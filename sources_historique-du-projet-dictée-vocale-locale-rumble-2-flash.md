# 📋 Historique du projet — Dictée vocale locale Rumble-2-Flash

*Synthèse de la conversation complète du 14 au 18 décembre 2026 — de la question initiale à la préparation de la publication open source.*

---

## 🎯 Objet du projet

Installer et utiliser localement, de façon sécurisée, le modèle de reconnaissance vocale **Reson8/Rumble-2-Flash** (0,5 Md de paramètres, Apache-2.0, base Qwen3-ASR, ~1,4 Go) sur **Windows 11 Pro**, uniquement sur **CPU**, pour un usage de dictée interactive « à la Dragon », puis publier l'outil développé sous licence libre.

**Matériel de l'utilisateur :** PC portable sous Windows 11 Pro, CPU suffisamment puissant (pas de GPU exploitable). Environnement : venv Python 3.12 dans `C:\Users\utilisateurwindows\Documents\Dictee_venv312`.

---

## 🗺️ Le parcours, étape par étape

### 1. Point de départ : installer Rumble-2-Flash sous Windows 11 Pro

- Identification du modèle officiel sur [Hugging Face](https://huggingface.co/Reson8/Rumble-2-Flash) (natif Transformers + vLLM).
- Premier dépôt GitHub examiné puis **écarté** (`47thtechcorner/RayCodes_Rumble-2-Flash` : auteur inconnu, un seul commit, code non auditable) au profit du modèle officiel utilisé directement.
- Décision : **native Windows + Transformers** (vLLM impossible sous Windows sans WSL2 ; le CPU seul suffit pour ce modèle 0,5B en float32).

### 2. Forme de l'outil : dictée interactive « à la Dragon »

- **Jupyter écarté** : une fois le flux « enregistrer → transcrire → accumuler → écrire » clarifié, un script Python natif est plus simple, plus robuste, plus léger (une seule fenêtre terminal, boucle continue).
- Architecture retenue : micro → tableau NumPy en RAM (16 kHz) → modèle → variable Python → affichage + **fichier Markdown incrémental** (aucun fichier audio intermédiaire, aucune trace sur disque).

### 3. Cahier des charges de l'outil (validé au fil de la conversation)

| Exigence | Décision |
|---|---|
| Statut visuel | Ligne de statut : `● REC` (rouge) / `○ ATTENTE` (vert), fichier de sortie alimenté, langue active |
| Nouveau fichier de sortie | Touche `N` (initialement Ctrl+N, abandonné : risque d'interception par Windows Terminal) |
| Transcription de fichier | Touche `O` : d'abord `.mp3`, puis **adapté en `.amr`** (format réel du magnétophone du téléphone) |
| Confinement des fichiers | **Racine du disque `R:\` uniquement**, en lecture comme en écriture, refus des sous-dossiers (rendu configurable ensuite via `DICTEE_RACINE`) |
| Langue | Variable `LANGUE`, bascule French/English par la **barre d'espace** (micro débrayé) |

### 4. Débogage en conditions réelles

1. **`SyntaxError: unterminated string literal`** : raw-string `r"R:\"` impossible (antislash final). Corrigé en `Path("R:/")` + docstrings en `r"""..."""`. Toute la partie Ctrl+N supprimée sur demande (touche `N` seule, hors écoute).
2. **`transformers>=5.20.0` refusé sous Python 3.9.13** : la branche 5.x exige Python ≥ 3.10/3.11. **Recommandation : recréer le venv en Python 3.12** (`py -3.12 -m venv venv`).
3. **« Cannot find the requested files in the disk cache »** : le modèle téléchargé dans `Dictee_venv312\models\rumble` était cherché relativement au répertoire de lancement `...\Dictee`. Correctifs : chemin du modèle **absolu, résolu via `__file__`**, vérification d'existence avec message explicite, `local_files_only=True`. (Clarification : `hf download` ≡ `snapshot_download`, le CLI n'était pas en cause.)
4. **Décodage AMR en échec** (`dimension mismatch 288 vs 320`) : trames de tailles hétérogènes ; correction par aplatissement (`ravel()`) de chaque trame avant concaténation + vidage du tampon du resampler (`resample(None)`) pour ne pas perdre la fin du fichier. Dépendance ajoutée : **PyAV** (`pip install av`), car libsndfile ne décode pas l'AMR.

### 5. Question juridique : publication open source

- **Mistral** : l'utilisateur possède tout le contenu généré (Conditions commerciales, section 3.1 : « you own all Output »). Publication libre.
- **Modèle** : Apache-2.0, non redistribué par le script (téléchargement par l'utilisateur final) → aucune friction.
- **Licence choisie** : **CeCILL-B** (permissive, équivalent BSD, droit français, obligation de conserver le nom des auteurs dans toute redistribution). Statut vérifié : version 1, OSI-approved, reconnue FSF, SPDX `CECILL-B`.
- **README** : bilingue français/anglais, demandé et livré avec le **flux d'exécution complet** (diagrammes ASCII du démarrage et de la boucle interactive).

---

## 📦 État final des livrables

### Script `dictee.py` (fonctionnel, testé et validé par l'utilisateur)

- **Contrôles** : `ENTRÉE` enregistrer/arrêter, `N` nouveau fichier de sortie (horodaté), `O` transcrire un `.amr` racine → `nom.amr.md`, `ESPACE` bascule French/English, `ÉCHAP` quitter.
- **Sécurité** : `HF_HUB_OFFLINE=1` posé par le script + `local_files_only=True` ; validation stricte de la racine d'échange (configurable via `DICTEE_RACINE`, défaut `R:\`) à chaque lecture/écriture ; aucun fichier audio sur disque ; aucun port réseau.
- **Chaîne de traitement** : `sounddevice` (16 kHz mono, RAM) → `apply_transcription_request(language=LANGUE, digits, filler, verbatim)` → `model.generate()` CPU float32 → commandes vocales → affichage → append `.md`.

### README bilingue (`README.md`)

Présentation, prérequis (Python 3.12), installation, tableau de configuration, tableau des contrôles, **flux d'exécution** (démarrage + boucle + chemins de fichiers), confidentialité, limitations, licence CeCILL-B avec liens officiels vérifiés ([texte français](https://cecill.info/licences/Licence_CeCILL-B_V1-fr.txt), [texte anglais](https://cecill.info/licences/Licence_CeCILL-B_V1-en.txt)), disclaimer d'indépendance (Reson8, CeCILL).

### Reste à faire par l'utilisateur (publication GitHub)

1. Créer le dépôt : `dictee.py`, `README.md`, `LICENSE` (texte CeCILL-B copié depuis cecill.info), `.gitignore` (`models/`, `venv/`).
2. Ajouter son nom d'auteur en tête du script et dans la section Licence.

---

## 🔗 Sources principales utilisées

- Modèle : [huggingface.co/Reson8/Rumble-2-Flash](https://huggingface.co/Reson8/Rumble-2-Flash) (carte d'utilisation, options, licence)
- Annonce : [huggingface.co/blog/rumble-2-flash](https://huggingface.co/blog/rumble-2-flash)
- Licences CeCILL : [cecill.info](https://cecill.info/)
- Conditions Mistral : [legal.mistral.ai/terms/commercial-terms-of-service](https://legal.mistral.ai/terms/commercial-terms-of-service/)
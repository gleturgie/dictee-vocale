# -*- coding: utf-8 -*-
#
# ------------------------------------------------------------------------------
# dictee-py-dictée-vocale-locale-rumble-2-flash.py
#
# Author:      Grégory Léturgie
# Created:     2026-12-29
# License:     CeCILL-B (see LICENSE file and http://www.cecill.info)
# Project:     dictee-vocale-Python
# Repository:  https://github.com/gleturgie/dictee-vocale
# Description: Dictée vocale locale avec Reson8/Rumble-2-Flash (CPU only).
# ------------------------------------------------------------------------------
#

r"""
dictee.py - Dictée vocale locale "à la Dragon" avec Reson8/Rumble-2-Flash (CPU only).

Principe : micro (NumPy en RAM, 16 kHz) -> modèle local -> texte
           -> affichage terminal + append incrémental dans un .md sur R:\

Contrôles (terminal au premier plan) :
    ENTRÉE   : démarrer / arrêter l'enregistrement du segment
    N        : (micro débrayé uniquement) basculer la sortie vers un NOUVEAU
               fichier R:\dictee_*.md
    O        : (micro débrayé uniquement) transcrire un .amr vers R:\<nom>.amr.md
               (le fichier interactif en cours n'est PAS modifié)
    ESPACE   : (micro débrayé uniquement) basculer la langue de transcription
               entre French et English (variable LANGUE)
    ÉCHAP    : quitter proprement (le fichier est déjà sauvegardé en continu)

Contrainte de sécurité : les fichiers de sortie (et sources .amr) sont créés et
lus UNIQUEMENT à la racine du disque configuré (R:\ par défaut). La racine est
positionnable via la variable d'environnement DICTEE_RACINE, ex. :
    set DICTEE_RACINE=S:\     (avant lancement)
Tout autre emplacement (sous-dossier, autre disque) est refusé.

Dépendances (venv, CPU) :
    pip install torch --index-url https://download.pytorch.org/whl/cpu
    pip install "transformers>=5.20.0" accelerate sounddevice
    pip install av                       # PyAV : décodage AMR (FFmpeg embarqué)
    pip install huggingface_hub[cli]   # une seule fois, pour le téléchargement

Téléchargement initial du modèle (une seule fois, réseau requis) :
    hf download Reson8/Rumble-2-Flash --local-dir models/rumble
Ensuite : set HF_HUB_OFFLINE=1  (aucune requête réseau, 100% local)
"""

import os
import sys
import re
import msvcrt
import threading
import datetime
from pathlib import Path, PureWindowsPath

# Force le mode hors-ligne : aucune requête réseau ne peut partir au démarrage.
# (Commenter la ligne UNIQUEMENT lors du tout premier téléchargement du modèle.)
os.environ.setdefault("HF_HUB_OFFLINE", "1")

import numpy as np
import sounddevice as sd
from transformers import AutoProcessor, AutoModelForMultimodalLM

# --------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------
MODELE_LOCAL   = str(Path(__file__).resolve().parent / "models" / "rumble")
# Chemin ABSOLU, résolu par rapport à l'emplacement du script (pas du répertoire
# de travail) : le script trouve le modèle même lancé depuis un autre dossier.
SR             = 16000                    # fréquence cible du modèle
DUREE_MAX      = 120                      # garde-fou : segment de 2 min max

# Racine d'échange : SEUL emplacement autorisé pour lire (sources .amr) et
# écrire (transcriptions). Positionnable via la variable d'environnement
# DICTEE_RACINE ; par défaut, la racine du disque R:\.
RACINE_SORTIE  = PureWindowsPath(
    os.environ.get("DICTEE_RACINE", "R:\\")
)

# Langue de transcription : "French" ou "English".
# Bascule en cours d'exécution avec la touche ESPACE (micro débrayé).
LANGUE = "French"

# Commandes vocales (post-traitement du texte transcrit)
COMMANDES_VOCALES = {
    "nouvelle ligne": "\n",
    "nouveau paragraphe": "\n\n",
    "point final": ".",
    "virgule": ", ",
    "point d'interrogation": " ? ",
}

# Couleurs ANSI (défaut sobre si terminal non compatible)
def _ansi(code): return f"\033[{code}m" if sys.stdout.isatty() else ""
C_ROUGE, C_VERT, C_JAUNE, C_BLEU, C_GRIS, C_RESET = (
    _ansi("31"), _ansi("32"), _ansi("33"), _ansi("36"), _ansi("90"), _ansi("0")
)

# --------------------------------------------------------------------------
# Sortie : verrouillage strict sur la racine configurée (R:\ par défaut)
# --------------------------------------------------------------------------
def valider_racine(chemin: Path):
    r"""Refuse tout chemin qui n'est pas un fichier direct à la racine configurée."""
    pw = PureWindowsPath(chemin)
    if pw.drive.upper() != RACINE_SORTIE.drive.upper() or pw.parent != RACINE_SORTIE:
        raise PermissionError(
            f"Chemin refusé : {chemin}. "
            f"Les fichiers ne peuvent être lus/écrits qu'à la racine de "
            f"{RACINE_SORTIE.drive}\\"
        )
    return chemin

def nouveau_fichier_sortie() -> Path:
    r"""Crée (ouvre en append) un fichier horodaté à la racine configurée."""
    horodatage = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    chemin = Path(RACINE_SORTIE.drive + "/") / f"dictee_{horodatage}.md"
    valider_racine(chemin)
    if not Path(RACINE_SORTIE.drive + "/").exists():
        raise RuntimeError(
            f"Le disque {RACINE_SORTIE.drive}\\ n'est pas accessible. "
            f"Positionne DICTEE_RACINE sur un disque présent et relance."
        )
    chemin.touch(exist_ok=True)
    return chemin

def ecrire_segment(chemin: Path, texte: str):
    r"""Append du segment transcrit. Échoue (et plante) si le chemin est hors racine."""
    valider_racine(chemin)
    with chemin.open("a", encoding="utf-8") as f:
        f.write(texte.rstrip() + "\n")

# --------------------------------------------------------------------------
# Enregistrement micro (thread, buffer NumPy en RAM, aucun fichier audio)
# --------------------------------------------------------------------------
class Enregistreur:
    def __init__(self):
        self._flux = None
        self._tampon = []
        self.actif = False

    def demarrer(self):
        self._tampon = []
        self.actif = True
        self._flux = sd.InputStream(
            samplerate=SR, channels=1, dtype="float32",
            callback=self._callback,
        )
        self._flux.start()

    def _callback(self, indata, frames, time_info, status):
        if self.actif:
            self._tampon.append(indata.copy())

    def arreter(self):
        self.actif = False
        if self._flux:
            self._flux.stop()
            self._flux.close()
            self._flux = None
        if not self._tampon:
            return np.zeros(0, dtype="float32")
        audio = np.concatenate(self._tampon, axis=0).flatten()
        if len(audio) > DUREE_MAX * SR:      # garde-fou
            audio = audio[: DUREE_MAX * SR]
        return audio

# --------------------------------------------------------------------------
# Transcription
# --------------------------------------------------------------------------
def charger_modele():
    dossier = Path(MODELE_LOCAL)
    if not (dossier / "config.json").exists():
        raise SystemExit(
            f"Modèle introuvable : {dossier}\n"
            f"Télécharge-le d'abord (une seule fois) :\n"
            f"    hf download Reson8/Rumble-2-Flash --local-dir \"{dossier}\"\n"
            f"Remarque : le dossier models\\rumble doit être à côté de ce script."
        )
    print(f"{C_GRIS}Chargement du modèle (CPU, float32)... 1-2 min{C_RESET}")
    processor = AutoProcessor.from_pretrained(MODELE_LOCAL, local_files_only=True)
    model = AutoModelForMultimodalLM.from_pretrained(
        MODELE_LOCAL, device_map="cpu", dtype="float32", local_files_only=True
    )
    print(f"{C_GRIS}Modèle prêt.{C_RESET}")
    return processor, model

def transcrire(processor, model, audio: np.ndarray) -> str:
    if audio.size == 0 or audio.size < SR // 4:      # < 0,25 s : ignore
        return ""
    inputs = processor.apply_transcription_request(
        audio=audio,
        language=LANGUE,
        digits=True,
        filler=False,
        verbatim=False,
    ).to(model.device, dtype=model.dtype)
    sortie = model.generate(**inputs, max_new_tokens=512)
    genere = sortie[:, inputs["input_ids"].shape[-1]:]
    texte = processor.decode(genere, return_format="transcription_only")[0]
    return appliquer_commandes(texte.strip())

def appliquer_commandes(texte: str) -> str:
    for vocal, effet in COMMANDES_VOCALES.items():
        texte = re.sub(rf"\s*{re.escape(vocal)}\s*", effet, texte, flags=re.IGNORECASE)
    return texte

def options_transcription():
    """Options communes pour apply_transcription_request."""
    return dict(language=LANGUE, digits=True, filler=False, verbatim=False)

def decoder_amr(chemin: Path) -> np.ndarray:
    """
    Décode un fichier .amr en tableau NumPy mono 16 kHz float32.
    PyAV embarque FFmpeg : seul moyen simple de décoder l'AMR sous Windows
    (soundfile/libsndfile ne connaît pas ce codec).
    """
    try:
        import av
    except ImportError:
        print(f"{C_ROUGE}Package 'av' (PyAV) manquant. Installe-le dans le venv : "
              f"pip install av{C_RESET}")
        return None
    try:
        conteneur = av.open(str(chemin))
        resampler = av.AudioResampler(format="flt", layout="mono", rate=SR)
        morceaux = []
        for trame in conteneur.decode(audio=0):
            for trame_resamplee in resampler.resample(trame):
                # Aplatir chaque trame : les trames n'ont pas toutes la même
                # longueur (288, 320 échantillons...), il faut des tableaux 1D
                # pour pouvoir les empiler bout à bout.
                morceaux.append(
                    np.asarray(trame_resamplee.to_ndarray(), dtype="float32").ravel()
                )
        # Vidage du tampon du resampler (derniers échantillons en attente)
        for trame_resamplee in resampler.resample(None):
            morceaux.append(
                np.asarray(trame_resamplee.to_ndarray(), dtype="float32").ravel()
            )
        conteneur.close()
        if not morceaux:
            return None
        return np.concatenate(morceaux)
    except Exception as e:
        print(f"{C_ROUGE}Échec du décodage de {chemin.name} : {e}{C_RESET}")
        return None

def transcrire_amr(processor, model):
    r"""
    Micro débrayé : demande le chemin d'un .amr (contraint à la racine de R:\),
    le transcrit et écrit le résultat dans R:\<nom>.amr.md.
    Le fichier interactif de dictée n'est PAS modifié.
    """
    print("\r\033[K", end="")
    chemin_txt = input(f"{C_JAUNE}Chemin du .amr à transcrire : {C_RESET}").strip().strip('"')
    if not chemin_txt:
        return
    chemin = Path(chemin_txt)
    # Le .amr source est AUSSI contraint à la racine configurée (aucun autre emplacement).
    pw = PureWindowsPath(chemin)
    if pw.drive.upper() != RACINE_SORTIE.drive.upper() or pw.parent != RACINE_SORTIE:
        print(f"{C_ROUGE}Source refusée : {chemin}. "
              f"Les fichiers .amr ne peuvent être lus qu'à la racine de "
              f"{RACINE_SORTIE.drive}\\{C_RESET}")
        return
    if chemin.suffix.lower() != ".amr":
        print(f"{C_ROUGE}Seuls les fichiers .amr sont acceptés (reçu : {chemin.suffix or 'sans extension'}).{C_RESET}")
        return
    if not chemin.exists():
        print(f"{C_ROUGE}Fichier introuvable : {chemin}{C_RESET}")
        return
    # Sortie : même nom que l'entrée + ".md", UNIQUEMENT à la racine configurée
    sortie = valider_racine(Path(RACINE_SORTIE.drive + "/") / (chemin.name + ".md"))
    print(f"{C_GRIS}… décodage AMR puis transcription de {chemin.name} "
          f"(CPU, patience si le fichier est long)…{C_RESET}")
    audio = decoder_amr(chemin)
    if audio is None:
        return
    texte = transcrire(processor, model, audio)
    if not texte:
        print(f"{C_ROUGE}Aucun texte détecté dans {chemin.name}.{C_RESET}")
        return
    try:
        with sortie.open("w", encoding="utf-8") as f:
            f.write(texte + "\n")
        print(f"{C_VERT}Transcrit vers {sortie}{C_RESET}")
    except (PermissionError, OSError) as e:
        print(f"{C_ROUGE}Écriture refusée : {e}{C_RESET}")

# --------------------------------------------------------------------------
# Affichage du statut
# --------------------------------------------------------------------------
def ligne_statut(fichier: Path, rec: bool, dernier_texte: str = ""):
    statut = (f"{C_ROUGE}● REC{C_RESET}" if rec else f"{C_VERT}○ ATTENTE{C_RESET}")
    sortie = f"{C_JAUNE}{fichier.name}{C_RESET} ({RACINE_SORTIE.drive}\\)"
    etiquette_langue = "FR" if LANGUE == "French" else "EN"
    ligne = f"  {statut}   →   {sortie}   {C_BLEU}[langue : {etiquette_langue}]{C_RESET}"
    if dernier_texte:
        apercu = dernier_texte[:60] + ("…" if len(dernier_texte) > 60 else "")
        ligne += f"   {C_GRIS}| dernier : {apercu}{C_RESET}"
    sys.stdout.write("\r\033[K" + ligne)   # efface la ligne et réécrit
    sys.stdout.flush()

# --------------------------------------------------------------------------
# Boucle principale
# --------------------------------------------------------------------------
def main():
    global LANGUE                                  # modifiée par la touche ESPACE
    processor, model = charger_modele()

    try:
        fichier = nouveau_fichier_sortie()
    except (RuntimeError, PermissionError) as e:
        print(f"{C_ROUGE}{e}{C_RESET}")
        sys.exit(1)

    enr = Enregistreur()
    transcription_en_cours = False

    print()
    print(f"{C_BLEU}=== Dictée locale Rumble-2-Flash (CPU) ==={C_RESET}")
    print(f"  ENTRÉE : enregistrer / stop   |   N : nouveau fichier   |   "
          f"O : transcrire un .amr   |   ESPACE : langue FR/EN   |   ÉCHAP : quitter")
    ligne_statut(fichier, False)
    print()

    while True:
        if not msvcrt.kbhit():
            continue
        touche = msvcrt.getwch()

        if touche == "\x1b":                          # ÉCHAP : quitter
            if transcription_en_cours:
                enr.arreter()
            print(f"\n{C_GRIS}Sortie. Fichier : {fichier}{C_RESET}")
            break

        elif touche == "\r":                          # ENTRÉE : bascule enregistrement
            if not transcription_en_cours:
                enr.demarrer()
                transcription_en_cours = True
                ligne_statut(fichier, True)
            else:
                audio = enr.arreter()
                transcription_en_cours = False
                sys.stdout.write("\r\033[K" + f"{C_GRIS}… transcription du segment…{C_RESET}\n")
                texte = transcrire(processor, model, audio)
                if texte:
                    ecrire_segment(fichier, texte)     # écrire AVANT d'afficher
                    print(f"{C_BLEU}{texte}{C_RESET}")
                ligne_statut(fichier, False, texte)

        elif touche == "n":                            # N (micro débrayé) : nouveau fichier
            if transcription_en_cours:
                continue                            # N : uniquement hors écoute
            try:
                ancien = fichier
                fichier = nouveau_fichier_sortie()
                print(f"\n{C_JAUNE}Nouveau fichier de sortie : {fichier} "
                      f"(précédent conservé : {ancien.name}){C_RESET}")
                ligne_statut(fichier, False)
            except (RuntimeError, PermissionError) as e:
                print(f"\n{C_ROUGE}{e}{C_RESET}")
                ligne_statut(fichier, False)

        elif touche == " ":                            # ESPACE : bascule FR <-> EN
            if transcription_en_cours:
                continue                            # bascule uniquement hors écoute
            LANGUE = "English" if LANGUE == "French" else "French"
            print(f"\n{C_BLEU}Langue de transcription : {LANGUE}{C_RESET}")
            ligne_statut(fichier, False)

        elif touche == "o" and not transcription_en_cours:   # O : transcrire un .amr
            try:
                transcrire_amr(processor, model)     # outfile interactif inchangé
            except PermissionError as e:
                print(f"{C_ROUGE}{e}{C_RESET}")
            ligne_statut(fichier, False)

    # Clôture du fichier .md
    valider_racine(fichier)
    with fichier.open("a", encoding="utf-8") as f:
        f.write("\n---\n")
    print(f"{C_VERT}Fichier complet : {fichier}{C_RESET}")

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nInterruption. Fichier sauvegardé en continu sur R:\\.")
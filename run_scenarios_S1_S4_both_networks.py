"""
Run all four S1-S4 scenarios for BOTH networks (network_1 = rede-sub-a-alt,
network_2 = Net3) through the Code2 pipeline, REPEATS times each -- 2 * 4 *
REPEATS runs total -- then automatically run synthesize_results.py once
everything is done, with no further input needed.

2026-09-09 (Hermione) : meme restructuration que run_S1_S2_both_networks.py --
1. CHAQUE LANCEMENT de ce script cree son propre experiment_v{N}/
   (experiment_v1, experiment_v2, ... premier numero libre, jamais
   reutilise) qui contient tous les results_<network>_<label>_rep<n>/ de
   CE lancement (40 par defaut : 2 reseaux x 4 scenarios x 5 repetitions).
2. experiment_v{N}/config_at_launch.py : copie du config.py ORIGINAL
   (avant toute variation NETWORK_TYPE/LEAK_SIZE/SENSOR_NOISE_TYPE) --
   tracabilite au niveau de l'experiment entier, en plus du config_used.py
   deja present dans chaque sous-dossier (detail exact par run).
3. Chaque sous-dossier results_.../ contient aussi debits_moyens.xlsx : le
   debit moyen du WDN (source_flow_lps) et le debit moyen de la fuite
   reellement realise pour ce scenario, tires de new_methodology_v2.json
   (produit par compute_new_methodology.py -- doit etre a jour).
4. synthesize_results.py est desormais lance automatiquement a la fin AVEC
   experiment_dir en argument -- la synthese ne porte donc que sur CE
   lancement (experiment_v{N}/synthese_resultats.xlsx), plus sur tout ce
   qui traine sur le disque (autres experiment_v*/, ancien emplacement).
Etat d'avant ces changements (points 1-4 ci-dessus) :
run_scenarios_S1_S4_both_networks_backup_2026-09-09_avant_experiment_v_par_run.py.
Etat d'avant ce dernier changement (point 4, synthese scopee a
experiment_dir) :
run_scenarios_S1_S4_both_networks_backup_2026-09-09_avant_synthese_scopee.py.

2026-09-28 (Hermione) : en plus de config_at_launch.py, chaque experiment_v{N}/
recoit desormais une copie du CODE utilise -- main_at_launch.py et
burst_problem_at_launch.py (liste FICHIERS_TRACES ci-dessous). Ainsi le dossier
d'un experiment dit lui-meme quel optimiseur et quelle fonction objectif l'ont
produit, sans avoir a le reconstituer par horodatage des backups. Etat d'avant :
voir les backups *_backup_2026-09-28_avant_trace_code.py.

Scenario labelling matches Code's canonical SCENARIO_AXES
(Code/run_experiments.py):
    S1 = small leak, moderate sensor noise ("sensor_noise_small")
    S2 = small leak, high     sensor noise ("sensor_noise_high")
    S3 = big   leak, moderate sensor noise ("sensor_noise_small")
    S4 = big   leak, high     sensor noise ("sensor_noise_high")

For each of the 2*4*REPEATS (network, scenario, repetition) combinations
this script:
  1. Rewrites config.py's NETWORK_TYPE / LEAK_SIZE / SENSOR_NOISE_TYPE lines
     in place.
  2. Runs main.py as a fresh subprocess (full process isolation, so each
     repetition gets an independent random noise draw).
  3. Moves the resulting results/ folder to
     results_<network>_<label>_rep<n>/ (e.g. results_network_1_S1_rep1/,
     ..._rep2/, ..., _rep5/) BEFORE the next run starts.

Archive naming includes an explicit _repN suffix so the REPEATS repetitions
of the same (network, scenario) are kept as distinct, clearly labelled runs
rather than relying on the generic _v2/_v3/... auto-versioning fallback
(which is still kept underneath, in case a _repN name is somehow already
taken -- e.g. from a partial earlier sweep -- so nothing is ever silently
overwritten).

config.py is restored to its original content in a finally block once every
run is done (or if the sweep is interrupted).

Once every run has finished (or the sweep stopped early on a failure),
synthesize_results.py is run automatically as a final step, scoped to THIS
run's experiment_v{N}/ folder -- so a fresh
experiment_v{N}/synthese_resultats.xlsx covering just this sweep's own
results is produced, without mixing in other experiment_v*/ folders or the
legacy location, and without any extra command from you.

Run from the Code2 directory:
    python run_scenarios_S1_S4_both_networks.py

Note: this launches 2*4*REPEATS full main.py runs, each optimizing every
candidate node with IPOP-CMA-ES (n_max_gen=600, restarts=2) -- expect this
to take a very long time (REPEATS=5 means 40 full runs). Let it run to
completion; if a run fails, the sweep stops there (see below) rather than
silently continuing with a corrupted state -- synthesis still runs on
whatever completed so far.
"""

import json
import os
import re
import shutil
import subprocess
import sys

CONFIG_PATH = "config.py"
RESULTS_DIR = "results"
# 2026-09-09 (Hermione) : prefixe des dossiers d'experiment -- chaque
# LANCEMENT de ce script obtient son propre experiment_v{N}/ (voir
# get_next_experiment_dir()), jamais reutilise/ecrase.
EXPERIMENT_PREFIX = "experiment_v"
# Produit par compute_new_methodology.py -- source du debit moyen du WDN
# et du debit moyen de la fuite ecrits dans debits_moyens.xlsx pour chaque
# scenario archive. Doit etre a jour pour que ces chiffres correspondent
# au C/E reellement utilises par CE run.
METHODOLOGY_JSON = "new_methodology_v2.json"
# 2026-09-28 (Hermione) : fichiers de CODE copies tels quels dans
# experiment_v{N}/ au lancement, sous le nom <nom>_at_launch.py, pour que chaque
# experiment garde la trace complete du code qui l'a produit -- et pas seulement
# du config.py. Motivation : experiment_v1 a v4 ont tourne avec des optimiseurs
# differents (CMA-ES sigma=0.1/0.25, GA, hybride) sans que rien dans le dossier
# ne le dise ; il fallait le reconstituer par horodatage des backups. Ajouter un
# nom de fichier dans cette liste suffit pour l'archiver aussi.
FICHIERS_TRACES = ["main.py", "burst_problem.py"]

NETWORKS = ["network_2", "network_5"]

SCENARIOS = [
    ("S1", "small", "sensor_noise_small"),
    ("S2", "small", "sensor_noise_high"),
    ("S3", "big", "sensor_noise_small"),
    ("S4", "big", "sensor_noise_high"),
]

# 2026-09-02: run every (network, scenario) combination this many times,
# each with an independent random noise draw, instead of once.
REPEATS = 5


def set_config(network_type, leak_size, sensor_noise_type, original_text):
    new_text = re.sub(
        r'^NETWORK_TYPE\s*=\s*".*"',
        f'NETWORK_TYPE = "{network_type}"',
        original_text,
        count=1,
        flags=re.MULTILINE,
    )
    new_text = re.sub(
        r'^LEAK_SIZE\s*=\s*".*"',
        f'LEAK_SIZE = "{leak_size}"',
        new_text,
        count=1,
        flags=re.MULTILINE,
    )
    new_text = re.sub(
        r'^SENSOR_NOISE_TYPE\s*=\s*".*"',
        f'SENSOR_NOISE_TYPE = "{sensor_noise_type}"',
        new_text,
        count=1,
        flags=re.MULTILINE,
    )
    # newline="" preserves config.py's existing line endings (CRLF on
    # Windows) instead of Python's default text-mode translation, so the
    # final "restore original content" step restores the exact original
    # bytes rather than silently changing every line ending.
    with open(CONFIG_PATH, "w", newline="") as f:
        f.write(new_text)
    return new_text


def get_next_experiment_dir():
    """2026-09-09 (Hermione) : un experiment_v{N}/ neuf par LANCEMENT de ce
    script (pas par scenario/repetition) -- N = le premier entier a partir
    de 1 dont experiment_v{N}/ n'existe pas encore.
    """
    n = 1
    while os.path.exists(f"{EXPERIMENT_PREFIX}{n}"):
        n += 1
    experiment_dir = f"{EXPERIMENT_PREFIX}{n}"
    os.makedirs(experiment_dir)
    return experiment_dir


def write_debits_moyens(dest, network_type, leak_size):
    """2026-09-09 (Hermione) : pour CE scenario archive, ecrit
    debits_moyens.xlsx (dans `dest`) avec le debit moyen du WDN
    (source_flow_lps, regime nominal) et le debit moyen de la fuite
    (leaks[leak_size]["realized_extra_lps"]) -- tous deux tires de
    new_methodology_v2.json, deja calibres pour le C/E actif de ce
    reseau/cette taille (pas une nouvelle simulation).
    """
    if not os.path.exists(METHODOLOGY_JSON):
        print(f"ATTENTION : {METHODOLOGY_JSON} introuvable -- pas de debits_moyens.xlsx "
              f"pour {dest} (lancer compute_new_methodology.py au moins une fois).")
        return None
    with open(METHODOLOGY_JSON, encoding="utf-8") as f:
        methodology = json.load(f)
    if network_type not in methodology:
        print(f"ATTENTION : {network_type!r} absent de {METHODOLOGY_JSON} -- "
              f"pas de debits_moyens.xlsx pour {dest} (relancer compute_new_methodology.py).")
        return None
    net_data = methodology[network_type]
    leak_data = net_data["leaks"][leak_size]

    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "debits_moyens"
    ws.append(["champ", "valeur", "unite", "commentaire"])
    ws.append(["reseau", network_type, "", ""])
    ws.append(["taille_fuite", leak_size, "", f"cible = {leak_data['target_pct']*100:.0f}% du debit source"])
    ws.append(["debit_moyen_wdn", net_data["source_flow_lps"], "L/s",
               "debit moyen fourni par le(s) reservoir(s), regime nominal (sans fuite)"])
    ws.append(["debit_moyen_fuite", leak_data["realized_extra_lps"], "L/s",
               f"debit de fuite reellement realise (cible {leak_data['target_pct']*100:.0f}%"
               f" = {leak_data['target_extra_lps']:.6f} L/s ; realise {leak_data['realized_pct']*100:.4f}%)"])
    ws.append(["emitter_coefficient_C", leak_data["coef"], "", ""])
    ws.append(["emitter_exponent_E", leak_data["exponent"], "", ""])
    ws.append(["converged", leak_data["converged"], "", "False = calibration non fiable, voir compute_new_methodology.py"])
    dest_path = os.path.join(dest, "debits_moyens.xlsx")
    wb.save(dest_path)
    return dest_path


def archive_results(experiment_dir, network_type, label, rep, config_text_used):
    dest = os.path.join(experiment_dir, f"{RESULTS_DIR}_{network_type}_{label}_rep{rep}")
    # Never delete/overwrite a previous run's results -- find the next
    # free versioned name instead (dest_v2, dest_v3, ...) so re-running a
    # scenario/repetition keeps every earlier run's output on disk.
    if os.path.exists(dest):
        v = 2
        while os.path.exists(f"{dest}_v{v}"):
            v += 1
        dest = f"{dest}_v{v}"
    if os.path.exists(RESULTS_DIR):
        # 2026-09-08 (Hermione) : tracabilite -- copier dans results/ AVANT
        # de le deplacer (1) le WDN avec la fuite reellement utilise pour CE
        # run (temp_leak.inp, ecrit par init.py a la racine de Code2 et
        # ecrase au run suivant) et (2) le config.py exact actif pendant ce
        # run (pas seulement les champs varies ici, tout le fichier -- pour
        # ne jamais avoir a deviner ce qui etait actif a partir du seul nom
        # de dossier).
        leak_inp_src = "temp_leak.inp"
        if os.path.exists(leak_inp_src):
            shutil.copyfile(leak_inp_src, os.path.join(RESULTS_DIR, "wdn_with_leak.inp"))
        else:
            print(f"ATTENTION : {leak_inp_src} introuvable -- pas de copie du WDN avec fuite pour {dest}.")
        with open(os.path.join(RESULTS_DIR, "config_used.py"), "w", newline="") as f:
            f.write(config_text_used)
        shutil.move(RESULTS_DIR, dest)
        return dest
    return None


def main():
    with open(CONFIG_PATH, newline="") as f:
        original_config_text = f.read()

    # 2026-09-09 (Hermione) : un experiment_v{N}/ par lancement de ce
    # script, avec une copie du config.py ORIGINAL pour la tracabilite au
    # niveau de l'experiment entier.
    experiment_dir = get_next_experiment_dir()
    with open(os.path.join(experiment_dir, "config_at_launch.py"), "w", newline="") as f:
        f.write(original_config_text)
    # 2026-09-28 (Hermione) : archiver aussi le code, pas seulement le config.
    # main.py et burst_problem.py ne sont PAS modifies pendant le sweep
    # (contrairement a config.py), donc une seule copie au lancement suffit --
    # pas besoin d'une copie par run comme config_used.py.
    copies = []
    for nom_fichier in FICHIERS_TRACES:
        if os.path.exists(nom_fichier):
            racine, ext = os.path.splitext(nom_fichier)
            nom_archive = f"{racine}_at_launch{ext}"
            shutil.copyfile(nom_fichier, os.path.join(experiment_dir, nom_archive))
            copies.append(nom_archive)
        else:
            print(f"ATTENTION : {nom_fichier} introuvable -- pas de copie dans "
                  f"{experiment_dir}/ (la tracabilite de cet experiment sera incomplete).")
    print(f"Dossier de cet experiment : {experiment_dir}/")
    print(f"    tracabilite : config_at_launch.py"
          + (" + " + " + ".join(copies) if copies else ""))

    try:
        for network_type in NETWORKS:
            for label, leak_size, sensor_noise_type in SCENARIOS:
                for rep in range(1, REPEATS + 1):
                    print(f"\n{'=' * 60}")
                    print(f"{network_type} / {label} / rep {rep}/{REPEATS}: "
                          f"LEAK_SIZE={leak_size!r}, "
                          f"SENSOR_NOISE_TYPE={sensor_noise_type!r}")
                    print(f"{'=' * 60}\n")

                    new_config_text = set_config(network_type, leak_size, sensor_noise_type, original_config_text)

                    # init.py writes results/mesures.xlsx as soon as it's
                    # imported, before main.py itself gets a chance to
                    # create the results/ folder.
                    os.makedirs(RESULTS_DIR, exist_ok=True)

                    result = subprocess.run([sys.executable, "main.py"])

                    if result.returncode != 0:
                        print(
                            f"\n{network_type}/{label}/rep{rep} FAILED "
                            f"(main.py exited with code {result.returncode}). "
                            f"Stopping the sweep here so you can check what "
                            f"went wrong -- config.py will still be restored, "
                            f"and synthesis will still run below on whatever "
                            f"of THIS experiment ({experiment_dir}/) completed "
                            f"so far."
                        )
                        return experiment_dir

                    dest = archive_results(experiment_dir, network_type, label, rep, new_config_text)
                    if dest is None:
                        print(
                            f"{network_type}/{label}/rep{rep} finished but "
                            f"no '{RESULTS_DIR}/' folder was found to "
                            f"archive -- check main.py's output."
                        )
                    else:
                        print(f"{network_type}/{label}/rep{rep} done -- "
                              f"results archived to {dest}/")
                        debits_path = write_debits_moyens(dest, network_type, leak_size)
                        if debits_path:
                            print(f"    debits moyens (WDN + fuite) ecrits dans {debits_path}")
    finally:
        with open(CONFIG_PATH, "w", newline="") as f:
            f.write(original_config_text)
        print(f"\nRestored {CONFIG_PATH} to its original content.")

    return experiment_dir


if __name__ == "__main__":
    experiment_dir = main()
    # 2026-09-09 (Hermione) : la synthese automatique est maintenant scopee
    # a CE experiment_dir -- que le sweep ci-dessus se soit termine
    # entierement ou arrete tot sur un echec -- pour produire un
    # experiment_v{N}/synthese_resultats.xlsx frais ne portant QUE sur ce
    # lancement, sans melanger les autres experiment_v*/ ni l'ancien
    # emplacement, et sans commande separee de ta part.
    print(f"\n{'=' * 60}")
    print(f"All runs done -- generating {experiment_dir}/synthese_resultats.xlsx ...")
    print(f"{'=' * 60}\n")
    subprocess.run([sys.executable, "synthesize_results.py", experiment_dir])

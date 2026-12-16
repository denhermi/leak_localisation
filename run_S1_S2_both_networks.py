"""
Run S1 and S2 (small-leak scenarios only) for BOTH networks (network_1 =
rede-sub-a-alt, network_2 = Net3) through the Code2 pipeline -- 4 runs total.

2026-09-08 : network_3 (fossolo) avait ete ajoute a NETWORKS ci-dessous, et
network_4 (Hanoi) exclu (C calibre tres au-dessus de la borne CMA-ES
xu=1.5 dans burst_problem.py -- un sweep sur Hanoi aurait ete non
informatif). 2026-09-09 (Hermione) : les 2 nouveaux reseaux sont retires
-- juges "bizarres" -- on revient a rede + Net3 uniquement. Etat d'avant ce
retrait : run_S1_S2_both_networks_backup_2026-09-09_avant_retrait_fossolo_hanoi.py.

2026-09-09 (Hermione, suite) : 3 changements supplementaires --
1. CHAQUE LANCEMENT de ce script cree son propre dossier experiment_v{N}/
   (experiment_v1, experiment_v2, ... -- le premier numero libre, jamais
   reutilise) qui contient les 4 sous-dossiers de CE lancement :
   experiment_v1/results_network_1_S1/, results_network_1_S2/,
   results_network_2_S1/, results_network_2_S2/. Un nouveau lancement plus
   tard cree experiment_v2/ avec les 4 memes noms de sous-dossiers a
   l'interieur (pas de collision possible avec experiment_v1/).
2. experiment_v{N}/config_at_launch.py : copie du config.py ORIGINAL (tel
   qu'il etait avant que ce script ne se mette a varier NETWORK_TYPE/
   LEAK_SIZE/SENSOR_NOISE_TYPE pour chaque scenario) -- tracabilite au
   niveau de l'experiment entier. Chaque sous-dossier results_.../ garde
   en plus SON PROPRE config_used.py (le detail exact pour ce scenario
   precis, deja en place depuis le 2026-09-08).
3. Chaque sous-dossier results_.../ contient aussi debits_moyens.xlsx : le
   debit moyen du WDN (source_flow_lps, regime nominal) et le debit moyen
   de la fuite reellement realise pour ce scenario -- les deux tires de
   new_methodology_v2.json (produit par compute_new_methodology.py, donc
   les valeurs deja calibrees pour le C/E actif, pas une nouvelle
   simulation) -- doit etre a jour (relancer compute_new_methodology.py)
   pour que ces chiffres correspondent au C/E reellement utilise.
Etat d'avant ces changements :
run_S1_S2_both_networks_backup_2026-09-09_avant_experiment_v_par_run.py.

This is a trimmed copy of run_scenarios_S1_S4_both_networks.py, limited to
S1/S2 to test the newly corrected "small" leak coefficients (2026-09-02 fix)
specifically -- S3/S4 (the "big" leak scenarios) are unaffected by that
open question and are not run here. Use
run_scenarios_S1_S4_both_networks.py for the full 4-scenario x 2-network
sweep once "small" is confirmed to work.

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

This is the two-network version of run_scenarios_S1_S4.py (which only
sweeps LEAK_SIZE/SENSOR_NOISE_TYPE for whatever NETWORK_TYPE config.py
already has). Here NETWORK_TYPE is swept too.

For each of the 8 (network, scenario) combinations this script:
  1. Rewrites config.py's NETWORK_TYPE / LEAK_SIZE / SENSOR_NOISE_TYPE lines
     in place.
  2. Runs main.py as a fresh subprocess (full process isolation).
  3. Moves the resulting results/ folder to results_<network>_<label>/
     (e.g. results_network_1_S1/, results_network_2_S3/) BEFORE the next
     run starts.

Archive naming deliberately includes the network name (results_network_1_S1,
not results_S1) so this does NOT collide with, or overwrite, the
results_S1/S2/S3/S4 folders already produced by run_scenarios_S1_S4.py for
network_2 in an earlier session (those used the leak coefficients from
before today's hydraulic recalibration, and are kept as a before/after
reference -- this script never touches them).

config.py is restored to its original content in a finally block once every
run is done (or if the sweep is interrupted).

Run from the Code2 directory:
    python run_S1_S2_both_networks.py

Note: this launches 4 full main.py runs (2 networks x 2 scenarios), each
optimizing every candidate node with IPOP-CMA-ES (n_max_gen=600, restarts=2)
-- still a long run, just half of the full 8-run sweep. If a run fails, the
sweep stops there (see below) rather than silently continuing with a
corrupted state.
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
# (source_flow_lps) et du debit moyen de la fuite (leaks[size]["realized_extra_lps"])
# ecrits dans debits_moyens.xlsx pour chaque scenario archive. Doit etre a
# jour (relancer compute_new_methodology.py) pour que ces chiffres
# correspondent au C/E reellement utilises par CE run.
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
]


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
    script (pas par scenario) -- N = le premier entier a partir de 1 dont
    experiment_v{N}/ n'existe pas encore. Cree le dossier et le retourne ;
    jamais reutilise ou ecrase un experiment_v{N}/ existant.
    """
    n = 1
    while os.path.exists(f"{EXPERIMENT_PREFIX}{n}"):
        n += 1
    experiment_dir = f"{EXPERIMENT_PREFIX}{n}"
    os.makedirs(experiment_dir)
    return experiment_dir


def archive_results(experiment_dir, network_type, label, config_text_used):
    dest = os.path.join(experiment_dir, f"{RESULTS_DIR}_{network_type}_{label}")
    # 2026-09-02: never delete/overwrite a previous run's results -- find
    # the next free versioned name instead (dest_v2, dest_v3, ...) so
    # re-running a scenario keeps every earlier run's output on disk.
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


def write_debits_moyens(dest, network_type, leak_size):
    """2026-09-09 (Hermione) : pour CE scenario archive, ecrit
    debits_moyens.xlsx (dans `dest`) avec le debit moyen du WDN (source_flow_lps,
    regime nominal) et le debit moyen de la fuite (leaks[leak_size]["realized_extra_lps"]) --
    tous deux tires de new_methodology_v2.json, produit par
    compute_new_methodology.py avec exactement le C/E actifs pour ce
    reseau/cette taille de fuite (donc pas une nouvelle simulation, la
    valeur deja calibree et validee pour ce scenario).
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


def main():
    with open(CONFIG_PATH, newline="") as f:
        original_config_text = f.read()

    # 2026-09-09 (Hermione) : un experiment_v{N}/ par lancement de ce
    # script, avec une copie du config.py ORIGINAL (avant toute
    # modification NETWORK_TYPE/LEAK_SIZE/SENSOR_NOISE_TYPE) pour la
    # tracabilite au niveau de l'experiment entier.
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
                print(f"\n{'=' * 60}")
                print(f"{network_type} / {label}: LEAK_SIZE={leak_size!r}, "
                      f"SENSOR_NOISE_TYPE={sensor_noise_type!r}")
                print(f"{'=' * 60}\n")

                new_config_text = set_config(network_type, leak_size, sensor_noise_type, original_config_text)

                # init.py writes results/mesures.xlsx as soon as it's
                # imported, before main.py itself gets a chance to create
                # the results/ folder -- see run_scenarios_S1_S4.py's note
                # (same underlying init.py behavior, now also fixed at the
                # source in init.py itself, but this stays as a
                # belt-and-suspenders safeguard).
                os.makedirs(RESULTS_DIR, exist_ok=True)

                result = subprocess.run([sys.executable, "main.py"])

                if result.returncode != 0:
                    print(
                        f"\n{network_type}/{label} FAILED (main.py exited "
                        f"with code {result.returncode}). Stopping the "
                        f"sweep here so you can check what went wrong -- "
                        f"config.py will still be restored below."
                    )
                    return

                dest = archive_results(experiment_dir, network_type, label, new_config_text)
                if dest is None:
                    print(
                        f"{network_type}/{label} finished but no "
                        f"'{RESULTS_DIR}/' folder was found to archive -- "
                        f"check main.py's output."
                    )
                else:
                    print(f"{network_type}/{label} done -- results archived to {dest}/")
                    debits_path = write_debits_moyens(dest, network_type, leak_size)
                    if debits_path:
                        print(f"    debits moyens (WDN + fuite) ecrits dans {debits_path}")
    finally:
        with open(CONFIG_PATH, "w", newline="") as f:
            f.write(original_config_text)
        print(f"\nRestored {CONFIG_PATH} to its original content.")


if __name__ == "__main__":
    main()

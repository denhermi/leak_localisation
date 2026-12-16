"""
Quick targeted re-run: network_2 (Net3) only, scenarios S1 and S2 only,
5 repetitions each (10 runs total) -- then auto-synthesis at the end.

This is the smaller, faster sibling of
run_scenarios_S1_S4_both_networks.py, for when you only want to re-check
Net3's small-leak scenarios (the ones that have been giving unreliable
results) without re-running network_1 or the big-leak scenarios S3/S4.

Archive naming is the SAME convention as run_scenarios_S1_S4_both_networks.py
(results_network_2_S1_rep1..5, results_network_2_S2_rep1..5) -- since
those names already exist from the earlier full sweep, the existing
auto-versioning fallback kicks in automatically (results_..._rep1_v2,
etc.), so nothing from that earlier sweep is overwritten. synthesize_
results.py picks up both the old and new _repN folders together (still
labelled by their repetition number), so the final synthesis will show
10 repetitions per scenario for network_2/S1 and S2 once this finishes.

config.py is restored to its original content in a finally block once
every run is done (or if the sweep is interrupted). synthesize_results.py
is run automatically at the very end either way.

Run from the Code2 directory:
    python run_network2_S1_S2_5x.py
"""

import os
import re
import shutil
import subprocess
import sys

CONFIG_PATH = "config.py"
RESULTS_DIR = "results"

NETWORKS = ["network_2"]

SCENARIOS = [
    ("S1", "small", "sensor_noise_small"),
    ("S2", "small", "sensor_noise_high"),
]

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
    with open(CONFIG_PATH, "w", newline="") as f:
        f.write(new_text)
    return new_text


def archive_results(network_type, label, rep, config_text_used):
    dest = f"{RESULTS_DIR}_{network_type}_{label}_rep{rep}"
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
                    os.makedirs(RESULTS_DIR, exist_ok=True)

                    result = subprocess.run([sys.executable, "main.py"])

                    if result.returncode != 0:
                        print(
                            f"\n{network_type}/{label}/rep{rep} FAILED "
                            f"(main.py exited with code {result.returncode}). "
                            f"Stopping here -- config.py will still be "
                            f"restored, and synthesis will still run below "
                            f"on whatever completed so far."
                        )
                        return

                    dest = archive_results(network_type, label, rep, new_config_text)
                    if dest is None:
                        print(
                            f"{network_type}/{label}/rep{rep} finished but "
                            f"no '{RESULTS_DIR}/' folder was found to "
                            f"archive -- check main.py's output."
                        )
                    else:
                        print(f"{network_type}/{label}/rep{rep} done -- "
                              f"results archived to {dest}/")
    finally:
        with open(CONFIG_PATH, "w", newline="") as f:
            f.write(original_config_text)
        print(f"\nRestored {CONFIG_PATH} to its original content.")


if __name__ == "__main__":
    main()
    print(f"\n{'=' * 60}")
    print("All runs done -- generating synthese_resultats.xlsx ...")
    print(f"{'=' * 60}\n")
    subprocess.run([sys.executable, "synthesize_results.py"])

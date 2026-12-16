"""
Run all four S1-S4 scenarios for network_2 (Net3) through the Code2 pipeline.

Scenario labelling matches Code's canonical SCENARIO_AXES
(Code/run_experiments.py):
    S1 = small leak, moderate sensor noise ("sensor_noise_small")
    S2 = small leak, high     sensor noise ("sensor_noise_high")
    S3 = big   leak, moderate sensor noise ("sensor_noise_small")
    S4 = big   leak, high     sensor noise ("sensor_noise_high")

For each scenario this script:
  1. Rewrites config.py's LEAK_SIZE / SENSOR_NOISE_TYPE lines in place.
  2. Runs main.py as a fresh subprocess (full process isolation -- avoids any
     stale worker-pool / cached-module state carrying over between
     scenarios).
  3. Moves the resulting results/ folder to results_<label>/ (e.g.
     results_S1/) BEFORE the next scenario starts, so nothing gets
     overwritten. This matters specifically because main.py's output layout
     was recently flattened to write directly into results/ with no
     per-scenario subfolder of its own.

config.py is restored to its original content in a finally block once all
four scenarios are done (or if the sweep is interrupted), so re-running
main.py by hand afterwards uses whatever configuration was there before.

Run from the Code2 directory:
    python run_scenarios_S1_S4.py
"""

import os
import re
import shutil
import subprocess
import sys

CONFIG_PATH = "config.py"
RESULTS_DIR = "results"

SCENARIOS = [
    ("S1", "small", "sensor_noise_small"),
    ("S2", "small", "sensor_noise_high"),
    ("S3", "big", "sensor_noise_small"),
    ("S4", "big", "sensor_noise_high"),
]


def set_config(leak_size, sensor_noise_type, original_text):
    new_text = re.sub(
        r'^LEAK_SIZE\s*=\s*".*"',
        f'LEAK_SIZE = "{leak_size}"',
        original_text,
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
    # newline="" preserves whatever line endings config.py already uses
    # (likely CRLF, since this runs on Windows) instead of Python's default
    # text-mode translation, which would silently rewrite every line ending
    # to LF -- harmless for Python itself, but it means the "restore
    # original content" step at the end would not actually restore the
    # original bytes.
    with open(CONFIG_PATH, "w", newline="") as f:
        f.write(new_text)
    return new_text


def archive_results(label, config_text_used):
    dest = f"{RESULTS_DIR}_{label}"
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


def main():
    with open(CONFIG_PATH, newline="") as f:
        original_config_text = f.read()

    try:
        for label, leak_size, sensor_noise_type in SCENARIOS:
            print(f"\n{'=' * 60}")
            print(f"Scenario {label}: LEAK_SIZE={leak_size!r}, "
                  f"SENSOR_NOISE_TYPE={sensor_noise_type!r}")
            print(f"{'=' * 60}\n")

            new_config_text = set_config(leak_size, sensor_noise_type, original_config_text)

            # init.py writes results/mesures.xlsx as soon as it's imported,
            # before main.py itself gets a chance to create the results/
            # folder (it normally relies on results/ already existing from a
            # previous run). Since archive_results() below MOVES results/ out
            # of the way after each scenario, it has to exist again before
            # the next scenario's subprocess starts, or main.py crashes at
            # "from init import *" with a missing-directory error.
            os.makedirs(RESULTS_DIR, exist_ok=True)

            result = subprocess.run([sys.executable, "main.py"])

            if result.returncode != 0:
                print(
                    f"\nScenario {label} FAILED (main.py exited with code "
                    f"{result.returncode}). Stopping the sweep here so you "
                    f"can check what went wrong -- config.py will still be "
                    f"restored to its original content below."
                )
                break

            dest = archive_results(label, new_config_text)
            if dest is None:
                print(
                    f"Scenario {label} finished but no '{RESULTS_DIR}/' "
                    f"folder was found to archive -- check main.py's output."
                )
            else:
                print(f"Scenario {label} done -- results archived to {dest}/")
    finally:
        with open(CONFIG_PATH, "w", newline="") as f:
            f.write(original_config_text)
        print(f"\nRestored {CONFIG_PATH} to its original content.")


if __name__ == "__main__":
    main()

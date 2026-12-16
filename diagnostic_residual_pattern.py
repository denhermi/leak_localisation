"""
diagnostic_residual_pattern.py -- teste si un second critere de classement,
base sur la DISPERSION du residu par capteur (plutot que sa seule moyenne
ponderee, l'Objective deja utilise par CMA-ES), ameliore le rang du vrai
noeud de fuite sur des runs DEJA TERMINES.

Contexte / hypothese (option B, discussion du 2026-10-05, suite a l'option A
qui s'est averee refutee par les donnees -- voir diagnostic_bound_landing
dans l'historique de conversation, non sauvegarde en fichier) :

Deux candidats peuvent avoir le meme Objective (erreur moyenne ponderee,
somme sur les capteurs) tout en ayant des profils de residus PAR CAPTEUR
tres differents -- un candidat au mauvais endroit peut compenser un mauvais
ajustement sur certains capteurs par un tres bon ajustement sur d'autres,
alors qu'un candidat au bon endroit devrait bien ajuster TOUS les capteurs
simultanement (c'est le meme mecanisme physique -- une fuite unique -- qui
doit expliquer toute la reponse spatiale a la fois). pattern_score =
ecart-type des residus moyens par capteur (deja en unites sigma, pression et
debit confondus car tous deux normalises par leur propre ecart-type de
bruit) : un score eleve = ajustement heterogene = suspect.

Ce script ne modifie AUCUN fichier de resultat existant : il relit un
dossier de run deja termine (ex. experiment_v20/results_network_2_S1_rep1),
RE-SIMULE une fois chaque noeud candidat au (C, E) deja trouve par CMA-ES
(1 simulation par candidat, contre les ~1000+ deja faites pour le trouver --
cout marginal), calcule pattern_score, puis compare le rang du vrai noeud de
fuite sous plusieurs classements : Objective seul (= ce que le pipeline fait
deja), et des combinaisons ponderees Objective + poids * pattern_score.

Les mesures et incertitudes capteur sont relues telles quelles depuis
mesures.xlsx / result_sensor_new_4.xlsx (PAS regenerees avec un nouveau
bruit aleatoire) pour rester fideles exactement a ce que le run original a
optimise. Le reseau de base (sans fuite) est reconstruit via wntr a partir
de networks/*.inp -- deterministe, identique a chaque reconstruction.

Usage:
    python diagnostic_residual_pattern.py experiment_v20/results_network_2_S1_rep1
    python diagnostic_residual_pattern.py experiment_v20/results_network_2_S1_rep1 experiment_v20/results_network_5_S1_rep1
    python diagnostic_residual_pattern.py "experiment_v20/results_network_2_S*_rep1"  # glob entre guillemets (PowerShell ne l'etend pas)
    python diagnostic_residual_pattern.py experiment_v20/results_network_5_S1_rep1 --max-nodes 10  # test rapide
"""
import argparse
import datetime
import glob
import os
import shutil
import sys
import tempfile
import uuid

import numpy as np
import pandas as pd
import wntr


class _Tee:
    """Duplique chaque print() vers la console ET un fichier log -- pour que
    la sortie reste visible en direct dans le terminal tout en etant
    sauvegardee automatiquement (plus besoin de penser a rediriger avec
    `| Tee-Object` a la main).
    """

    def __init__(self, *streams):
        self.streams = streams

    def write(self, data):
        for s in self.streams:
            s.write(data)

    def flush(self):
        for s in self.streams:
            s.flush()

NBR_HOUR = 24
TIME_STEP = 300

# 2026-10-05: chemins et vrais noeuds de fuite recopies depuis config.py
# (NETWORKS["network_2"/"network_5"]) -- en dur ici plutot que d'importer
# config.py, pour ne jamais dependre du NETWORK_TYPE actuellement selectionne
# dans config.py (qui change au fil des runs) et pouvoir analyser des runs
# network_2 ET network_5 dans le meme appel.
NETWORK_INFO = {
    "network_2": {"file": "networks/Net3_LPS.inp", "true_node": "269"},
    "network_5": {"file": "networks/Jilin.inp", "true_node": "21"},
}

_BASE_WDN_CACHE = {}


def _get_base_wdn(network_type):
    """Reseau de base (sans fuite), construit une seule fois par type de
    reseau et reutilise pour tous les candidats de tous les runs de ce type
    -- memes options temporelles que init.py (nbr_hour, time_step).
    """
    if network_type not in _BASE_WDN_CACHE:
        wdn = wntr.network.WaterNetworkModel(NETWORK_INFO[network_type]["file"])
        wdn.options.time.duration = NBR_HOUR * 3600
        wdn.options.time.hydraulic_timestep = TIME_STEP
        wdn._options.time.report_timestep = TIME_STEP
        _BASE_WDN_CACHE[network_type] = wdn
    return _BASE_WDN_CACHE[network_type]


def _detect_network_type(run_dir):
    name = os.path.basename(os.path.normpath(run_dir))
    for net in NETWORK_INFO:
        if net in name:
            return net
    raise ValueError(f"impossible de deduire le type de reseau depuis le nom du dossier : {run_dir}")


def _load_run_data(run_dir):
    """Reconstruit mesures/incertitudes EXACTEMENT comme ce run les a
    utilisees (pas de nouveau bruit genere) -- voir init.py pour la formule
    d'origine (pressure_measured_leak_corrected = leak_pressure_with_noise -
    bias, error_pressure[sensor] = (std, bias)).
    """
    sensors = pd.read_excel(os.path.join(run_dir, "result_sensor_new_4.xlsx"))
    sensors["Sensor"] = sensors["Sensor"].astype(str)
    error_by_sensor = {
        row["Sensor"]: (float(row["Std"]), float(row["Bias"]))
        for _, row in sensors.iterrows()
    }

    mesures = pd.ExcelFile(os.path.join(run_dir, "mesures.xlsx"))
    pressure_noisy = mesures.parse("leak_pressure_with_noise", index_col=0)
    flow_noisy = mesures.parse("leak_flowrate_with_noise", index_col=0)
    pressure_noisy.columns = pressure_noisy.columns.astype(str)
    flow_noisy.columns = flow_noisy.columns.astype(str)

    pressure_sensors = list(pressure_noisy.columns)
    flow_sensor = list(flow_noisy.columns)

    measured_pressure = pd.DataFrame(index=pressure_noisy.index, columns=pressure_sensors)
    for col in pressure_sensors:
        measured_pressure[col] = pressure_noisy[col] - error_by_sensor[col][1]

    measured_flow = pd.DataFrame(index=flow_noisy.index, columns=flow_sensor)
    for col in flow_sensor:
        measured_flow[col] = flow_noisy[col] - error_by_sensor[col][1]

    candidates = pd.read_excel(
        os.path.join(run_dir, "result_leak_new_4.xlsx"), converters={"Node": str}
    )

    return {
        "pressure_sensors": pressure_sensors,
        "flow_sensor": flow_sensor,
        "error_by_sensor": error_by_sensor,
        "measured_pressure": measured_pressure,
        "measured_flow": measured_flow,
        "candidates": candidates,
    }


def _simulate_candidate(wdn, node, emitter_coefficient, emitter_exponent, temp_dir):
    """Une simulation EPANET pour un candidat (C, E) deja trouve -- meme
    mecanique que burst_problem.py's _evaluate_solution_process (reutilise
    le meme wdn entre candidats, reset emitter_coefficient=0.0 apres coup).
    """
    leak = wdn.get_node(node)
    leak.emitter_coefficient = emitter_coefficient / 1000
    wdn.options.hydraulic.emitter_exponent = emitter_exponent
    uid = uuid.uuid4().hex
    try:
        sim = wntr.sim.EpanetSimulator(wdn)
        return sim.run_sim(
            file_prefix=os.path.join(temp_dir, f"temp_{uid}"),
            save_hyd=False,
            use_hyd=False,
            version=2.2,
            convergence_error=True,
        )
    finally:
        leak.emitter_coefficient = 0.0
        for f in glob.glob(os.path.join(temp_dir, f"temp_{uid}*")):
            try:
                os.remove(f)
            except PermissionError:
                pass


def _per_sensor_residuals(result, run_data, flow_weight):
    """Reproduit la formule de burst_problem.py (_evaluate_solution_process),
    mais retourne en plus le residu moyen PAR CAPTEUR (pour pattern_score) --
    le scalaire combine sert de verification croisee avec la colonne
    Objective deja sauvegardee par le run original.
    """
    pressures = result.node["pressure"].loc[:, run_data["pressure_sensors"]]
    flows = result.link["flowrate"].loc[:, run_data["flow_sensor"]]

    per_sensor = {}

    error_p_cols = {}
    for sensor in run_data["pressure_sensors"]:
        std = run_data["error_by_sensor"][sensor][0]
        normalized = (run_data["measured_pressure"][sensor] - pressures[sensor]).abs() / std
        error_p_cols[sensor] = normalized
        per_sensor[sensor] = float(normalized.mean())
    error_p = pd.DataFrame(error_p_cols)
    error_p_new = (error_p.sum(axis=1) / len(run_data["pressure_sensors"])) * sum(
        run_data["error_by_sensor"][s][0] for s in run_data["pressure_sensors"]
    )

    error_f_cols = {}
    for sensor in run_data["flow_sensor"]:
        std = run_data["error_by_sensor"][sensor][0]
        normalized = (run_data["measured_flow"][sensor] - flows[sensor]).abs() / std
        error_f_cols[sensor] = normalized
        per_sensor[sensor] = float(normalized.mean())
    error_f = pd.DataFrame(error_f_cols)
    error_f_new = (error_f.sum(axis=1) / len(run_data["flow_sensor"])) * sum(
        run_data["error_by_sensor"][s][0] for s in run_data["flow_sensor"]
    )

    objective = float(error_p_new.mean() + flow_weight * error_f_new.mean())
    pattern_score = float(np.std(list(per_sensor.values())))
    return objective, pattern_score


def analyze_run(run_dir, flow_weight=5.0, max_nodes=None, verbose=True):
    network_type = _detect_network_type(run_dir)
    true_node = NETWORK_INFO[network_type]["true_node"]
    wdn = _get_base_wdn(network_type)
    run_data = _load_run_data(run_dir)

    candidates = run_data["candidates"]
    if max_nodes:
        candidates = candidates.head(max_nodes)

    temp_dir = tempfile.mkdtemp(prefix="diag_residual_")
    rows = []
    try:
        for _, row in candidates.iterrows():
            node = row["Node"]
            try:
                result = _simulate_candidate(
                    wdn, node, float(row["emitter_coefficient"]), float(row["emitter_exponent"]), temp_dir
                )
                objective_recomputed, pattern_score = _per_sensor_residuals(result, run_data, flow_weight)
            except Exception as exc:  # noqa: BLE001 - script de diagnostic : on saute le candidat, pas de crash
                if verbose:
                    print(f"  [skip] node={node}: {exc!r}")
                continue
            rows.append({
                "Node": node,
                "Objective": float(row["Objective"]),
                "Objective_recomputed": objective_recomputed,
                "pattern_score": pattern_score,
                "is_true_node": node == true_node,
            })
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)

    df = pd.DataFrame(rows)
    if df.empty:
        return df

    discrepancy = (df["Objective"] - df["Objective_recomputed"]).abs()
    if verbose and discrepancy.max() > 1e-2:
        print(f"  [warn] max |Objective - recompute| = {discrepancy.max():.4g} sur {run_dir} "
              "(normal si le run original a utilise un flow_weight different de --flow-weight)")

    df["rank_objective"] = df["Objective"].rank(method="first").astype(int)

    def z(s):
        std = s.std()
        return (s - s.mean()) / std if std > 1e-12 else s * 0.0

    z_obj = z(df["Objective"])
    z_pat = z(df["pattern_score"])

    weight_cols = []
    for weight in (0.0, 0.25, 0.5, 0.75, 1.0, 1.5, 2.0):
        col = f"rank_w{weight}"
        df[col] = (z_obj + weight * z_pat).rank(method="first").astype(int)
        weight_cols.append(col)

    df["network_type"] = network_type
    df["run_dir"] = run_dir
    df.attrs["weight_cols"] = weight_cols
    return df.sort_values("Objective").reset_index(drop=True)


def summarize(all_dfs):
    weight_cols = all_dfs[0].attrs["weight_cols"]
    combined = pd.concat(all_dfs, ignore_index=True)

    summary_rows = []
    for (network_type, run_dir), group in combined.groupby(["network_type", "run_dir"]):
        true_rows = group[group["is_true_node"]]
        if true_rows.empty:
            continue
        row = {"network_type": network_type, "run_dir": run_dir,
               "rank_objective": int(true_rows["rank_objective"].iloc[0])}
        for w in weight_cols:
            row[w] = int(true_rows[w].iloc[0])
        summary_rows.append(row)

    summary = pd.DataFrame(summary_rows)
    print("\n=== rang du vrai noeud, par run ===")
    print(summary.to_string(index=False))

    agg_tables = {}
    print("\n=== agrege par reseau : top1_success_rate (rang moyen) ===")
    for w in ["rank_objective"] + weight_cols:
        agg = summary.groupby("network_type")[w].agg(
            top1_rate=lambda s: (s == 1).mean(), mean_rank="mean"
        )
        agg_tables[w] = agg
        print(f"\n--- {w} ---")
        print(agg)

    return summary, combined, agg_tables


def _save_outputs(output_dir, summary, combined, agg_tables):
    os.makedirs(output_dir, exist_ok=True)

    summary_path = os.path.join(output_dir, "summary.xlsx")
    with pd.ExcelWriter(summary_path, engine="openpyxl") as writer:
        summary.to_excel(writer, sheet_name="rang_par_run", index=False)
        for w, agg in agg_tables.items():
            # Excel sheet names: max 31 caracteres, pas de "."
            sheet = w.replace(".", "_")[:31]
            agg.to_excel(writer, sheet_name=sheet)

    candidates_path = os.path.join(output_dir, "candidates_detail.csv")
    combined.to_csv(candidates_path, index=False)

    print(f"\nResultats sauvegardes dans : {os.path.abspath(output_dir)}")
    print(f"  - summary.xlsx        (rang du vrai noeud par run + agreges par poids)")
    print(f"  - candidates_detail.csv (tous les candidats, tous les runs, bruts)")
    print(f"  - log.txt              (cette sortie complete)")


def _expand_run_dirs(raw_args):
    expanded = []
    for arg in raw_args:
        if os.path.isdir(arg):
            expanded.append(arg)
        else:
            matches = sorted(glob.glob(arg))
            if not matches:
                print(f"[warn] aucun dossier ne correspond a : {arg}")
            expanded.extend(d for d in matches if os.path.isdir(d))
    return expanded


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("run_dirs", nargs="+",
                         help="dossiers de run deja termines, ou motif glob entre guillemets")
    parser.add_argument("--flow-weight", type=float, default=5.0,
                         help="doit matcher le flow_weight utilise par le run original (5.0 par defaut)")
    parser.add_argument("--max-nodes", type=int, default=None,
                         help="limiter le nombre de candidats re-simules par run (tests rapides)")
    parser.add_argument("--output-dir", default=None,
                         help="dossier de sauvegarde (par defaut : diagnostic_residual_pattern_runs/<horodatage>)")
    args = parser.parse_args()

    output_dir = args.output_dir or os.path.join(
        "diagnostic_residual_pattern_runs",
        datetime.datetime.now().strftime("%Y%m%d_%H%M%S"),
    )
    os.makedirs(output_dir, exist_ok=True)
    log_path = os.path.join(output_dir, "log.txt")

    real_stdout = sys.stdout
    with open(log_path, "w", encoding="utf-8") as log_file:
        sys.stdout = _Tee(real_stdout, log_file)
        try:
            run_dirs = _expand_run_dirs(args.run_dirs)
            if not run_dirs:
                print("Aucun dossier de run valide.")
                sys.exit(1)

            all_dfs = []
            for run_dir in run_dirs:
                print(f"Analyse de {run_dir} ...")
                df = analyze_run(run_dir, flow_weight=args.flow_weight, max_nodes=args.max_nodes)
                if df.empty:
                    print(f"  [warn] aucun candidat exploitable dans {run_dir}")
                    continue
                all_dfs.append(df)

            if not all_dfs:
                print("Aucun run exploitable.")
                sys.exit(1)

            summary, combined, agg_tables = summarize(all_dfs)
            _save_outputs(output_dir, summary, combined, agg_tables)
        finally:
            sys.stdout = real_stdout


if __name__ == "__main__":
    main()

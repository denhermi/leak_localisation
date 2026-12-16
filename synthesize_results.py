"""
Synthesize localization results across every results_<network>_<label>*
run folder (produced by run_scenarios_S1_S4_both_networks.py or its
smaller siblings) into a single Excel summary -- rebuilt 2026-09-02 to
match the metrics/methodology already used in Code's synthesis scripts
(aggregate_experiments.py, compare_network_2_s1s2_200_214.py) rather than
just re-deriving a bare rank from the raw sensitivity_analysis file.

Folder naming recognized (2026-09-03: ONLY _repN folders are read):
  results_<network>_<label>_rep<n>              (n-th repetition of a
                                                   REPEATS-times sweep)
  optionally followed by _v2, _v3, ... if that exact name was already
  taken on disk (run_scenarios_S1_S4_both_networks.py's
  archive_results() auto-versioning fallback, so nothing is ever silently
  overwritten).

  Older one-off results_<network>_<label>[_v2, _v3, ...] folders WITHOUT
  a _repN suffix -- from earlier ad-hoc runs on this machine, made under
  different config.py parameters at the time (different leak
  coefficients and/or sensor noise) -- are deliberately IGNORED. They
  are not comparable to the current 5-repetition sweep and mixing them
  in would silently corrupt the synthesis/aggregate.

For each run folder this reads:
  - metrics.xlsx (written by display.py's metrics(), already computed by
    main.py at the end of every run) for the true leak node's Rank,
    Objective, Sp (normalized_rank_score), Sc (coef_score), Se
    (exp_score), parameter_score, global_score, and predicted vs true
    (coefficient, exponent).
  - the network's own .inp file, to compute the real pipe-network
    (Dijkstra, sum of pipe lengths) distance in km between the top1
    (best-ranked) node and the true leak node -- 0 km if the method
    found the right node outright.

Note (2026-09-02): metrics.xlsx's own "is_leak_node" column was found to
be wrong for every network_2 run (an int64-vs-str comparison bug in
display.py, now fixed there -- see its 2026-09-02 comment) but pre-existing
metrics.xlsx files on disk still have the old, wrong column. This script
does NOT rely on is_leak_node -- it looks up the true node's row directly
by comparing Node (as a string) against config.NETWORKS[network]["leak_node"],
which is unaffected by that bug.

Output: synthese_resultats.xlsx, one sheet:
  - "Synthese": one row per run folder -- network, scenario, repetition,
    version, true node, its rank/total and rank_pct, Objective, Sp/Sc/Se/
    parameter_score/global_score, predicted vs true (coef, exp), top1
    node, whether top1 IS the true node, and dist_km (0 if so).

Safe to re-run any time -- it only reads results_* folders and metrics.xlsx
files, and writes/overwrites synthese_resultats.xlsx; it never touches any
results_* folder.

2026-09-09 (Hermione) : parametre optionnel "experiment" -- limite la
synthese a UN SEUL dossier experiment_v<N> (au lieu de tout melanger).
Quand il est donne, synthese_resultats.xlsx est ecrit DANS ce dossier
(experiment_v<N>/synthese_resultats.xlsx), a cote de son
config_at_launch.py et de ses results_.../ -- sinon (comportement par
defaut, inchange), tout est cherche/melange et le fichier va a la racine
de Code2/.

Run from the Code2 directory:
    python synthesize_results.py
    python synthesize_results.py experiment_v3
"""

import argparse
import glob
import heapq
import os
import re

import pandas as pd

import config

# 2026-09-09 (Hermione) : run_scenarios_S1_S4_both_networks.py archive
# desormais chaque lancement sous experiment_v{N}/ au lieu de deposer les
# dossiers results_... directement dans Code2/ -- les deux patterns sont
# donc cherches : l'ancien emplacement (compat. avec les sweeps
# precedents, deja sur le disque) et le nouveau, imbrique.
RESULTS_GLOBS = [
    "results_network_*_S*",                 # emplacement historique (avant 2026-09-09)
    "experiment_v*/results_network_*_S*",   # emplacement actuel, un experiment_v{N}/ par lancement
]
# 2026-09-03: ONLY match folders from a REPEATS-sweep repetition
# (results_<network>_<scenario>_rep<n>, optionally _v2/_v3/... if that
# exact name collided) -- the _repN part is now REQUIRED, not optional.
# Older one-off results_<network>_<scenario>[_v2...] folders (from
# earlier, differently-configured ad-hoc runs on this machine) are
# deliberately excluded: they used different config.py parameters at the
# time and are NOT comparable to the current 5-repetition sweep.
# 2026-09-09 : matched against the folder's BASENAME only (not the full
# path), so this still works whether the folder sits directly in Code2/
# or nested under experiment_v{N}/.
FOLDER_RE = re.compile(r"^results_(network_\d+)_(S\d)_rep(\d+)(?:_v(\d+))?$")


# ---------------------------------------------------------------------
# Network graph (Dijkstra distance between top1 and the true leak node)
# ---------------------------------------------------------------------
def parse_inp_graph(path):
    """Build an undirected {node: [(neighbor, length_m), ...]} graph from
    an EPANET .inp file's PIPES/PUMPS/VALVES sections (pumps/valves get a
    0-length edge -- only pipe length matters for physical distance)."""
    graph = {}

    def add_edge(n1, n2, length):
        graph.setdefault(n1, []).append((n2, length))
        graph.setdefault(n2, []).append((n1, length))

    with open(path, encoding="utf-8", errors="replace") as f:
        text = f.read()

    def section(name):
        m = re.search(rf"^\[{name}\]\s*\n(.*?)(?=^\[)", text, re.S | re.M)
        return m.group(1) if m else ""

    for line in section("PIPES").splitlines():
        line = line.split(";", 1)[0].strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) < 4:
            continue
        _id, n1, n2, length = parts[0], parts[1], parts[2], parts[3]
        add_edge(n1, n2, float(length))

    for section_name in ("PUMPS", "VALVES"):
        for line in section(section_name).splitlines():
            line = line.split(";", 1)[0].strip()
            if not line:
                continue
            parts = line.split()
            if len(parts) < 3:
                continue
            _id, n1, n2 = parts[0], parts[1], parts[2]
            add_edge(n1, n2, 0.0)

    return graph


def dijkstra_distance(graph, source, target):
    if source == target:
        return 0.0
    dist = {source: 0.0}
    pq = [(0.0, source)]
    visited = set()
    while pq:
        d, u = heapq.heappop(pq)
        if u in visited:
            continue
        visited.add(u)
        if u == target:
            return d
        for v, w in graph.get(u, []):
            nd = d + w
            if v not in dist or nd < dist[v]:
                dist[v] = nd
                heapq.heappush(pq, (nd, v))
    return None


def load_network_graphs():
    """One Dijkstra graph per network, keyed the same way as config.NETWORKS."""
    graphs = {}
    for network, spec in config.NETWORKS.items():
        graphs[network] = parse_inp_graph(spec["file"])
    return graphs


# ---------------------------------------------------------------------
# Per-run-folder extraction
# ---------------------------------------------------------------------
def find_run_folders(experiment_filter=None):
    """experiment_filter=None (par defaut) : comportement historique --
    cherche a la fois l'emplacement historique (results_.../ directement
    dans Code2/) et TOUS les experiment_v*/results_.../ confondus.
    experiment_filter="experiment_v3" (ex.) : ne cherche QUE dans ce
    dossier-la (experiment_v3/results_.../), pour synthetiser un seul
    lancement a la fois plutot que de tout melanger.
    """
    rows = []
    seen = set()
    if experiment_filter is not None:
        patterns = [os.path.join(experiment_filter, "results_network_*_S*")]
    else:
        patterns = RESULTS_GLOBS
    for pattern in patterns:
        for folder in glob.glob(pattern):
            if not os.path.isdir(folder):
                continue
            name = os.path.basename(folder)
            m = FOLDER_RE.match(name)
            if not m:
                continue
            folder_norm = os.path.normpath(folder)
            if folder_norm in seen:
                continue
            seen.add(folder_norm)
            network, label, rep, version = m.group(1), m.group(2), m.group(3), m.group(4)
            rep = int(rep) if rep else None
            version = int(version) if version else 1
            # 2026-09-09 : "experiment" = le nom du dossier experiment_v{N}/
            # parent quand le run vient de la, sinon vide (emplacement
            # historique, directement dans Code2/).
            parent = os.path.basename(os.path.dirname(folder_norm))
            experiment = parent if parent.startswith("experiment_v") else ""
            rows.append((folder, network, label, rep, version, experiment))
    rows.sort(key=lambda r: (r[1], r[2], r[3] if r[3] is not None else 0, r[4], r[5]))
    return rows


def summarize_folder(folder, network, label, rep, version, experiment, graphs):
    metrics_path = os.path.join(folder, "metrics.xlsx")
    if not os.path.exists(metrics_path):
        return None

    df = pd.read_excel(metrics_path, converters={"Node": str})
    n_candidates = len(df)

    true_node = str(config.NETWORKS[network]["leak_node"])
    true_rows = df.loc[df["Node"] == true_node]

    top1_rows = df.loc[df["Rank"] == 1]
    top1_node = str(top1_rows.iloc[0]["Node"]) if not top1_rows.empty else None

    dist_km = None
    if top1_node is not None:
        d = dijkstra_distance(graphs[network], top1_node, true_node)
        dist_km = d / 1000.0 if d is not None else None

    if true_rows.empty:
        return {
            "network": network, "scenario": label, "repetition": rep,
            "version": version, "experiment": experiment, "run_folder": folder,
            "true_node": true_node,
            "true_node_found": False, "n_candidates": n_candidates,
            "top1_node": top1_node, "dist_km": dist_km,
        }

    row = true_rows.iloc[0]
    rank = int(row["Rank"])
    return {
        "network": network,
        "scenario": label,
        "repetition": rep,
        "version": version,
        "experiment": experiment,
        "run_folder": folder,
        "true_node": true_node,
        "true_node_found": True,
        "n_candidates": n_candidates,
        "rank": rank,
        "rank_pct": round(rank / n_candidates * 100, 1),
        "objective": float(row["Objective"]),
        "Sp_normalized_rank_score": float(row["normalized_rank_score"]),
        "Sc_coef_score": float(row["coef_score"]),
        "Se_exp_score": float(row["exp_score"]),
        "parameter_score": float(row["parameter_score"]),
        "global_score": float(row["global_score"]),
        "coef_pred": float(row["coef_pred"]),
        "coef_true": float(row["coef_true"]),
        "coef_relative_error": float(row["coef_relative_error"]),
        "exp_pred": float(row["exp_pred"]),
        "exp_true": float(row["exp_true"]),
        "exp_relative_error": float(row["exp_relative_error"]),
        "top1_node": top1_node,
        "is_top1_correct": top1_node == true_node,
        "is_top5_correct": rank <= 5,
        "dist_km_top1_to_true": dist_km,
    }


def parse_args():
    parser = argparse.ArgumentParser(
        description=(
            "Synthetise les resultats results_<network>_<label>_rep<n>/ "
            "en synthese_resultats.xlsx."
        )
    )
    parser.add_argument(
        "experiment",
        nargs="?",
        default=None,
        metavar="experiment_vN",
        help=(
            "Optionnel. Nom exact d'un dossier experiment_v<N> (ex. "
            "experiment_v3) pour ne synthetiser QUE les runs de CE "
            "lancement-la ; synthese_resultats.xlsx est alors ecrit DANS "
            "ce dossier. Omis (par defaut) : comportement historique -- "
            "tous les experiment_v*/ ET l'emplacement historique "
            "(results_.../ directement dans Code2/) sont cherches et "
            "melanges dans un seul synthese_resultats.xlsx a la racine "
            "de Code2."
        ),
    )
    return parser.parse_args()


def main():
    args = parse_args()
    experiment_filter = args.experiment
    if experiment_filter is not None and not os.path.isdir(experiment_filter):
        print(f"ERREUR : dossier {experiment_filter!r} introuvable -- "
              f"lance ce script depuis Code2/, avec le nom exact du "
              f"dossier (ex. experiment_v3).")
        return

    graphs = load_network_graphs()
    summaries = []
    for folder, network, label, rep, version, experiment in find_run_folders(experiment_filter):
        summary = summarize_folder(folder, network, label, rep, version, experiment, graphs)
        if summary is None:
            print(f"  skipping {folder}: no metrics.xlsx found")
            continue
        summaries.append(summary)

    if not summaries:
        if experiment_filter is not None:
            print(f"Aucun dossier results_network_*_S* avec metrics.xlsx "
                  f"trouve dans {experiment_filter}/.")
        else:
            print("No results_network_*_S* folders with metrics.xlsx found "
                  "(searched directly in the current directory and under "
                  "experiment_v*/).")
        return

    summary_df = pd.DataFrame(summaries)

    # One "Synthese" sheet with every run, plus (when there are repeated
    # runs) a "Synthese_agg" sheet averaging global_score/rank/etc. across
    # repetitions of the same (network, scenario) -- makes the effect of
    # random noise draws on localization quality easy to see at a glance.
    # 2026-09-09 (Hermione) : quand limite a un seul experiment_v{N}/,
    # synthese_resultats.xlsx est ecrit DANS ce dossier -- colocalise avec
    # config_at_launch.py, les results_.../ et leurs debits_moyens.xlsx --
    # au lieu de la racine de Code2 (comportement par defaut inchange).
    out_path = (
        os.path.join(experiment_filter, "synthese_resultats.xlsx")
        if experiment_filter is not None
        else "synthese_resultats.xlsx"
    )
    try:
        writer_ctx = pd.ExcelWriter(out_path, engine="openpyxl")
    except PermissionError:
        print(
            f"\nERROR: cannot write {out_path} -- it looks like it is "
            f"currently open in Excel (or another program). Close it and "
            f"re-run this script.\n"
        )
        return
    with writer_ctx as writer:
        summary_df.to_excel(writer, sheet_name="Synthese", index=False)

        numeric_cols = [c for c in [
            "rank", "rank_pct", "objective", "Sp_normalized_rank_score",
            "Sc_coef_score", "Se_exp_score", "parameter_score",
            "global_score", "coef_relative_error", "exp_relative_error",
            "dist_km_top1_to_true",
        ] if c in summary_df.columns]

        # Only aggregate rows that actually belong to a labelled REPEATS
        # sweep (repetition is not NaN) -- otherwise older, one-off runs
        # from earlier ad-hoc sweeps (different config at the time) would
        # get silently mixed into the same (network, scenario) average.
        rep_df = summary_df[summary_df["repetition"].notna()]
        if numeric_cols and not rep_df.empty:
            agg = (
                rep_df.groupby(["network", "scenario"])[numeric_cols]
                .agg(["mean", "std", "count"])
            )
            agg.columns = ["_".join(c) for c in agg.columns]
            agg = agg.reset_index()
            if "is_top1_correct" in rep_df.columns:
                rate = (
                    rep_df.groupby(["network", "scenario"])["is_top1_correct"]
                    .mean()
                    .rename("top1_success_rate")
                    .reset_index()
                )
                agg = agg.merge(rate, on=["network", "scenario"])
            if "is_top5_correct" in rep_df.columns:
                rate5 = (
                    rep_df.groupby(["network", "scenario"])["is_top5_correct"]
                    .mean()
                    .rename("top5_success_rate")
                    .reset_index()
                )
                agg = agg.merge(rate5, on=["network", "scenario"])
            agg.to_excel(writer, sheet_name="Synthese_agg", index=False)

    print(f"Wrote {out_path} ({len(summary_df)} runs summarized).")
    display_cols = ["network", "scenario", "repetition", "version", "rank",
                     "n_candidates", "rank_pct", "Sp_normalized_rank_score",
                     "Sc_coef_score", "Se_exp_score", "global_score",
                     "is_top1_correct", "is_top5_correct",
                     "dist_km_top1_to_true"]
    display_cols = [c for c in display_cols if c in summary_df.columns]
    print(summary_df[display_cols].to_string(index=False))


if __name__ == "__main__":
    main()

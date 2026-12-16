"""
Shannon entropy of the leak-location probability distribution -- Net3
(network_2) and Jilin (network_5), all scenarios/repetitions/temperatures
from experiment_v22.

Reads directly from experiment_v22/results_<network_type>_<scenario>_<rep>/
T_<...>/result_prob_new_4.xlsx (already produced automatically by
pourcentage_fuite() at the end of each run -- no need to relaunch anything).
Same folder-naming convention as plot_T_effect_Net3_S4.py and
plot_T0_1_all_scenarios_v22.py.

A lower entropy means the probability mass is more concentrated on a few
candidate nodes (more confident/precise localization); a higher entropy
means it is spread more uniformly over all candidates.

Requires: pandas, numpy, openpyxl
(pip install pandas numpy openpyxl)

A lancer depuis Code2/ (ou ajuster EXPERIMENT_DIR en chemin absolu si lance
d'ailleurs) :
    python entropy_Net3_Jilin_v22.py
"""

import os
import numpy as np
import pandas as pd

# --- Configuration ---------------------------------------------------------

EXPERIMENT_DIR = r"C:\Users\DELL XPS 15\Documents\recherche2\code_work\Code2\experiment_v22"

NETWORKS = {
    "Net3": {"network_type": "network_2", "leak_node": "269"},
    "Jilin": {"network_type": "network_5", "leak_node": "21"},
}

SCENARIOS = ["S1", "S2", "S3", "S4"]
REPS = [f"rep{i}" for i in range(1, 6)]

# Dossiers T_* produits par pourcentage_fuite() -> (label affiche, nom de dossier)
TEMPERATURES = [
    (0.1, "T_0_1"),
    (1, "T_1"),
    (5, "T_5"),
    (10, "T_10"),
]

OUT_PATH = os.path.join(EXPERIMENT_DIR, "entropy_Net3_Jilin_v22.xlsx")


def shannon_entropy(p, base=None):
    """
    Compute Shannon entropy for a probability vector.

    Parameters
    ----------
    p : array-like
        Probability vector (expected to sum to 1).
    base : float or None, optional
        Logarithm base. None (default) uses the natural logarithm
        (entropy in nats). Use base=2 for entropy in bits.
    """
    p = np.asarray(p, dtype=float).ravel()
    if not np.isclose(p.sum(), 1.0, atol=1e-6):
        raise ValueError(f"p must sum to 1 (got {p.sum():.6f})")
    p = np.clip(p, 1e-12, 1.0)
    entropy = -np.sum(p * np.log(p))
    if base is not None:
        entropy = entropy / np.log(base)
    return entropy


def load_probabilities(network_type, scenario, rep, t_folder):
    path = os.path.join(
        EXPERIMENT_DIR, f"results_{network_type}_{scenario}_{rep}",
        t_folder, "result_prob_new_4.xlsx",
    )
    df = pd.read_excel(path)
    df["node"] = df["node"].astype(str)
    return df


# --- Compute entropy for every (network, scenario, rep, T) combination -----

rows = []
for net_name, net_cfg in NETWORKS.items():
    network_type = net_cfg["network_type"]
    leak_node = net_cfg["leak_node"]

    for scenario in SCENARIOS:
        for rep in REPS:
            for t_label, t_folder in TEMPERATURES:
                try:
                    df = load_probabilities(network_type, scenario, rep, t_folder)
                except FileNotFoundError:
                    print(f"Skipping missing: {net_name}/{scenario}/{rep}/{t_folder}")
                    continue

                df_sorted = df.sort_values("probability", ascending=False).reset_index(drop=True)
                entropy_value = shannon_entropy(df_sorted["probability"].values)

                best = df_sorted.iloc[0]
                leak_rows = df_sorted.index[df_sorted["node"] == leak_node]
                if len(leak_rows) == 0:
                    true_prob, true_rank = np.nan, np.nan
                else:
                    true_rank = int(leak_rows[0]) + 1  # 1-indexed rank
                    true_prob = float(df_sorted.loc[leak_rows[0], "probability"])

                rows.append({
                    "network": net_name,
                    "scenario": scenario,
                    "repetition": rep,
                    "temperature": t_label,
                    "n_candidates": int(len(df_sorted)),
                    "entropy": float(entropy_value),
                    "best_node": best["node"],
                    "best_probability": float(best["probability"]),
                    "true_node": leak_node,
                    "true_node_probability": true_prob,
                    "true_node_rank": true_rank,
                })

detail_df = pd.DataFrame(rows)
detail_df.sort_values(["network", "scenario", "repetition", "temperature"], inplace=True)

# --- Summary: mean entropy/rank + max best-node probability, over reps ----
# "best_probability_pct_max" = highest best_probability (converted to %)
# seen across the 5 repetitions for that (network, scenario, temperature).

detail_df["best_probability_pct"] = detail_df["best_probability"] * 100

summary_df = (
    detail_df.groupby(["network", "scenario", "temperature"])
    .agg(
        entropy=("entropy", "mean"),
        true_node_rank=("true_node_rank", "mean"),
        best_probability_pct_max=("best_probability_pct", "max"),
    )
    .reset_index()
    .sort_values(["network", "scenario", "temperature"])
)

with pd.ExcelWriter(OUT_PATH) as writer:
    detail_df.to_excel(writer, sheet_name="detail", index=False)
    summary_df.to_excel(writer, sheet_name="summary_mean_over_reps", index=False)

print("Saved:", OUT_PATH)
print()
print(summary_df.to_string(index=False))

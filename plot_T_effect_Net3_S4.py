"""
Effect of the temperature parameter T on the spatial probability
distribution -- Net3, S4 (high leak intensity / high noise scenario).

Produces a single 1x4 image (T = 0.1, 1, 5, 10) for ONE (network, scenario)
combination, unlike plot_T0_1_all_scenarios_v22.py which compares two
networks at a single fixed T.

2026-10-08 (Claude, pour Hermione) : donnees lues directement dans
experiment_v22/results_network_2_S4_rep4/ (deja produites automatiquement
par pourcentage_fuite() a la fin du run -- pas besoin de relancer quoi que
ce soit). rep4 choisie pour la MEME raison que dans
plot_T0_1_all_scenarios_v22.py : c'est la repetition dont le rang du vrai
noeud est le plus proche de la mediane des 5 repetitions pour Net3/S4
(rangs 1->12, 2->8, 3->1, 4->9, 5->9, mediane=9 -> rep4) -- choix coherent
avec le panneau Net3/S4 qu'affichera la Figure 5 (meme run).

Requires: wntr, pandas, matplotlib, openpyxl
(pip install wntr pandas matplotlib openpyxl)

A lancer depuis Code2/ (ou ajuster EXPERIMENT_DIR / NET3_INP en chemins
absolus si lance d'ailleurs) :
    python plot_T_effect_Net3_S4.py
"""

import os
import pandas as pd
import matplotlib.pyplot as plt
import wntr

# --- Configuration ---------------------------------------------------------

EXPERIMENT_DIR = r"C:\Users\DELL XPS 15\Documents\recherche2\code_work\Code2\experiment_v22"
NETWORK_TYPE = "network_2"
SCENARIO = "S4"
REP = "rep4"  # rang le plus proche de la mediane des 5 reps pour Net3/S4 (voir docstring)
LEAK_NODE = "269"

NET3_INP = r"C:\Users\DELL XPS 15\Documents\recherche2\code_work\Code2\networks\Net3_LPS.inp"

# Dossiers T_* produits par pourcentage_fuite() -> (label affiche, nom de dossier)
TEMPERATURES = [
    (0.1, "T_0_1"),
    (1, "T_1"),
    (5, "T_5"),
    (10, "T_10"),
]

RUN_DIR = os.path.join(EXPERIMENT_DIR, f"results_{NETWORK_TYPE}_{SCENARIO}_{REP}")

# --- Topology loading (loaded once) ----------------------------------------

wn = wntr.network.WaterNetworkModel(NET3_INP)
G = wn.to_graph()
pos = {n: wn.get_node(n).coordinates for n in wn.node_name_list}
junctions = wn.junction_name_list
edges = list(G.edges())


def load_probabilities(t_folder):
    path = os.path.join(RUN_DIR, t_folder, "result_prob_new_4.xlsx")
    df = pd.read_excel(path)
    df["node"] = df["node"].astype(str)
    return dict(zip(df["node"], df["probability"]))


def plot_panel(ax, t_label, t_folder):
    probs = load_probabilities(t_folder)

    # pipes (network edges)
    for u, v in edges:
        x = [pos[u][0], pos[v][0]]
        y = [pos[u][1], pos[v][1]]
        ax.plot(x, y, color="#bbbbbb", linewidth=0.8, zorder=1)

    # nodes colored by leak probability (scale fit to this panel's own data)
    xs = [pos[n][0] for n in junctions]
    ys = [pos[n][1] for n in junctions]
    vals = [probs.get(n, 0.0) for n in junctions]
    sc = ax.scatter(
        xs, ys, c=vals, cmap="jet",
        s=26, edgecolors="black", linewidths=0.3, zorder=2,
    )

    # highlight the true leak node
    lx, ly = pos[LEAK_NODE]
    lp = probs.get(LEAK_NODE, float("nan"))
    ax.scatter([lx], [ly], s=380, marker="*", facecolor="none",
               edgecolors="red", linewidths=2.0, zorder=4)
    ax.scatter([lx], [ly], s=120, marker="*", color="red", zorder=5)

    y_mid = (min(ys) + max(ys)) / 2
    x_mid = (min(xs) + max(xs)) / 2
    y_off = -16 if ly >= y_mid else 16
    va = "top" if y_off < 0 else "bottom"
    x_off = -10 if lx > x_mid else 10
    ha = "right" if x_off < 0 else "left"
    ax.annotate(
        f"{LEAK_NODE}\np = {lp:.3f}",
        xy=(lx, ly), xytext=(x_off, y_off), textcoords="offset points",
        fontsize=7, fontweight="bold", color="red", ha=ha, va=va,
        bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="red", alpha=0.9),
        arrowprops=dict(arrowstyle="-", color="red", lw=0.7),
    )

    ax.set_title(f"T = {t_label}", fontsize=13, fontweight="bold")
    ax.set_aspect("equal")
    ax.axis("off")
    return sc


# --- Combined 2x2 figure: T = 0.1, 1, 5, 10 ---------------------------------
# Each panel is color-normalized to its own min/max (same "jet" palette
# everywhere) so internal contrast stays visible on every panel.

fig, axes = plt.subplots(2, 2, figsize=(11, 11), gridspec_kw={"wspace": 0.3, "hspace": 0.25})
for ax, (t_label, t_folder) in zip(axes.flat, TEMPERATURES):
    sc = plot_panel(ax, t_label, t_folder)
    fig.colorbar(sc, ax=ax, fraction=0.046, pad=0.04, label="Probability")

fig.suptitle(
    "Effect of the temperature parameter T on the spatial probability "
    "distribution (Net3, S4: high leak intensity / high noise scenario)",
    fontsize=15, fontweight="bold",
)

out_path = os.path.join(EXPERIMENT_DIR, "T_effect_Net3_S4_v22.png")
fig.savefig(out_path, dpi=200, bbox_inches="tight")
plt.close(fig)
print("Saved:", out_path)

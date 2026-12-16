"""
Compares leak-probability network graphs at T = 0.1 across the four S1-S4
scenarios, mixing two networks: Net3 (leak node 269) and Jilin (leak node 21).

2026-10-08 (Claude, pour Hermione) : adapte de l'ancien
Entropy_2/plot_T0_1_all_scenarios.py -- Rede remplace par Jilin (network_5),
et les donnees sont lues directement dans experiment_v22 (deja produites
automatiquement par pourcentage_fuite() a la fin de chaque run -- pas besoin
de relancer quoi que ce soit), au lieu des anciens dossiers
temperature_sensitivity_<N>/ sous Entropy_2.

Produces a single 4x2 image (rows = scenario, columns = network) with the
true leak node highlighted on every panel.

Requires: wntr, pandas, matplotlib, openpyxl
(pip install wntr pandas matplotlib openpyxl)

A lancer depuis Code2/ (ou ajuster EXPERIMENT_DIR / NETWORKS[...]["inp"] en
chemins absolus si lance d'ailleurs) :
    python plot_T0_1_all_scenarios_v22.py
"""

import os
import pandas as pd
import matplotlib.pyplot as plt
import wntr

# --- Configuration ---------------------------------------------------------

# Dossier de l'experiment dont on tire les 2 x 4 resultats (S1-S4 x Net3/Jilin).
# Ajuste REP si tu veux une autre repetition que la 1ere pour l'un des deux
# reseaux (les deux n'ont pas besoin d'etre la meme rep).
EXPERIMENT_DIR = r"C:\Users\DELL XPS 15\Documents\recherche2\code_work\Code2\experiment_v22"
REP = "rep1"

# Fichiers .inp "propres" (sans fuite) pour la topologie -- les coordonnees
# des noeuds ne dependent pas de la fuite, donc les .inp de base suffisent.
NET3_INP = r"C:\Users\DELL XPS 15\Documents\recherche2\code_work\Code2\networks\Net3_LPS.inp"
JILIN_INP = r"C:\Users\DELL XPS 15\Documents\recherche2\code_work\Code2\networks\Jilin.inp"

T_FOLDER = "T_0_1"

NETWORKS = {
    "Net3": {"inp": NET3_INP, "leak_node": "269", "network_type": "network_2"},
    "Jilin": {"inp": JILIN_INP, "leak_node": "21", "network_type": "network_5"},
}

ROW_ORDER = ["S1", "S2", "S3", "S4"]
COL_ORDER = ["Net3", "Jilin"]

# --- Topology loading (cached per network, each loaded once) --------------

_topo_cache = {}


def get_topology(net_name):
    if net_name not in _topo_cache:
        wn = wntr.network.WaterNetworkModel(NETWORKS[net_name]["inp"])
        G = wn.to_graph()
        pos = {n: wn.get_node(n).coordinates for n in wn.node_name_list}
        junctions = wn.junction_name_list
        edges = list(G.edges())
        _topo_cache[net_name] = (pos, junctions, edges)
    return _topo_cache[net_name]


def load_probabilities(net_name, scen_label):
    network_type = NETWORKS[net_name]["network_type"]
    path = os.path.join(
        EXPERIMENT_DIR, f"results_{network_type}_{scen_label}_{REP}",
        T_FOLDER, "result_prob_new_4.xlsx",
    )
    df = pd.read_excel(path)
    df["node"] = df["node"].astype(str)
    return dict(zip(df["node"], df["probability"]))


def plot_panel(ax, net_name, scen_label):
    leak_node = NETWORKS[net_name]["leak_node"]
    pos, junctions, edges = get_topology(net_name)
    probs = load_probabilities(net_name, scen_label)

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
    lx, ly = pos[leak_node]
    lp = probs.get(leak_node, float("nan"))
    ax.scatter([lx], [ly], s=380, marker="*", facecolor="none",
               edgecolors="red", linewidths=2.0, zorder=4)
    ax.scatter([lx], [ly], s=120, marker="*", color="red", zorder=5)

    # keep the annotation away from the title: push it down when the leak
    # node sits in the upper half of the network, up otherwise
    y_mid = (min(ys) + max(ys)) / 2
    x_mid = (min(xs) + max(xs)) / 2
    y_off = -16 if ly >= y_mid else 16
    va = "top" if y_off < 0 else "bottom"
    x_off = -10 if lx > x_mid else 10
    ha = "right" if x_off < 0 else "left"
    ax.annotate(
        f"{leak_node}\np = {lp:.3f}",
        xy=(lx, ly), xytext=(x_off, y_off), textcoords="offset points",
        fontsize=7, fontweight="bold", color="red", ha=ha, va=va,
        bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="red", alpha=0.9),
        arrowprops=dict(arrowstyle="-", color="red", lw=0.7),
    )

    ax.set_title(f"{net_name} {scen_label}", fontsize=13, fontweight="bold")
    ax.set_aspect("equal")
    ax.axis("off")
    return sc


# --- Combined 4x2 figure: S1..S4 rows, Net3 / Jilin columns ----------------
# Each panel is color-normalized to its own min/max (same "jet" palette
# everywhere) so internal contrast stays visible on every panel.

fig, axes = plt.subplots(4, 2, figsize=(11, 17), gridspec_kw={"wspace": 0.3, "hspace": 0.15})
for i, scen_label in enumerate(ROW_ORDER):
    for j, net_name in enumerate(COL_ORDER):
        sc = plot_panel(axes[i, j], net_name, scen_label)
        fig.colorbar(sc, ax=axes[i, j], fraction=0.046, pad=0.04, label="Probability")

fig.suptitle(
    "Leak probability per node at T = 0.1 -- Net3 (leak node 269) vs Jilin (leak node 21)",
    fontsize=16, fontweight="bold",
)

out_path = os.path.join(EXPERIMENT_DIR, "T0_1_all_scenarios_comparison_v22_jilin.png")
fig.savefig(out_path, dpi=200, bbox_inches="tight")
plt.close(fig)
print("Saved:", out_path)

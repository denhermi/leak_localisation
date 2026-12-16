"""
Compares leak-probability network graphs at T = 0.1 across all 8 temperature
sensitivity scenarios in Entropy_2, mixing two different networks:

  - Net3 (leak node 269): scenarios 33, 28, 23, 24  -> S1, S2, S3, S4
  - Rede (leak node N18): scenarios 30, 31, 21, 22  -> S1, S2, S3, S4

Produces a single 4x2 image (rows = scenario, columns = network) with the
true leak node highlighted on every panel.

Requires: wntr, pandas, matplotlib, openpyxl
(pip install wntr pandas matplotlib openpyxl)
"""

import os
import pandas as pd
import matplotlib.pyplot as plt
import wntr

# --- Configuration ---------------------------------------------------------

ROOT_DIR = r"C:\Users\DELL XPS 15\Documents\recherche2\code_work\Code2\experiment_v22"

NET3_INP = r"C:\Users\DELL XPS 15\Documents\recherche2\code_work\Code2\networks\Net3_LPS.inp"
JILIN_INP = r"C:\Users\DELL XPS 15\Documents\recherche2\code_work\Code2\networks\Jilin.inp"

T_FOLDER = "T_0_1"

NETWORKS = {
    "Net3": {"inp": NET3_INP, "leak_node": "269"},
    "Jilin": {"inp": JILIN_INP, "leak_node": "21"},
}

# scenario folder number -> (network name, scenario label)
SCENARIOS = {
    33: ("Net3", "S1"),
    30: ("Rede", "S1"),
    28: ("Net3", "S2"),
    31: ("Rede", "S2"),
    23: ("Net3", "S3"),
    21: ("Rede", "S3"),
    24: ("Net3", "S4"),
    22: ("Rede", "S4"),
}

ROW_ORDER = ["S1", "S2", "S3", "S4"]
COL_ORDER = ["Net3", "Rede"]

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


def load_probabilities(scenario_number):
    path = os.path.join(
        ROOT_DIR, f"temperature_sensitivity_{scenario_number}", T_FOLDER,
        "result_prob_new_4.xlsx",
    )
    df = pd.read_excel(path)
    df["node"] = df["node"].astype(str)
    return dict(zip(df["node"], df["probability"]))


def plot_panel(ax, scenario_number):
    net_name, scen_label = SCENARIOS[scenario_number]
    leak_node = NETWORKS[net_name]["leak_node"]
    pos, junctions, edges = get_topology(net_name)
    probs = load_probabilities(scenario_number)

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


# --- Combined 4x2 figure: S1..S4 rows, Net3 / Rede columns -----------------
# Each panel is color-normalized to its own min/max (same "jet" palette
# everywhere) so internal contrast stays visible on every panel.

lookup = {v: k for k, v in SCENARIOS.items()}  # (net_name, scen_label) -> scenario number

fig, axes = plt.subplots(4, 2, figsize=(11, 17), gridspec_kw={"wspace": 0.3, "hspace": 0.15})
for i, scen_label in enumerate(ROW_ORDER):
    for j, net_name in enumerate(COL_ORDER):
        scenario_number = lookup[(net_name, scen_label)]
        sc = plot_panel(axes[i, j], scenario_number)
        fig.colorbar(sc, ax=axes[i, j], fraction=0.046, pad=0.04, label="Probability")

fig.suptitle(
    "Leak probability per node at T = 0.1 -- Net3 (leak node 269) vs Rede (leak node N18)",
    fontsize=16, fontweight="bold",
)

out_path = os.path.join(ROOT_DIR, "T0_1_all_scenarios_comparison.png")
fig.savefig(out_path, dpi=200, bbox_inches="tight")
plt.close(fig)
print("Saved:", out_path)

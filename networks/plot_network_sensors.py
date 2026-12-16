"""
Plots the Net3 and Rede network topologies side by side, highlighting each
network's pressure sensors (nodes), flow sensor (pipes), and true leak node.

Sensor and leak node definitions come from config.py (NETWORKS dict) in this
same folder. The actual .inp topology files used here are local copies that
match the node/pipe IDs referenced in config.py (config.py's own "file"
paths point to another project's folder and are not resolvable from here).

Requires: wntr, matplotlib
(pip install wntr matplotlib)
"""

import os
import sys

import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
import wntr

ROOT_DIR = r"C:\Users\DELL XPS 15\Documents\recherche2\code_work\Code2"
sys.path.insert(0, ROOT_DIR)
import config  # noqa: E402  (NETWORKS dict: pressure_sensors, flow_sensor, leak_node, exclude_nodes)

# Local .inp files matching each config.py network entry.
INP_FILES = {
    "network_5": os.path.join(ROOT_DIR, "networks", "Jilin.inp"),  # Jilin
    "network_2": os.path.join(ROOT_DIR, "networks", "Net3_LPS.inp"),  # Net3
}

NETWORK_LABELS = {
    "network_5": "Jilin",
    "network_2": "Net3",
}


LEGEND_LOC = {
    "network_5": "lower right",  # Jilin
    "network_2": "lower left",   # Net3
}


def plot_network(ax, key):
    cfg = config.NETWORKS[key]
    wn = wntr.network.WaterNetworkModel(INP_FILES[key])
    G = wn.to_graph()
    pos = {n: wn.get_node(n).coordinates for n in wn.node_name_list}

    exclude = set(cfg.get("exclude_nodes", []))
    junctions = [n for n in wn.junction_name_list if n not in exclude]

    pressure_sensors = set(cfg["pressure_sensors"])
    flow_sensor_pipes = set(cfg["flow_sensor"])
    leak_node = cfg["leak_node"]

    # pipes: gray by default, flow-sensor pipes highlighted
    for u, v, name in G.edges(keys=True):
        x = [pos[u][0], pos[v][0]]
        y = [pos[u][1], pos[v][1]]
        if name in flow_sensor_pipes:
            ax.plot(x, y, color="tab:orange", linewidth=4, zorder=3, solid_capstyle="round")
        else:
            ax.plot(x, y, color="#bbbbbb", linewidth=0.8, zorder=1)

    # base junction nodes (not sensors, not the leak node)
    base_nodes = [n for n in junctions if n != leak_node and n not in pressure_sensors]
    ax.scatter([pos[n][0] for n in base_nodes], [pos[n][1] for n in base_nodes],
               s=18, color="#888888", zorder=2)

    # pressure sensor nodes
    ps_nodes = [n for n in pressure_sensors if n != leak_node]
    ax.scatter([pos[n][0] for n in ps_nodes], [pos[n][1] for n in ps_nodes],
               s=90, marker="s", color="tab:blue", edgecolors="black",
               linewidths=0.6, zorder=4)
    for n in ps_nodes:
        ax.annotate(n, xy=pos[n], xytext=(6, 6), textcoords="offset points",
                    fontsize=7, color="tab:blue", fontweight="bold")

    # true leak node
    lx, ly = pos[leak_node]
    ax.scatter([lx], [ly], s=380, marker="*", facecolor="none",
               edgecolors="red", linewidths=2.0, zorder=5)
    ax.scatter([lx], [ly], s=120, marker="*", color="red", zorder=6)
    ax.annotate(
        f"{leak_node} (leak)", xy=(lx, ly), xytext=(10, -14), textcoords="offset points",
        fontsize=9, fontweight="bold", color="red",
        bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="red", alpha=0.9),
        arrowprops=dict(arrowstyle="-", color="red", lw=0.7),
    )

    legend_handles = [
        Line2D([0], [0], color="tab:orange", lw=4, label=f"Flow sensor pipe ({', '.join(sorted(flow_sensor_pipes))})"),
        Line2D([0], [0], marker="s", color="w", markerfacecolor="tab:blue",
               markeredgecolor="black", markersize=9, label="Pressure sensor"),
        Line2D([0], [0], marker="*", color="w", markerfacecolor="red",
               markeredgecolor="red", markersize=14, label="Leak node"),
    ]
    ax.legend(handles=legend_handles, loc=LEGEND_LOC[key], fontsize=8, framealpha=0.9)

    ax.set_title(NETWORK_LABELS[key], fontsize=15, fontweight="bold")
    ax.set_aspect("equal")
    ax.axis("off")


fig, axes = plt.subplots(1, 2, figsize=(18, 9))
plot_network(axes[0], "network_5")  # Jilin
plot_network(axes[1], "network_2")  # Net3

fig.suptitle(
    "Network topology -- pressure sensors, flow sensor pipes & leak node",
    fontsize=16, fontweight="bold",
)

out_path = os.path.join(ROOT_DIR, "networks_sensors_leak_overview.png")
fig.savefig(out_path, dpi=200, bbox_inches="tight")
plt.close(fig)
print("Saved:", out_path)

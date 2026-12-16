import wntr
import pandas as pd
import numpy as np
import os
from config import *
from wntr.network.controls import Rule, ControlAction, SimTimeCondition, AndCondition
from wntr.network.elements import LinkStatus
import matplotlib.pyplot as plt
import time

"""
Initialize and run the water network simulations.

This module loads the selected network from `config.py`, runs a baseline
simulation without a leak, then applies a leak scenario with sensor noise.
It saves results to Excel and creates comparison plots for pressure and flow.
"""

wdn = wntr.network.WaterNetworkModel(selected_config["file"])
pressure_sensors = selected_config["pressure_sensors"]
flow_sensor = selected_config["flow_sensor"]
leak_node = selected_config["leak_node"]
sensor_noise = selected_config["sensor_noise"]

wdn.options.time.duration = nbr_hour*3600
wdn.options.time.hydraulic_timestep = time_step
wdn._options.time.report_timestep = time_step

# Run a baseline simulation without a leak in the network.
wntr.network.io.write_inpfile(wdn, 'network_sim.inp' )
sim = wntr.sim.EpanetSimulator(wdn)
result = sim.run_sim(
        save_hyd=False,
        use_hyd=False,
        version=2.2,
        convergence_error=True) 

pressure_measured = result.node['pressure'].loc[:,pressure_sensors]
flow_measured = result.link['flowrate'].loc[:,flow_sensor]
print("pressure :", pressure_measured)

epsilon = 1e-8

# flow_weights = [0.1, 1, 5, 8]
# 2026-09-28 (Hermione) : [5] -> [1], avec le passage de la fonction
# objectif en chi2 standardise (burst_problem.py) et error_flow_coef = 1
# (config.py). Les residus etant desormais en unites de sigma, pression et
# debit sont commensurables sans facteur d'echelle. Doit rester coherent
# avec error_flow_coef dans config.py.
#
# 2026-10-01 (Hermione) : [1] -> [5], retour a la formule d'objectif
# d'origine (burst_problem.py, chi2 abandonne faute de gain mesure -- voir
# claude/experiment_v7_ga_chi2_resultat.md). Doit rester coherent avec
# error_flow_coef dans config.py.
flow_weights = [5]

# 1. Ratio normalisé
# ratio1 = (flow_measured.std() / flow_measured.mean()).mean() / ((pressure_measured.std() / pressure_measured.mean()).mean() + epsilon)

# ratio2 = pressure_measured.values.mean() / flow_measured.values.mean()

# ratio3 = (
#     pressure_measured.std().mean() /
#     (flow_measured.std().mean() + epsilon)
# )


# # flow_weights.append(ratio1)
# # flow_weights.append(ratio2)
# flow_weights.append(ratio3)

# Create random sensor noise and add it to the measured data.

def add_noise(data, noise_mean, noise_std):
    """Return a noisy version of the input data using Gaussian noise."""
    noise = np.random.normal(noise_mean, noise_std, data.shape)
    return data + noise

pressure_measured_noisy = pd.DataFrame(index=pressure_measured.index, columns=pressure_measured.columns)
flow_measured_noisy = pd.DataFrame(index=flow_measured.index, columns=flow_measured.columns)

for col in pressure_measured.columns:
    noise = sensor_noise[col]
    pressure_measured_noisy[col] = add_noise(pressure_measured[col], noise["mean"], noise["std"])

for col in flow_measured.columns:
    noise = sensor_noise[col]
    flow_measured_noisy[col] = add_noise(flow_measured[col], noise["mean"], noise["std"])


# Calculate error statistics between noisy and original measurements.
def error(data_noisy, data_measured):
    std = (data_noisy - data_measured).std()
    bias = (data_noisy - data_measured).mean()
    return (std, bias)

error_pressure = {}
error_flow = {}

for col in pressure_measured.columns:
    error_pressure[col] = error(pressure_measured_noisy[col], pressure_measured[col])

for col in flow_measured.columns:
    error_flow[col] = error(flow_measured_noisy[col], flow_measured[col])

# ratio4 = (sum(error_pressure[s][0] for s in pressure_sensors)/len(error_pressure)) / \
#     (sum(error_flow[s][0] for s in flow_sensor)/len(error_flow))

# flow_weights.append(ratio4)

print (flow_weights)

# Apply bias correction to noisy measurements.
def correction(data, bias):
    return data - bias

# Add leak to the network
wdn = wntr.network.WaterNetworkModel("network_sim.inp")
leak = wdn.get_node(leak_node)

leak.emitter_coefficient = emitter_coefficient/1000
wdn.options.hydraulic.emitter_exponent = emitter_exponent

# Save the network with the leak
wntr.network.io.write_inpfile(wdn, 'temp_leak.inp', version=2.2)

start = time.perf_counter()
sim = wntr.sim.EpanetSimulator(wdn)
end = time.perf_counter()
print("Simulation time:", end - start)

# Run the network with leak and save result
leak_result = sim.run_sim( 
        save_hyd=False,
        use_hyd=False,
        version=2.2,
        convergence_error=True) 

pressure_measured_leak = leak_result.node['pressure'].loc[:,pressure_sensors]
flow_measured_leak = leak_result.link['flowrate'].loc[:,flow_sensor]

# Add sensor noise to the leak scenario measurements.
pressure_measured_leak_noise = pd.DataFrame(index=pressure_measured_leak.index, columns=pressure_measured_leak.columns)
flow_measured_leak_noise = pd.DataFrame(index=flow_measured_leak.index, columns=flow_measured_leak.columns)

for col in pressure_measured_leak.columns:
    noise = sensor_noise[col]
    pressure_measured_leak_noise[col] = add_noise(pressure_measured_leak[col], noise["mean"], noise["std"])

for col in flow_measured_leak.columns:
    noise = sensor_noise[col]
    flow_measured_leak_noise[col] = add_noise(flow_measured_leak[col], noise["mean"], noise["std"])


# Save the simulation result
# 2026-09-01: init.py runs (and writes here) as soon as it's imported --
# before main.py gets a chance to create the results/ folder itself (it
# normally only worked because results/ happened to already exist from a
# previous run). Create it here too so init.py doesn't crash with "Cannot
# save file into a non-existent directory" on a fresh checkout or right
# after something else (e.g. a scenario sweep script) has moved results/
# out of the way.
os.makedirs("results", exist_ok=True)
with pd.ExcelWriter("results/mesures.xlsx", engine="openpyxl") as writer:

    flow_measured_leak_noise.to_excel(writer, sheet_name="leak_flowrate_with_noise", index=True)
    pressure_measured_leak_noise.to_excel(writer, sheet_name="leak_pressure_with_noise", index=True)
    flow_measured_leak.to_excel(writer, sheet_name="leak_flow_without_noise", index=True)
    pressure_measured_leak.to_excel(writer, sheet_name="leak_pressure_without_noise", index=True)
    flow_measured_noisy.to_excel(writer, sheet_name="flowrate_with_noise", index=True)
    pressure_measured_noisy.to_excel(writer, sheet_name="pressure_with_noise", index=True)
    flow_measured.to_excel(writer, sheet_name="flowrate_without_noise", index=True)
    pressure_measured.to_excel(writer, sheet_name="pressure_without_noise", index=True)


# Correct noisy leak measurements using the previously estimated bias.
#
# 2026-09-03: briefly changed this to use the exact configured noise mean
# (sensor_noise[col]["mean"]) instead of estimating it from
# error_pressure/error_flow -- REVERTED per explicit direction. Reasoning
# for the revert: this simulation exists to mimic a real deployment,
# where the sensor's true bias is NOT known -- it has to be estimated
# from data, same as in the field. Reaching into config.py for the exact
# value is a shortcut that only works because we are the ones who wrote
# the simulation; it does not reflect what would be possible in reality,
# so it defeats the purpose of testing the pipeline under realistic
# uncertainty. Keep estimating bias (and std) from the noisy vs. true
# baseline comparison below, as originally written. Do not reintroduce
# this shortcut, here or for any other "known in the simulation but
# unknown in reality" parameter.
pressure_measured_leak_corrected = pd.DataFrame(index=pressure_measured_leak.index, columns=pressure_measured_leak.columns)
flow_measured_leak_corrected = pd.DataFrame(index=flow_measured_leak.index, columns=flow_measured_leak.columns)
for col in pressure_measured_leak_noise.columns:
    std, bias = error_pressure[col]
    pressure_measured_leak_corrected[col] = correction(pressure_measured_leak_noise[col], bias)

for col in flow_measured_leak_noise.columns:
    std, bias = error_flow[col]
    flow_measured_leak_corrected[col] = correction(flow_measured_leak_noise[col], bias)


# Plot comparison figures for pressure and flow with/without leak.
time_hours = pressure_measured.index

for col in pressure_measured.columns:
    fig, axes = plt.subplots(1, 2, figsize=(14,6))
    
    axes[0].plot(time_hours, pressure_measured_leak[col], label="Pressure with leak", linewidth=2)
    axes[0].plot(time_hours, pressure_measured[col], label="Pressure without leak", linestyle="--")
    axes[0].set_xlabel("Time (hours)") 
    axes[0].set_ylabel("Pressure (m)")
    axes[0].set_title(' Pressure sensor '+col)
    axes[0].legend()

    axes[1].plot(time_hours, pressure_measured_leak_noise[col], label="Pressure with leak + noise", linestyle="solid")
    axes[1].plot(time_hours, pressure_measured_noisy[col], label="Pressure without leak + noise", linestyle="--")
    axes[1].legend()
    axes[1].set_xlabel("Time (hours)") 
    axes[1].set_ylabel("Pressure (m)")
    axes[1].set_title(' Pressure sensor '+col)
    # plt.show()
    plt.tight_layout()
    plt.savefig(f'results/pressure_with_and_without_leak{col}_new4.png', dpi=300)

for col in flow_measured.columns:
    fig, axes = plt.subplots(1, 2, figsize=(14,6))
    axes[0].plot(time_hours, flow_measured_leak[col], label="Flow with leak", linewidth=2)
    axes[0].plot(time_hours, flow_measured[col], label="Flow without leak", linestyle="--")
    axes[0].set_xlabel("Time (hours)") 
    axes[0].set_ylabel("Flow (m3/s)")
    axes[0].set_title(' Flow sensor '+col)

    axes[0].legend()

    axes[1].plot(time_hours, flow_measured_leak_noise[col], label="Flow with leak + noise", linestyle="solid")
    axes[1].plot(time_hours, flow_measured_noisy[col], label="Flow without leak + noise", linestyle="-.")
    axes[1].set_xlabel("Time (hours)") 
    axes[1].set_ylabel("Flow (m3/s)")
    axes[1].legend()
    axes[1].set_title(' Flow sensor '+col)
    
    plt.tight_layout()
    plt.savefig(f'results/flow_with_and_without_leak{col}_new4.png', dpi=300)


leak_node_pressure_measured = result.node['pressure'].loc[:,leak_node]
leak_node_pressure_measured_leak = leak_result.node['pressure'].loc[:,leak_node]

leak_node_flow_measured = result.node['demand'].loc[:,leak_node]
leak_node_flow_measured_leak = leak_result.node['demand'].loc[:,leak_node]

fig, axes = plt.subplots(1, 2, figsize=(14,6))

axes[0].plot(time_hours, leak_node_pressure_measured_leak, label="Pressure with leak", linewidth=2)
axes[0].plot(time_hours, leak_node_pressure_measured, label="Pressure without leak", linestyle="--")
axes[0].set_xlabel("Time (hours)") 
axes[0].set_ylabel("Pressure (m)")
axes[0].set_title(' Pressure at node '+leak_node)
axes[0].legend()

axes[1].plot(time_hours, leak_node_flow_measured_leak, label="Flow with leak", linewidth="2")
axes[1].plot(time_hours, leak_node_flow_measured, label="Flow without leak", linestyle="--")
axes[1].legend()
axes[1].set_xlabel("Time (hours)") 
axes[1].set_ylabel("Flow (m3)")
axes[1].set_title(' Flow at node '+leak_node)

plt.tight_layout()
plt.savefig(f'results/pressure_flow_leak_node{leak_node}_new4.png', dpi=300)



# node_list = wdn.node_name_list
# # node_list.remove('River')
# # node_list.remove('Lake')
# # node_list.remove('1')
# # node_list.remove('2')
# # node_list.remove('3')
# node_list.remove('RNF1')
# def plot_wdn_with_annotations(wdn,
#                               leak_node,
#                               sensor_nodes,
#                               test_nodes,
#                               figsize=(10,8),
#                               title="WDN — leak + sensors + test nodes",
#                               savepath=None):
    
#     fig, ax = plt.subplots(figsize=figsize)
#     ax.set_title(title)

#     node_coords = {}
#     for node_name, node in wdn.nodes():
#         try:
#             x, y = node.coordinates
#             node_coords[node_name] = (float(x), float(y))
#         except:
#             pass

#     if len(node_coords) == 0:
#         raise ValueError("Aucune coordonnée trouvée dans wdn. Vérifiez que vos nœuds ont .coordinates")

#     for link_name, link in wdn.links():
#         try:
#             u = link.start_node_name
#             v = link.end_node_name
#             if u in node_coords and v in node_coords:
#                 x = [node_coords[u][0], node_coords[v][0]]
#                 y = [node_coords[u][1], node_coords[v][1]]
#                 ax.plot(x, y, color="lightgray", linewidth=1, zorder=1)
#         except:
#             pass

#     tx = [node_coords[n][0] for n in test_nodes]
#     ty = [node_coords[n][1] for n in test_nodes]
#     ax.scatter(tx, ty, color="lightgray", s=50, marker='o', edgecolor="black", zorder=2)

#     sx = [node_coords[n][0] for n in sensor_nodes]
#     sy = [node_coords[n][1] for n in sensor_nodes]
#     ax.scatter(sx, sy, color="blue", s=110, marker='s', edgecolor="black", zorder=3)

#     lx, ly = node_coords[leak_node]
#     ax.scatter([lx], [ly], color="red", s=100, marker="*", edgecolor="black", linewidth=0.8, zorder=10)

#     # ---- 6. Labels ----
#     # for n in sensor_nodes:
#     #     x, y = node_coords[n]
#     #     ax.text(x-1, y-1, n, fontsize=9)

#     # for n in test_nodes:
#     #     x, y = node_coords[n]
#     #     ax.text(x+0.5, y+0.5, n, fontsize=9)

#     # x, y = node_coords[leak_node]
#     # ax.text(x+0.5, y+0.5, leak_node, fontsize=10, fontweight="bold")

#     ax.set_aspect("equal")
#     ax.set_xlabel("X")
#     ax.set_ylabel("Y")
#     plt.tight_layout()

#     if savepath:
#         plt.savefig(savepath, dpi=300)

#     plt.show()
# leak = leak_node
# sensors = pressure_sensors
# # tests = ['113','157', '269', '185', '149', '229']


# plot_wdn_with_annotations(wdn, leak, sensors, node_list, savepath="wdn_map.png")


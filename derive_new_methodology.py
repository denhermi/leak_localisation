"""
Derive the new leak-flow (2% / 10% of total nominal flow) and sensor-noise
(1% / 3% of each sensor's own true baseline mean) parameters requested by
Hermione on 2026-09-06.

Methodology (same rigor as the earlier 1%/3% Yang-et-al-based derivation):
  - "Total nominal flow" of a WDN = mean over 24h of the sum of demand at
    every junction (no leak), in L/s. Recomputed fresh here (not reused
    from memory) to be verifiable.
  - "Sensor baseline mean" = mean over 24h of that sensor's own true
    reading (no leak, no noise), in wntr's native SI units (m for
    pressure, m3/s for flow) -- same units add_noise() operates on in
    init.py, to avoid the historical units bug.
  - Leak coefficient C for each (network, leak_size) is back-solved by
    bisection against a REAL EPANET simulation with the leak applied
    (not a static formula), holding the emitter exponent at
    config.emitter_exponent (0.9), so that:
        mean(leak_node demand WITH leak - leak_node demand WITHOUT leak)
        ------------------------------------------------------------
                       total nominal flow
    equals the target percentage (2% small / 10% big).
  - Sensor noise std = pct * sensor_baseline_mean (pct = 1% small, 3% big).
    Noise mean (bias) is set to 0 for every sensor (generalizing what
    flow sensors already had), per the "biais nul par defaut" option
    discussed earlier -- documented explicitly, not silently assumed.

Writes a JSON file with everything needed to update config.py and build
the Excel deliverable.
"""
import json
import copy
import wntr
import numpy as np

import config as cfg

TARGETS = {"small": 0.02, "big": 0.10}
NOISE_PCT = {"sensor_noise_small": 0.01, "sensor_noise_high": 0.03}


def run_baseline(network_key):
    net = cfg.NETWORKS[network_key]
    wdn = wntr.network.WaterNetworkModel(net["file"])
    wdn.options.time.duration = cfg.nbr_hour * 3600
    wdn.options.time.hydraulic_timestep = cfg.time_step
    wdn.options.time.report_timestep = cfg.time_step
    sim = wntr.sim.EpanetSimulator(wdn)
    result = sim.run_sim(save_hyd=False, use_hyd=False, version=2.2, convergence_error=True)
    return wdn, result


def total_nominal_flow_lps(wdn, result, exclude_nodes):
    junctions = [n for n in wdn.junction_name_list if n not in exclude_nodes]
    demand = result.node["demand"].loc[:, junctions]
    total_series_m3s = demand.sum(axis=1)
    return float(total_series_m3s.mean()) * 1000.0  # L/s


def sensor_means(result, pressure_sensors, flow_sensor):
    means = {}
    for s in pressure_sensors:
        means[s] = {"type": "pressure", "mean_native": float(result.node["pressure"].loc[:, s].mean())}
    for s in flow_sensor:
        means[s] = {"type": "flow", "mean_native": float(result.link["flowrate"].loc[:, s].mean())}
    return means


def leak_flow_lps(network_key, coef, exponent):
    net = cfg.NETWORKS[network_key]
    wdn = wntr.network.WaterNetworkModel(net["file"])
    wdn.options.time.duration = cfg.nbr_hour * 3600
    wdn.options.time.hydraulic_timestep = cfg.time_step
    wdn.options.time.report_timestep = cfg.time_step
    leak = wdn.get_node(net["leak_node"])
    leak.emitter_coefficient = coef / 1000.0
    wdn.options.hydraulic.emitter_exponent = exponent
    sim = wntr.sim.EpanetSimulator(wdn)
    result = sim.run_sim(save_hyd=False, use_hyd=False, version=2.2, convergence_error=True)
    leak_demand = result.node["demand"].loc[:, net["leak_node"]]
    return float(leak_demand.mean()) * 1000.0, result  # L/s


def bisect_coef(network_key, target_extra_lps, exponent, lo, hi, baseline_leak_node_lps, tol_rel=0.002, max_iter=40):
    # baseline_leak_node_lps: leak_node's own normal demand with NO leak (L/s)
    # We want (leak_flow_with_leak - baseline_leak_node_lps) == target_extra_lps
    def f(c):
        total_lps, _ = leak_flow_lps(network_key, c, exponent)
        extra = total_lps - baseline_leak_node_lps
        return extra

    flo = f(lo)
    fhi = f(hi)
    tries = 0
    while fhi < target_extra_lps and tries < 10:
        hi *= 2
        fhi = f(hi)
        tries += 1

    for i in range(max_iter):
        mid = (lo + hi) / 2
        fmid = f(mid)
        rel_err = abs(fmid - target_extra_lps) / target_extra_lps
        if rel_err < tol_rel:
            return mid, fmid, i + 1
        if fmid < target_extra_lps:
            lo = mid
        else:
            hi = mid
    return mid, fmid, max_iter


def main():
    out = {"networks": {}}

    for network_key in ["network_5", "network_2"]:
        net = cfg.NETWORKS[network_key]
        wdn, result = run_baseline(network_key)
        total_lps = total_nominal_flow_lps(wdn, result, net["exclude_nodes"])
        means = sensor_means(result, net["pressure_sensors"], net["flow_sensor"])
        baseline_leak_node_lps = float(result.node["demand"].loc[:, net["leak_node"]].mean()) * 1000.0

        print(f"=== {network_key} ===")
        print(f"  total nominal flow: {total_lps:.6f} L/s")
        print(f"  leak_node ({net['leak_node']}) baseline demand: {baseline_leak_node_lps:.6f} L/s")
        for s, m in means.items():
            print(f"  sensor {s} ({m['type']}): mean = {m['mean_native']:.8f} native units")

        # search bracket per network (rede is tiny coefficients ~1e-4, Net3 ~0.1-1)
        if network_key == "network_5":
            lo, hi = 1e-6, 0.01
        else:
            lo, hi = 1e-4, 5.0

        leaks = {}
        for size, pct in TARGETS.items():
            target_extra_lps = pct * total_lps
            coef, realized_extra, n_iter = bisect_coef(
                network_key, target_extra_lps, cfg.emitter_exponent, lo, hi, baseline_leak_node_lps
            )
            realized_pct = realized_extra / total_lps
            print(f"  [{size}] target={pct*100:.1f}% ({target_extra_lps:.6f} L/s) "
                  f"-> coef={coef:.8g}, realized_extra={realized_extra:.6f} L/s "
                  f"({realized_pct*100:.4f}%), iters={n_iter}")
            leaks[size] = {
                "target_pct": pct,
                "target_extra_lps": target_extra_lps,
                "coef": coef,
                "realized_extra_lps": realized_extra,
                "realized_pct": realized_pct,
                "exponent": cfg.emitter_exponent,
                "iters": n_iter,
            }

        noise = {}
        for noise_key, pct in NOISE_PCT.items():
            noise[noise_key] = {}
            for s, m in means.items():
                std = pct * abs(m["mean_native"])
                noise[noise_key][s] = {"mean": 0.0, "std": std, "pct": pct, "sensor_type": m["type"],
                                        "baseline_mean_native": m["mean_native"]}

        out["networks"][network_key] = {
            "total_nominal_flow_lps": total_lps,
            "leak_node": net["leak_node"],
            "leak_node_baseline_lps": baseline_leak_node_lps,
            "sensor_means": means,
            "leaks": leaks,
            "noise": noise,
        }

    with open("new_methodology_2pct10pct.json", "w") as f:
        json.dump(out, f, indent=2)
    print("\nWrote new_methodology_2pct10pct.json")


if __name__ == "__main__":
    main()

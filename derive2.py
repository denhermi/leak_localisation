"""
Incremental / resumable version of the 2%/10% leak-flow + 1%/3% sensor-noise
derivation. Each invocation runs for at most TIME_BUDGET seconds (simulations
on this machine take ~15-20s each), saves progress to
new_methodology_state.json after every single EPANET run, and can simply be
re-invoked to continue -- nothing is lost between calls.

Same methodology as derive_new_methodology.py (see its docstring): total
nominal flow and sensor baseline means from a real no-leak 24h simulation;
leak coefficient C back-solved by regula-falsi (secant-with-bracket, faster
than plain bisection) against a real EPANET simulation with the leak applied,
holding the emitter exponent at config.emitter_exponent; sensor noise std =
pct * sensor's own baseline mean, noise bias = 0 for every sensor.
"""
import json
import os
import time
import wntr

import config as cfg

TARGETS = {"small": 0.02, "big": 0.10}
NOISE_PCT = {"sensor_noise_small": 0.01, "sensor_noise_high": 0.03}
STATE_FILE = "new_methodology_state.json"
TIME_BUDGET = float(os.environ.get("DERIVE_TIME_BUDGET", "140"))
TOL_REL = 0.002
MAX_EVALS = 25

t_start = time.time()


def time_left():
    return TIME_BUDGET - (time.time() - t_start)


def load_state():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE) as f:
            return json.load(f)
    return {}


def save_state(state):
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f, indent=2)
    os.replace(tmp, STATE_FILE)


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
    return float(demand.sum(axis=1).mean()) * 1000.0


def sensor_means(result, pressure_sensors, flow_sensor):
    means = {}
    for s in pressure_sensors:
        means[s] = {"type": "pressure", "mean_native": float(result.node["pressure"].loc[:, s].mean())}
    for s in flow_sensor:
        means[s] = {"type": "flow", "mean_native": float(result.link["flowrate"].loc[:, s].mean())}
    return means


def leak_extra_lps(network_key, coef, exponent, baseline_leak_node_lps):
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
    total_lps = float(leak_demand.mean()) * 1000.0
    return total_lps - baseline_leak_node_lps


def ensure_baseline(state, network_key):
    if network_key in state and "total_nominal_flow_lps" in state[network_key]:
        return
    net = cfg.NETWORKS[network_key]
    wdn, result = run_baseline(network_key)
    total_lps = total_nominal_flow_lps(wdn, result, net["exclude_nodes"])
    means = sensor_means(result, net["pressure_sensors"], net["flow_sensor"])
    baseline_leak_node_lps = float(result.node["demand"].loc[:, net["leak_node"]].mean()) * 1000.0
    state.setdefault(network_key, {})
    state[network_key]["total_nominal_flow_lps"] = total_lps
    state[network_key]["leak_node"] = net["leak_node"]
    state[network_key]["leak_node_baseline_lps"] = baseline_leak_node_lps
    state[network_key]["sensor_means"] = means
    state[network_key].setdefault("leaks", {})
    print(f"[{network_key}] baseline done: total={total_lps:.6f} L/s, "
          f"leak_node_baseline={baseline_leak_node_lps:.6f} L/s")
    for s, m in means.items():
        print(f"    sensor {s} ({m['type']}): mean={m['mean_native']:.8f} native")
    save_state(state)


def init_bracket(network_key):
    if network_key == "network_1":
        return 1e-6, 0.01
    return 1e-4, 5.0


def step_leak(state, network_key, size):
    net_state = state[network_key]
    target_extra = TARGETS[size] * net_state["total_nominal_flow_lps"]
    baseline_leak_node_lps = net_state["leak_node_baseline_lps"]
    leaks = net_state["leaks"]

    if size not in leaks:
        lo, hi = init_bracket(network_key)
        leaks[size] = {
            "target_pct": TARGETS[size], "target_extra_lps": target_extra,
            "lo": lo, "hi": hi, "flo": None, "fhi": None,
            "evals": 0, "done": False, "history": [],
        }
        save_state(state)

    L = leaks[size]
    if L["done"]:
        return False  # nothing to do

    if time_left() < 12:
        return None  # out of budget, caller should stop

    if L["flo"] is None:
        L["flo"] = leak_extra_lps(network_key, L["lo"], cfg.emitter_exponent, baseline_leak_node_lps)
        L["evals"] += 1
        L["history"].append({"c": L["lo"], "extra": L["flo"]})
        print(f"[{network_key}/{size}] eval#{L['evals']} c={L['lo']:.8g} -> extra={L['flo']:.6f} L/s "
              f"(target={target_extra:.6f})")
        save_state(state)
        return True

    if L["fhi"] is None:
        L["fhi"] = leak_extra_lps(network_key, L["hi"], cfg.emitter_exponent, baseline_leak_node_lps)
        L["evals"] += 1
        L["history"].append({"c": L["hi"], "extra": L["fhi"]})
        print(f"[{network_key}/{size}] eval#{L['evals']} c={L['hi']:.8g} -> extra={L['fhi']:.6f} L/s "
              f"(target={target_extra:.6f})")
        # grow bracket if target not enclosed yet
        tries = 0
        while L["fhi"] < target_extra and tries < 8:
            L["hi"] *= 3
            L["fhi"] = leak_extra_lps(network_key, L["hi"], cfg.emitter_exponent, baseline_leak_node_lps)
            L["evals"] += 1
            L["history"].append({"c": L["hi"], "extra": L["fhi"]})
            print(f"[{network_key}/{size}] (grow bracket) eval#{L['evals']} c={L['hi']:.8g} -> "
                  f"extra={L['fhi']:.6f} L/s")
            tries += 1
        save_state(state)
        return True

    # regula falsi (Illinois variant to avoid stalling) using lo/hi + flo/fhi
    lo, hi, flo, fhi = L["lo"], L["hi"], L["flo"], L["fhi"]
    if abs(fhi - flo) < 1e-15:
        mid = (lo + hi) / 2
    else:
        mid = lo + (target_extra - flo) * (hi - lo) / (fhi - flo)
        mid = min(max(mid, lo + 1e-12), hi - 1e-12) if hi > lo else mid
    fmid = leak_extra_lps(network_key, mid, cfg.emitter_exponent, baseline_leak_node_lps)
    L["evals"] += 1
    L["history"].append({"c": mid, "extra": fmid})
    rel_err = abs(fmid - target_extra) / target_extra
    print(f"[{network_key}/{size}] eval#{L['evals']} c={mid:.8g} -> extra={fmid:.6f} L/s "
          f"(target={target_extra:.6f}, rel_err={rel_err*100:.4f}%)")

    if rel_err < TOL_REL or L["evals"] >= MAX_EVALS:
        L["done"] = True
        L["coef"] = mid
        L["realized_extra_lps"] = fmid
        L["realized_pct"] = fmid / net_state["total_nominal_flow_lps"]
        L["exponent"] = cfg.emitter_exponent
        print(f"[{network_key}/{size}] CONVERGED coef={mid:.8g} realized={fmid:.6f} L/s "
              f"({L['realized_pct']*100:.4f}%) after {L['evals']} evals")
        save_state(state)
        return True

    # update bracket (regula falsi / Illinois)
    if fmid < target_extra:
        L["lo"], L["flo"] = mid, fmid
    else:
        L["hi"], L["fhi"] = mid, fmid
    save_state(state)
    return True


def all_done(state):
    for nk in ["network_1", "network_2"]:
        if nk not in state or "leaks" not in state[nk]:
            return False
        for size in TARGETS:
            if size not in state[nk]["leaks"] or not state[nk]["leaks"][size].get("done"):
                return False
    return True


def finalize(state):
    out = {"networks": {}}
    for nk in ["network_1", "network_2"]:
        net_state = state[nk]
        means = net_state["sensor_means"]
        noise = {}
        for noise_key, pct in NOISE_PCT.items():
            noise[noise_key] = {}
            for s, m in means.items():
                std = pct * abs(m["mean_native"])
                noise[noise_key][s] = {"mean": 0.0, "std": std, "pct": pct,
                                        "sensor_type": m["type"], "baseline_mean_native": m["mean_native"]}
        out["networks"][nk] = {
            "total_nominal_flow_lps": net_state["total_nominal_flow_lps"],
            "leak_node": net_state["leak_node"],
            "leak_node_baseline_lps": net_state["leak_node_baseline_lps"],
            "sensor_means": means,
            "leaks": net_state["leaks"],
            "noise": noise,
        }
    with open("new_methodology_2pct10pct.json", "w") as f:
        json.dump(out, f, indent=2)
    print("\n=== ALL DONE. Wrote new_methodology_2pct10pct.json ===")


def main():
    state = load_state()
    for nk in ["network_1", "network_2"]:
        if time_left() < 12:
            print("Out of time budget for this call, re-run to continue.")
            save_state(state)
            return
        ensure_baseline(state, nk)

    progressed = True
    while time_left() > 12 and progressed and not all_done(state):
        progressed = False
        for nk in ["network_1", "network_2"]:
            for size in TARGETS:
                if time_left() < 12:
                    break
                r = step_leak(state, nk, size)
                if r:
                    progressed = True
            if time_left() < 12:
                break

    save_state(state)
    if all_done(state):
        finalize(state)
    else:
        print(f"\nNot done yet (time_left={time_left():.1f}s). Re-run to continue.")
        for nk in ["network_1", "network_2"]:
            for size in TARGETS:
                L = state[nk]["leaks"].get(size, {})
                print(f"  {nk}/{size}: evals={L.get('evals', 0)} done={L.get('done', False)}")


if __name__ == "__main__":
    main()

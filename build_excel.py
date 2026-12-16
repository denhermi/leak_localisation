"""
Build the Excel deliverable requested by Hermione (2026-09-06): un fichier
montrant les valeurs de bruit, les valeurs de debit de fuite, et les
parametres C et E qui en resultent, pour la nouvelle methodologie
(fuites = 2%/10% du debit total nominal, bruit = 1%/3% de la moyenne
propre de chaque capteur).

Reads:
  - config.py directly (LEAK_COEFFICIENTS, NETWORKS -- the ACTIVE, already
    -updated values, including the bias kept unchanged per instruction).
  - new_methodology_2pct10pct.json (produced by derive2.py) for the
    derivation details: target %, total nominal flow, realized leak flow,
    realized %.

To (re)run from scratch (including regenerating the JSON yourself for
full traceability), run derive2.py first (see its own docstring / the run
instructions) -- it is resumable, just re-run it until it prints
"ALL DONE". Then run this script.

Output: results/nouvelle_methodologie_C_E_bruit.xlsx
"""
import json
import os
import pandas as pd

import config as cfg

with open("new_methodology_2pct10pct.json") as f:
    deriv = json.load(f)

leak_rows = []
noise_rows = []

for network_key in ["network_1", "network_2"]:
    net_cfg = cfg.NETWORKS[network_key]
    net_deriv = deriv["networks"][network_key]
    total_lps = net_deriv["total_nominal_flow_lps"]

    for size in ["small", "big"]:
        L = net_deriv["leaks"][size]
        coef_active = cfg.LEAK_COEFFICIENTS[network_key][size]
        leak_rows.append({
            "network": network_key,
            "leak_size": size,
            "target_pct": L["target_pct"] * 100,
            "total_nominal_flow_lps": total_lps,
            "target_extra_lps": L["target_extra_lps"],
            "coef_C_active_in_config": coef_active,
            "coef_C_derived": L["coef"],
            "exponent_E": L["exponent"],
            "realized_extra_lps": L["realized_extra_lps"],
            "realized_pct": L["realized_pct"] * 100,
            "n_evals_bisection": L["evals"],
        })

    for noise_key, pct_label in [("sensor_noise_small", "small (1%)"), ("sensor_noise_high", "high (3%)")]:
        cfg_noise = net_cfg[noise_key]
        deriv_noise = net_deriv["noise"][noise_key]
        for sensor, cfg_vals in cfg_noise.items():
            baseline_mean = deriv_noise[sensor]["baseline_mean_native"]
            sensor_type = deriv_noise[sensor]["sensor_type"]
            std_pct_of_mean = (cfg_vals["std"] / abs(baseline_mean) * 100) if baseline_mean else float("nan")
            noise_rows.append({
                "network": network_key,
                "sensor": sensor,
                "sensor_type": sensor_type,
                "noise_level": pct_label,
                "baseline_mean_native": baseline_mean,
                "noise_mean_bias_active_in_config": cfg_vals["mean"],
                "noise_std_active_in_config": cfg_vals["std"],
                "std_as_pct_of_baseline_mean": std_pct_of_mean,
            })

df_leaks = pd.DataFrame(leak_rows)
df_noise = pd.DataFrame(noise_rows)

os.makedirs("results", exist_ok=True)
out_path = "results/nouvelle_methodologie_C_E_bruit.xlsx"
with pd.ExcelWriter(out_path, engine="openpyxl") as writer:
    df_leaks.to_excel(writer, sheet_name="Debits_fuite_C_E", index=False)
    df_noise.to_excel(writer, sheet_name="Bruit_capteurs", index=False)

print(f"Wrote {out_path}")
print(df_leaks.to_string(index=False))
print()
print(df_noise.to_string(index=False))

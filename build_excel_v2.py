"""
Construit le livrable Excel demande par Hermione (2026-09-06) : un
fichier montrant les valeurs de bruit, les valeurs de debit de fuite, et
les parametres C et E qui en resultent -- version v2, alignee sur
compute_new_methodology.py (debit de fuite = %du debit de la ou des
SOURCES, pas de la somme des demandes de jonctions).

Lit :
  - config.py directement (LEAK_COEFFICIENTS, NETWORKS -- valeurs deja
    actives, biais/mean inchange).
  - new_methodology_v2.json (produit par compute_new_methodology.py) pour
    les details de calcul : debit source, cible %, debit realise, etc.

A lancer apres compute_new_methodology.py :
    python build_excel_v2.py
Sortie : results/nouvelle_methodologie_C_E_bruit_v2.xlsx"""
import json
import os
import pandas as pd

import config as cfg

with open("new_methodology_v2.json") as f:
    deriv = json.load(f)

leak_rows = []
noise_rows = []

for network_key in ["network_1", "network_2"]:
    net_cfg = cfg.NETWORKS[network_key]
    net_deriv = deriv[network_key]
    source_lps = net_deriv["source_flow_lps"]
    crosscheck_lps = net_deriv["junction_demand_total_lps_crosscheck"]

    for size in ["small", "big"]:
        L = net_deriv["leaks"][size]
        coef_active = cfg.LEAK_COEFFICIENTS[network_key][size]
        leak_rows.append({
            "network": network_key,
            "leak_size": size,
            "target_pct": L["target_pct"] * 100,
            "source_flow_lps": source_lps,
            "junction_demand_crosscheck_lps": crosscheck_lps,
            "reservoir_names": ", ".join(net_deriv["reservoir_names"]),
            "target_extra_lps": L["target_extra_lps"],
            "coef_C_active_in_config": coef_active,
            "coef_C_derived": L["coef"],
            "exponent_E": L["exponent"],
            "realized_extra_lps": L["realized_extra_lps"],
            "realized_pct": L["realized_pct"] * 100,
            "n_simulations": L["n_simulations"],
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
out_path = "results/nouvelle_methodologie_C_E_bruit_v2.xlsx"
with pd.ExcelWriter(out_path, engine="openpyxl") as writer:
    df_leaks.to_excel(writer, sheet_name="Debits_fuite_C_E", index=False)
    df_noise.to_excel(writer, sheet_name="Bruit_capteurs", index=False)

print(f"Wrote {out_path}")
print(df_leaks.to_string(index=False))
print()
print(df_noise.to_string(index=False))

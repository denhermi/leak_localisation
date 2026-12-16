# from config import emitter_coefficient, emitter_exponent
# from init import pd, np, wntr, error_flow, error_pressure, pressure_measured, flow_measured, add_noise, correction
# from init import pressure_measured_leak, pressure_measured_leak_corrected, pressure_measured_leak_noise
# from init import flow_measured_leak, flow_measured_leak_corrected, flow_measured_leak_noise, leak_result, leak_node
# import matplotlib.pyplot as plt
import os
import pandas as pd
import numpy as np
import wntr

run_output_dir = os.path.join("results", "temperature_sensitivity_24")

# Lire le fichier Excel
df = pd.read_excel('results/result_leak_24.xlsx', header=0)  # pas d'en-tête

# Reconstruire results
results = []
for _, row in df.iterrows():
    results.append([str(int(row[0])), float(row[1])])

# print(results)

# Ou en une ligne avec compréhension de liste
# results = [[row[0], float(row[1]), float(row[2]), float(row[3])] 
#            for _, row in df.iterrows()]

def _resolve_network_path():
    """Return the water network input path regardless of the current working directory."""
    candidates = [
        "network_sim.inp",
        os.path.join("results", "network_sim.inp"),
        os.path.join(os.path.dirname(__file__), "results", "network_sim.inp"),
    ]
    for candidate in candidates:
        if os.path.exists(candidate):
            return candidate
    raise FileNotFoundError("Could not find network_sim.inp in the expected locations.")

def _boltzmann_probabilities(errors, temperature):
    """Compute Boltzmann-type probabilities from a vector of objective errors."""
    if temperature <= 0:
        raise ValueError("Temperature must be strictly positive.")

    energies = np.asarray(errors, dtype=float)
    logits = -energies - np.max(energies)

    logits = logits / float(temperature)
    # logits = logits - np.max(logits)
    exp_logits = np.exp(logits)
    return exp_logits / exp_logits.sum()

def pourcentage_fuite(result, temperatures=(0.1, 1, 5, 10), run_label=None, run_output_dir=None):
    """Compute leak-node probabilities for several temperatures and export Excel/HTML outputs."""
    network_path = _resolve_network_path()
    if run_output_dir is None:
        base_output_dir = os.path.join("results", "temperature_sensitivity")
        run_output_dir = os.path.join(base_output_dir, run_label) if run_label else base_output_dir
    os.makedirs(run_output_dir, exist_ok=True)

    wdn = wntr.network.WaterNetworkModel(network_path)
    errors = np.array([r[1] for r in result], dtype=float)
    summary_rows = []

    excel_path = os.path.join(run_output_dir, "temperature_sensitivity_summary.xlsx")
    with pd.ExcelWriter(excel_path, engine="openpyxl") as writer:
        for temperature in temperatures:
            probs = _boltzmann_probabilities(errors, temperature)
            result_prob = [(str(int(r[0])), probs[i], r[1]) for i, r in enumerate(result)]
            result_map = {str(node_id): value for node_id, value, _ in result_prob}

            df = pd.DataFrame(
                {
                    "node": [node_id for node_id, _, _ in result_prob],
                    "objective": [objective for _, _, objective in result_prob],
                    "probability": [prob for _, prob, _ in result_prob],
                }
            )
            df = df.sort_values("probability", ascending=False).reset_index(drop=True)

            sheet_name = f"T_{str(temperature).replace('.', '_')}"
            df.to_excel(writer, sheet_name=sheet_name, index=False)

            temp_output_dir = os.path.join(run_output_dir, sheet_name)
            os.makedirs(temp_output_dir, exist_ok=True)
            df.to_excel(os.path.join(temp_output_dir, "result_prob_new_4.xlsx"), index=False)

            # metrics(
            #     input_excel=os.path.join(run_output_dir, "result_leak_new_4.xlsx"),
            #     output_excel=os.path.join(temp_output_dir, "metrics.xlsx"),
            # )

            html_path = os.path.join(temp_output_dir, f"Prob_leak_T_{str(temperature).replace('.', '_')}.html")
            wntr.graphics.plot_interactive_network(
                wdn,
                node_attribute=result_map,
                filename=html_path,
                auto_open=False,
            )

            # if temperature == 1:
            #     wntr.graphics.plot_interactive_network(
            #         wdn,
            #         node_attribute=result_map,
            #         filename="results/Prob_leak_new_4.html",
            #         auto_open=False,
            #     )

            best_row = df.iloc[0]
            summary_rows.append(
                {
                    "temperature": temperature,
                    "best_node": best_row["node"],
                    "best_probability": float(best_row["probability"]),
                    "best_objective": float(best_row["objective"]),
                    "excel_sheet": sheet_name,
                    "html_file": html_path,
                }
            )

    summary_df = pd.DataFrame(summary_rows)
    summary_df.to_excel(os.path.join(run_output_dir, "temperature_sensitivity_overview.xlsx"), index=False)

    return summary_df

pourcentage_fuite(results, run_label=f"flow_weight_S1", run_output_dir=run_output_dir)

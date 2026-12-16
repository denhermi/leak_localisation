"""
Display and result management utilities for burst localization.

This module creates comparison plots for pressure and flow measurements,
computes probabilities for candidate leak nodes, saves results to Excel,
and computes global metrics based on known leak parameters and localization.
"""

from config import emitter_coefficient, emitter_exponent
from init import pd, np, wntr, error_flow, error_pressure, pressure_measured, flow_measured, add_noise, correction
from init import pressure_measured_leak, pressure_measured_leak_corrected, pressure_measured_leak_noise
from init import flow_measured_leak, flow_measured_leak_corrected, flow_measured_leak_noise, leak_result, leak_node
import matplotlib.pyplot as plt
import os

def display_plot():

    time_hours = pressure_measured.index / 3600

    # Visualize real, noisy, and bias-corrected pressure and flow data.
    for col in pressure_measured.columns:
        fig, axes = plt.subplots(1, 2, figsize=(14,6))
        
        axes[0].plot(time_hours, pressure_measured[col], label="Pressure without leak", linewidth=2)
        axes[0].plot(time_hours, pressure_measured_leak[col], label="Pressure with leak", linewidth=2)
        axes[0].plot(time_hours, pressure_measured_leak_noise[col], label="Pressure with leak and noise", linestyle="--")
        axes[0].plot(time_hours, pressure_measured_leak_corrected[col], label="Pressure with leak and noise corrected", linestyle=":")
        axes[0].set_xlabel("Time (hours)") 
        axes[0].set_ylabel("Pressure (m)")
        axes[0].set_title(' Pressure sensor '+col)
        axes[0].legend()

        plt.tight_layout()
        plt.savefig(f'results/pressure_sensor{col}_new.png', dpi=300)

    for col in flow_measured.columns:
        fig, axes = plt.subplots(1, 2, figsize=(14,6))
        axes[0].plot(time_hours, flow_measured[col], label="Flow without leak", linewidth=2)
        axes[0].plot(time_hours, flow_measured_leak[col], label="Flow with leak", linewidth=2)
        axes[0].plot(time_hours, flow_measured_leak_noise[col], label="Flow with leak and noise", linestyle="--")
        axes[0].plot(time_hours, flow_measured_leak_corrected[col], label="Flow with leak and noise corrected", linestyle=":")
        axes[0].set_xlabel("Time (hours)") 
        axes[0].set_ylabel("Flow (m3/s)")
        axes[0].set_title(' Flow sensor '+col)

        axes[0].legend()

        plt.tight_layout()
        plt.savefig(f'results/flow_sensor{col}_new.png', dpi=300)

    # Visualize the leak node demand time series.
    leak_flow = leak_result.node['demand'].loc[:,leak_node]
    leak = pd.DataFrame(leak_flow)
    leak.to_excel("results/leak_flow.xlsx", index=False)
    plt.figure(figsize=(10,5))
    plt.plot(leak_flow.index/3600, leak_flow.values, label='Leak flow')
    plt.xlabel('Time (hours)')
    plt.ylabel('Leak flow (m³/s)')
    plt.title('Leak flow at node {}'.format(leak_node))
    plt.legend()
    plt.savefig(f'results/flow_leak_new.png', dpi=300)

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
            result_prob = [(r[0], probs[i], r[1]) for i, r in enumerate(result)]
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

            metrics(
                input_excel=os.path.join(run_output_dir, "result_leak_new_4.xlsx"),
                output_excel=os.path.join(temp_output_dir, "metrics.xlsx"),
            )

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


def saving_results(result, run_output_dir=None):
    """Save optimization results and sensor error summaries to Excel.

    Returns a DataFrame of sorted leak candidates and the rows with the
    optimization objective value.
    """
    if run_output_dir is None:
        run_output_dir = os.path.join("results", "temperature_sensitivity")
    os.makedirs(run_output_dir, exist_ok=True)

    data = [(node_id, error, emitter_coefficient, emitter_exponent) for node_id, error, emitter_coefficient, emitter_exponent in result]
    df = pd.DataFrame(data, columns=["Node", "Objective", "emitter_coefficient", "emitter_exponent"])
    df.sort_values('Objective', inplace= True)
    df.to_excel(os.path.join(run_output_dir, "result_leak_new_4.xlsx"), index=False)

    df2 = pd.DataFrame.from_dict(
        {**error_flow, **error_pressure},
        orient="index",
        columns=["Std", "Bias"]
    )

    df2.reset_index(inplace=True)
    df2.rename(columns={"index": "Sensor"}, inplace=True)
    df2.to_excel(os.path.join(run_output_dir, "result_sensor_new_4.xlsx"), index=False)

    error_min = [row for row in result if row[1] == min(r[1] for r in result)]

    return df, error_min

import pandas as pd
import numpy as np

default_input_excel = os.path.join("results", "result_leak_new_4.xlsx")
default_output_excel = os.path.join("results", "metrics.xlsx")

def leak_localisation_metrics(
        input_excel,
        output_excel,
        leak_node,
        emitter_coefficient,
        emitter_exponent,
        weight_location=0.5,
        weight_coef=0.25,
        weight_exp=0.25
    ):
    """Compute localization metrics from optimization results.

    The function reads the results Excel file, ranks candidate nodes, and
    computes scores for node localization and parameter estimation accuracy.
    """

    # converters={"Node": str}: without this, all-digit node IDs (e.g.
    # Net3's "269") get read back by pandas as int64, so "node == leak_node"
    # below (leak_node is always a string, from config.py) silently never
    # matches -- is_leak_node ends up False for every row, even the true
    # leak node. Fixed 2026-09-02 (ported from Code's display.py, which
    # already had this fix). Existing metrics.xlsx files for network_2
    # written before this fix have a wrong is_leak_node column -- everything
    # else in them (Rank, scores, etc. for any given node) is unaffected.
    df = pd.read_excel(input_excel, converters={"Node": str})

    # Sort candidates by objective value.
    df_sorted = df.sort_values("Objective").reset_index(drop=True)

    total_nodes = len(df_sorted)

    results = []

    for rank_index, row in df_sorted.iterrows():

        node = row["Node"]

        rank = rank_index + 1

        # localisation score
        MRR = 1 / rank

        normalized_rank_score = 1 - (rank - 1) / (total_nodes - 1)

        # found parameter estimates
        coef_pred = row["emitter_coefficient"]
        exp_pred = row["emitter_exponent"]

        # coefficient estimation errors
        coef_abs_error = abs(coef_pred - emitter_coefficient)
        coef_rmse = np.sqrt((coef_pred - emitter_coefficient)**2)
        coef_rel_error = coef_abs_error / abs(emitter_coefficient)

        # exponent estimation errors
        exp_abs_error = abs(exp_pred - emitter_exponent)
        exp_rmse = np.sqrt((exp_pred - emitter_exponent)**2)
        exp_rel_error = exp_abs_error / abs(emitter_exponent)

        # Leak Intensity parameter prediction scores
        coef_score = 1 - coef_rel_error
        exp_score = 1 - exp_rel_error

        parameter_score = (coef_score + exp_score) / 2

        # combined global score
        global_score = (
            weight_location * normalized_rank_score +
            weight_coef * coef_score +
            weight_exp * exp_score
        )

        results.append({

            "Node": node,

            "Objective": row["Objective"],

            "Rank": rank,

            "MRR": MRR,

            "normalized_rank_score": normalized_rank_score,

            "coef_pred": coef_pred,
            "coef_true": emitter_coefficient,

            "coef_abs_error": coef_abs_error,
            "coef_RMSE": coef_rmse,
            "coef_relative_error": coef_rel_error,
            "coef_score": coef_score,

            "exp_pred": exp_pred,
            "exp_true": emitter_exponent,

            "exp_abs_error": exp_abs_error,
            "exp_RMSE": exp_rmse,
            "exp_relative_error": exp_rel_error,
            "exp_score": exp_score,

            "parameter_score": parameter_score,

            "global_score": global_score,

            "is_leak_node": str(node) == str(leak_node)

        })

    results_df = pd.DataFrame(results)

    # Save computed metrics to an Excel file.
    results_df.to_excel(output_excel, index=False)

    return results_df

def metrics(input_excel=None, output_excel=None):
    """Generate localization metrics using the optimization result."""
    input_excel = input_excel or default_input_excel
    output_excel = output_excel or default_output_excel
    leak_localisation_metrics(input_excel, output_excel, leak_node, emitter_coefficient, emitter_exponent)


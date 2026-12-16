import os
from pathlib import Path
import numpy as np
import pandas as pd


# def shannon_entropy(p):
#     """Compute Shannon entropy for a probability vector."""
#     p = np.asarray(p, dtype=float).ravel()
#     p = np.clip(p, 1e-12, 1.0)
#     return -np.sum(p * np.log(p))

import numpy as np

def shannon_entropy(p, base=None):
    """
    Compute Shannon entropy for a probability vector.

    Parameters
    ----------
    p : array-like
        Probability vector (expected to sum to 1).
    base : float or None, optional
        Logarithm base. None (default) uses the natural logarithm
        (entropy in nats). Use base=2 for entropy in bits.

    Returns
    -------
    float
        Shannon entropy of p.
    """
    p = np.asarray(p, dtype=float).ravel()

    if not np.isclose(p.sum(), 1.0, atol=1e-6):
        raise ValueError(f"p must sum to 1 (got {p.sum():.6f})")

    p = np.clip(p, 1e-12, 1.0)

    entropy = -np.sum(p * np.log(p))
    if base is not None:
        entropy = entropy / np.log(base)

    return entropy

def _read_probability_dataframe(path):
    """Read a result file and return a dataframe with a normalized probability column."""
    df = pd.read_excel(path)
    for col in ["probability", "Probability", "prob", "Prob"]:
        if col in df.columns:
            return df[[col]].rename(columns={col: "probability"})
    raise ValueError(
        f"No probability column found in {path}. Available columns: {df.columns.tolist()}"
    )


def _parse_temperature_name(name):
    """Extract the temperature value from a subfolder name like T_0_1."""
    if not name.startswith("T_"):
        raise ValueError(f"Unexpected temperature folder name: {name}")
    return float(name[2:].replace("_", "."))


def evaluate_entropy_for_run(run_dir):
    """Evaluate entropy for each temperature folder inside a temperature_sensitivity run."""
    run_dir = Path(run_dir)
    if not run_dir.exists() or not run_dir.is_dir():
        raise FileNotFoundError(f"Run directory not found: {run_dir}")

    entropy_rows = []
    for temp_dir in sorted(run_dir.iterdir()):
        if not temp_dir.is_dir() or not temp_dir.name.startswith("T_"):
            continue

        probability_file = temp_dir / "result_prob_new_4.xlsx"
        if not probability_file.exists():
            excel_files = list(temp_dir.glob("*.xlsx"))
            probability_file = excel_files[0] if excel_files else None
        if probability_file is None or not Path(probability_file).exists():
            continue

        df = _read_probability_dataframe(probability_file)
        entropy_value = shannon_entropy(df["probability"].values)
        best_row = df.sort_values("probability", ascending=False).iloc[0]

        entropy_rows.append(
            {
                "run_folder": run_dir.name,
                "temperature": _parse_temperature_name(temp_dir.name),
                "entropy": float(entropy_value),
                "best_probability": float(best_row["probability"]),
                "objective_of_best": float(best_row.get("objective", np.nan)) if "objective" in best_row.index else np.nan,
                "candidate_count": int(len(df)),
                "source_file": str(probability_file.relative_to(run_dir)),
            }
        )

    if not entropy_rows:
        raise ValueError(f"No temperature result folders found in {run_dir}")

    summary_df = pd.DataFrame(entropy_rows)
    summary_df.sort_values(["temperature"], inplace=True)
    summary_path = run_dir / "entropy_summary.xlsx"
    summary_df.to_excel(summary_path, index=False)
    return summary_df


def evaluate_entropy_for_all_results(results_root="results"):
    """Evaluate entropy for all temperature sensitivity result directories under results_root."""
    results_root = Path(results_root)
    if not results_root.exists() or not results_root.is_dir():
        raise FileNotFoundError(f"Results root not found: {results_root}")

    all_rows = []
    for run_dir in sorted(results_root.iterdir()):
        if not run_dir.is_dir() or not run_dir.name.startswith("temperature_sensitivity"):
            continue
        try:
            run_df = evaluate_entropy_for_run(run_dir)
        except (FileNotFoundError, ValueError) as exc:
            print(f"Skipping {run_dir.name}: {exc}")
            continue

        all_rows.extend(run_df.to_dict(orient="records"))

    if not all_rows:
        raise ValueError("No entropy results were produced. Check the result folders and file structure.")

    all_df = pd.DataFrame(all_rows)
    all_df.sort_values(["run_folder", "temperature"], inplace=True)
    overview_path = results_root / "temperature_sensitivity_entropy_overview.xlsx"
    all_df.to_excel(overview_path, index=False)
    return all_df


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Compute Shannon entropy from temperature sensitivity probability results."
    )
    parser.add_argument(
        "--results-root",
        default="results",
        help="Root folder containing temperature_sensitivity result directories.",
    )
    parser.add_argument(
        "--run-folder",
        default=None,
        help="If set, evaluate only a single run folder under results_root.",
    )
    args = parser.parse_args()

    if args.run_folder:
        summary = evaluate_entropy_for_run(Path(args.results_root) / args.run_folder)
        print(summary)
    else:
        summary = evaluate_entropy_for_all_results(args.results_root)
        print(summary)

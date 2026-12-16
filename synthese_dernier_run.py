"""
Synthese scopee aux 40 runs du dernier sweep (lance a 21h38 le 2026-09-07,
termine a 06h36 le 2026-09-08) -- reutilise EXACTEMENT la meme logique
d'extraction que synthesize_results.py (import direct, aucune duplication
de code), mais restreinte a une liste EXPLICITE de 40 dossiers plutot qu'a
tout ce qui matche results_network_*_S* sur le disque.

Pourquoi une liste explicite et pas juste "tous les dossiers recents"
----------------------------------------------------------------------
En comparant le coef_true/exp_true REELLEMENT enregistre dans le
metrics.xlsx de chaque dossier existant (ce qui a ete utilise pour CE run
precis, pas ce qui est dans config.py maintenant) au (C,E) actuellement
actif dans config.py, il s'avere que les 66 dossiers results_* presents
sur le disque ne forment PAS un seul sweep homogene :

- 26 dossiers plus anciens (14h25 -> 21h10 le 2026-09-07) utilisent une
  configuration differente de l'actuelle. Sur ces 26, 16 (network_1
  S1/S2, network_2 S1, network_2 S2/rep1) ont un coefficient C different
  (avant que TARGET_PCTS["small"] passe de ~1% a 2% et que
  compute_new_methodology.py soit relance a 21h23-21h24 le 2026-09-07).
  Les 10 autres (network_1 S3/S4, 16h18->18h47) ont PAR COINCIDENCE le
  meme (C,E) que la config actuelle -- seul le "small" a change, pas le
  "big" -- mais viennent d'un sweep lance a un autre moment, avec
  d'autres graines CMA-ES : ce ne sont pas les memes runs que ceux dont
  tu parles.
- Les 40 dossiers listes dans FOLDER_WHITELIST ci-dessous (21h38 le
  2026-09-07 -> 06h36 le 2026-09-08), tous produits APRES ce dernier
  passage de compute_new_methodology.py, sont les seuls a former un
  sweep complet et homogene sous la config ACTUELLEMENT active -- c'est
  exactement "les 40 resultats que tu viens de lancer a partir de
  22h38" (les horodatages disque montrent 21h38, cf. note ci-dessous).

Le script verifie lui-meme, avant d'ecrire quoi que ce soit, que chacun
de ces 40 dossiers correspond bien au (C,E) actuellement dans config.py
-- si ce n'est plus le cas (par exemple si tu relances
compute_new_methodology.py entre-temps), il te le signale au lieu
d'ecrire une synthese silencieusement perimee.

Ne touche jamais a synthese_resultats.xlsx (le fichier existant, qui
melange les 66 dossiers sans distinction de config) -- ecrit uniquement
dans un nouveau fichier, synthese_dernier_run_40.xlsx.

A LANCER TOI-MEME :
    python synthese_dernier_run.py
"""
import os

import pandas as pd

import config
import synthesize_results as sr

FOLDER_WHITELIST = [
    "results_network_1_S1_rep1_v2",
    "results_network_1_S1_rep2_v2",
    "results_network_1_S1_rep3_v2",
    "results_network_1_S1_rep4_v2",
    "results_network_1_S1_rep5_v2",
    "results_network_1_S2_rep1_v2",
    "results_network_1_S2_rep2_v2",
    "results_network_1_S2_rep3_v2",
    "results_network_1_S2_rep4_v2",
    "results_network_1_S2_rep5_v2",
    "results_network_1_S3_rep1_v2",
    "results_network_1_S3_rep2_v2",
    "results_network_1_S3_rep3_v2",
    "results_network_1_S3_rep4_v2",
    "results_network_1_S3_rep5_v2",
    "results_network_1_S4_rep1_v2",
    "results_network_1_S4_rep2_v2",
    "results_network_1_S4_rep3_v2",
    "results_network_1_S4_rep4_v2",
    "results_network_1_S4_rep5_v2",
    "results_network_2_S1_rep1_v2",
    "results_network_2_S1_rep2_v2",
    "results_network_2_S1_rep3_v2",
    "results_network_2_S1_rep4_v2",
    "results_network_2_S1_rep5_v2",
    "results_network_2_S2_rep1_v2",
    "results_network_2_S2_rep2",
    "results_network_2_S2_rep3",
    "results_network_2_S2_rep4",
    "results_network_2_S2_rep5",
    "results_network_2_S3_rep1",
    "results_network_2_S3_rep2",
    "results_network_2_S3_rep3",
    "results_network_2_S3_rep4",
    "results_network_2_S3_rep5",
    "results_network_2_S4_rep1",
    "results_network_2_S4_rep2",
    "results_network_2_S4_rep3",
    "results_network_2_S4_rep4",
    "results_network_2_S4_rep5",
]
assert len(FOLDER_WHITELIST) == 40, f"Attendu 40 dossiers, la liste en contient {len(FOLDER_WHITELIST)}"

# S1/S2 = petite fuite, S3/S4 = grosse fuite (cf. run_scenarios_S1_S4_both_networks.py)
SIZE_OF_SCENARIO = {"S1": "small", "S2": "small", "S3": "big", "S4": "big"}


def main():
    graphs = sr.load_network_graphs()
    summaries = []
    problems = []

    for folder in FOLDER_WHITELIST:
        m = sr.FOLDER_RE.match(folder)
        if not m:
            raise RuntimeError(
                f"Le nom de dossier {folder!r} ne correspond pas au format attendu par "
                f"synthesize_results.FOLDER_RE -- verifier FOLDER_WHITELIST ci-dessus."
            )
        network, label, rep, version = m.group(1), m.group(2), m.group(3), m.group(4)
        rep = int(rep) if rep else None
        version = int(version) if version else 1

        if not os.path.isdir(folder):
            problems.append(f"{folder} : dossier introuvable sur le disque")
            continue

        summary = sr.summarize_folder(folder, network, label, rep, version, graphs)
        if summary is None:
            problems.append(f"{folder} : pas de metrics.xlsx dedans")
            continue
        summaries.append(summary)

    if problems:
        print("ATTENTION -- dossiers attendus mais introuvables ou incomplets :")
        for p in problems:
            print("  -", p)

    if len(summaries) != 40:
        print(f"\nATTENTION : seulement {len(summaries)}/40 runs recuperes (voir ci-dessus). "
              f"La synthese ci-dessous ne portera que sur ces {len(summaries)} runs.")

    summary_df = pd.DataFrame(summaries)

    # Verification finale : ces runs utilisent-ils encore le (C,E) actuellement
    # actif dans config.py ? (Si tu relances compute_new_methodology.py entre
    # deux lancements de ce script, la reponse deviendrait non -- ce controle
    # evite d'ecrire une synthese qui semble a jour mais ne l'est plus.)
    mismatches = []
    for _, row in summary_df.iterrows():
        expected_coef = config.LEAK_COEFFICIENTS[row["network"]][SIZE_OF_SCENARIO[row["scenario"]]]
        expected_exp = config.EMITTER_EXPONENTS[row["network"]]
        if abs(row["coef_true"] - expected_coef) > 1e-9 or abs(row["exp_true"] - expected_exp) > 1e-9:
            mismatches.append(
                f"{row['run_folder']} : coef_true={row['coef_true']:.8g} (attendu {expected_coef:.8g}), "
                f"exp_true={row['exp_true']} (attendu {expected_exp})"
            )
    if mismatches:
        print("\nATTENTION -- ces runs ne correspondent PLUS au (C,E) actuellement dans "
              "config.py (la synthese ci-dessous decrit quand meme fidelement CES runs, "
              "mais ils ne refletent plus la methodologie active) :")
        for m_ in mismatches:
            print("  -", m_)
    else:
        print("\nOK : les 40 runs utilisent tous le (C,E) actuellement actif dans config.py.")

    out_path = "synthese_dernier_run_40.xlsx"
    try:
        writer_ctx = pd.ExcelWriter(out_path, engine="openpyxl")
    except PermissionError:
        print(
            f"\nERREUR : impossible d'ecrire {out_path} -- il est probablement ouvert dans "
            f"Excel (ou un autre programme). Ferme-le et relance ce script.\n"
        )
        return

    with writer_ctx as writer:
        summary_df.to_excel(writer, sheet_name="Synthese", index=False)

        numeric_cols = [c for c in [
            "rank", "rank_pct", "objective", "Sp_normalized_rank_score",
            "Sc_coef_score", "Se_exp_score", "parameter_score",
            "global_score", "coef_relative_error", "exp_relative_error",
            "dist_km_top1_to_true",
        ] if c in summary_df.columns]

        rep_df = summary_df[summary_df["repetition"].notna()]
        if numeric_cols and not rep_df.empty:
            agg = (
                rep_df.groupby(["network", "scenario"])[numeric_cols]
                .agg(["mean", "std", "count"])
            )
            agg.columns = ["_".join(c) for c in agg.columns]
            agg = agg.reset_index()
            if "is_top1_correct" in rep_df.columns:
                rate = (
                    rep_df.groupby(["network", "scenario"])["is_top1_correct"]
                    .mean()
                    .rename("top1_success_rate")
                    .reset_index()
                )
                agg = agg.merge(rate, on=["network", "scenario"])
            if "is_top5_correct" in rep_df.columns:
                rate5 = (
                    rep_df.groupby(["network", "scenario"])["is_top5_correct"]
                    .mean()
                    .rename("top5_success_rate")
                    .reset_index()
                )
                agg = agg.merge(rate5, on=["network", "scenario"])
            agg.to_excel(writer, sheet_name="Synthese_agg", index=False)

    print(f"\nEcrit {out_path} ({len(summary_df)} runs sur les 40 attendus).")
    display_cols = ["network", "scenario", "repetition", "version", "rank",
                     "n_candidates", "rank_pct", "Sp_normalized_rank_score",
                     "Sc_coef_score", "Se_exp_score", "global_score",
                     "is_top1_correct", "is_top5_correct",
                     "dist_km_top1_to_true"]
    display_cols = [c for c in display_cols if c in summary_df.columns]
    print(summary_df[display_cols].to_string(index=False))


if __name__ == "__main__":
    main()

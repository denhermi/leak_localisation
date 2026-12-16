"""
Main entry point for burst localization optimization.

This script loads the simulated water network, excludes invalid nodes,
then evaluates a burst localization optimization problem for each
candidate node using CMA-ES. After optimization, results are saved and
visualized with the project display utilities.
"""

if __name__ == "__main__":
    from init import *
    from burst_problem import (
        BurstLocalizationProblem,
        shutdown_process_pool,
        cleanup_all_worker_temp_dirs,
        get_reliability_summary,
        reset_reliability_summary,
        snap_exponent_to_grid,
    )
    from pymoo.algorithms.soo.nonconvex.cmaes import CMAES
    from pymoo.algorithms.soo.nonconvex.ga import GA
    from pymoo.optimize import minimize
    import pandas as pd
    from pymoo.core.termination import Termination
    from display import *
    from parameter_estimation import estimer_parametres_candidat
    import time
    import os
    import json
    import math
    import numpy as np

    class FtolStagnationTermination(Termination):
        """Stop optimization when objective value stagnates.

        This termination criterion stops when the best objective value has not
        changed significantly over the last `n_last` generations, or when the
        maximum generation count is reached.
        """

        def __init__(self, tol=1e-6, n_last=20, n_max_gen=200):
            super().__init__()
            self.tol = tol
            self.n_last = n_last
            self.n_max_gen = n_max_gen
            self.f_hist = []
            # 2026-10-01: taille de population du dernier _update(), pour
            # detecter un restart IPOP-CMA-ES (voir note ci-dessous).
            self._last_pop_size = None

        def _update(self, algorithm):
            # Hard cap on generations.
            if algorithm.n_gen >= self.n_max_gen:
                return True

            # Need a best solution to check stagnation.
            if algorithm.opt is None or len(algorithm.opt) == 0:
                return False

            # 2026-10-01: algorithm.opt est recalcule a chaque generation comme
            # le meilleur de la population COURANTE (pymoo/core/algorithm.py,
            # filter_optimum(self.pop, ...)), pas un incumbent global cumule.
            # Or IPOP-CMA-ES redemarre avec une population agrandie
            # (incpopsize) et sigma reinitialise : f_hist melangeait donc,
            # a la frontiere d'un restart, des valeurs du restart precedent
            # (converge, sigma petit) et du nouveau (tout juste redemarre),
            # ce qui pouvait declencher un faux positif de stagnation avant
            # que le nouveau restart n'ait vraiment eu ses n_last=40
            # generations -- contrairement a l'intention decrite plus haut
            # dans main.py ("chaque restart a besoin de sa propre fenetre de
            # stagnation"), qui n'etait pas implementee. On detecte le
            # restart via le saut de taille de population (algorithm.pop est
            # reconstruit chaque generation a la taille courante, cf.
            # CMAES._infill) et on repart d'une fenetre vide.
            pop_size = len(algorithm.pop)
            if self._last_pop_size is not None and pop_size != self._last_pop_size:
                self.f_hist = []
            self._last_pop_size = pop_size

            F = algorithm.opt.get("F")
            f_val = float(F.min())
            self.f_hist.append(f_val)

            # Wait until we have enough history.
            if len(self.f_hist) < self.n_last:
                return False

            recent = self.f_hist[-self.n_last:]
            return (max(recent) - min(recent)) <= self.tol

    # flow_weights = [5]
    sensitivity_dir = os.path.join("results", "sensitivity_analysis")
    os.makedirs(sensitivity_dir, exist_ok=True)
    sensitivity_frames = []

    # 2026-09-01: everything below uses the worker-process pool (indirectly,
    # via BurstLocalizationProblem -> evaluate_population_parallel). Wrapped
    # in try/finally so shutdown_process_pool() always runs, even if a
    # node's optimization raises partway through -- otherwise the worker
    # processes it started could keep running after this script exits.
    try:
        for flow_weight in flow_weights:
          results = []
          result_rows = []
          # 2026-09-01: running totals of candidate-evaluation reliability
          # across every node in this flow_weight (ported from
          # Code/main.py) -- see burst_problem.py's get_reliability_summary
          # / reset_reliability_summary and its 2026-09-01 module docstring
          # note on the (Error 307) "cannot read hydraulics file" race this
          # is meant to catch and retry rather than silently penalize.
          run_reliability_totals = {
              "success_first_try": 0,
              "success_after_retry": 0,
              "penalty_transient_exhausted": 0,
              "penalty_non_transient": 0,
          }
          # Load the baseline simulated network and build the candidate node list.
          wdn = wntr.network.WaterNetworkModel("network_sim.inp")
          node_list = wdn.node_name_list

          exclude_nodes = selected_config["exclude_nodes"]

          # Remove excluded nodes from the candidate list.
          for node in exclude_nodes:
              if node in node_list:
                  node_list.remove(node)

          # node_list = ["105", "139", "159", "191", "269", "183", "205", "215"]
          # node_list = ["N25", "N18", "N40", "N7" ]

          # Run optimization for the current candidate node.
          for node in node_list:
              # 2026-09-01: zero the reliability counters before this
              # node's optimization so get_reliability_summary() right
              # after minimize() reflects ONLY this node's candidates, not
              # a running total carried over from earlier nodes.
              reset_reliability_summary()

              start = time.perf_counter()
              problem = BurstLocalizationProblem(
                  wdn,
                  node=node,
                  pressure_sensor=pressure_sensors,
                  flow_sensor=flow_sensor,
                  measured_pressure=pressure_measured_leak_corrected,
                  measured_flow=flow_measured_leak_corrected,
                  error_pressure=error_pressure,
                  error_flow=error_flow,
                  flow_weight=flow_weight,
              )
              # 2026-09-01: switched from the single-population baseline to
              # IPOP-CMA-ES (restarts=2, incpopsize=2, restart_from_best=True).
              # This is the exact configuration validated in
              # compare_cmaes_strategies.py's "restart_ipop" branch across 6
              # independent comparison runs on node 269 (S2 scenario): lowest
              # collapse rate (17% vs baseline's 33%), best parameter recovery
              # when it doesn't collapse (mean_exp=0.868 vs baseline's 0.689,
              # mean_parameter_score=0.643 vs 0.174), and much faster
              # (~9.9s vs ~168s mean wall time). n_last/n_max_gen are widened
              # accordingly since each restart needs its own stagnation window.
              # ---------------------------------------------------------------
              # 2026-09-28 (Hermione) : RETOUR A LA CONFIGURATION v1 decrite
              # juste au-dessus (IPOP-CMA-ES, sigma au defaut pymoo = 0.1,
              # termination tol=1e-3 / n_last=40 / n_max_gen=600), apres quatre
              # variantes testees en septembre. Motif : une mesure, pas une
              # preference.
              #
              # Rangs du vrai noeud sur Rede / S1 (44 noeuds candidats, mediane
              # sur les repetitions ; un classement aleatoire donnerait 22.5) :
              #   v1  CETTE config (IPOP, sigma 0.1)   rang 10.0  (5 rep)
              #       Se 0.958 | Sc  0.764 | global 0.827   <-- meilleure partout
              #   v2  sigma=0.25 + restarts            rangs 34, 28 (2 rep connues)
              #   v3  sigma=0.25 sans restarts         rang 29.0  (3 rep)
              #       Se 0.951 | Sc  0.805 | global 0.520
              #   v4  GA seul                          rang 13.0  (5 rep)
              #       Se 0.640 | Sc -0.472 | global 0.527
              #   v5  hybride GA -> CMA-ES (polissage) rang 34.5  (4 rep)
              #       Se 0.802 | Sc  0.055 | global 0.347
              #
              # L'hybride s'est revele PIRE QUE LE HASARD sur la localisation :
              # rangs 29, 37, 37, 32 sur 4 repetitions, tous dans la moitie
              # basse (p=0.0175 contre un classement aleatoire ; p=0.0097 contre
              # cette config-ci). Sweep arrete apres 4 runs -- experiment_v5 est
              # conserve, c'est un resultat et non un echec a effacer.
              #
              # INTERPRETATION : plus un optimiseur minimise BIEN cet objectif,
              # plus la localisation se degrade (v1 minimise le moins, en restant
              # pres de l'initialisation pymoo au centre de la boite E=1.0 ->
              # rang 10 ; GA explore large -> 13 ; l'hybride minimise le mieux ->
              # 34.5). Le facteur limitant est donc la FONCTION OBJECTIF, pas la
              # recherche. Coherent avec profil_E.py : le profil J(E) de
              # l'objectif actuel est monotone croissant, son minimum est sur la
              # borne E=0.5, loin de la vraie valeur 0.9 -- et la bonne
              # estimation de E par v1 est donc un artefact d'initialisation,
              # pas une identification. Voir dans le projet :
              # claude/diagnostic_fonction_objectif_ponderation.md et
              # claude/separabilite_noeuds_limite_information.md.
              #
              # PROCHAINE ETAPE PREVUE, en un changement SEPARE de celui-ci pour
              # que les deux effets restent attribuables : corriger la fonction
              # objectif dans burst_problem.py (chi2 standardise -- residus/sigma
              # au carre, somme sur les capteurs, sans la remultiplication par
              # sigma qui annule la normalisation).
              #
              # Etats conserves et restaurables tels quels :
              #   main_backup_2026-09-28_hybride_ga_cmaes.py         hybride (v5)
              #   main_backup_2026-09-28_avant_hybride_ga_cmaes.py   GA seul (v4)
              #   main_backup_2026-09-21_avant_ga.py                 sigma=0.25 sans rst (v3)
              #   main_backup_2026-09-14_avant_config_code_exacte.py sigma=0.25 + rst (v2)
              #   main_backup_2026-09-13_avant_sigma_0.25.py         CETTE config (v1)
              # ---------------------------------------------------------------
              # ---------------------------------------------------------------
              # 2026-09-28 (Hermione, plus tard dans la journee) : GA remis en
              # place, AVEC l'objectif chi2 desormais corrige dans
              # burst_problem.py. But : remplir la case manquante du plan
              # d'experiences.
              #
              #                     | ancien objectif (L1, mal normalise) | objectif chi2
              #   IPOP-CMA-ES       | experiment_v1  rang med 10.0        | experiment_v6
              #   sigma=0.25 -rst   | experiment_v3  rang med 29.0        | --
              #   GA seul           | experiment_v4  rang med 13.0        | <-- CETTE CONFIG
              #   hybride GA->CMAES | experiment_v5  rang med 34.5        | --
              #   (rangs sur Rede/S1, 44 noeuds candidats)
              #
              # Pourquoi cette case precisement : experiment_v6 (chi2 +
              # IPOP-CMA-ES) a confirme que le chi2 repare l'estimation des
              # parametres -- E estime a 0.84 / 0.83 pour E_vrai = 0.9, Se 0.937 /
              # 0.924, et PLUS AUCUN noeud colle a la borne 0.5 (contre 70 % des
              # noeuds sous 0.6 avec GA sur l'ancien objectif). Mais la
              # localisation y etait mauvaise (rangs 38 et 28 sur 44, n=1 par
              # cellule seulement). Or c'est GA qui localisait le mieux sur
              # l'ancien objectif. La combinaison chi2 + GA n'avait jamais ete
              # testee : c'est elle qui decide si un schema en deux temps
              # (GA pour la localisation, puis estimation des parametres sur une
              # liste courte de candidats) tient de bout en bout avec un critere
              # statistiquement defendable.
              #
              # Reglages GA IDENTIQUES a ceux d'experiment_v4 (tol=1e-10,
              # n_last=30, n_max_gen=450, pop_size=n_processes, defauts pymoo
              # pour SBX/PM/tournoi) : la SEULE difference avec v4 est la
              # fonction objectif. Comparaison propre.
              #
              # Note : avec tol=1e-10 le critere de stagnation ne declenche
              # quasiment jamais, les runs vont donc au plafond n_max_gen=450 --
              # c'etait deja le cas dans v4, on le conserve pour comparabilite.
              #
              # Etat d'avant ce changement : main_backup_2026-09-28_v1_avec_chi2.py
              # (config v1 IPOP-CMA-ES + objectif chi2, celle d'experiment_v6).
              # changement ce 06/10/2026, tol=1e-10, n_last=30, n_max_gen=600
              # ---------------------------------------------------------------
              termination = FtolStagnationTermination(tol=1e-10, n_last=30, n_max_gen=200) #tol=1e-3, n_last=40, n_max_gen=600)
              # 2026-10-04 : x0 fixe explicitement, decouple du centre de la
              # boite. Sans ca, CMAES demarre par defaut au centre de
              # [xl, xu] -- qui valait C=0.75 avec les anciennes bornes
              # lineaires [0, 1.5], mais vaut C=10**((-4+log10(1.5))/2)
              # =~ 0.0122 avec les nouvelles bornes en log10(C) (voir
              # burst_problem.py, note 2026-10-04 au-dessus de
              # BurstLocalizationProblem) : le plancher LOG10_C_MIN=-4,
              # choisi seulement pour permettre d'exprimer "quasiment pas de
              # fuite", ecrase le milieu de la boite tres loin des vraies
              # valeurs de C (toutes entre 0.045 et 2.1 selon E, cf.
              # diagnostic_identifiabilite_batch.py), et experiment_v17 a
              # demarre 60x plus bas que tous les runs precedents -- resultats
              # nettement degrades par rapport a v15/v16, pas un hasard de
              # seed. x0 restaure explicitement le point de depart historique
              # (C=0.75, E=1.0, soit log10(0.75) en coordonnee de recherche)
              # independamment du choix de plancher.
              x0 = np.array([math.log10(0.75), 1.0])
              algorithm = CMAES(
                  pop_size=n_processes,
                  x0=x0,
                #   restarts=2,
                #   incpopsize=2,
                #   restart_from_best=True,
              )


              res = minimize(problem, algorithm, termination, seed=2, verbose=True)

              end = time.perf_counter()
              print("Optimization time:", end - start)
              # 2026-10-04: res.X[0] is log10(emitter_coefficient) in search
              # space (see burst_problem.py's 2026-10-04 note above
              # BurstLocalizationProblem) -- converted back to the real
              # coefficient right here, the one place this pipeline reads
              # res.X, so every downstream consumer (results_rows below,
              # display.py's leak_localisation_metrics, Sc_coef_score, etc.)
              # keeps seeing the physical coefficient exactly as before.
              emitter_coefficient_estimated = float(10.0 ** res.X[0])
              # Snapped the same way as every candidate was before simulation
              # (see burst_problem.py's snap_exponent_to_grid / E_GRID_STEP)
              # so the reported exponent matches the value actually simulated.
              emitter_exponent_estimated = float(snap_exponent_to_grid(res.X[1]))
              print(node, f'[{emitter_coefficient_estimated}, {emitter_exponent_estimated}]')

              # 2026-09-01: one concise line per node reporting how many of
              # this node's candidate evaluations needed a retry or ended
              # up penalized -- see burst_problem.py's get_reliability_summary.
              node_reliability = get_reliability_summary()
              n_candidates_evaluated = sum(node_reliability.values())
              n_penalized = (
                  node_reliability["penalty_transient_exhausted"]
                  + node_reliability["penalty_non_transient"]
              )
              if n_candidates_evaluated:
                  print(
                      f"  reliability for node {node}: "
                      f"{n_penalized}/{n_candidates_evaluated} candidates "
                      f"penalized ({100 * n_penalized / n_candidates_evaluated:.1f}%), "
                      f"{node_reliability['success_after_retry']} needed a retry"
                  )
              for key in run_reliability_totals:
                  run_reliability_totals[key] += node_reliability[key]

              results.append([node, float(res.F[0]), emitter_coefficient_estimated, emitter_exponent_estimated])
              result_rows.append(
                  {
                      "Node": node,
                      "Objective": float(res.F[0]),
                      "emitter_coefficient": emitter_coefficient_estimated,
                      "emitter_exponent": emitter_exponent_estimated,
                      "flow_weight": float(flow_weight),
                  }
              )

          df = pd.DataFrame(result_rows)
          df.sort_values("Objective", inplace=True)
          df.to_excel(
              os.path.join(sensitivity_dir, f"results_flow_weight_{flow_weight}.xlsx"),
              index=False,
          )

          # 2026-10-04: passe 2, separee de la localisation -- estime (C, E)
          # sur le SEUL noeud le mieux classe, avec un budget dedie (profil
          # de vraisemblance en E, C resolu par Brent a chaque E -- voir
          # parameter_estimation.py). Le CMA-ES ci-dessus sert a CLASSER les
          # noeuds, pas a estimer C/E precisement : les deux objectifs
          # tirent dans des directions opposees sur le meme budget (voir le
          # commentaire du 2026-09-28 plus haut : "plus un optimiseur
          # minimise bien cet objectif, plus la localisation se degrade",
          # confirme a nouveau sur experiment_v18 apres le passage de C en
          # log10 : meilleure minimisation, rang degrade sur network_2/S1).
          # N'utilise JAMAIS C_vrai/E_vrai/LEAK_COEFFICIENTS : le C de
          # depart est celui trouve par CE MEME CMA-ES pour ce noeud --
          # deployable sur un cas reel, pas seulement en validation
          # synthetique. E_vrai/C_vrai ne sont lus qu'APRES, pour le rapport
          # de validation (ce run etant synthetique) -- jamais pour le calcul.
          top = df.iloc[0]
          top_node = str(top["Node"])
          print(f"\nPasse 2 (estimation C/E, noeud retenu {top_node}, "
                f"sans verite terrain, depart C={top['emitter_coefficient']:.6g}) :")
          capteurs_p_estim = [str(s) for s in pressure_sensors]
          capteurs_f_estim = [str(s) for s in flow_sensor]
          sigma_estim = {s: error_pressure[s][0] for s in capteurs_p_estim}
          sigma_estim.update({s: error_flow[s][0] for s in capteurs_f_estim})
          df_profil_top, resume_top = estimer_parametres_candidat(
              os.path.abspath("network_sim.inp"), top_node,
              float(top["emitter_coefficient"]),
              pressure_measured_leak_corrected[capteurs_p_estim],
              flow_measured_leak_corrected[capteurs_f_estim],
              sigma_estim, capteurs_p_estim, capteurs_f_estim,
          )
          # Verite terrain -- disponible ici uniquement parce que ce run est
          # synthetique (sweep de validation) ; sert au rapport, jamais a
          # l'estimation ci-dessus.
          vrai_noeud = str(selected_config["leak_node"])
          resume_top.update(dict(
              est_vrai_noeud=(top_node == vrai_noeud),
              vrai_noeud=vrai_noeud,
              E_vrai=emitter_exponent,
              C_vrai=emitter_coefficient,
          ))
          ic = ("non atteint dans [0.5, 1.5]" if resume_top["IC_E_bas"] is None
                or resume_top["IC_E_haut"] is None else
                f"[{resume_top['IC_E_bas']:.3f}, {resume_top['IC_E_haut']:.3f}]")
          print(f"  => noeud retenu {top_node} (vrai noeud : {vrai_noeud}) | "
                f"E_opt = {resume_top['E_opt']:.3f} (vrai {emitter_exponent}) | "
                f"IC 1 sigma : {ic} | C_opt = {resume_top['C_opt']:.6g} (vrai {emitter_coefficient:.6g})")
          with pd.ExcelWriter(
              os.path.join(sensitivity_dir, f"estimation_parametres_top_candidat_flow_weight_{flow_weight}.xlsx"),
              engine="openpyxl",
          ) as w:
              df_profil_top.to_excel(w, sheet_name="profil", index=False)
              pd.DataFrame([resume_top]).to_excel(w, sheet_name="resume", index=False)
          # 2026-09-01: flattened -- used to be
          # "results/temperature_sensitivity/flow_weight_<w>/". That nesting
          # only earned its keep when sweeping several flow_weight values;
          # flow_weight is now fixed to a single value (flow_weights = [5]
          # in init.py), so it was just an extra, pointless subfolder to
          # look in. If flow_weights is ever swept again, reintroduce a
          # per-flow_weight subfolder here so each sweep value keeps its
          # own files instead of overwriting the previous one's.
          run_output_dir = "results"
          saving_results(results, run_output_dir=run_output_dir)
          print(df)

          # 2026-09-01: run-level candidate-evaluation reliability summary
          # (ported from Code/main.py). This is the number to check before
          # trusting a run's results: a high penalized fraction means
          # CMA-ES searched against a partly corrupted objective landscape
          # for this flow_weight, not that the localization method itself
          # performed badly.
          n_total_candidates = sum(run_reliability_totals.values())
          n_total_penalized = (
              run_reliability_totals["penalty_transient_exhausted"]
              + run_reliability_totals["penalty_non_transient"]
          )
          penalized_fraction = (
              n_total_penalized / n_total_candidates if n_total_candidates else None
          )
          if penalized_fraction is not None:
              print(
                  f"flow_weight={flow_weight}: {n_total_penalized}/{n_total_candidates} "
                  f"candidate evaluations penalized ({100 * penalized_fraction:.1f}%)"
              )
          else:
              print(f"flow_weight={flow_weight}: no candidates evaluated")
          with open(os.path.join(run_output_dir, "candidate_reliability.json"), "w") as f:
              json.dump(
                  {
                      "flow_weight": flow_weight,
                      "n_nodes": len(node_list),
                      "n_total_candidate_evaluations": n_total_candidates,
                      "n_total_penalized": n_total_penalized,
                      "penalized_fraction": penalized_fraction,
                      **run_reliability_totals,
                  },
                  f,
                  indent=2,
              )

          pourcentage_fuite(results, run_label=f"flow_weight_{flow_weight}", run_output_dir=run_output_dir)
          display_plot()
          metrics(
              input_excel=os.path.join(run_output_dir, "result_leak_new_4.xlsx"),
              output_excel=os.path.join(run_output_dir, "metrics.xlsx"),
          )

          sensitivity_frames.append(df)

          # if flow_weight == error_flow_coef:
          #     saving_results(results)
          #     print(df)
          #     pourcentage_fuite(results)
          #     display_plot()
          #     metrics()
    finally:
        shutdown_process_pool()
        # 2026-09-01: best-effort bulk cleanup of every worker's leftover temp
        # files, now that every worker process has exited.
        cleanup_all_worker_temp_dirs()

    if sensitivity_frames:
        sensitivity_summary_df = pd.concat(sensitivity_frames, ignore_index=True)
        sensitivity_summary_df.to_excel(
            os.path.join(sensitivity_dir, "flow_weight_sensitivity_summary.xlsx"),
            index=False,
        )

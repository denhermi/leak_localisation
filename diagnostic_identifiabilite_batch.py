"""
diagnostic_identifiabilite_batch.py -- diagnostic d'identifiabilite C/E
(profil_E.analyser_dossier) sur TOUS les runs archives d'un dossier
experiment_vN/, pour un ou plusieurs reseaux. Ecrit UN SEUL fichier Excel
combine, au lieu d'un profil_E_<reseau>.xlsx par run.

2026-10-04 (suite au diagnostic manuel sur experiment_v15/
results_network_2_S1_rep1 et results_network_5_S1_rep1, qui a montre un
contraste net : E non identifiable sur network_2 -- IC a 1 sigma non atteint
dans [0.5, 1.5] -- contre bien identifie sur network_5 -- IC [0.833, 0.912]).
Ce script sert a verifier si ce contraste est systematique (tous scenarios/
repetitions) ou specifique a ce seul rep.

CE SCRIPT NE MODIFIE RIEN au pipeline : il lit des dossiers de run deja
archives (results_<reseau>_<scenario>_rep<n>/) et ecrit un seul xlsx a la
racine du dossier experiment_vN/ passe en argument.

-----------------------------------------------------------------------------
UTILISATION (depuis le dossier Code2, avec le venv active)
-----------------------------------------------------------------------------
    python diagnostic_identifiabilite_batch.py experiment_v15

    # reseaux/scenarios restreints, grille plus fine :
    python diagnostic_identifiabilite_batch.py experiment_v15 ^
        --reseaux network_2,network_5 --scenarios S1,S2,S3,S4 --n-E 21

    # tester aussi plusieurs reps a la fois (par defaut : tous les rep*
    # trouves) :
    python diagnostic_identifiabilite_batch.py experiment_v15 --reps 1,2,3

SORTIE (a la racine du dossier experiment_vN passe en argument) :
    diagnostic_identifiabilite_<experiment>.xlsx
        feuille "detail"  : une ligne par (reseau, scenario, rep) -- le vrai
                             noeud uniquement (pas de noeuds supplementaires
                             ici, pour que le cout reste raisonnable sur
                             beaucoup de runs ; utiliser profil_E.py
                             directement avec --noeuds pour explorer un run
                             precis plus en detail)
        feuille "agg"     : moyenne/ecart-type par (reseau, scenario)

COUT : ~n_E x 4 simulations EPANET par run (ex. 21 x 4 = 84 avec le defaut
n_E=21). Pour network_2 + network_5, 4 scenarios, 5 reps : 40 runs, soit
~3360 simulations au total. A comparer aux ~1000-1200 evaluations PAR NOEUD
d'un run CMA-ES/GA -- ce diagnostic reste largement moins cher, mais prevoir
plusieurs dizaines de minutes pour un passage complet. Pour un premier apercu
rapide, utiliser --n-E 11 (~40 simulations/run) et/ou --reps 1.
"""

import argparse
import os
import re
import sys
import time

import pandas as pd

from profil_E import analyser_dossier

DOSSIER_PATTERN = re.compile(r"^results_(?P<reseau>network_\d+)_(?P<scenario>S\d+)_rep(?P<rep>\d+)$")


def decouvrir_runs(experiment_dir, reseaux=None, scenarios=None, reps=None):
    """Liste les sous-dossiers results_<reseau>_<scenario>_rep<n> d'un
    dossier experiment_vN/, filtres par reseau/scenario/rep si demande."""
    runs = []
    for nom in sorted(os.listdir(experiment_dir)):
        chemin = os.path.join(experiment_dir, nom)
        if not os.path.isdir(chemin):
            continue
        m = DOSSIER_PATTERN.match(nom)
        if not m:
            continue
        reseau, scenario, rep = m["reseau"], m["scenario"], int(m["rep"])
        if reseaux and reseau not in reseaux:
            continue
        if scenarios and scenario not in scenarios:
            continue
        if reps and rep not in reps:
            continue
        # config_used.py / mesures.xlsx / wdn_with_leak.inp / leak_flow.xlsx
        # sont requis par analyser_dossier -- filtrer tout de suite les
        # dossiers incomplets plutot que de planter au milieu du batch.
        requis = ["config_used.py", "mesures.xlsx", "wdn_with_leak.inp", "leak_flow.xlsx"]
        manquants = [f for f in requis if not os.path.exists(os.path.join(chemin, f))]
        if manquants:
            print(f"  (ignore {nom} : fichiers manquants {manquants})")
            continue
        runs.append((reseau, scenario, rep, chemin))
    return runs


def main():
    ap = argparse.ArgumentParser(
        description="Diagnostic d'identifiabilite C/E sur tous les runs archives d'un experiment_vN/.")
    ap.add_argument("experiment_dir", help="dossier experiment_vN a scanner, ex. experiment_v15")
    ap.add_argument("--reseaux", default="", help="reseaux a inclure, separes par des virgules (defaut : tous trouves)")
    ap.add_argument("--scenarios", default="", help="scenarios a inclure, ex. S1,S2 (defaut : tous trouves)")
    ap.add_argument("--reps", default="", help="numeros de repetition a inclure, ex. 1,2 (defaut : toutes trouvees)")
    ap.add_argument("--n-E", type=int, default=21, help="nombre de valeurs de E sur la grille (defaut 21)")
    ap.add_argument("--rigoureux", action="store_true",
                    help="C minimise l'objectif reel (Brent) au lieu d'egaler le debit de fuite (plus lent)")
    ap.add_argument("--verbose", action="store_true", help="affiche le detail de chaque run (tres long)")
    args = ap.parse_args()

    experiment_dir = args.experiment_dir.rstrip("/\\")
    if not os.path.isdir(experiment_dir):
        sys.exit(f"ERREUR : dossier {experiment_dir!r} introuvable. Lance ce script depuis Code2/.")

    reseaux = [r.strip() for r in args.reseaux.split(",") if r.strip()] or None
    scenarios = [s.strip() for s in args.scenarios.split(",") if s.strip()] or None
    reps = [int(r.strip()) for r in args.reps.split(",") if r.strip()] or None

    runs = decouvrir_runs(experiment_dir, reseaux, scenarios, reps)
    if not runs:
        sys.exit(f"ERREUR : aucun dossier results_<reseau>_<scenario>_rep<n> complet trouve dans {experiment_dir!r} "
                  f"avec ces filtres.")

    print(f"{len(runs)} run(s) trouve(s) dans {experiment_dir!r} :")
    for reseau, scenario, rep, _ in runs:
        print(f"  {reseau} / {scenario} / rep{rep}")
    print(f"\nGrille : n_E={args.n_E}{' (mode rigoureux)' if args.rigoureux else ''} "
          f"-- ~{args.n_E * (10 if args.rigoureux else 4)} simulations/run, "
          f"~{len(runs) * args.n_E * (10 if args.rigoureux else 4)} simulations au total.\n")

    lignes = []
    t0 = time.time()
    for i, (reseau, scenario, rep, dossier) in enumerate(runs, start=1):
        t_run = time.time()
        print(f"[{i}/{len(runs)}] {reseau} / {scenario} / rep{rep} ...", end=" ", flush=True)
        try:
            _, dr, _, cfg = analyser_dossier(dossier, n_E=args.n_E, rigoureux=args.rigoureux,
                                             verbose=args.verbose)
        except SystemExit as exc:
            print(f"ECHEC : {exc}")
            continue
        sous = dr[dr.est_vrai_noeud].iloc[0].to_dict()
        sous.update(dict(reseau=reseau, scenario=scenario, rep=rep,
                         leak_size=cfg.LEAK_SIZE, sensor_noise_type=cfg.SENSOR_NOISE_TYPE))
        lignes.append(sous)
        ic = ("non atteint" if sous["IC_E_bas"] is None or sous["IC_E_haut"] is None
              else f"[{sous['IC_E_bas']:.3f}, {sous['IC_E_haut']:.3f}]")
        print(f"E_opt={sous['E_opt_chi2']:.3f} (vrai {sous['E_vrai']}) | IC={ic} | "
              f"{time.time() - t_run:.0f}s")

    if not lignes:
        sys.exit("ERREUR : aucun run n'a produit de resultat exploitable.")

    detail = pd.DataFrame(lignes)
    colonnes = ["reseau", "scenario", "rep", "leak_size", "sensor_noise_type",
                "noeud", "E_vrai", "E_opt_chi2", "E_opt_objectif_actuel",
                "IC_E_bas", "IC_E_haut", "largeur_IC",
                "C_vrai", "C_opt", "chi2_min", "chi2_reduit_min",
                "objectif_actuel_min", "ddl",
                "debit_fuite_vrai", "variation_pct_debit_24h"]
    detail = detail[[c for c in colonnes if c in detail.columns]]

    agg = (detail.groupby(["reseau", "scenario"])
           .agg(n_runs=("rep", "count"),
                E_opt_mean=("E_opt_chi2", "mean"),
                E_opt_std=("E_opt_chi2", "std"),
                largeur_IC_mean=("largeur_IC", "mean"),
                largeur_IC_std=("largeur_IC", "std"),
                pct_IC_non_atteint=("largeur_IC", lambda s: 100 * s.isna().mean()),
                chi2_reduit_min_mean=("chi2_reduit_min", "mean"),
                variation_pct_debit_24h_mean=("variation_pct_debit_24h", "mean"))
           .reset_index())

    nom_experiment = os.path.basename(experiment_dir)
    sortie = os.path.join(experiment_dir, f"diagnostic_identifiabilite_{nom_experiment}.xlsx")
    with pd.ExcelWriter(sortie, engine="openpyxl") as w:
        detail.to_excel(w, sheet_name="detail", index=False)
        agg.to_excel(w, sheet_name="agg", index=False)

    print(f"\nEcrit : {sortie}")
    print(f"Temps total : {time.time() - t0:.0f}s pour {len(lignes)} run(s).")
    print("\nResume par (reseau, scenario) -- largeur_IC = NaN veut dire IC non atteint dans [0.5, 1.5] "
          "(E non identifiable sur CE run) :")
    print(agg.to_string(index=False))


if __name__ == "__main__":
    main()

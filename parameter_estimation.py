"""
parameter_estimation.py -- estimation finale de (C, E) sur le noeud retenu
par la localisation CMA-ES, SANS verite terrain.

2026-10-04. Contexte : le CMA-ES de la boucle de localisation (main.py) sert
a CLASSER les noeuds candidats, pas a estimer C/E precisement -- ces deux
buts tirent dans des directions opposees sur le meme budget (voir le
commentaire de main.py du 2026-09-28 : "plus un optimiseur minimise bien cet
objectif, plus la localisation se degrade", confirme empiriquement sur
experiment_v18 : passer C en log10 a rendu CMA-ES meilleur pour minimiser,
et le rang de localisation s'est degrade sur network_2/S1).

Ce module fournit une PASSE SEPAREE, dediee, pour estimer C et E une fois le
noeud candidat retenu -- en balayant E sur une grille et en minimisant C a
chaque valeur (profil de vraisemblance chi2), exactement la methode deja
validee dans profil_E.py (option --rigoureux), MAIS sans jamais lire la
vraie fuite : le point de depart de C vient du CMA-ES de la passe de
localisation (le C qu'il a trouve pour ce noeud), pas de C_vrai/
LEAK_COEFFICIENTS/leak_flow.xlsx. E n'est jamais fixe : on le cherche
toujours, avec en sortie un intervalle de confiance (Delta chi2 = 1) plutot
qu'un point unique trompeur quand la crete est plate.

DEPLOYABLE SUR UN CAS REEL (pas seulement en validation synthetique) : tout
ce qu'elle utilise -- mesures capteurs, leurs incertitudes, le modele
hydraulique de base, le C trouve par la passe de localisation -- existe sur
le terrain. Reutilise telles quelles les fonctions pures de profil_E.py
(simuler, objectif_chi2, resoudre_C_brent, intervalle_confiance) : aucune
duplication, et surtout aucun fichier archive requis (contrairement a
profil_E.py, concu pour analyser un run deja termine et archive sur disque
-- ici tout vient directement de la memoire du run en cours).
"""

import numpy as np
import pandas as pd
from scipy.optimize import minimize_scalar

from profil_E import simuler, objectif_chi2, intervalle_confiance
from burst_problem import LOG10_C_MIN, LOG10_C_MAX


def _resoudre_C_borne(evaluer):
    """C qui minimise l'objectif reel, par minimisation BORNEE (scipy,
    method='bounded') sur log10(C) dans [LOG10_C_MIN, LOG10_C_MAX] -- les
    memes bornes que la recherche CMA-ES de la passe 1 (burst_problem.py).

    2026-10-04 : profil_E.py's resoudre_C_brent (methode de Brent avec un
    bracket explicite autour d'un C de depart) plante si ce depart n'est pas
    deja pres de l'optimum -- scipy exige un triplet (xa, xb, xc) ou f(xb)
    est deja plus bas que f(xa) et f(xc), sans quoi ValueError. C'etait sans
    risque dans profil_E.py, dont le C de depart est ancre sur la verite
    terrain (donc deja tres proche de l'optimum). Ici, C_initial vient du
    CMA-ES de la passe de localisation -- correct en general mais pas
    garanti proche a un facteur 3 pres -- donc une methode BORNEE (ne
    necessite que de savoir que l'optimum est QUELQUE PART dans l'intervalle
    connu, jamais de bracket deja valide) est la seule option qui ne peut
    pas planter selon la qualite du depart. Cout : ~20-40 simulations par
    valeur de E au lieu de ~6-10 pour Brent-avec-bracket -- reste tres
    largement moins cher que les ~1000-1200 evaluations par noeud d'un run
    CMA-ES/GA complet.
    """
    n_eval = {"n": 0}

    def f(log10C):
        n_eval["n"] += 1
        return evaluer(10.0 ** log10C)

    r = minimize_scalar(f, bounds=(LOG10_C_MIN, LOG10_C_MAX), method="bounded",
                        options={"xatol": 1e-4, "maxiter": 40})
    return 10.0 ** r.x, n_eval["n"]


def estimer_parametres_candidat(chemin_inp, noeud, C_initial, mes_p, mes_f, sigma,
                                capteurs_p, capteurs_f, n_E=21, verbose=True):
    """Profil de vraisemblance en E pour UN candidat, C resolu par Brent a
    chaque E (equivalent du mode --rigoureux de profil_E.py), amorce depuis
    C_initial -- PAS la verite terrain, le C trouve par la passe de
    localisation CMA-ES pour ce noeud.

    Parametres
    ----------
    chemin_inp   reseau de base (tous emetteurs a zero), ex. network_sim.inp
    noeud        noeud candidat (le mieux classe par la localisation)
    C_initial    C de depart -- le res.X de CMA-ES pour ce noeud, PAS C_vrai
    mes_p, mes_f mesures capteurs corrigees du biais (DataFrames, memes
                 objets que measured_pressure/measured_flow de
                 BurstLocalizationProblem)
    sigma        dict {capteur: ecart-type}, memes valeurs que
                 error_pressure[s][0] / error_flow[s][0]
    capteurs_p, capteurs_f  listes de noms de capteurs (str)
    n_E          nombre de valeurs de E sur la grille [0.5, 1.5] (defaut 21)

    Retourne (df_profil, resume) :
      df_profil  une ligne par valeur de E : E, C, chi2, chi2_reduit
      resume     dict : E_opt, IC_E_bas, IC_E_haut, largeur_IC, C_opt,
                 chi2_min, chi2_reduit_min, ddl, n_simulations
    """
    n_points = len(mes_p) * (len(capteurs_p) + len(capteurs_f))
    ddl = n_points - 2
    Es = np.linspace(0.5, 1.5, n_E)
    if verbose:
        print(f"  (C_initial={C_initial:.6g} sert uniquement de point de reference pour le "
              f"rapport -- la minimisation bornee ci-dessous balaie tout l'intervalle connu "
              f"de C a chaque E, independamment de ce depart)")

    lignes = []
    n_sim_total = 0
    for E in Es:
        def evaluer(C, E=E):
            sp, sf, _ = simuler(chemin_inp, noeud, C, E, capteurs_p, capteurs_f)
            return objectif_chi2(mes_p, mes_f, sp, sf, sigma, capteurs_p, capteurs_f)

        C_opt, n_sim = _resoudre_C_borne(evaluer)
        n_sim_total += n_sim

        chi2 = evaluer(C_opt)
        n_sim_total += 1
        lignes.append(dict(E=float(E), C=float(C_opt), chi2=chi2, chi2_reduit=chi2 / ddl))
        if verbose:
            print(f"  E={E:.3f}  C={C_opt:.8g}  chi2={chi2:12.2f} (reduit {chi2/ddl:6.3f})")

    df = pd.DataFrame(lignes)
    E_lo, E_opt, E_hi = intervalle_confiance(df.E.tolist(), df.chi2.tolist())
    best = df.loc[df.chi2.idxmin()]
    resume = dict(
        noeud=noeud,
        E_opt=E_opt,
        IC_E_bas=E_lo, IC_E_haut=E_hi,
        largeur_IC=(None if E_lo is None or E_hi is None else E_hi - E_lo),
        C_opt=float(best.C), chi2_min=float(best.chi2),
        chi2_reduit_min=float(best.chi2) / ddl,
        ddl=ddl, n_simulations=n_sim_total,
    )
    return df, resume

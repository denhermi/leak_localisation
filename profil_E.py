"""
profil_E.py -- profil de vraisemblance en E, avec C resolu a l'interieur.

2026-09-28 (Hermione). Idee : le probleme a 2 variables (C, E) est en realite un
probleme a 1 variable. Pour E fixe, le coefficient C qui reproduit le debit de
fuite observe se retrouve en 2-3 pas de Newton (verifie : erreur relative < 1e-5
meme en partant d'une valeur fausse d'un facteur 10). On balaie donc E sur une
grille, on resout C a l'interieur, et on obtient le PROFIL J(E).

Ce que ca donne, et qu'aucun metaheuristique ne donne :
  1. La crete d'identifiabilite (C,E) devient visible au lieu d'etre deduite.
  2. Un intervalle de confiance sur E par la regle Delta-chi2 = 1.
  3. Un test d'adequation du modele : chi2_min doit valoir ~ le nombre de degres
     de liberte (n_points - 2). Un ecart important signale une mauvaise
     specification (bruit, correction de biais, modele hydraulique).
  4. La courbure de J en E, utile pour ponderer le classement des noeuds.

COUT : ~4 simulations par valeur de E et par noeud (3 pas de Newton + 1 eval),
soit ~84 simulations pour 21 valeurs de E. A comparer aux ~1000-1200 evaluations
par noeud d'un run CMA-ES/GA.

CE SCRIPT NE MODIFIE RIEN. Il lit un dossier de run deja archive et ecrit ses
propres fichiers de sortie. Aucun fichier du pipeline n'est touche.

-----------------------------------------------------------------------------
D'OU VIENNENT LES DONNEES (verifie dans init.py, 2026-09-28)
-----------------------------------------------------------------------------
Le script relit les mesures EXACTES qu'a vues l'optimiseur pour ce run precis,
depuis mesures.xlsx archive. init.py ne fixe aucune graine aleatoire
(np.random.normal sans seed), donc relancer init.py donnerait un AUTRE tirage de
bruit : il faut bien relire l'archive, pas regenerer.

Reconstruction (init.py lignes 82-94 et 181-189) :
  sigma_s = ecart-type( pressure_with_noise[s] - pressure_without_noise[s] )
  biais_s = moyenne  ( pressure_with_noise[s] - pressure_without_noise[s] )
  mesure_corrigee[s] = leak_pressure_with_noise[s] - biais_s
Idem pour les debits. C'est exactement ce que burst_problem.py recoit dans
measured_pressure / measured_flow et error_pressure / error_flow.

Le reseau de base est obtenu en remettant a zero tous les emetteurs de
wdn_with_leak.inp archive (ce fichier est network_sim.inp + la fuite). Le script
affiche combien d'emetteurs il a annules : si ce nombre est > 1, verifier, car
le reseau de base contiendrait alors des emetteurs legitimes.

-----------------------------------------------------------------------------
UTILISATION (depuis le dossier Code2)
-----------------------------------------------------------------------------
    python profil_E.py experiment_v4/results_network_1_S1_rep1

    # plusieurs noeuds (le vrai noeud de fuite est toujours inclus) :
    python profil_E.py experiment_v4/results_network_1_S1_rep1 --noeuds N1,N24,N5

    # grille plus fine :
    python profil_E.py experiment_v4/results_network_1_S1_rep1 --n-E 41

    # variante rigoureuse : C minimise l'objectif reel (Brent) au lieu
    # d'egaler le debit de fuite. Plus lent (~10 sim/E au lieu de 4).
    python profil_E.py experiment_v4/results_network_1_S1_rep1 --rigoureux

SORTIES (dans le dossier de run, prefixees profil_E_) :
    profil_E_<reseau>.xlsx   feuille "profil" : une ligne par (noeud, E)
                             feuille "resume" : une ligne par noeud
    profil_E_<reseau>.png    J(E) par noeud, avec l'IC a 1 sigma
"""

import argparse
import importlib.util
import math
import os
import sys

import numpy as np
import pandas as pd
import wntr

# L'objectif actuel de burst_problem.py combine pression et debit avec ce poids
# (error_flow_coef dans config.py, flow_weights dans init.py).
FLOW_WEIGHT_ACTUEL = 5.0
# Poids pour la variante chi2 : 1 est le point de depart naturel, les residus
# etant deja adimensionnels (exprimes en ecarts-types de leur propre capteur).
FLOW_WEIGHT_CHI2 = 1.0

NEWTON_STEPS = 3


# ---------------------------------------------------------------------------
# Lecture du run archive
# ---------------------------------------------------------------------------
def charger_config(dossier):
    """Importe le config_used.py archive du run (copie exacte du config.py actif)."""
    chemin = os.path.join(dossier, "config_used.py")
    if not os.path.exists(chemin):
        sys.exit(f"ERREUR : {chemin} introuvable. Ce dossier n'est pas un run archive complet.")
    spec = importlib.util.spec_from_file_location("config_used", chemin)
    cfg = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cfg)
    return cfg


def charger_mesures(dossier, capteurs_p, capteurs_f):
    """Reconstruit sigma, biais et mesures corrigees depuis mesures.xlsx."""
    chemin = os.path.join(dossier, "mesures.xlsx")
    if not os.path.exists(chemin):
        sys.exit(f"ERREUR : {chemin} introuvable.")
    x = pd.ExcelFile(chemin)
    attendues = {"pressure_with_noise", "pressure_without_noise",
                 "leak_pressure_with_noise", "flowrate_with_noise",
                 "flowrate_without_noise", "leak_flowrate_with_noise"}
    manquantes = attendues - set(x.sheet_names)
    if manquantes:
        sys.exit(f"ERREUR : feuilles manquantes dans {chemin} : {sorted(manquantes)}")

    def lire(nom):
        d = x.parse(nom, index_col=0)
        d.columns = [str(c) for c in d.columns]
        return d

    p_sans_bruit = lire("pressure_without_noise")
    p_bruit = lire("pressure_with_noise")
    p_fuite_bruit = lire("leak_pressure_with_noise")
    q_sans_bruit = lire("flowrate_without_noise")
    q_bruit = lire("flowrate_with_noise")
    q_fuite_bruit = lire("leak_flowrate_with_noise")

    sigma, biais = {}, {}
    for s in capteurs_p:
        d = p_bruit[s] - p_sans_bruit[s]
        sigma[s], biais[s] = float(d.std()), float(d.mean())
    for s in capteurs_f:
        d = q_bruit[s] - q_sans_bruit[s]
        sigma[s], biais[s] = float(d.std()), float(d.mean())

    mes_p = pd.DataFrame({s: p_fuite_bruit[s] - biais[s] for s in capteurs_p})
    mes_f = pd.DataFrame({s: q_fuite_bruit[s] - biais[s] for s in capteurs_f})
    return mes_p, mes_f, sigma, biais


def charger_debit_fuite_vrai(dossier, ref_demande_vrai_noeud):
    """Lit leak_flow.xlsx (ecrit par display.py:52-54) : la demande simulee
    SANS bruit au noeud de fuite reel, AVEC la fuite. display.py l'ecrit
    avec index=False a partir d'une Series nommee par le noeud : la toute
    premiere valeur relue est donc le nom de la colonne (l'identifiant du
    noeud), pas une mesure -- on l'ecarte.

    2026-10-04 : CETTE demande n'est pas la fuite seule -- c'est demande de
    base du noeud + fuite. Sur network_2 le noeud 269 a une demande de base
    nulle (ca passait inapercu), mais sur network_5 le noeud 21 a une
    demande de base de 0.0927 (verifie sur wdn_with_leak.inp) : sans
    soustraction, la "cible" utilisee pour le Newton etait polluee par cette
    consommation normale, sans rapport avec C/E. On soustrait donc
    ref_demande_vrai_noeud (meme noeud, simulation de base SANS emetteur,
    positionnellement alignee -- display.py a ecrit sans index donc on ne
    peut pas aligner sur le temps, mais les deux simulations ont le meme
    nombre de pas et le meme ordre)."""
    chemin = os.path.join(dossier, "leak_flow.xlsx")
    if not os.path.exists(chemin):
        sys.exit(f"ERREUR : {chemin} introuvable.")
    d = pd.read_excel(chemin, header=None)
    demande_totale = d.iloc[1:, 0].astype(float).reset_index(drop=True)
    base = ref_demande_vrai_noeud.reset_index(drop=True)
    if len(demande_totale) != len(base):
        sys.exit(f"ERREUR : leak_flow.xlsx a {len(demande_totale)} pas de temps, "
                  f"la simulation de base en a {len(base)} -- desalignement, verifier.")
    return demande_totale - base


def charger_reseau_de_base(dossier):
    """wdn_with_leak.inp archive, tous emetteurs remis a zero."""
    chemin = os.path.join(dossier, "wdn_with_leak.inp")
    if not os.path.exists(chemin):
        sys.exit(f"ERREUR : {chemin} introuvable.")
    wn = wntr.network.WaterNetworkModel(chemin)
    n_annules = 0
    for nom in wn.junction_name_list:
        j = wn.get_node(nom)
        if getattr(j, "emitter_coefficient", None):
            j.emitter_coefficient = 0.0
            n_annules += 1
    return chemin, n_annules


# ---------------------------------------------------------------------------
# Simulation et objectifs
# ---------------------------------------------------------------------------
def simuler(chemin_inp, noeud, C, E, capteurs_p, capteurs_f):
    """Une simulation EPANET 24 h : emetteur C (L/s/m^E) au noeud, exposant E.

    Retourne aussi la table COMPLETE node['demand'] (tous les noeuds), pour
    que l'appelant puisse lire la demande au noeud candidat lui-meme -- voir
    debit_de_fuite_noeud ci-dessous pour pourquoi (2026-10-04)."""
    wn = wntr.network.WaterNetworkModel(chemin_inp)
    for nom in wn.junction_name_list:
        wn.get_node(nom).emitter_coefficient = 0.0
    wn.options.hydraulic.emitter_exponent = E
    if noeud is not None:
        wn.get_node(noeud).emitter_coefficient = C / 1000.0   # meme convention que burst_problem.py
    r = wntr.sim.EpanetSimulator(wn).run_sim()
    return (r.node["pressure"].loc[:, capteurs_p],
            r.link["flowrate"].loc[:, capteurs_f],
            r.node["demand"])


def objectif_actuel(mes_p, mes_f, sim_p, sim_f, sigma, capteurs_p, capteurs_f):
    """Reproduit EXACTEMENT burst_problem.py lignes 329-337 (L1, normalisation
    qui s'annule, flow_weight = 5)."""
    ep = sum((mes_p[s] - sim_p[s]).abs() / sigma[s] for s in capteurs_p)
    ep = ep / len(capteurs_p) * sum(sigma[s] for s in capteurs_p)
    ef = sum((mes_f[s] - sim_f[s]).abs() / sigma[s] for s in capteurs_f)
    ef = ef / len(capteurs_f) * sum(sigma[s] for s in capteurs_f)
    return float(ep.mean() + FLOW_WEIGHT_ACTUEL * ef.mean())


def objectif_chi2(mes_p, mes_f, sim_p, sim_f, sigma, capteurs_p, capteurs_f):
    """chi2 standardise : somme sur (t, capteurs) des residus/sigma au carre.
    C'est le maximum de vraisemblance sous bruit gaussien. Retourne la SOMME
    (non la moyenne) : c'est la forme sur laquelle s'applique Delta-chi2 = 1."""
    cp = sum((((mes_p[s] - sim_p[s]) / sigma[s]) ** 2).sum() for s in capteurs_p)
    cf = sum((((mes_f[s] - sim_f[s]) / sigma[s]) ** 2).sum() for s in capteurs_f)
    return float(cp + FLOW_WEIGHT_CHI2 * cf)


def debit_de_fuite_noeud(demande_avec, demande_sans, noeud):
    """Debit de fuite emis AU NOEUD lui-meme : demande simulee avec emetteur
    moins demande de base (meme noeud, meme pas de temps), moyenne sur 24h.

    2026-10-04 : remplace l'ancienne version qui sommait les CAPTEURS de
    debit (`sum(sim_f[s] for s in capteurs_f) - sum(ref_f...)`), en supposant
    qu'ils encadrent toute la source -- vrai pour network_2/Net3 (2 capteurs,
    101+329, les deux conduites d'alimentation) mais FAUX pour network_5/
    Jilin (1 seul capteur, '32', ailleurs dans le reseau) : sur
    experiment_v15/results_network_5_S1_rep1 ce proxy donnait un debit cible
    NEGATIF (-0.0061 m3/s, mauvais signe) alors que la vraie fuite (lue
    directement ici) vaut +0.027 m3/s. Lire la demande au noeud candidat lui
    meme est le bilan de masse direct, robuste a la topologie."""
    return float((demande_avec[noeud] - demande_sans[noeud]).mean())


def resoudre_C_newton(chemin_inp, noeud, E, cible, C0, ref_demande, capteurs_p, capteurs_f):
    """C tel que le debit de fuite egale `cible`, par pas de Newton
    C *= cible / debit_obtenu. Converge en 2-3 pas (verifie)."""
    C = C0
    n_sim = 0
    for _ in range(NEWTON_STEPS):
        _, _, demande = simuler(chemin_inp, noeud, C, E, capteurs_p, capteurs_f)
        n_sim += 1
        q = debit_de_fuite_noeud(demande, ref_demande, noeud)
        if q <= 0:
            C *= 2.0
            continue
        C *= cible / q
    return C, n_sim


def resoudre_C_brent(chemin_inp, noeud, E, C_depart, evaluer, facteur=3.0):
    """Variante rigoureuse : C minimise l'objectif reel, par Brent sur
    log(C), amorce autour de la valeur Newton."""
    from scipy.optimize import minimize_scalar
    compteur = {"n": 0}

    def f(logC):
        compteur["n"] += 1
        return evaluer(math.exp(logC))

    r = minimize_scalar(
        f,
        bracket=(math.log(C_depart / facteur), math.log(C_depart), math.log(C_depart * facteur)),
        method="brent",
        options={"xtol": 1e-4, "maxiter": 20},
    )
    return math.exp(r.x), compteur["n"]


# ---------------------------------------------------------------------------
# Intervalle de confiance
# ---------------------------------------------------------------------------
def intervalle_confiance(Es, chi2s, delta=1.0):
    """IC a 1 sigma : {E : chi2(E) <= chi2_min + delta}, par interpolation
    lineaire entre points de grille. Retourne (E_min, E_opt, E_max) ; une borne
    vaut None si le seuil n'est pas atteint dans la plage exploree."""
    Es, chi2s = np.asarray(Es, float), np.asarray(chi2s, float)
    i = int(np.argmin(chi2s))
    seuil = chi2s[i] + delta

    def croiser(gauche):
        idx = range(i, 0, -1) if gauche else range(i, len(Es) - 1)
        for k in idx:
            k2 = k - 1 if gauche else k + 1
            if chi2s[k2] >= seuil:
                a, b = chi2s[k], chi2s[k2]
                if b == a:
                    return float(Es[k2])
                t = (seuil - a) / (b - a)
                return float(Es[k] + t * (Es[k2] - Es[k]))
        return None

    return croiser(True), float(Es[i]), croiser(False)


# ---------------------------------------------------------------------------
# Logique reutilisable (2026-10-04 : extraite de main() pour que
# diagnostic_identifiabilite_batch.py puisse l'appeler sur beaucoup de
# dossiers sans dupliquer le code ni ecrire un xlsx/png par dossier).
# ---------------------------------------------------------------------------
def analyser_dossier(dossier, noeuds_supplementaires=(), n_E=21, rigoureux=False, verbose=True):
    """Calcule le profil J(E) pour un dossier de run archive.

    Retourne (df_profil, df_resume, reseau, cfg) :
      df_profil  une ligne par (noeud, valeur de E)
      df_resume  une ligne par noeud (le vrai noeud toujours inclus)
      reseau     cfg.NETWORK_TYPE (string)
      cfg        le module config_used.py importe (utile pour LEAK_SIZE,
                 SENSOR_NOISE_TYPE, etc. cote appelant)
    """
    def log(msg=""):
        if verbose:
            print(msg)

    cfg = charger_config(dossier)
    reseau = cfg.NETWORK_TYPE
    spec = cfg.NETWORKS[reseau]
    capteurs_p = [str(s) for s in spec["pressure_sensors"]]
    capteurs_f = [str(s) for s in spec["flow_sensor"]]
    vrai_noeud = str(spec["leak_node"])
    E_vrai = cfg.EMITTER_EXPONENTS[reseau]
    C_vrai = cfg.LEAK_COEFFICIENTS[reseau][cfg.LEAK_SIZE]

    log(f"Run        : {dossier}")
    log(f"Reseau     : {reseau} | fuite {cfg.LEAK_SIZE} | bruit {cfg.SENSOR_NOISE_TYPE}")
    log(f"Vrai noeud : {vrai_noeud} | C_vrai = {C_vrai:.10g} | E_vrai = {E_vrai}")
    log(f"Capteurs   : pression {capteurs_p} | debit {capteurs_f}")

    mes_p, mes_f, sigma, biais = charger_mesures(dossier, capteurs_p, capteurs_f)
    log("\nsigma estime par capteur : "
        + ", ".join(f"{s}={sigma[s]:.6g}" for s in capteurs_p + capteurs_f))
    log("biais estime par capteur : "
        + ", ".join(f"{s}={biais[s]:.6g}" for s in capteurs_p + capteurs_f))

    chemin_inp, n_annules = charger_reseau_de_base(dossier)
    log(f"\nReseau de base : {chemin_inp} ({n_annules} emetteur(s) remis a zero)")
    if n_annules > 1:
        log("  ATTENTION : plus d'un emetteur annule -- le reseau de base en contenait "
            "peut-etre de legitimes. A verifier avant d'exploiter les resultats.")

    # Reference sans fuite (une seule fois, pour la demande de base a tous
    # les noeuds) + debit de fuite reel lu directement au noeud de fuite
    # (voir charger_debit_fuite_vrai -- 2026-10-04, remplace l'ancien bilan
    # sur les capteurs de debit, qui echouait sur network_5).
    _, _, ref_demande = simuler(chemin_inp, None, 0.0, E_vrai, capteurs_p, capteurs_f)
    debit_vrai = charger_debit_fuite_vrai(dossier, ref_demande[vrai_noeud])
    cible = float(debit_vrai.mean())
    variation_pct = 100 * float(debit_vrai.std()) / cible if cible else float("nan")
    log(f"Debit de fuite reel au noeud (leak_flow.xlsx - demande de base) : {cible:.10g} m3/s "
        f"(ecart-type sur 24h {float(debit_vrai.std()):.3g}, soit {variation_pct:.1f}% de la "
        f"moyenne -- plus ce chiffre est grand, plus la pression locale varie sur 24h et plus "
        f"C/E devraient etre separables)")
    if cible <= 0:
        sys.exit(f"ERREUR ({dossier}) : debit de fuite reel negatif ou nul -- verifier le run.")

    noeuds = [vrai_noeud] + [n.strip() for n in noeuds_supplementaires
                             if n.strip() and n.strip() != vrai_noeud]
    n_points = len(mes_p) * (len(capteurs_p) + len(capteurs_f))
    ddl = n_points - 2
    Es = np.linspace(0.5, 1.5, n_E)
    if n_E < 11:
        log(f"\nATTENTION : grille de {n_E} valeurs de E seulement. L'intervalle de "
            f"confiance est obtenu par interpolation lineaire entre points de grille : "
            f"il sera peu fiable (sous-estime) en dessous de ~11 points, et 21 est "
            f"recommande. Grille grossiere acceptable pour un simple essai.")

    lignes, resume, n_sim_total = [], [], 1
    for noeud in noeuds:
        log(f"\n--- noeud {noeud} ---")
        C_prec = C_vrai
        for E in Es:
            def evaluer(C):
                sp, sf, _ = simuler(chemin_inp, noeud, C, E, capteurs_p, capteurs_f)
                return objectif_chi2(mes_p, mes_f, sp, sf, sigma, capteurs_p, capteurs_f)

            C, ns = resoudre_C_newton(chemin_inp, noeud, E, cible, C_prec,
                                      ref_demande, capteurs_p, capteurs_f)
            if rigoureux:
                C, ns2 = resoudre_C_brent(chemin_inp, noeud, E, C, evaluer)
                ns += ns2
            sp, sf, demande = simuler(chemin_inp, noeud, C, E, capteurs_p, capteurs_f)
            ns += 1
            n_sim_total += ns
            C_prec = C   # depart chaud pour la valeur de E suivante

            j_chi2 = objectif_chi2(mes_p, mes_f, sp, sf, sigma, capteurs_p, capteurs_f)
            j_act = objectif_actuel(mes_p, mes_f, sp, sf, sigma, capteurs_p, capteurs_f)
            q = debit_de_fuite_noeud(demande, ref_demande, noeud)
            lignes.append(dict(noeud=noeud, E=float(E), C=float(C),
                               chi2=j_chi2, chi2_reduit=j_chi2 / ddl,
                               objectif_actuel=j_act,
                               debit_fuite=q, ecart_debit_rel=(q - cible) / cible,
                               n_simulations=ns))
            log(f"  E={E:.3f}  C={C:.8g}  chi2={j_chi2:12.2f} "
                f"(reduit {j_chi2/ddl:6.3f})  obj_actuel={j_act:.6f}")

        sous = [l for l in lignes if l["noeud"] == noeud]
        E_lo, E_opt, E_hi = intervalle_confiance([l["E"] for l in sous],
                                                 [l["chi2"] for l in sous])
        best = min(sous, key=lambda l: l["chi2"])
        best_act = min(sous, key=lambda l: l["objectif_actuel"])
        resume.append(dict(
            noeud=noeud, est_vrai_noeud=(noeud == vrai_noeud),
            E_opt_chi2=E_opt, E_opt_objectif_actuel=best_act["E"],
            IC_E_bas=E_lo, IC_E_haut=E_hi,
            largeur_IC=(None if E_lo is None or E_hi is None else E_hi - E_lo),
            C_opt=best["C"], chi2_min=best["chi2"],
            chi2_reduit_min=best["chi2"] / ddl,
            objectif_actuel_min=best_act["objectif_actuel"],
            E_vrai=E_vrai, C_vrai=C_vrai, ddl=ddl,
            debit_fuite_vrai=cible, variation_pct_debit_24h=variation_pct))
        ic = ("non atteint dans [0.5, 1.5]" if E_lo is None or E_hi is None
              else f"[{E_lo:.3f}, {E_hi:.3f}] (largeur {E_hi - E_lo:.3f})")
        log(f"  => E_opt = {E_opt:.3f} (vrai {E_vrai}) | IC 1 sigma : {ic}")
        log(f"  => chi2_min = {best['chi2']:.1f} pour {ddl} ddl "
            f"-> chi2 reduit = {best['chi2']/ddl:.3f}")

    log(f"\nTotal : {n_sim_total} simulations EPANET pour {len(noeuds)} noeud(s) x {n_E} valeurs de E.")
    return pd.DataFrame(lignes), pd.DataFrame(resume), reseau, cfg


# ---------------------------------------------------------------------------
# Programme principal (usage mono-dossier, interactif)
# ---------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(
        description="Profil de vraisemblance en E (C resolu a l'interieur) sur un run archive.")
    ap.add_argument("dossier", help="dossier d'un run archive, ex. experiment_v4/results_network_1_S1_rep1")
    ap.add_argument("--noeuds", default="", help="noeuds candidats supplementaires, separes par des virgules")
    ap.add_argument("--n-E", type=int, default=21, help="nombre de valeurs de E sur la grille (defaut 21)")
    ap.add_argument("--rigoureux", action="store_true",
                    help="C minimise l'objectif reel (Brent) au lieu d'egaler le debit de fuite")
    args = ap.parse_args()

    dossier = args.dossier.rstrip("/\\")
    if not os.path.isdir(dossier):
        sys.exit(f"ERREUR : dossier {dossier!r} introuvable. Lance ce script depuis Code2/.")

    noeuds_sup = [n for n in args.noeuds.split(",")]
    df, dr, reseau, cfg = analyser_dossier(dossier, noeuds_supplementaires=noeuds_sup,
                                           n_E=args.n_E, rigoureux=args.rigoureux, verbose=True)

    base = os.path.join(dossier, f"profil_E_{reseau}")
    with pd.ExcelWriter(base + ".xlsx", engine="openpyxl") as w:
        df.to_excel(w, sheet_name="profil", index=False)
        dr.to_excel(w, sheet_name="resume", index=False)
    print(f"\nEcrit : {base}.xlsx")

    E_vrai = float(dr["E_vrai"].iloc[0])
    vrai_noeud = dr.loc[dr.est_vrai_noeud, "noeud"].iloc[0]
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(figsize=(9, 5.5))
        for noeud in dr["noeud"]:
            sous = df[df.noeud == noeud]
            style = "-" if noeud == vrai_noeud else "--"
            lw = 2.2 if noeud == vrai_noeud else 1.2
            etiquette = f"{noeud}" + (" (vrai noeud)" if noeud == vrai_noeud else "")
            ax.plot(sous.E, sous.chi2 - sous.chi2.min(), style, lw=lw, label=etiquette)
        ax.axhline(1.0, color="grey", ls=":", lw=1,
                   label="seuil IC 1 sigma (Delta chi2 = 1)")
        ax.axvline(E_vrai, color="black", ls="-.", lw=1, label=f"E vrai = {E_vrai}")
        ax.set_xlabel("exposant de fuite E")
        ax.set_ylabel(r"$\chi^2(E) - \chi^2_{min}$")
        ax.set_title(f"Profil de vraisemblance en E -- {reseau}, fuite {cfg.LEAK_SIZE}, "
                     f"bruit {cfg.SENSOR_NOISE_TYPE}\n(C resolu a l'interieur pour chaque E)")
        ax.set_yscale("symlog", linthresh=1.0)
        ax.legend(fontsize=8)
        ax.grid(alpha=0.3)
        fig.tight_layout()
        fig.savefig(base + ".png", dpi=150)
        print(f"Ecrit : {base}.png")
    except Exception as exc:
        print(f"(graphique non produit : {exc!r})")

    print("Rappel : un run CMA-ES/GA consomme ~1000-1200 evaluations PAR NOEUD.")


if __name__ == "__main__":
    main()

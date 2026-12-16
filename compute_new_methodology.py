"""
Nouvelle methodologie (2026-09-06, v2) pour choisir C et E (debit de fuite)
et le bruit des capteurs -- remplace derive2.py.

Ce que Hermione a demande et ce qui a change par rapport a derive2.py
--------------------------------------------------------------------
1. "Debit de la fuite = 2%/5% du debit MOYEN DE LA SOURCE (ou des
   sources) en regime nominal." -- derive2.py utilisait a tort la somme
   des demandes de TOUTES les jonctions comme "debit total nominal". Ici
   on utilise le debit reellement fourni par le(s) reservoir(s) du reseau
   (wdn.reservoir_name_list -- pas un nom code en dur : RNF1 pour
   network_1, River+Lake pour network_2, verifie en lisant les .inp),
   dans la simulation nominale (sans fuite), exactement comme dans
   init.py. Un controle de coherence imprime aussi la somme des demandes
   de jonctions a titre de verification (les deux doivent etre proches
   par conservation de la masse). (Corrige le 2026-09-06 : ce commentaire
   disait encore "2%/10%" alors que TARGET_PCTS valait deja 1%/5% a
   l'epoque -- code et commentaire desaccordes, realignes une premiere
   fois. RE-corrige le 2026-09-08 : TARGET_PCTS est passe entre-temps a
   2%/5% (confirme par Hermione dans config.py le 2026-09-08) sans que ce
   commentaire soit mis a jour -- meme type de desaccord reproduit une
   seconde fois, realigne de nouveau ici. TARGET_PCTS ci-dessous reste la
   seule source de verite : si les deux redivergent un jour, c'est la
   valeur de TARGET_PCTS/config.py qui fait foi, pas ce texte.)

2. "Avec les debits trouves, on deduit C et E qu'on aurait du choisir
   nous-memes." -- E est desormais fixe PAR RESEAU via EMITTER_EXPONENTS
   dans config.py (0.7 pour network_1/rede, 0.9 pour network_2/Net3,
   depuis le 2026-09-06 -- avant cette date, E=0.9 pour les deux). C est
   deduit (pas devine) a partir du debit cible et de ce E, en inversant
   directement l'equation de l'emetteur EPANET :

        Q [L/s] = C * P[m]^E

   en utilisant la pression nominale (sans fuite) au noeud de fuite comme
   premiere estimee. C'est UNIQUEMENT une amorce : ajouter la fuite fait
   un peu baisser la pression locale, donc le debit reellement obtenu
   avec cette amorce est legerement inferieur a la cible. On corrige avec
   1 a quelques simulations EPANET reelles supplementaires (regula falsi)
   jusqu'a 0.2% d'erreur relative.
   C'etait la question de Hermione sur `init_bracket()` dans derive2.py :
   les bornes [1e-6, 0.01] / [1e-4, 5.0] etaient arbitraires (choisies a
   la main pour "couvrir large" sans justification physique). Ici il n'y
   a plus de bornes arbitraires : le point de depart vient directement de
   la physique du probleme.

   Note sur le E different par reseau (2026-09-06) : pour UN SEUL couple
   (debit cible, pression nominale), Q=C*P^E est une equation a deux
   inconnues -- pour N'IMPORTE QUEL E choisi, C=cible/P0^E reproduit
   exactement la meme cible. Changer E ne "debloque" donc pas C en soi ;
   la vraie raison pour laquelle le C calibre de rede semblait "trop
   proche de 0" est que les bornes de recherche CMA-ES de C dans
   burst_problem.py (xl=0, xu=1) sont partagees entre les deux reseaux
   alors que le C reel de rede (~1e-4-1e-3) occupe moins de 0.2% de cet
   intervalle, contre une bonne fraction pour Net3 (~0.2-2). Abaisser E
   pour rede est un ajustement complementaire demande explicitement
   (2026-09-06), pas une correction du probleme de bornes lui-meme (qui
   resterait a traiter separement si besoin : bornes par reseau, ou
   recherche de C en echelle log).

3. "Ces valeurs sont calculees dans le init apres la simulation nominale,
   sauvegardees dans un fichier, puis on met a jour config pour continuer
   le processus habituel." -- ce script reutilise EXACTEMENT le meme code
   de simulation nominale que init.py (WaterNetworkModel + EpanetSimulator,
   sans fuite, sans bruit), calcule tout dessus, sauvegarde le resultat
   complet dans new_methodology_v2.json, PUIS met a jour config.py
   automatiquement (avec sauvegarde horodatee de l'ancien fichier, jamais
   d'ecrasement silencieux). main.py / les scripts de sweep n'ont besoin
   d'aucun changement : ils relisent config.py comme d'habitude.

4. Bruit des capteurs : std = 1% ("small") / 3% ("high") de la moyenne
   PROPRE de chaque capteur (pression ET debit, comme demande le
   2026-09-06 : "ajouter aux moyennes de chaque capteur"), calculee sur
   la meme simulation nominale, en unites natives wntr (m, m3/s) pour
   eviter le bug d'unites historique. Le biais (mean) de chaque capteur
   N'EST PAS touche (instruction explicite du 2026-09-06 : "garde le
   biais comme c'etait") -- seul le std est remplace.

5. Le bloc de commentaire "AUTO-GENERATED SUMMARY" dans config.py (entre
   les marqueurs START/END, juste au-dessus de LEAK_COEFFICIENTS) est
   desormais regenere automatiquement a chaque lancement (fonction
   build_summary_comment ci-dessous), pour que les chiffres commentes ne
   puissent plus se decaler des vraies valeurs actives comme c'est arrive
   avec le "2%/10%" reste par erreur apres le passage a 1%/5%.

6. 2026-09-08 (Hermione) : ajout de 2 nouveaux reseaux -- fossolo
   (network_3 ; capteurs pression 13/25/18, capteur debit pipe 58, noeud
   de fuite 7) et Hanoi (network_4 ; capteurs pression 10/23/18, capteur
   debit pipe 1, noeud de fuite 30) -- pour tester S1/S2 avec les memes
   TARGET_PCTS/NOISE_PCTS que les 2 reseaux existants (2%/5% de fuite,
   1%/3% de bruit, inchanges). IDs verifies directement dans
   fossolo.inp/Hanoi.inp. E (EMITTER_EXPONENTS) mis a 0.9 par defaut pour
   ces 2 nouveaux reseaux dans config.py (valeur de depart de network_2
   avant son propre ajustement) -- pas encore diagnostique pour
   fossolo/Hanoi, a revoir si le C calibre tombe trop pres du bord de
   recherche CMA-ES (meme logique que network_1). Biais des capteurs
   (mean) mis a 0 par defaut (aucun biais specifique demande) -- a
   changer a la main dans config.py si besoin, le std sera de toute
   facon recalcule ici. La boucle sur les reseaux (main(),
   build_summary_comment(), update_config_file()) est desormais pilotee
   par NETWORK_KEYS ci-dessous plutot que par une liste ecrite en dur a 4
   endroits differents (risque d'oubli a chaque reseau ajoute) : pour un
   futur reseau, l'ajouter ici ET dans cfg.NETWORKS/cfg.EMITTER_EXPONENTS
   (config.py), rien d'autre a toucher dans ce fichier.

A LANCER TOI-MEME (aucune simulation n'est faite par Claude) :
    cd Code2
    python compute_new_methodology.py
Duree estimee : ~25-30 simulations EPANET x ~15-20s sur cette machine =
7-9 minutes. Le script imprime sa progression au fur et a mesure.
"""
import json
import re
import shutil
import time
from datetime import date

import wntr

import config as cfg

TARGET_PCTS = {"small": 0.02, "big": 0.05}
NOISE_PCTS = {"sensor_noise_small": 0.01, "sensor_noise_high": 0.03}
TOL_REL = 0.002
MAX_REFINE_EVALS = 12
TODAY = date.today().isoformat()

# 2026-09-08 : liste explicite des reseaux traites par ce script (avant,
# "network_1"/"network_2" etaient repetes en dur a 4 endroits differents
# -- main(), build_summary_comment() x2, update_config_file() x2 --
# risque d'oubli a chaque ajout de reseau, corrige ici une fois pour
# toutes).
# 2026-09-09 (Hermione) : network_3 (fossolo) et network_4 (Hanoi) retires
# de la liste active -- juges "bizarres" (Hanoi en particulier : elevation
# plate sur tout le reseau, C calibre tres au-dessus des bornes de
# recherche CMA-ES ; fossolo demandait un changement de noeud de fuite).
# On revient a rede + Net3 uniquement. Leurs definitions completes restent
# dans config.py (NETWORKS/EMITTER_EXPONENTS/LEAK_COEFFICIENTS, rien
# supprime) au cas ou on veuille y revenir -- il suffirait de les rajouter
# ici. Etat d'avant ce retrait : compute_new_methodology_backup_2026-09-09_avant_retrait_fossolo_hanoi.py.
NETWORK_KEYS = ["network_2", "network_5"]


# ---------------------------------------------------------------------
# 1. Simulation nominale (identique a init.py : pas de fuite, pas de bruit)
# ---------------------------------------------------------------------
def run_nominal_simulation(network_key):
    net = cfg.NETWORKS[network_key]
    wdn = wntr.network.WaterNetworkModel(net["file"])
    wdn.options.time.duration = cfg.nbr_hour * 3600
    wdn.options.time.hydraulic_timestep = cfg.time_step
    wdn.options.time.report_timestep = cfg.time_step
    sim = wntr.sim.EpanetSimulator(wdn)
    result = sim.run_sim(save_hyd=False, use_hyd=False, version=2.2, convergence_error=True)
    return wdn, result


def source_flow_lps(wdn, result, junction_demand_lps_for_sanity_check):
    """Debit moyen fourni par le(s) reservoir(s) du reseau (pas les
    reservoirs de stockage/tanks -- wdn.reservoir_name_list exclut deja
    les Tanks par construction wntr), sur les 24h de la simulation
    nominale. C'est directement "le debit de la source ou des sources en
    regime nominal" demande.

    Note sur le signe : la convention de signe de wntr pour la colonne
    "demand" d'un Reservoir n'est pas re-verifiee ici en executant du
    code (on n'execute rien sans que Hermione le lance elle-meme) --  on
    prend donc la valeur absolue de la somme, et on l'imprime a cote de
    la somme brute et du controle de coherence ci-dessous pour que ce
    soit visible et verifiable au premier lancement, plutot que suppose.
    """
    reservoir_names = wdn.reservoir_name_list
    if not reservoir_names:
        raise ValueError(f"Aucun reservoir trouve dans {wdn.name} -- verifier le fichier .inp")
    demand = result.node["demand"].loc[:, reservoir_names]
    raw_mean_lps = float(demand.sum(axis=1).mean()) * 1000.0
    source_lps = abs(raw_mean_lps)
    rel_diff = abs(source_lps - junction_demand_lps_for_sanity_check) / junction_demand_lps_for_sanity_check
    print(f"    reservoir(s) = {reservoir_names}")
    print(f"    debit source (brut, signe wntr) = {raw_mean_lps:.6f} L/s ; "
          f"|source| = {source_lps:.6f} L/s")
    print(f"    controle de coherence vs somme des demandes de jonctions "
          f"({junction_demand_lps_for_sanity_check:.6f} L/s) : ecart relatif = {rel_diff*100:.3f}% "
          f"({'OK (<5%)' if rel_diff < 0.05 else 'ATTENTION : ecart > 5%, a examiner avant de faire confiance a cette cible'})")
    return source_lps


def junction_demand_total_lps(wdn, result, exclude_nodes):
    junctions = [n for n in wdn.junction_name_list if n not in exclude_nodes]
    demand = result.node["demand"].loc[:, junctions]
    return float(demand.sum(axis=1).mean()) * 1000.0


def sensor_means(result, pressure_sensors, flow_sensor):
    means = {}
    for s in pressure_sensors:
        means[s] = {"type": "pressure", "mean_native": float(result.node["pressure"].loc[:, s].mean())}
    for s in flow_sensor:
        means[s] = {"type": "flow", "mean_native": float(result.link["flowrate"].loc[:, s].mean())}
    return means


# ---------------------------------------------------------------------
# 2. Simulation AVEC fuite, pour un C candidat donne (identique a init.py)
# ---------------------------------------------------------------------
def leak_extra_lps(network_key, coef, exponent, baseline_leak_node_lps):
    net = cfg.NETWORKS[network_key]
    wdn = wntr.network.WaterNetworkModel(net["file"])
    wdn.options.time.duration = cfg.nbr_hour * 3600
    wdn.options.time.hydraulic_timestep = cfg.time_step
    wdn.options.time.report_timestep = cfg.time_step
    leak = wdn.get_node(net["leak_node"])
    leak.emitter_coefficient = coef / 1000.0  # meme convention que init.py/burst_problem.py
    wdn.options.hydraulic.emitter_exponent = exponent
    sim = wntr.sim.EpanetSimulator(wdn)
    result = sim.run_sim(save_hyd=False, use_hyd=False, version=2.2, convergence_error=True)
    leak_demand = result.node["demand"].loc[:, net["leak_node"]]
    total_lps = float(leak_demand.mean()) * 1000.0
    return total_lps - baseline_leak_node_lps


# ---------------------------------------------------------------------
# 3. Amorce analytique pour C (remplace les bornes arbitraires de derive2.py)
# ---------------------------------------------------------------------
def analytical_seed_coef(target_extra_lps, baseline_pressure_leak_node_m, exponent):
    """Inverse directement Q[L/s] = C * P[m]^E avec la pression NOMINALE
    (sans fuite) au noeud de fuite. Uniquement un point de depart : la
    fuite elle-meme fait baisser P localement, donc le debit reel avec ce
    C sera un peu sous la cible -- affine ensuite par simulation reelle.
    """
    if baseline_pressure_leak_node_m <= 0:
        raise ValueError(
            f"Pression nominale au noeud de fuite non positive ({baseline_pressure_leak_node_m} m) "
            "-- impossible d'inverser l'equation de l'emetteur, verifier le noeud de fuite."
        )
    return target_extra_lps / (baseline_pressure_leak_node_m ** exponent)


def solve_coef(network_key, size, target_extra_lps, exponent, baseline_leak_node_lps, p0_leak_node_m):
    """Trouve C tel que leak_extra_lps(...) ~= target_extra_lps, en
    partant de l'amorce analytique puis en raffinant par regula falsi
    (secante avec encadrement) contre de vraies simulations EPANET.
    `exponent` doit etre le E PROPRE au reseau (cfg.EMITTER_EXPONENTS[network_key]),
    pas cfg.emitter_exponent (qui ne reflete que le NETWORK_TYPE actif).

    Retourne (C, extra_lps, history, converged). converged=False dans 2 cas
    distincts, corriges le 2026-09-08 (avant cette date, les deux etaient
    silencieusement etiquetes "CONVERGE" par process_network, masquant un
    vrai probleme -- vu sur fossolo/big : C a diverge jusqu'a 6.8e8 sans
    jamais s'approcher de la cible, pour une erreur relative finale de 17%) :
      1. L'encadrement (bracket-expansion) n'a pas reussi a depasser la
         cible apres 8 essais -- Q(C) semble plafonner (probablement une
         limite hydraulique reelle pres du noeud de fuite : la pression
         locale s'effondre avant que le debit cible soit atteignable, quel
         que soit C). Continuer vers la regula falsi extrapolerait HORS
         d'un encadrement valide contre une courbe concave -- exactement
         ce qui a produit le C=6.8e8 de fossolo/big. On s'arrete la.
      2. L'encadrement a reussi mais la regula falsi n'a pas atteint
         TOL_REL apres MAX_REFINE_EVALS iterations.
    Dans les deux cas, le C retourne est le meilleur point trouve mais NE
    DOIT PAS etre considere fiable sans verification manuelle -- voir le
    message affiche et le champ "converged" dans new_methodology_v2.json /
    le marqueur dans le resume auto-genere de config.py.
    """
    history = []

    c_seed = analytical_seed_coef(target_extra_lps, p0_leak_node_m, exponent)
    f_seed = leak_extra_lps(network_key, c_seed, exponent, baseline_leak_node_lps)
    history.append({"c": c_seed, "extra": f_seed, "note": "amorce analytique (Q=C*P0^E)"})
    print(f"    [{network_key}/{size}] amorce analytique (E={exponent}): C={c_seed:.8g} -> extra={f_seed:.6f} L/s "
          f"(cible={target_extra_lps:.6f} L/s)")

    rel_err = abs(f_seed - target_extra_lps) / target_extra_lps
    if rel_err < TOL_REL:
        return c_seed, f_seed, history, True

    # Deuxieme point : la fuite fait baisser P localement, donc le debit
    # reel avec c_seed est en general legerement EN DESSOUS de la cible
    # -- on augmente C pour compenser. On encadre en augmentant jusqu'a
    # depasser la cible si besoin, sinon on diminue si on l'a deja
    # depassee (rare, mais possible pour de tres grosses fuites).
    lo, hi = c_seed, c_seed
    flo, fhi = f_seed, f_seed
    if f_seed < target_extra_lps:
        hi = c_seed * 1.2
        tries = 0
        bracket_ok = False
        while True:
            fhi = leak_extra_lps(network_key, hi, exponent, baseline_leak_node_lps)
            history.append({"c": hi, "extra": fhi, "note": "encadrement (hausse)"})
            print(f"    [{network_key}/{size}] encadrement: C={hi:.8g} -> extra={fhi:.6f} L/s")
            if fhi >= target_extra_lps:
                bracket_ok = True
                break
            if tries >= 8:
                break
            hi *= 1.3
            tries += 1
        if not bracket_ok:
            print(f"    [{network_key}/{size}] ATTENTION -- NON CONVERGE : la cible "
                  f"({target_extra_lps:.6f} L/s) n'a pas ete depassee apres {tries + 1} "
                  f"essais d'encadrement (C jusqu'a {hi:.6g}, extra max atteint "
                  f"{fhi:.6f} L/s). Q(C) semble plafonner -- possible limite "
                  f"hydraulique reelle au noeud de fuite, pas seulement un C trop "
                  f"petit. Arret ici plutot que d'extrapoler hors d'un encadrement "
                  f"valide -- retourne le meilleur point trouve, NON CONVERGE.")
            return hi, fhi, history, False
    else:
        lo = c_seed * 0.8
        tries = 0
        bracket_ok = False
        while True:
            flo = leak_extra_lps(network_key, lo, exponent, baseline_leak_node_lps)
            history.append({"c": lo, "extra": flo, "note": "encadrement (baisse)"})
            print(f"    [{network_key}/{size}] encadrement: C={lo:.8g} -> extra={flo:.6f} L/s")
            if flo <= target_extra_lps:
                bracket_ok = True
                break
            if tries >= 8:
                break
            lo *= 0.7
            tries += 1
        if not bracket_ok:
            print(f"    [{network_key}/{size}] ATTENTION -- NON CONVERGE : la cible "
                  f"({target_extra_lps:.6f} L/s) n'a pas ete atteinte par le bas apres "
                  f"{tries + 1} essais d'encadrement (C jusqu'a {lo:.6g}, extra min "
                  f"atteint {flo:.6f} L/s). Arret ici plutot que d'extrapoler hors "
                  f"d'un encadrement valide -- retourne le meilleur point trouve, "
                  f"NON CONVERGE.")
            return lo, flo, history, False

    for _ in range(MAX_REFINE_EVALS):
        if abs(fhi - flo) < 1e-15:
            mid = (lo + hi) / 2
        else:
            mid = lo + (target_extra_lps - flo) * (hi - lo) / (fhi - flo)
        fmid = leak_extra_lps(network_key, mid, exponent, baseline_leak_node_lps)
        history.append({"c": mid, "extra": fmid, "note": "regula falsi"})
        rel_err = abs(fmid - target_extra_lps) / target_extra_lps
        print(f"    [{network_key}/{size}] raffinement: C={mid:.8g} -> extra={fmid:.6f} L/s "
              f"(erreur relative={rel_err*100:.4f}%)")
        if rel_err < TOL_REL:
            return mid, fmid, history, True
        if fmid < target_extra_lps:
            lo, flo = mid, fmid
        else:
            hi, fhi = mid, fmid

    print(f"    [{network_key}/{size}] ATTENTION -- NON CONVERGE : encadrement valide "
          f"mais {MAX_REFINE_EVALS} iterations de regula falsi n'ont pas suffi a "
          f"atteindre {TOL_REL*100:.2f}% d'erreur relative (dernier point : "
          f"erreur={rel_err*100:.4f}%). Retourne le meilleur point trouve, NON "
          f"CONVERGE.")
    return mid, fmid, history, False


# ---------------------------------------------------------------------
# 4. Boucle principale : pour chaque reseau, simulation nominale une
#    seule fois, puis calcul des 2 tailles de fuite + du bruit dessus.
# ---------------------------------------------------------------------
def process_network(network_key):
    net = cfg.NETWORKS[network_key]
    print(f"\n=== {network_key} : simulation nominale (sans fuite, sans bruit) ===")
    wdn, result = run_nominal_simulation(network_key)

    junction_total_lps = junction_demand_total_lps(wdn, result, net["exclude_nodes"])
    src_lps = source_flow_lps(wdn, result, junction_total_lps)

    means = sensor_means(result, net["pressure_sensors"], net["flow_sensor"])
    for s, m in means.items():
        print(f"    capteur {s} ({m['type']}): moyenne = {m['mean_native']:.8f} (unites natives wntr)")

    baseline_leak_node_lps = float(result.node["demand"].loc[:, net["leak_node"]].mean()) * 1000.0
    p0_leak_node_m = float(result.node["pressure"].loc[:, net["leak_node"]].mean())
    print(f"    noeud de fuite {net['leak_node']}: demande nominale = {baseline_leak_node_lps:.6f} L/s, "
          f"pression nominale = {p0_leak_node_m:.6f} m")

    # E propre a CE reseau (cfg.EMITTER_EXPONENTS[network_key]) -- surtout
    # PAS cfg.emitter_exponent, qui ne vaut que pour le NETWORK_TYPE
    # actuellement actif dans config.py et donnerait le mauvais E a
    # l'autre reseau de la boucle (bug corrige le 2026-09-06 : c'etait
    # sans consequence tant que E=0.9 pour les deux, mais aurait donne un
    # resultat faux silencieusement des que E differe par reseau).
    exponent = cfg.EMITTER_EXPONENTS[network_key]
    print(f"    E utilise pour ce reseau = {exponent} (cfg.EMITTER_EXPONENTS['{network_key}'])")

    leaks = {}
    for size, pct in TARGET_PCTS.items():
        target_extra_lps = pct * src_lps
        coef, realized_extra, history, converged = solve_coef(
            network_key, size, target_extra_lps, exponent, baseline_leak_node_lps, p0_leak_node_m
        )
        realized_pct = realized_extra / src_lps
        # 2026-09-08 : n'affiche "CONVERGE" que si solve_coef l'a reellement
        # atteint -- avant, ce label etait affiche inconditionnellement,
        # masquant les cas ou le C retourne est juste "le meilleur trouve"
        # (voir solve_coef).
        status = "CONVERGE" if converged else "NON CONVERGE -- NE PAS UTILISER SANS VERIFICATION"
        print(f"    [{size}] {status}: cible={pct*100:.0f}% du debit source ({target_extra_lps:.6f} L/s) "
              f"-> C={coef:.8g} (E={exponent}), realise={realized_extra:.6f} L/s ({realized_pct*100:.4f}%), "
              f"{len(history)} simulations")
        leaks[size] = {
            "target_pct": pct, "target_extra_lps": target_extra_lps,
            "coef": coef, "exponent": exponent,
            "realized_extra_lps": realized_extra, "realized_pct": realized_pct,
            "n_simulations": len(history), "history": history,
            "converged": converged,
        }

    noise = {}
    for noise_key, pct in NOISE_PCTS.items():
        noise[noise_key] = {
            s: {"std": pct * abs(m["mean_native"]), "pct": pct,
                "sensor_type": m["type"], "baseline_mean_native": m["mean_native"]}
            for s, m in means.items()
        }

    return {
        "source_flow_lps": src_lps,
        "junction_demand_total_lps_crosscheck": junction_total_lps,
        "reservoir_names": wdn.reservoir_name_list,
        "leak_node": net["leak_node"],
        "leak_node_baseline_lps": baseline_leak_node_lps,
        "leak_node_baseline_pressure_m": p0_leak_node_m,
        "sensor_means": means,
        "leaks": leaks,
        "noise": noise,
    }


# ---------------------------------------------------------------------
# 5. Mise a jour de config.py (sauvegarde horodatee, puis remplacement
#    cible du dict LEAK_COEFFICIENTS, du bloc de commentaire
#    AUTO-GENERATED SUMMARY, et des seuls champs "std" de
#    sensor_noise_small/high -- le "mean"/biais n'est jamais touche, et
#    EMITTER_EXPONENTS n'est jamais reecrit non plus : c'est une entree
#    choisie a la main, pas une valeur deduite par ce script).
# ---------------------------------------------------------------------
def format_coef(x):
    return repr(round(x, 10))


def build_summary_comment(results):
    """Regenere le bloc de commentaire entre les marqueurs
    AUTO-GENERATED SUMMARY dans config.py, pour que les chiffres commentes
    ne puissent plus devenir perimes (c'est exactement ce qui est arrive
    au commentaire "2%/10%" reste apres le passage reel a 1%/5% -- corrige
    a la main le 2026-09-06, cette fonction evite que ca se reproduise).
    """
    lines = []
    lines.append("# === AUTO-GENERATED SUMMARY (compute_new_methodology.py) -- START ===")
    lines.append(f"# Regenere automatiquement le {TODAY} par compute_new_methodology.py -- ne pas")
    lines.append("# editer ce bloc a la main (il sera ecrase au prochain lancement du script).")
    lines.append("#")
    lines.append("#   reseau       taille  cible   C derive       E    debit realise    % reel")
    for network_key in NETWORK_KEYS:
        for size in ["small", "big"]:
            L = results[network_key]["leaks"][size]
            flag = "" if L.get("converged", True) else "   *** NON CONVERGE -- NE PAS UTILISER ***"
            lines.append(
                f"#   {network_key:<11} {size:<6} {L['target_pct']*100:>4.0f}%   "
                f"{L['coef']:<14.8g} {L['exponent']:<4} {L['realized_extra_lps']:>10.6f} L/s   "
                f"{L['realized_pct']*100:>6.4f}%{flag}"
            )
    lines.append("#")
    lines.append("# Debit source (regime nominal, moyenne sur 24h) :")
    for network_key in NETWORK_KEYS:
        r = results[network_key]
        lines.append(
            f"#   {network_key}: reservoirs={r['reservoir_names']}, "
            f"debit_source={r['source_flow_lps']:.6f} L/s "
            f"(controle somme-jonctions={r['junction_demand_total_lps_crosscheck']:.6f} L/s)"
        )
    lines.append("#")
    lines.append("# Details complets (toutes les simulations intermediaires de chaque C) :")
    lines.append("# new_methodology_v2.json")
    lines.append("# === AUTO-GENERATED SUMMARY (compute_new_methodology.py) -- END ===")
    return "\n".join(lines)


def _find_balanced_brace_block(text, marker):
    """Trouve `marker` (doit se terminer par '{', ex. '"network_3": {')
    dans `text` et retourne (open_idx, close_idx) : les indices de
    l'accolade ouvrante et de sa fermante correspondante, en comptant les
    accolades imbriquees (pas juste la premiere '}' venue).

    2026-09-08 : ecrit pour corriger un bug latent dans la mise a jour du
    bruit des capteurs (voir plus bas) -- une regex globale sur tout
    config.py attrapait le PREMIER "<capteur>": {"mean":...,"std":...}
    trouve n'importe ou dans le fichier, sans savoir s'il etait dans
    sensor_noise_small, sensor_noise_high, OU MEME dans le mauvais reseau
    (ex. le capteur "18" existe a la fois dans fossolo et Hanoi). Cette
    fonction permet d'isoler le bloc texte exact avant d'y appliquer le
    remplacement.
    """
    start = text.find(marker)
    if start == -1:
        raise ValueError(f"marqueur introuvable : {marker!r}")
    open_idx = start + len(marker) - 1
    if text[open_idx] != "{":
        raise ValueError(f"le marqueur {marker!r} ne se termine pas par '{{'")
    depth = 0
    i = open_idx
    while i < len(text):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return open_idx, i
        i += 1
    raise ValueError(f"accolade fermante non trouvee pour {marker!r}")


def update_config_file(results):
    backup_name = f"config_backup_{TODAY}_avant_v2.py"
    shutil.copyfile("config.py", backup_name)
    print(f"\nAncien config.py sauvegarde dans {backup_name} (jamais ecrase).")

    with open("config.py", encoding="utf-8", newline="") as f:
        text = f.read()

    # --- LEAK_COEFFICIENTS (construit dynamiquement pour tous les
    # reseaux de NETWORK_KEYS -- avant le 2026-09-08 ce bloc etait ecrit
    # en dur pour exactement network_1/network_2, il fallait le retoucher
    # a la main a chaque reseau ajoute) ---
    leak_lines = ["LEAK_COEFFICIENTS = {"]
    for network_key in NETWORK_KEYS:
        leak_lines.append(f"    \"{network_key}\": {{")
        leak_lines.append(f"        \"small\": {format_coef(results[network_key]['leaks']['small']['coef'])},")
        leak_lines.append(f"        \"big\": {format_coef(results[network_key]['leaks']['big']['coef'])},")
        leak_lines.append("    },")
    leak_lines.append("}")
    new_leak_block = "\n".join(leak_lines)
    text, n = re.subn(r"LEAK_COEFFICIENTS = \{.*?\n\}", lambda m_: new_leak_block, text, count=1, flags=re.DOTALL)
    if n != 1:
        raise RuntimeError("Impossible de localiser le bloc LEAK_COEFFICIENTS dans config.py -- "
                            "aucune modification ecrite, config.py inchange.")

    # --- AUTO-GENERATED SUMMARY (empeche les commentaires numeriques de devenir perimes) ---
    summary_block = build_summary_comment(results)
    text, n = re.subn(
        r"# === AUTO-GENERATED SUMMARY \(compute_new_methodology\.py\) -- START ===.*?"
        r"# === AUTO-GENERATED SUMMARY \(compute_new_methodology\.py\) -- END ===",
        lambda m_: summary_block, text, count=1, flags=re.DOTALL
    )
    if n != 1:
        raise RuntimeError(
            "Impossible de localiser le bloc AUTO-GENERATED SUMMARY dans config.py -- "
            "aucune modification ecrite, config.py inchange. (Ce marqueur doit exister deja dans "
            "config.py pour que la mise a jour automatique fonctionne -- voir config.py actuel.)"
        )

    # --- sensor_noise std (mean/biais laisse tel quel) ---
    # 2026-09-08 : re-ecrit pour cibler precisement le bloc
    # NETWORKS["<network_key>"]["<noise_key>"] via comptage d'accolades
    # equilibre (_find_balanced_brace_block), au lieu d'une regex globale
    # sur tout le texte. BUG CORRIGE ICI : l'ancienne regex attrapait le
    # PREMIER "<capteur>": {"mean":...,"std":...} trouve n'importe ou dans
    # config.py -- pour un meme capteur, le bloc "sensor_noise_high"
    # apparait AVANT "sensor_noise_small" dans le fichier, donc le
    # remplacement "small" tombait systematiquement sur l'entree "high"
    # (elle-meme ecrasee juste apres par le vrai remplacement "high"), et
    # l'entree "small" n'etait JAMAIS touchee. Invisible pour network_1/2
    # car leurs valeurs "small" dataient d'un run anterieur et restaient
    # numeriquement valides (meme reseau physique, memes moyennes
    # capteurs) -- devenu visible avec fossolo/Hanoi (network_3/4) dont le
    # placeholder mean=0/std=0 n'a jamais ete remplace pour "small"
    # (rapporte par Hermione le 2026-09-08). Meme classe de bug pour un
    # capteur partage entre 2 reseaux (ex. "18", present a la fois dans
    # fossolo et Hanoi) -- corrige du meme coup par le scoping.
    networks_marker = "NETWORKS = {"
    nd_open, nd_close = _find_balanced_brace_block(text, networks_marker)
    networks_block = text[nd_open:nd_close + 1]

    for network_key in NETWORK_KEYS:
        net_marker = f'"{network_key}": {{'
        net_open, net_close = _find_balanced_brace_block(networks_block, net_marker)
        net_block = networks_block[net_open:net_close + 1]

        for noise_key in ["sensor_noise_small", "sensor_noise_high"]:
            noise_marker = f'"{noise_key}": {{'
            n_open, n_close = _find_balanced_brace_block(net_block, noise_marker)
            noise_block = net_block[n_open:n_close + 1]

            for sensor, vals in results[network_key]["noise"][noise_key].items():
                new_std = vals["std"]
                # cible precisement l'entree de CE capteur DANS CE bloc de
                # bruit deja isole (ex: "N28": {"mean": 6, "std": 1.559}) --
                # pour ne jamais toucher au "mean".
                pattern = re.compile(
                    r'("' + re.escape(sensor) + r'":\s*\{"mean":\s*[0-9.eE+-]+,\s*"std":\s*)([0-9.eE+-]+)(\})'
                )
                noise_block, n = pattern.subn(
                    lambda m_: m_.group(1) + repr(new_std) + m_.group(3), noise_block, count=1
                )
                if n != 1:
                    raise RuntimeError(
                        f"Impossible de localiser l'entree du capteur {sensor} dans {noise_key} "
                        f"({network_key}) -- aucune modification ecrite, config.py inchange."
                    )

            net_block = net_block[:n_open] + noise_block + net_block[n_close + 1:]

        networks_block = networks_block[:net_open] + net_block + networks_block[net_close + 1:]

    text = text[:nd_open] + networks_block + text[nd_close + 1:]

    with open("config.py", "w", encoding="utf-8", newline="") as f:
        f.write(text)
    print("config.py mis a jour (LEAK_COEFFICIENTS + resume auto-genere + std des bruits ; "
          "le biais/mean et EMITTER_EXPONENTS n'ont pas ete touches).")


def main():
    t0 = time.time()
    results = {}
    for network_key in NETWORK_KEYS:
        results[network_key] = process_network(network_key)

    with open("new_methodology_v2.json", "w") as f:
        json.dump(results, f, indent=2)
    print(f"\nResultats complets sauvegardes dans new_methodology_v2.json ({time.time()-t0:.0f}s)")

    # 2026-09-08 : resume bien visible des scenarios NON CONVERGES avant
    # d'ecrire config.py -- le C retourne pour ceux-la est ecrit quand meme
    # (pour ne pas bloquer la mise a jour des autres reseaux/tailles qui,
    # eux, ont convergé), mais ne doit pas etre utilise dans une experience
    # CMA-ES sans revoir le noeud de fuite ou la cible pour ce cas.
    non_converged = [
        (network_key, size)
        for network_key, r in results.items()
        for size, L in r["leaks"].items()
        if not L["converged"]
    ]
    if non_converged:
        print(f"\n{'!' * 60}")
        print(f"ATTENTION : {len(non_converged)} scenario(s) N'ONT PAS CONVERGE. Le C "
              f"ecrit dans config.py pour ces cas est juste le meilleur point trouve, "
              f"PAS une calibration fiable -- A NE PAS UTILISER dans une experience "
              f"CMA-ES sans revoir le noeud de fuite ou la cible :")
        for network_key, size in non_converged:
            L = results[network_key]["leaks"][size]
            print(f"  - {network_key}/{size} : cible={L['target_pct']*100:.0f}%, "
                  f"realise seulement {L['realized_pct']*100:.4f}% (C={L['coef']:.6g})")
        print(f"{'!' * 60}\n")

    update_config_file(results)

    # Reimport pour verifier que config.py reste valide et lisible.
    import importlib
    importlib.reload(cfg)
    print("\nVerification : config.py se recharge sans erreur.")
    print("LEAK_COEFFICIENTS =", cfg.LEAK_COEFFICIENTS)
    print("EMITTER_EXPONENTS =", cfg.EMITTER_EXPONENTS)
    print(f"\nTermine en {time.time()-t0:.0f}s. Prochaine etape : python build_excel_v2.py")


if __name__ == "__main__":
    main()

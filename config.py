# ============================================================
# NETWORK SELECTION: change this value to switch networks
# Options: "network_1" (rede-sub-a-alt), "network_2" (Net3_LPS),
# "network_3" (fossolo, ajoute le 2026-09-08), "network_4" (Hanoi,
# ajoute le 2026-09-08)
# ============================================================
NETWORK_TYPE = "network_2"

# ============================================================
# SENSOR NOISE TYPE: "sensor_noise_small" or "sensor_noise_high"
# ============================================================
SENSOR_NOISE_TYPE = "sensor_noise_high"

# ============================================================
# Leak size: "small" or "big"
# ============================================================
LEAK_SIZE = "small"

# Global parameters
nbr_hour = 24
time_step = 300
report_time = 300

# ============== 2026-09-06 EMITTER EXPONENT E (per network, CURRENT) ==============
# E used to be a single flat value (0.9) for both networks. Hermione
# noted the calibrated C for rede ends up very close to 0 (see
# LEAK_COEFFICIENTS below) and asked whether freeing E could help.
# Answer worked out together: NO -- for a single (target flow, nominal
# pressure) pair, Q = C*P^E is one equation with two unknowns, so for
# ANY E there is a C that reproduces the same target (C = target/P0^E).
# Freeing E does not add information; it just traces the same
# identifiability ridge already diagnosed for Net3's C non-convergence.
# The real reason rede's C looks "too close to 0" is that C's CMA-ES
# search bounds (xl=0, xu=1 in burst_problem.py, line ~459) are shared
# across both networks regardless of true scale -- rede's true C
# (~1e-4-1e-3) sits in under 0.2% of that [0,1] interval, vs Net3's
# (~0.2-2) which uses a healthy chunk of it.
# Per instruction (2026-09-06), E is set per network by hand instead:
# lower for rede so its calibrated C moves further from the near-zero
# edge of the search interval. This does NOT fix the search-bound-scale
# issue by itself (see options discussed in chat: per-network C bounds,
# or searching C in log-space) -- it is a separate, complementary tweak.
EMITTER_EXPONENTS = {
    # 2026-09-09 (Hermione) : rede ramene a 0.9 (comme network_2) -- le
    # 0.7 choisi le 2026-09-06 etait un ajustement complementaire (pour
    # eloigner le C calibre du bord bas des bornes CMA-ES), pas une
    # correction du vrai probleme (bornes de C partagees, voir la borne
    # C elle-meme retouchee ci-dessous dans burst_problem.py). Ancien E
    # avant ce changement : 0.7 (voir config_backup_2026-09-09_avant_E_rede_0.9.py).
    # IMPORTANT : LEAK_COEFFICIENTS["network_1"] ci-dessous est ENCORE
    # calibre pour l'ANCIEN E=0.7 -- perime des que E passe a 0.9 (Q=C*P^E
    # depend de E, donc C doit etre recalcule). Relancer
    # `python compute_new_methodology.py` avant tout sweep sur network_1.
    "network_1": 0.9,
    "network_2": 0.9,
    # 2026-09-08 : network_3 (fossolo) et network_4 (Hanoi) ajoutes.
    # Valeur de depart = 0.9 (comme network_2 avant son propre
    # ajustement), pas encore diagnostiquee pour ces 2 reseaux -- a
    # revoir a la baisse si le C calibre par compute_new_methodology.py
    # se retrouve trop pres du bord de l'intervalle de recherche CMA-ES
    # (meme logique que pour network_1, voir note ci-dessus).
    "network_3": 0.9,
    "network_4": 0.9,
    "network_5": 0.9,

}
emitter_exponent = EMITTER_EXPONENTS[NETWORK_TYPE]

# 2026-09-03: temporarily set to 1 (no extra weighting of flow vs
# pressure in the objective) to test whether the flow-heavy weighting
# (previously 5) is what prevents the emitter coefficient C from
# converging correctly on Net3 -- see the (C,E) identifiability
# diagnosis discussed for Net3/S1-S2. Was 5. [test annule : la valeur
# est restee a 5 jusqu'au 2026-09-28.]
#
# 2026-09-28 (Hermione) : 5 -> 1, en meme temps que le passage de la
# fonction objectif en chi2 standardise (burst_problem.py). Raison : les
# residus y sont maintenant adimensionnels (divises par le sigma de leur
# propre capteur), donc pression et debit sont deja commensurables et un
# poids de 1 est le point de depart naturel. Dans l'ancienne formule ce
# coefficient devait a lui seul franchir 4 ordres de grandeur entre des
# metres et des m3/s, ce qu'il ne faisait pas. Le parametre est conserve
# (et non supprime) pour permettre un test de sensibilite a lambda.
# Doit rester coherent avec flow_weights dans init.py.
#
# 2026-10-01 (Hermione) : 1 -> 5, retour a la formule d'objectif d'origine
# dans burst_problem.py (chi2 abandonne, voir le commentaire date la-bas
# et claude/experiment_v7_ga_chi2_resultat.md : aucun gain mesure). 5 est
# la valeur coherente avec CETTE formule-ci, pas avec le chi2.
# 2026-10-06 error_flow_coef = 5 -> 1  retour à la config de v11
error_flow_coef = 5
n_processes = 14

# Emitter coefficients according to leak size and network.
#
# ============== 2026-09-06 METHODOLOGY (leak magnitude, CURRENT) ==============
# LEAK MAGNITUDE: 1% ("small") / 5% ("big") of the MEAN FLOW SUPPLIED BY
# THE NETWORK'S RESERVOIR(S) in the nominal (no-leak) simulation -- SAME
# rule on both WDNs. Corrected 2026-09-06: an earlier version of this
# derivation (derive2.py / new_methodology_2pct10pct.json) used 2%/10% of
# the SUM OF JUNCTION DEMANDS instead, which Hermione pointed out was not
# what she asked for ("le debit moyen de la source ou des sources en
# regime nominal"). Current script: compute_new_methodology.py, which
# also cross-checks the two quantities (they should be close by
# conservation of mass) and prints a warning if they diverge by >5%.
# Reservoirs used (verified by reading the .inp files directly, via
# wdn.reservoir_name_list -- not hard-coded): network_1 -> RNF1;
# network_2 -> River, Lake (the 3 Tanks are internal storage, already
# excluded from the candidate leak-node list, and are not counted as a
# "source" here either).
# 2026-09-08 : network_3 (fossolo) -> reservoir 37 ; network_4 (Hanoi)
# -> reservoir 1 (aucun Tank dans ces 2 reseaux) -- verifie en lisant
# fossolo.inp / Hanoi.inp directement.
#
# C is deduced (not guessed) for the FIXED exponent E =
# EMITTER_EXPONENTS[network] above, by inverting the EPANET emitter
# equation Q[L/s] = C*P[m]^E using the leak node's own nominal pressure
# as a first estimate, then refining with a few real EPANET simulations
# (regula falsi) until within 0.2% of the target -- see
# compute_new_methodology.py for the full method and reasoning (it
# replaces the arbitrary, unjustified bisection brackets an earlier
# version of this script used).
#
# Values below are from the last completed run of
# compute_new_methodology.py (2026-09-06, source-flow basis, target
# 1%/5%). IMPORTANT: this run used E=0.9 for BOTH networks (the flat
# value, before the per-network EMITTER_EXPONENTS change above) --
# rede's C below has NOT yet been recalibrated at E=0.7. Re-run
# compute_new_methodology.py to refresh these numbers for rede; it will
# also rewrite this comment block automatically (see the AUTO-GENERATED
# marker below) so it cannot go stale like this again.
#
#                 target             realized leak flow      % of source
#   network_1 small (1%):  coef=0.00020651248   0.007209 L/s     1.0000%  (E=0.9, TO REFRESH at E=0.7)
#   network_1 big   (5%):  coef=0.001042605     0.036044 L/s     5.0001%  (E=0.9, TO REFRESH at E=0.7)
#   network_2 small (1%):  coef=0.22464576      7.101739 L/s     0.9980%  (E=0.9)
#   network_2 big   (5%):  coef=1.1318707       35.578135 L/s    5.0000%  (E=0.9)
#
# Full derivation (all intermediate evaluations) saved in
# new_methodology_v2.json, reproducible by re-running
# compute_new_methodology.py.
#
# === AUTO-GENERATED SUMMARY (compute_new_methodology.py) -- START ===
# Regenere automatiquement le 2026-10-02 par compute_new_methodology.py -- ne pas
# editer ce bloc a la main (il sera ecrase au prochain lancement du script).
#
#   reseau       taille  cible   C derive       E    debit realise    % reel
#   network_2   small     2%   0.45096407     0.9   14.231241 L/s   2.0000%
#   network_2   big       5%   1.1318707      0.9   35.578135 L/s   5.0000%
#   network_5   small     2%   0.52544303     0.9    5.830450 L/s   2.0004%
#   network_5   big       5%   1.3961058      0.9   14.583586 L/s   5.0037%
#
# Debit source (regime nominal, moyenne sur 24h) :
#   network_2: reservoirs=['River', 'Lake'], debit_source=711.564720 L/s (controle somme-jonctions=690.653920 L/s)
#   network_5: reservoirs=['28'], debit_source=291.457713 L/s (controle somme-jonctions=291.457713 L/s)
#
# Details complets (toutes les simulations intermediaires de chaque C) :
# new_methodology_v2.json
# === AUTO-GENERATED SUMMARY (compute_new_methodology.py) -- END ===
#
# ============== 2026-09-02 METHODOLOGY (leak magnitude) -- SUPERSEDED ==============
# The block below documents the 1%%/3%%-of-nominal-demand methodology (Yang et
# al. 2023) that was tried on 2026-09-02, itself superseding the original flat
# values (small=0.2, big=0.8 both networks, later small=0.1/big=0.2 for
# network_1). Kept below for reference only -- NOT currently in effect.
#   network_2 small (1%):  coef=0.226517     6.905 L/s            1.00%
#   network_2 big   (3%):  coef=0.681953    20.722 L/s            3.00%
#   network_1 small (1%):  coef=0.00017929   0.00709 L/s          0.99%
#   network_1 big   (3%):  coef=0.00054550   0.02155 L/s          3.00%
#
# ============== 2026-09-06 SENSOR NOISE METHODOLOGY (CURRENT) ==============
# Generalizes the flow-meter-only 1%/2% discussion of 2026-09-02 to EVERY
# sensor (pressure included), with new percentages: noise STD = 1%
# ("small") / 3% ("high") of that sensor's OWN true baseline mean reading
# (no leak, no noise), computed in wntr's native SI units (m for pressure,
# m3/s for flow -- same units add_noise() operates on in init.py, to avoid
# the historical units bug).
#
# Noise MEAN (bias) is UNCHANGED from the 2026-09-02 values below (explicit
# instruction 2026-09-06: "garde le biais comme c'etait") -- only the STD
# is replaced by the new %-of-own-mean rule.
#
# LEAK_COEFFICIENTS below is the ACTIVE methodology (1%/5% of source flow,
# see above). See NETWORKS[...]["sensor_noise_small"/"sensor_noise_high"]
# below for the new noise values (same 2026-09-06 derivation).
#
# ============== 2026-09-02 SENSOR NOISE: reverted to original values -- SUPERSEDED ==============
# Earlier on 2026-09-02 this file went through several rounds of *deriving* a
# sensor-noise level from first principles (fixed instrument-accuracy
# values, literature-anchored for pressure via Yang et al.'s 1 kPa, a
# reasoned default for flow) -- see git history / chat log for that
# reasoning if useful later. After looking at the resulting graphs, the
# call was made to STOP trying to hand-derive "the right" noise level and
# revert to the values already established in this file before that
# investigation started:
#   network_1: N28 mean=6 std=1(high)/0.5(small), N39 mean=21 std=1.2/0.6,
#              N7 mean=18 std=1/0.5, B1 mean=0 std=0.002/0.001
#   network_2: 111 mean=6, 121 mean=13, 189 mean=21, 199 mean=5,
#              211 mean=18, 145 mean=12 (std 1/1.2/1/1.2/1/1.2 high,
#              0.5/0.6/0.5/0.6/0.5/0.6 small), 101/329 mean=0
#              std=0.002/0.001 (high), 0.001 (small... see git history)
# These were kept AS-IS (not re-derived) through the 1%/3% leak-magnitude
# work. Now superseded by the 2026-09-06 %-of-own-mean methodology above.
#
# See also burst_problem.py's 2026-09-02 note: emitter_exponent search
# bounds tightened from [0, 1] to [0.5, 1.5], to keep CMA-ES out of the
# degenerate e->0 trap (Q = C*P^e -> C, pressure-independent). Not
# reverted -- still in effect. Note this is the SEARCH bound (what CMA-ES
# is allowed to try), separate from EMITTER_EXPONENTS above (the FIXED
# true value used to generate the synthetic leak).
LEAK_COEFFICIENTS = {
    "network_2": {
        "small": 0.4509640696,
        "big": 1.1318707271,
    },
    "network_5": {
        "small": 0.5254430264,
        "big": 1.396105813,
    },
}

emitter_coefficient = LEAK_COEFFICIENTS[NETWORK_TYPE].get(LEAK_SIZE, 0.2)

# Definition of the two networks
NETWORKS = {
    "network_1": {
        "file": "networks/rede-sub-a-alt.inp",
        "pressure_sensors": ['N28', 'N39', 'N7'],
        "flow_sensor": ['B1'],
        "leak_node": 'N18',
        "exclude_nodes": ['RNF1'],
        # 2026-09-06: sensor_noise STD = 1% (small) / 3% (high) of each
        # sensor's own true baseline mean (native units). MEAN (bias) kept
        # unchanged from before, per explicit instruction.
        # Baseline means (derive2.py, 2026-09-06): N28=51.9673805 m,
        # N39=52.1646385 m, N7=47.6222878 m, B1=0.00072085 m3/s.
        "sensor_noise_high": {
            "N28": {"mean": 6, "std": 1.5590214157104492},
            "N39": {"mean": 21, "std": 1.5649391555786132},
            "N7": {"mean": 18, "std": 1.4286686325073241},
            "B1": {"mean": 0, "std": 2.1625610534101723e-05}
        },
        "sensor_noise_small": {
            "N28": {"mean": 6, "std": 0.5196738052368164},
            "N39": {"mean": 21, "std": 0.5216463851928711},
            "N7": {"mean": 18, "std": 0.4762228775024414},
            "B1": {"mean": 0, "std": 7.208536844700575e-06}
        }
    },
    "network_2": {
        "file": "networks/Net3_LPS.inp",
        # "pressure_sensors": ['157', '169', '181', '231', '257'],
        # "pressure_sensors": ['111', '121', '189', '199', '211', '145'],
        # 2026-10-05 (Hermione) : reactive le jeu 50/61/107/109/143/253
        # (introduit le 2026-09-30, desactive le 2026-10-02) pour le
        # retester -- experiment_v9/v10/v11 (qui l'utilisaient) montrent les
        # meilleurs rangs network_2/S1 vus a date (v11 : rang moyen 4.4,
        # top1=0.2, contre 5.6-11.0 avec 111/121/189/199/211/145 sur
        # v1-v20) et S3 comparable (top1=0.6). sensor_noise_high/small
        # COMMENTES juste en dessous pour 111/121/189/199/211/145, a
        # reactiver si besoin de revenir en arriere.
        "pressure_sensors": ['50', '61', '107', '109', '143', '253'],
        "flow_sensor": ['101', '329'],
        "leak_node": '269',
        "exclude_nodes": ['Lake', 'River', '1', '2', '3'],
        # 2026-09-06: sensor_noise STD = 1% (small) / 3% (high) of each
        # sensor's own true baseline mean (native units). MEAN (bias) kept
        # unchanged from before, per explicit instruction.
        # Baseline means (derive2.py, 2026-09-06): 111=44.9579849 m,
        # 121=50.1723938 m, 189=45.2540398 m, 199=45.1972389 m,
        # 211=41.5246277 m, 145=47.8289909 m, 101=0.12087426 m3/s,
        # 329=0.59069043 m3/s.
        # 2026-09-30: pressure_sensors changed from
        # ['111','121','189','199','211','145'] to
        # ['50','61','107','109','143','253']. Std below RECOMPUTED as
        # 1%/3% of each NEW sensor's own true baseline pressure (re-run
        # EPANET baseline sim, same methodology as derive2.py). Bias
        # ("mean") reused BY POSITION from the old sensor list (explicit
        # user choice, not re-derived): 50<-111=6, 61<-121=13, 107<-189=21,
        # 109<-199=5, 143<-211=18, 253<-145=12. New baseline means: 50=
        # 7.8924041 m, 61=73.5288773 m, 107=42.3026924 m, 109=43.3091011 m,
        # 143=48.2439079 m, 253=32.4107323 m.
        # 2026-10-02: restaure l'ancien jeu de capteurs (111/121/189/199/211/145,
        # std ci-dessous) pour retester cette combinaison -- voir
        # sensor_noise_high/small COMMENTES juste en dessous pour le jeu
        # 50/61/107/109/143/253 introduit le 2026-09-30, a reactiver si besoin.
        # "sensor_noise_high": {
        #     "111": {"mean": 6, "std": 1.3487395477294921},
        #     "121": {"mean": 13, "std": 1.5051718139648438},
        #     "189": {"mean": 21, "std": 1.357621192932129},
        #     "199": {"mean": 5, "std": 1.3559171676635742},
        #     "211": {"mean": 18, "std": 1.245738830566406},
        #     "145": {"mean": 12, "std": 1.4348697280883789},
        #     "101": {"mean": 0, "std": 0.0036262279003858567},
        #     "329": {"mean": 0, "std": 0.01772071301937103}
        # },
        # "sensor_noise_small": {
        #     "111": {"mean": 6, "std": 0.4495798492431641},
        #     "121": {"mean": 13, "std": 0.5017239379882813},
        #     "189": {"mean": 21, "std": 0.45254039764404297},
        #     "199": {"mean": 5, "std": 0.45197238922119143},
        #     "211": {"mean": 18, "std": 0.4152462768554688},
        #     "145": {"mean": 12, "std": 0.478289909362793},
        #     "101": {"mean": 0, "std": 0.0012087426334619522},
        #     "329": {"mean": 0, "std": 0.0059069043397903444}
        # },
        "sensor_noise_high": {
            "50": {"mean": 6, "std": 0.23677212238311768},
            "61": {"mean": 13, "std": 2.2058663177490234},
            "107": {"mean": 21, "std": 1.2690807723999022},
            "109": {"mean": 5, "std": 1.2992730331420899},
            "143": {"mean": 18, "std": 1.4473172378540038},
            "253": {"mean": 12, "std": 0.9723219680786133},
            "101": {"mean": 0, "std": 0.0036262279003858567},
            "329": {"mean": 0, "std": 0.01772071301937103}
        },
        "sensor_noise_small": {
            "50": {"mean": 6, "std": 0.07892404079437255},
            "61": {"mean": 13, "std": 0.7352887725830078},
            "107": {"mean": 21, "std": 0.4230269241333008},
            "109": {"mean": 5, "std": 0.4330910110473633},
            "143": {"mean": 18, "std": 0.482439079284668},
            "253": {"mean": 12, "std": 0.3241073226928711},
            "101": {"mean": 0, "std": 0.0012087426334619522},
            "329": {"mean": 0, "std": 0.0059069043397903444}
        }
    },
    "network_3": {
        "file": "networks/fossolo.inp",
        # Ajoute le 2026-09-08 (Hermione). Capteurs de pression 13/25/18,
        # capteur de debit = pipe 58 (sortie immediate du reservoir 37).
        # IDs verifies directement dans fossolo.inp (les junctions et le
        # pipe existent bien sous ces noms).
        #
        # 2026-09-08 (suite) : leak_node change de 7 -> 9. Diagnostic :
        # le noeud 7 est sur la boucle peripherique en conduites 16 mm
        # (pipes 5-6, 6-7, 7-24 a 16 mm, seule 22-7 fait 26 mm), pression
        # nominale 42.7 m -- son debit de fuite plafonne physiquement vers
        # 1.40 L/s (verifie par simulation a C tres grand), sous la cible
        # "big"/5% (1.6955 L/s = 5% x 33.910 L/s) : compute_new_methodology.py
        # ne convergeait donc jamais pour network_3/big (voir commentaire
        # AUTO-GENERATED SUMMARY plus haut, "NON CONVERGE", et
        # new_methodology_v2.json). Le noeud 9 (meme zone peripherique,
        # une conduite adjacente plus grosse : 9-36 a 32.6 mm) a une marge
        # bien plus confortable (plafond ~3.17 L/s) et converge pour 2%
        # ET 5% -- verifie par simulation directe avec l'algorithme exact
        # de solve_coef() (amorce analytique + regula falsi, TOL_REL=0.2%)
        # avant ce changement : small -> C=0.0238628 (realise 2.0011%, 3
        # simulations), big -> C=0.0834681 (realise 5.0055%, 7 simulations).
        #
        # IMPORTANT : LEAK_COEFFICIENTS["network_3"] ci-dessous est ENCORE
        # celui calibre pour l'ANCIEN noeud de fuite (7) -- perime des que
        # leak_node passe a 9. NE PAS lancer main.py / un sweep CMA-ES sur
        # network_3 avant d'avoir relance `python compute_new_methodology.py`
        # (il va recalibrer C pour le noeud 9 automatiquement, ainsi que
        # sensor_noise_small qui etait bloque a 0 -- voir la sauvegarde
        # config_backup_2026-09-08_avant_leak_node_9_fossolo.py pour l'etat
        # complet d'avant ce changement).
        "pressure_sensors": ['13', '25', '18'],
        "flow_sensor": ['58'],
        "leak_node": '9',
        "exclude_nodes": ['37'],
        # PLACEHOLDER 2026-09-08 : mean=0 par defaut -- aucun biais
        # specifique demande pour ce reseau (contrairement a
        # network_1/2 dont les biais viennent de l'historique
        # 2026-09-02) ; a changer a la main ici si un biais precis est
        # voulu. Le "std" sera de toute facon ecrase par
        # compute_new_methodology.py au premier lancement.
        "sensor_noise_high": {
            "13": {"mean": 12, "std": 1.5088990402221678},
            "25": {"mean": 27, "std": 1.5572432327270507},
            "18": {"mean": 7, "std": 1.6557624435424805},
            "58": {"mean": 0, "std": 0.0010173000767827033}
        },
        "sensor_noise_small": {
            "13": {"mean": 12, "std": 0.5029663467407227},
            "25": {"mean": 27, "std": 0.5190810775756836},
            "18": {"mean": 7, "std": 0.5519208145141602},
            "58": {"mean": 0, "std": 0.00033910002559423447}
        }
    },
    "network_4": {
        "file": "networks/Hanoi.inp",
        # Ajoute le 2026-09-08 (Hermione). Capteurs de pression 10/23/18,
        # capteur de debit = pipe 1 (sortie immediate du reservoir 1).
        # Note : le reservoir et le pipe portent tous les deux le nom "1"
        # -- namespaces separes noeuds/liens en EPANET, pas un bug.
        #
        # 2026-09-08 (suite) : leak_node change de 30 -> 9. Diagnostic :
        # Hanoi a une elevation plate (30.0 m sur les 32 jonctions,
        # reservoir a 100.0 m -- benchmark de conception au moindre cout,
        # sans marge de pression). Le noeud 30 est en bout de la branche
        # la plus defavorisee, pression nominale 0.85 m -- son debit de
        # fuite plafonne physiquement vers 10.3 L/s (verifie par
        # simulation a C tres grand), tres loin des cibles 2%/5%
        # (110.8 L/s / 276.9 L/s) : NON CONVERGE pour les DEUX tailles
        # (realise seulement 0.18-0.19%, voir AUTO-GENERATED SUMMARY plus
        # haut et new_methodology_v2.json). Le noeud 9 (zone proche du
        # reservoir, pression nominale 11.96 m) a une marge confortable
        # (plafond ~366 L/s) et converge pour 2% ET 5% -- verifie par
        # simulation directe avec l'algorithme exact de solve_coef()
        # avant ce changement : small -> C=16.1762 (realise 2.0012%, 5
        # simulations), big -> C=101.339 (realise 5.0061%, 7 simulations).
        #
        # ATTENTION (distinct du changement de noeud) : ce C (~16-101)
        # est 7 a 68x au-dessus de la borne superieure de recherche
        # CMA-ES pour l'emitter coefficient (xu=1.5, en dur dans
        # burst_problem.py ligne ~459, partagee par tous les reseaux) --
        # tant que cette borne n'est pas traitee specifiquement pour
        # network_4, un sweep CMA-ES sur Hanoi resterait NON INFORMATIF
        # (CMA-ES plafonnerait a C=1.5, tres loin de la vraie fuite
        # injectee), meme avec un C bien calibre ici. Decision du
        # 2026-09-08 (Hermione) : exclure Hanoi du sweep S1/S2 pour
        # l'instant (voir run_S1_S2_both_networks.py, NETWORKS ne contient
        # pas network_4) -- a revoir une fois la borne traitee.
        #
        # IMPORTANT : LEAK_COEFFICIENTS["network_4"] ci-dessous est ENCORE
        # celui calibre pour l'ANCIEN noeud de fuite (30) -- perime des
        # que leak_node passe a 9. NE PAS lancer main.py sur network_4
        # avant d'avoir relance `python compute_new_methodology.py` (il va
        # recalibrer C pour le noeud 9 automatiquement) -- voir la
        # sauvegarde config_backup_2026-09-08_avant_leak_node_9_hanoi.py
        # pour l'etat complet d'avant ce changement.
        "pressure_sensors": ['10', '23', '18'],
        "flow_sensor": ['1'],
        "leak_node": '9',
        "exclude_nodes": ['1'],
        # PLACEHOLDER 2026-09-08 : voir note network_3 ci-dessus (meme
        # convention mean=0 par defaut, std ecrase au premier lancement).
        "sensor_noise_high": {
            "10": {"mean": 4, "std": 0.3324304103851318},
            "23": {"mean": 9, "std": 0.4452345371246338},
            "18": {"mean": 10, "std": 0.6406752777099609},
            "1": {"mean": 0, "std": 0.16616702556610108}
        },
        "sensor_noise_small": {
            "10": {"mean": 13, "std": 0.11081013679504395},
            "23": {"mean": 9, "std": 0.14841151237487793},
            "18": {"mean": 10, "std": 0.2135584259033203},
            "1": {"mean": 0, "std": 0.05538900852203369}
        }
    },
    "network_5": {
        "file": "networks/Jilin.inp",
        "pressure_sensors": ['9', '18', '17'],
        "flow_sensor": ['32'],
        "leak_node": '21',
        "exclude_nodes": ['28'],
        "sensor_noise_high": {
            "9": {"mean": 4, "std": 0.47280512809753417},
            "18": {"mean": 9, "std": 0.41636363983154295},
            "17": {"mean": 27, "std": 0.44058368682861326},
            "32": {"mean": 0, "std": 0.008743731379508972}
        },
        "sensor_noise_small": {
            "9": {"mean": 4, "std": 0.15760170936584472},
            "18": {"mean": 9, "std": 0.13878787994384767},
            "17": {"mean": 27, "std": 0.1468612289428711},
            "32": {"mean": 0, "std": 0.0029145771265029906}
        }
    }
}


selected_config = NETWORKS[NETWORK_TYPE].copy()
selected_config["sensor_noise"] = selected_config[SENSOR_NOISE_TYPE]
selected_config["leak_size"] = LEAK_SIZE
selected_config["emitter_coefficient"] = emitter_coefficient

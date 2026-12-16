"""
Define the burst localization optimization problem.

This module evaluates candidate leak scenarios by simulating a water network
for different emitter coefficients and exponents, then compares simulated
pressure and flow measurements against observed data.

2026-09-01: switched candidate evaluation from Python THREADS to a persistent
pool of separate OS PROCESSES (see _get_process_pool / evaluate_population_parallel
below). Two reasons, both already diagnosed on this same project's other
pipeline copy (Code/burst_problem.py, 2026-08-24 notes) and confirmed to
apply here too since this file used the identical threading approach:

  1. Correctness: wntr.sim.EpanetSimulator wraps the EPANET C toolkit, which
     is not guaranteed thread-safe -- the compiled library can keep internal
     state shared across threads *within the same process*, even though each
     thread here created its own Python-level WaterNetworkModel object via
     copy.deepcopy(wn_base). Two threads calling into the same loaded EPANET
     library at once can silently corrupt each other's simulation. Separate
     OS processes each load their own independent copy of that library, so
     this cannot happen.
  2. Performance: Python's GIL only lets one thread execute Python bytecode
     at a time in a given process; if the C call into EPANET doesn't release
     it during the hydraulic solve, 14 "concurrent" threads end up running
     one at a time anyway. Separate processes are not subject to the GIL.

Practical consequences of the switch, both required for it to work correctly
(not just "processes instead of threads" as a drop-in swap):
  - Each worker process now loads its OWN copy of the network from
    "network_sim.inp" once, and reuses it for every candidate that worker
    ever evaluates (see _get_worker_wdn) -- re-parsing the .inp file on every
    single candidate would be needlessly expensive across a whole run.
  - Because that WaterNetworkModel object is reused across many candidates
    on the same worker, leak.emitter_coefficient is reset to 0.0 in a
    `finally` block after every evaluation (success OR failure) -- otherwise
    a stray leak from one candidate could carry over to the next candidate
    evaluated by that same worker, silently simulating two leaks at once.
  - Each worker process writes its temporary EPANET files into its OWN
    subfolder (_get_worker_temp_dir) rather than the shared working
    directory -- several processes creating/deleting many small files in the
    exact same folder at the same time is a known source of file I/O races
    ("cannot open input file" errors), independent of the unique uuid
    already used to name each candidate's temp files.
  - A candidate's EPANET simulation is now wrapped in try/except, returning
    a large fixed PENALTY_ERROR instead of raising. This was NOT needed with
    the old threading.Thread-based code only because an exception raised
    inside a plain Thread target is silently swallowed by Python -- results[idx]
    would simply stay unset and the run would later crash with a confusing
    KeyError instead. With a ProcessPoolExecutor, future.result() correctly
    re-raises any worker exception, so without this try/except the very
    first CMA-ES candidate whose (emitter_coefficient, emitter_exponent) is
    extreme enough to fail EPANET's hydraulic solver (a normal, expected
    occurrence during CMA-ES's exploration of the search space) would crash
    the whole optimization run outright.

2026-09-01 (second pass): ported the TRANSIENT-I/O RETRY mechanism from
Code/burst_problem.py (dated there 2026-08-24), after this project's own
compare_cmaes_strategies.py run hit:
    EpanetException('(Error 307) cannot read hydraulics file %s')
on a perfectly ordinary candidate (node=269, emitter_coefficient=0.91,
emitter_exponent=0.79 -- nothing extreme). This is the SAME family of
problem Code/burst_problem.py already diagnosed and fixed: several worker
processes writing/reading many small EPANET temp files at once in the same
working directory can lose a write-then-immediate-read race (made more
likely by antivirus real-time scanning or cloud-sync -- e.g. OneDrive --
briefly locking a just-written file; this machine's own now-removed stale
cleanup path, "...Universidade de Lisboa...", is itself evidence of an
institutional OneDrive-synced folder having been in play here before).
Code's original heuristic (_is_transient_io_error) only matched EPANET
Error 302 ("cannot open input file") and 303 ("cannot open report file"),
because that is what its own pilot runs happened to hit -- it does NOT
match Error 307 ("cannot READ hydraulics file"), a different EPANET
internal file operation hit by a candidate here. Extended below to also
match "(Error 307)" and the substring "cannot read", not just "cannot
open" -- same underlying race, different EPANET internal file access.
Genuine hydraulic non-convergence (e.g. Error 106) is still NOT retried;
only file-access errors that look like a transient race are.
"""

import glob
import math
import os
import random
import time
import uuid

import concurrent.futures
import numpy as np
import pandas as pd
import wntr
from pymoo.core.problem import Problem

from config import error_flow_coef, n_processes

# Large fixed penalty returned for a candidate whose EPANET simulation fails
# outright (non-convergence, or a transient I/O error that persists through
# every retry -- see below) -- legitimate objective values in this project
# are of order 1-10, so this is unambiguously "bad fit" to CMA-ES without
# risking confusion with a real result or overflow downstream.
PENALTY_ERROR = 1e6

# 2026-09-01 (ported from Code/burst_problem.py): how many times to retry a
# candidate evaluation that fails with what looks like a TRANSIENT file I/O
# race (see _is_transient_io_error), and how long to wait between retries.
# wntr writes each candidate's temp files then immediately asks the EPANET
# toolkit (a separate ctypes/C call) to open/read them; under n_processes
# worker processes doing this concurrently, that hand-off can occasionally
# lose the race. These are NOT genuine hydraulic non-convergence, so
# silently penalizing them corrupts CMA-ES's view of the objective
# landscape. A short retry directly targets this instead.
_TRANSIENT_RETRY_ATTEMPTS = 3
_TRANSIENT_RETRY_DELAY_SECONDS = 0.15

# Caps how many of the (potentially very numerous) retry/failure diagnostic
# messages any one worker process will ever print for the whole run -- see
# get_reliability_summary() below for the complete, non-truncated record.
_MAX_DIAGNOSTIC_PRINTS_PER_WORKER = 5
_diagnostic_print_count = 0

_PROCESS_POOL = None

# 2026-09-01 (ported from Code/burst_problem.py): candidate-evaluation
# outcome counters, aggregated in the MAIN process (see
# evaluate_population_parallel) across every candidate. Safe as plain
# module-level globals because only the main process ever writes to this
# dict; worker processes each return their own outcome string.
_RELIABILITY_COUNTS = {
    "success_first_try": 0,
    "success_after_retry": 0,
    "penalty_transient_exhausted": 0,
    "penalty_non_transient": 0,
}


def get_reliability_summary():
    """Return a copy of the candidate-evaluation reliability counters.

    Counts of success_first_try / success_after_retry /
    penalty_transient_exhausted / penalty_non_transient, accumulated since
    the process started (or since the last reset_reliability_summary()
    call). This is the complete record of run quality -- console output
    alone under-reports it (see _MAX_DIAGNOSTIC_PRINTS_PER_WORKER).
    """
    return dict(_RELIABILITY_COUNTS)


def reset_reliability_summary():
    """Zero out the reliability counters (call before a fresh segment, e.g.
    once per node, so get_reliability_summary() reflects only that segment
    rather than a running total)."""
    for key in _RELIABILITY_COUNTS:
        _RELIABILITY_COUNTS[key] = 0


def _is_transient_io_error(exc):
    """Heuristic: does `exc` look like a transient file I/O race rather
    than a genuine hydraulic non-convergence?

    Matches EPANET toolkit error codes 302 ("cannot open input file"), 303
    ("cannot open report file"), and 307 ("cannot read hydraulics file"),
    plus the literal substrings "cannot open" / "cannot read" as a
    fallback for message variants. 307 was added 2026-09-01 after being
    observed directly on this project (see module docstring) -- Code's
    original heuristic only covered 302/303. Genuine hydraulic issues
    (e.g. Error 106 "no results saved to report on", or "Simulation did
    not converge at time ...") are deliberately NOT matched -- those are
    real non-convergence for that candidate's parameters, for which the
    fixed PENALTY_ERROR is the correct response, not a retry.
    """
    message = str(exc)
    return (
        "cannot open" in message
        or "cannot read" in message
        or "(Error 302)" in message
        or "(Error 303)" in message
        or "(Error 307)" in message
    )


def _get_process_pool(max_workers):
    """Return the persistent worker-process pool, creating it on first use.

    Reused across every CMA-ES generation and every candidate node so the
    (comparatively expensive, especially on Windows) cost of starting worker
    processes is paid once per `python main.py` run, not once per generation.
    """
    global _PROCESS_POOL
    if _PROCESS_POOL is None:
        _PROCESS_POOL = concurrent.futures.ProcessPoolExecutor(max_workers=max_workers)
    return _PROCESS_POOL


def shutdown_process_pool():
    """Shut down the persistent worker-process pool, if one was created.

    main.py should call this once, after all node optimizations are
    finished, inside a `finally` block so it still runs even if something
    raised partway through -- otherwise the worker processes it started
    could keep running after the script exits.
    """
    global _PROCESS_POOL
    if _PROCESS_POOL is not None:
        _PROCESS_POOL.shutdown(wait=True)
        _PROCESS_POOL = None


def cleanup_all_worker_temp_dirs(base_path=None):
    """Best-effort bulk removal of every worker's private temp folder.

    Call once from main.py after shutdown_process_pool(), once every worker
    process has exited (so temp files are unlikely to still be locked).
    Never raises.

    Unlike Code/'s copy of this function, Code2 has no run_experiments.py /
    prepare_run_dir giving each run a fresh isolated folder -- Code2 always
    runs in the same working directory, so leftover _worker_tmp_<pid>
    folders from a run would otherwise accumulate across repeated
    `python main.py` invocations if this were not called.
    """
    for worker_dir in glob.glob(os.path.join(base_path or os.getcwd(), "_worker_tmp_*")):
        import shutil
        shutil.rmtree(worker_dir, ignore_errors=True)


def _get_worker_temp_dir():
    """Return (creating if needed) this worker process's private temp folder.

    Giving every worker process its own subfolder means no two worker
    processes ever create/delete files in the exact same directory at the
    exact same time -- avoiding a source of file I/O races distinct from
    (and in addition to) the unique uuid already used per candidate, and a
    complementary mitigation to the retry logic below (same underlying
    contention, two independent reductions of it).
    """
    worker_dir = f"_worker_tmp_{os.getpid()}"
    os.makedirs(worker_dir, exist_ok=True)
    return worker_dir


def _remove_temp_files(uid, base_path):
    """Best-effort, non-blocking cleanup of one candidate's temp EPANET files.

    Never raises -- a locked file here (Windows can briefly hold a lock on a
    just-closed .rpt/.hyd file, the same contention behind the retry logic
    above) is left behind and cleaned up later by cleanup_all_worker_temp_dirs,
    rather than risking a PermissionError propagating out of a `finally`
    block and killing the whole run.
    """
    for candidate in glob.glob(os.path.join(base_path, f"temp_{uid}*")):
        try:
            if os.path.exists(candidate):
                os.remove(candidate)
        except PermissionError:
            pass


_WORKER_WDN = None
_WORKER_WDN_PATH = None


def _get_worker_wdn(network_path):
    """Return this worker process's cached WaterNetworkModel, building it once.

    Built fresh the first time this worker process calls it, then reused for
    every subsequent candidate this worker evaluates (any node, any
    generation) for the rest of the run. Safe to reuse across candidates:
    EpanetSimulator.run_sim() starts a fresh EPANET toolkit session on every
    call regardless of whether the Python-level WaterNetworkModel handed to
    it was just built or has been reused many times already.
    """
    global _WORKER_WDN, _WORKER_WDN_PATH
    if _WORKER_WDN is None or _WORKER_WDN_PATH != network_path:
        _WORKER_WDN = wntr.network.WaterNetworkModel(network_path)
        _WORKER_WDN_PATH = network_path
    return _WORKER_WDN


def _evaluate_solution_process(args):
    """Evaluate one candidate solution. Runs inside a worker process.

    Output: a (error, outcome, attempts_used) tuple. `error` is the scalar
    objective (float), or PENALTY_ERROR if the candidate still fails after
    retries. `outcome` is one of "success_first_try", "success_after_retry",
    "penalty_transient_exhausted", "penalty_non_transient" --
    evaluate_population_parallel aggregates this into the module's
    reliability counters. `attempts_used` is how many attempts this
    candidate needed (1.._TRANSIENT_RETRY_ATTEMPTS).

    A failure that looks transient (_is_transient_io_error) is retried a
    few times (_TRANSIENT_RETRY_ATTEMPTS) with a short jittered delay
    before falling back to PENALTY_ERROR; genuine non-convergence errors
    go straight to the penalty, no retry.
    """
    global _diagnostic_print_count

    (node, emitter_coefficient, emitter_exponent, pressure_sensor,
     flow_sensor, measured_pressure, measured_flow, error_pressure,
     error_flow, network_path, flow_weight) = args

    worker_temp_dir = _get_worker_temp_dir()
    wdn = _get_worker_wdn(network_path)
    error = None
    outcome = None
    leak = None
    attempt = 0

    for attempt in range(_TRANSIENT_RETRY_ATTEMPTS):
        uid = uuid.uuid4().hex
        try:
            wdn.options.hydraulic.emitter_exponent = emitter_exponent

            leak = wdn.get_node(node)
            leak.emitter_coefficient = emitter_coefficient / 1000

            sim = wntr.sim.EpanetSimulator(wdn)
            results_sim = sim.run_sim(
                file_prefix=os.path.join(worker_temp_dir, f"temp_{uid}"),
                save_hyd=False,
                use_hyd=False,
                version=2.2,
                convergence_error=True,
            )

            pressures = results_sim.node['pressure'].loc[:, pressure_sensor]
            flows = results_sim.link['flowrate'].loc[:, flow_sensor]

            error_p = pd.DataFrame(index=pressures.index, columns=pressures.columns)
            error_f = pd.DataFrame(index=flows.index, columns=flows.columns)

            # 2026-10-01 (Hermione) : RETOUR a la formule d'origine (celle
            # d'experiment_v1/v4/v10/v11), avec flow_weight remis a 5.
            #
            # Etat intermediaire abandonne : le chi2 standardise introduit le
            # 2026-09-28 (residus au carre / sigma^2, somme sur les capteurs,
            # flow_weight=1 -- voir burst_problem_backup_2026-09-28_avant_chi2.py
            # pour la formule juste avant cette correction, et
            # claude/provenance_fonction_objectif_wls.md pour sa justification
            # theorique, qui reste valide sur le fond). Motif de l'abandon :
            # experiment_v7 (GA + chi2, 40 runs) compare a experiment_v4 (GA +
            # cette formule-ci, 40 runs) n'a montre AUCUN gain statistiquement
            # mesurable (toutes les p > 0.17, voir
            # claude/experiment_v7_ga_chi2_resultat.md) -- l'argument theorique
            # etait correct mais l'effet pratique nul.
            #
            # flow_weight=5 n'est coherent QU'AVEC cette formule-ci (celle qui
            # divise par sigma puis remultiplie par somme(sigma) avant de
            # moyenner) -- PAS avec le chi2, ou les residus sont deja en unites
            # de sigma (flow_weight=1 y est le point de depart naturel). Garder
            # cette coherence si l'un des deux change de nouveau sans l'autre.
            #
            # Etat d'avant ce retour : burst_problem_backup_2026-10-01_avant_retour_objectif_original.py
            # (chi2, flow_weight=1 -- c'etait la config d'experiment_v7/v8/v9).
            for sensor in pressure_sensor:
                error_p[sensor] = abs(measured_pressure[sensor] - pressures[sensor]) / error_pressure[sensor][0]
            error_p_new = (error_p.sum(axis=1) / len(pressure_sensor)) * sum(error_pressure[sensor][0] for sensor in pressure_sensor)

            for sensor in flow_sensor:
                error_f[sensor] = abs(measured_flow[sensor] - flows[sensor]) / error_flow[sensor][0]
            error_f_new = (error_f.sum(axis=1) / len(flow_sensor)) * sum(error_flow[sensor][0] for sensor in flow_sensor)

            error = float(error_p_new.mean(axis=0) + (flow_weight * error_f_new.mean(axis=0)))
            outcome = "success_first_try" if attempt == 0 else "success_after_retry"
        except Exception as exc:  # noqa: BLE001 - any solver/scoring failure becomes a penalty, not a crash
            attempts_left = _TRANSIENT_RETRY_ATTEMPTS - attempt - 1
            if _is_transient_io_error(exc) and attempts_left > 0:
                if _diagnostic_print_count < _MAX_DIAGNOSTIC_PRINTS_PER_WORKER:
                    _diagnostic_print_count += 1
                    print(
                        f"[retry] transient-looking I/O error for node={node} "
                        f"(attempt {attempt + 1}/{_TRANSIENT_RETRY_ATTEMPTS}): "
                        f"{exc!r} -- retrying with a fresh temp file. "
                        f"(worker diagnostic print {_diagnostic_print_count}/"
                        f"{_MAX_DIAGNOSTIC_PRINTS_PER_WORKER} -- further "
                        "retries/failures on this worker are counted "
                        "silently; see get_reliability_summary().)"
                    )
                # Small random jitter so that if many workers hit a
                # transient error at the same moment (e.g. a shared
                # antivirus/cloud-sync pass), they do not all retry in
                # lockstep and immediately collide again.
                time.sleep(_TRANSIENT_RETRY_DELAY_SECONDS + random.uniform(0, 0.1))
            else:
                outcome = (
                    "penalty_transient_exhausted"
                    if _is_transient_io_error(exc)
                    else "penalty_non_transient"
                )
                if _diagnostic_print_count < _MAX_DIAGNOSTIC_PRINTS_PER_WORKER:
                    _diagnostic_print_count += 1
                    print(
                        f"[warning] candidate evaluation failed (node={node}, "
                        f"emitter_coefficient={emitter_coefficient}, "
                        f"emitter_exponent={emitter_exponent}) after "
                        f"{attempt + 1} attempt(s): {exc!r} -- returning "
                        f"penalty error {PENALTY_ERROR:.0e} instead of "
                        f"crashing the run. (worker diagnostic print "
                        f"{_diagnostic_print_count}/{_MAX_DIAGNOSTIC_PRINTS_PER_WORKER}"
                        " -- further retries/failures on this worker are "
                        "counted silently; see get_reliability_summary().)"
                    )
                error = PENALTY_ERROR
        finally:
            # Reset unconditionally (success, retry, or final failure) since
            # this WaterNetworkModel is REUSED across every candidate this
            # worker ever evaluates.
            if leak is not None:
                leak.emitter_coefficient = 0.0
            _remove_temp_files(uid, worker_temp_dir)

        if error is not None:
            break

    return error, outcome, attempt + 1


def evaluate_population_parallel(X, problem, flow_weight=None):
    """Evaluate a batch of candidate solutions using a persistent process pool.

    Each candidate's EPANET simulation runs in a SEPARATE OS PROCESS, drawn
    from a process pool sized to config.n_processes and reused across
    CMA-ES generations. Also updates this module's reliability counters
    (get_reliability_summary) with each candidate's outcome.

    2026-10-04: X[:, 0] is log10(emitter_coefficient), not the coefficient
    itself -- see BurstLocalizationProblem's docstring for why. Converted
    back to the real coefficient right here, at the boundary between the
    search space (what CMA-ES sees) and the physical simulation (what
    _evaluate_solution_process needs) -- so _evaluate_solution_process,
    main.py's res.X[0] consumers, etc. all still need the one conversion
    documented where res.X is read, nothing else changes.
    """
    if flow_weight is None:
        flow_weight = getattr(problem, "flow_weight", error_flow_coef)

    pool = _get_process_pool(max_workers=n_processes)

    jobs = [
        pool.submit(
            _evaluate_solution_process,
            (
                problem.node,
                10.0 ** x[0], snap_exponent_to_grid(x[1]),
                problem.pressure_sensor,
                problem.flow_sensor,
                problem.measured_pressure,
                problem.measured_flow,
                problem.error_pressure,
                problem.error_flow,
                problem.network_path,
                flow_weight,
            ),
        )
        for x in X
    ]

    errors = []
    for job in jobs:
        error, outcome, _attempts_used = job.result()
        errors.append(error)
        if outcome in _RELIABILITY_COUNTS:
            _RELIABILITY_COUNTS[outcome] += 1

    return np.array(errors)


# 2026-10-04: X[0] searched as log10(emitter_coefficient) instead of the
# coefficient itself. Diagnosed with profil_E.py / diagnostic_identifiabilite_
# batch.py (see claude/ notes dated 2026-10-04): for a fixed E, the
# coefficient that reproduces the observed leak flow, C(E) = target/P^E,
# spans ~46x between E=0.5 and E=1.5 on network_2's true leak node (up to
# ~15x on network_5) -- a sharply curved ridge in linear (C, E) space that
# becomes a STRAIGHT LINE in (log C, E) space. CMA-ES adapts a Gaussian
# (ellipsoidal) search covariance: tracking a line is its normal regime,
# tracking an exponential curve across ~1.5 orders of magnitude is not --
# consistent with E_opt repeatedly landing exactly on a search bound (0.5 or
# 1.5) rather than scattered along the ridge, across every network_2 run in
# experiment_v15/v16. This does NOT fix the underlying non-identifiability
# (the ridge itself is a property of the data, not of the coordinates) --
# only the search geometry along it. LOG10_C_MIN=-4 replaces the old literal
# C=0 bound (log10(0) is undefined); a physical coefficient of
# 10**-4/1000 = 1e-7 is already indistinguishable from "no leak" at any
# realistic pressure. LOG10_C_MAX keeps the upper bound at the same C=1.5
# used since 2026-09-09 (see that date's comment below for why 1.5).
LOG10_C_MIN = -4.0
LOG10_C_MAX = math.log10(1.5)

# 2026-10-04: X[1] (emitter_exponent) snapped to a 0.05 grid over [0.5, 1.5]
# (21 values: 0.5, 0.55, ..., 1.5) before every physical simulation, to
# shrink the search space CMA-ES effectively explores on this axis -- CMA-ES
# itself still proposes continuous X[1] values internally (so its covariance
# adaptation is unaffected), only the value actually simulated is snapped.
E_GRID_STEP = 0.05
E_GRID_MIN = 0.5
E_GRID_MAX = 1.5


def snap_exponent_to_grid(e):
    """Snap an emitter_exponent candidate to the nearest E_GRID_STEP point."""
    steps = round((e - E_GRID_MIN) / E_GRID_STEP)
    return min(E_GRID_MAX, max(E_GRID_MIN, E_GRID_MIN + steps * E_GRID_STEP))


class BurstLocalizationProblem(Problem):
    """Define the optimization problem for burst localization.

    The decision variables represent candidate leak parameters: X[0] is
    log10(emitter_coefficient) (see the 2026-10-04 note above this class --
    converted back to the real coefficient in evaluate_population_parallel,
    right before the physical simulation), X[1] is the emitter_exponent
    itself (searched linearly, unaffected by this change). The objective is
    to minimize the mismatch between simulated and measured sensor data.
    """

    def __init__(self, wn_base, pressure_sensor, flow_sensor,
                 measured_pressure, measured_flow, node,
                 error_pressure, error_flow, flow_weight=None):

        # 2026-09-02: emitter_exponent (X[1]) bounded to [0.5, 1.5], no
        # longer [0, 1]. Root cause this fixes: for small leaks the
        # sensor-noise-dominated objective (see config.py's 2026-09-02
        # sensor-noise comment) is nearly flat across candidate nodes, so
        # CMA-ES was free to drift the exponent toward 0 -- Q = C*P^e -> C
        # (constant, pressure-independent), a degenerate fit that is not a
        # physically plausible leak/burst signature but can match noisy
        # data as well as (or better than) the true leak's actual
        # exponent. [0.5, 1.5] keeps the search within the physically
        # meaningful FAVAD/orifice range (EPANET's own declared default is
        # 0.5, the classical Torricelli value; real burst/leak exponents in
        # the literature run roughly 0.5-2.5) and away from the degenerate
        # e=0 trap, without allowing implausibly steep e>1.5 either.

        # 2026-09-09 (Hermione) : emitter_coefficient (X[0]) borne
        # superieure testee a 1.0, puis REVENUE a 1.5 dans la foulee --
        # LEAK_COEFFICIENTS["network_2"]["big"] (Net3, cible 5%) =
        # 1.1318707271 est au-dessus de 1.0, donc CMA-ES n'aurait plus pu
        # atteindre ce C reel sur network_2/big (S3/S4) avec la borne a
        # 1.0. Decision d'Hermione (2026-09-09) : garder 1.5 pour ne pas
        # casser ce scenario. Historique de la sequence : 1.5 (borne
        # d'origine, cf. burst_problem_backup_2026-09-09_avant_bornes_C_0_1.py)
        # -> 1.0 (burst_problem_backup_2026-09-09_avant_retour_borne_C_1.5.py)
        # -> 1.5 (ici, definitif pour l'instant). 2026-10-04 : bornes sur X[0]
        # exprimees en log10(C) -- [LOG10_C_MIN, LOG10_C_MAX] couvre le meme
        # C physique que l'ancien [0, 1.5] (voir le commentaire au-dessus de
        # la classe), hormis le plancher a 1e-4 au lieu de 0 exactement.
        super().__init__(n_var=2, n_obj=1, xl=[LOG10_C_MIN, 0.5], xu=[LOG10_C_MAX, 1.5])

        self.wn_base = wn_base
        # Candidate evaluations run in separate worker processes (see
        # evaluate_population_parallel). Instead of pickling a copy of
        # wn_base across the process boundary on every candidate, each
        # worker loads its own copy of the network straight from the
        # "network_sim.inp" file that init.py writes into the run's working
        # directory before main.py starts optimizing. Resolved to an
        # absolute path so it keeps working regardless of a worker
        # process's own current working directory.
        self.network_path = os.path.abspath("network_sim.inp")
        self.pressure_sensor = pressure_sensor
        self.flow_sensor = flow_sensor
        self.measured_pressure = measured_pressure
        self.measured_flow = measured_flow
        self.node = node
        self.error_pressure = error_pressure
        self.error_flow = error_flow
        self.flow_weight = error_flow_coef if flow_weight is None else flow_weight

    def _evaluate(self, X, out, *args, **kwargs):
        out["F"] = evaluate_population_parallel(X, self, flow_weight=self.flow_weight).reshape(-1, 1)

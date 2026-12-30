"""
The main script that initializes and runs the unsteady simulation
"""

from scipy.integrate import solve_ivp
from pathlib import Path
import sys

project_root = Path(__file__).resolve().parents[4]
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from src.backend.unsteady.engine.objects import StateVector, History

import src.backend.unsteady.engine.config as config
import src.backend.unsteady.engine.registry as registry
import src.backend.unsteady.engine.variable_initialization as var_init
import src.backend.unsteady.engine.transitions as transitions
import src.backend.unsteady.engine.warnings as warnings
import src.backend.unsteady.engine.rhs as rhs

import src.backend.unsteady.physics.N2O_properties.N2O_properties as N2O
import src.backend.unsteady.physics.CEA.CEA_interpolator as CEA



class SolverStalledError(RuntimeError):
    """
    Raised by _StallDetector when solve_ivp advances unsustainably slowly. Happens when LSODA has shrunk its step below any meaningful size.
    Also raised when solve_ivp gives up on a step (status -1).
    """

class _StallDetector:
    """
    Wraps a scipy RHS callable, counts evaluations, and raises SolverStalledError when sim time isn't advancing. Checks every 'check_every' evals whether 't' moved forward by at least 'min_dt_s' since the previous check.
    """

    def __init__(self, wrapped, check_every: int = 1000, min_dt_s: float = 1e-3) -> None:
        self._wrapped = wrapped
        self._check_every = check_every
        self._min_dt_s = min_dt_s
        self._eval_count = 0
        self._t_last_check = None # sim time seen at last checkpoint
        self._eval_last_check = 0

    def __call__(self, t, y, *args, **kwargs):
        self._eval_count += 1
        if self._eval_count - self._eval_last_check >= self._check_every:
            if self._t_last_check is not None:
                dt = t - self._t_last_check
                if dt < self._min_dt_s:
                    raise SolverStalledError(
                        f"Solver stalled at t = {t:.6f} s: sim time advanced only {dt*1000:.3f} ms across {self._check_every} evaluations. This usually means the operating point is physically unstable (chamber pressure very close to tank pressure, so injector authority is near zero). Try reducing the regression rate coefficient or increasing the feed pressure loss."
                    )
            self._t_last_check = t
            self._eval_last_check = self._eval_count
        return self._wrapped(t, y, *args, **kwargs)


def run_unsteady(rocket_inputs_filename: str, # should end in .jsonc
                 rocket_inputs_filepath: str | Path = Path(f"{project_root}") / "user_data" / "simulation_configs" / "unsteady", # where to find json inputs
                 output_dir_filepath: str | Path = Path(f"{project_root}") / "user_data" / "simulation_results" / "unsteady"): # creates a folder in this dir, leaves all outputs in that folder
    """
    The main function for running the unsteady simulation.
    Takes a JSON file of rocket inputs, outputs another JSON with simulation performance
    """
    
    # reset terminal printer outer
    rhs.reset_console_table()

    # load rocket inputs and simulation settings
    rocket_inputs_full_filepath = Path(f"{rocket_inputs_filepath}") / f"{rocket_inputs_filename}"
    print(f"Loading rocket inputs from config\n")
    sim_config = config.load_unsteady_config(rocket_inputs_full_filepath)
    rocket_inputs = sim_config["rocket_inputs"]
    sim_settings = sim_config["simulation_settings"]
    rocket_inputs_metadata = sim_config["metadata"]
    
    # add transition_events dict to rocket_inputs (transition_events contains guidelines on when to abort certain phases)
    # this is not the cleanest way to implement, transition_events should probably be passed on its own into args=... on solve_ivp below; worth doing if this code is ever refactored. this is a safe implementation for now since nothing else (other than some code in transitions.py) reads these keys from rocket_inputs. 
    rocket_inputs.update(sim_settings.get("transition_events", {}))
    
    # this dict contains constants (gravity, universal gas constant, etc)
    constants_dict = var_init.initialize_natural_constants_dict()
    
    # saturated N2O property table, "lemmon_span" unless the config's simulation_settings_override says otherwise
    N2O.select_N2O_table(sim_settings.get("N2O_properties", N2O.DEFAULT_TABLE))
    rocket_inputs["N2O_properties"] = N2O.active_N2O_table()
    
    # calculate initial state at t=0
    print("Calculating t=0 physical states\n")
        # compute rocket constants based on rocket inputs (parachute area, injector hole area, etc)
    var_init.compute_rocket_variables(rocket_inputs)
        # compute initial state vector
    initial_state_dict = var_init.initialize_state_vector(rocket_inputs, constants_dict)
    
    # NASA-CEA and N2O lookups log their table excursions in module-level state, so clear it per run or excursions
    # accumulate across simulations
    CEA.reset_envelope_log()
    N2O.reset_N2O_excursion_log()
    
    # initialize History object & log the starting state
    active_phase = "phase_1"
    phase_metadata = {"active_phase": active_phase} # carries frozen variables (t_burnout, T_c, W_c, gamma_f, T_feed) between phases
    cv_funcs = registry.get_active_functions(rocket_inputs["CV_models"], active_phase)
    history = History(rocket_inputs)
    _, live_0 = rhs.evaluate(0.0, initial_state_dict, rocket_inputs, cv_funcs, constants_dict, phase_metadata)
    history.log_timestep(t=0.0, state_dict=initial_state_dict, derived_dict=live_0, phase=active_phase)
    
    # initialize warnings dictionary & log starting state
    warnings_dict = {}
    warnings.warn_initialization_limits(rocket_inputs, warnings_dict)
    
    ###################
    # MAIN PHASE LOOP #
    ###################
    current_time = 0.0
    y_current = StateVector.to_array(initial_state_dict)
    static_fire = rocket_inputs["CV_models"]["CV6_trajectory"] == "static_fire"

    while not active_phase.startswith("terminal"):
        print(f"\n--- {active_phase.upper()} ---")
        
        cv_funcs = registry.get_active_functions(rocket_inputs["CV_models"], active_phase)
        transitions_here = transitions.TRANSITION_REGISTRY[active_phase]
        active_events = [event for event, _ in transitions_here]

        # Pull dynamic timeout from settings, fallback to 60.0 if not explicitly defined
        phase_timeout = sim_settings.get("phase_max_times", {}).get(active_phase, 60.0)

        # Wrap the RHS with a stall detector so an unstable operating point can't hang the sim forever
        _stall_check_every = sim_settings.get("solver", {}).get("stall_check_every", 1000)
        _stall_min_dt_s    = sim_settings.get("solver", {}).get("stall_min_dt_s",    1e-3)
        active_rhs = _StallDetector(rhs.rhs, check_every=_stall_check_every, min_dt_s=_stall_min_dt_s,) # idk why this last comma is needed but every time I remove it the program breaks

        # the RHS (purge gas, console table) reads the phase out of phase_metadata
        phase_metadata["active_phase"] = active_phase

        solution = solve_ivp(
            fun=active_rhs,
            t_span=(current_time, current_time + phase_timeout), 
            y0=y_current,
            method=sim_settings.get("solver", {}).get("integration_method", "LSODA"),
            events=active_events,
            args=(rocket_inputs, cv_funcs, constants_dict, phase_metadata),
            max_step=sim_settings.get("solver", {}).get("max_step_s", 0.05),
            rtol=sim_settings.get("solver", {}).get("rtol", 1e-6),
            atol=sim_settings.get("solver", {}).get("atol", 1e-9)
        )
        
        # log every step after the first (the first is the last step of the previous phase)
        live = None
        for i in range(1, len(solution.t)): 
            t_step = solution.t[i]
            state_dict = StateVector.unpack(solution.y[:, i])
            live = rhs.evaluate(t_step, state_dict, rocket_inputs, cv_funcs, constants_dict, phase_metadata)[1]
            history.log_timestep(t=t_step, state_dict=state_dict, derived_dict=live, phase=active_phase)
            
        current_time = solution.t[-1]
        y_current = solution.y[:, -1]
        if live is None: # the phase ended where it started
            live = rhs.evaluate(current_time, StateVector.unpack(y_current), rocket_inputs, cv_funcs, constants_dict, phase_metadata)[1]
        
        # non-terminal events (leaving the launch rail) only record what happened; the phase goes on
        for k, (event_func, handler) in enumerate(transitions_here):
            if not event_func.terminal and len(solution.t_events[k]):
                t_event = float(solution.t_events[k][0])
                record = handler(StateVector.unpack(solution.y_events[k][0]), rocket_inputs, t_event, None)
                history.record(record)
                history.log_event(t_event, "EVENT", f"Event '{event_func.__name__}' triggered: " + ", ".join(f"{key} = {value:.6g}" for key, value in record.items()))

        if solution.status == 1:
            # solve_ivp records which event stopped it
            triggered_idx = next(k for k, times in enumerate(solution.t_events) if len(times) and transitions_here[k][0].terminal)
            event_func, handler = transitions_here[triggered_idx]
            
            state_dict = StateVector.unpack(y_current)
            clamped_state_dict, next_phase, new_metadata = handler(state_dict, rocket_inputs, current_time, live)
            # a static fire has no flight; the run is over once the engine stops
            if next_phase == "phase_6" and static_fire:
                next_phase = "terminal_static_fire_complete"
            
            phase_metadata.update(new_metadata)
            y_current = StateVector.to_array(clamped_state_dict)
            
            event_name = event_func.__name__
            history.log_event(current_time, "PHASE_TRANSITION", f"Event '{event_name}' triggered. Exiting {active_phase} to {next_phase}")
            
            # check for anything sus between phase transitions
            warnings.warn_on_transition(event_name, current_time, warnings_dict, state_dict, live, rocket_inputs)
            
            print(f"\n>>> [{event_name}] --> {active_phase.capitalize()} transitioned to {next_phase} at t={current_time:.3f} s")
            active_phase = next_phase
            
        else:
            # solve_ivp returned without a terminal event firing (v1.6.6: in phase 1 that means no ignition). v1.6.10:
            # unless the integrator itself failed, which was reported as a failed ignition or a phase timeout
            if solution.status == -1:
                raise SolverStalledError(f"The solver failed in {active_phase} at t = {current_time:.6g} s ({solution.message}). This is a numerical failure, not a result: the run's physics did not end it. Changing solver.rtol in the simulation settings may resolve it.")
            print(f"Simulation ended or timed out. Message: {solution.message}")
            active_phase = "terminal_ignition_failed" if active_phase == "phase_1" else "terminal_phase_timeout"

    # TERMINAL STATE HANDLING
    # note for anyone messing with this code in the future: the next ~20 lines should probably be handed off to another function, especially the parts individually calling warning checks/functions. but it works for now so idc
    _launch_cfg = sim_settings.get("warnings", {}).get("launch_capability", {})
    _min_twr = _launch_cfg.get("min_peak_thrust_to_weight", 5.0)
    _min_gain = _launch_cfg.get("min_altitude_gain", 10.0) # v1.6.3: read "min_altitude_gain_m", which the settings file never had
    _min_rail_speed = _launch_cfg.get("min_rail_departure_speed", 30.0)
    launch_metrics = history.launch_metrics()
    terminal_info = transitions.terminal_state_info(active_phase)
    
    # watch for any post-hoc verdicts (ie rocket never got off the ground)
    ended_nominally = terminal_info["completed_nominally"]
    if ended_nominally and not static_fire and launch_metrics["altitude_gain"] < _min_gain:
        active_phase = "terminal_failed_to_launch"
        terminal_info = transitions.terminal_state_info(active_phase)
    
    history.set_terminal_state(terminal_info, current_time)
    print(f"\n{terminal_info['console']}")
    
    if not terminal_info["completed_nominally"]:
        history.log_event(current_time, f"ABORT_{terminal_info['code'].upper()}", terminal_info["message"])
        warnings.warn_terminal_state(warnings_dict, terminal_info, current_time)
    # check if the rocket actually made it off the ground and off the rail fast enough
    if not static_fire:
        warnings.warn_launch_capability(warnings_dict, launch_metrics, _min_twr, _min_gain, report_launch_failure=ended_nominally, min_rail_speed=_min_rail_speed)
    # for CEA and N2O properties lookup, turn clamp logs into warnings.
    warnings.warn_CEA_outside_tested_range(warnings_dict, history.time_series, history.derived_series)
    warnings.warn_CEA_envelope_excursions(warnings_dict)
    warnings.warn_N2O_envelope_excursions(warnings_dict)
    
    finalized_warnings = warnings.finalize_warnings(warnings_dict) if rocket_inputs_metadata.get("warnings", True) else None # keep warnings by default if not specified
    
    
    print("\nSimulation complete. Exporting...")
    return history.export(rocket_inputs, finalized_warnings, rocket_inputs_metadata, output_dir_filepath)

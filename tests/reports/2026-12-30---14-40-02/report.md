# Backend test report

Generated 2026-12-30 14:40:02. 183 passed, 0 failed, 183 total.

## Environment

| | |
|---|---|
| generated | 2026-12-30T14:40:01 |
| python | 3.13.1 |
| platform | Windows-11-10.0.26300-SP0 |
| cwd | C:\Users\leoam\Documents\Mostly VS Code\Git Files\MRT-Steady-Unsteady |
| numpy | 2.4.6 |
| scipy | 1.17.1 |
| matplotlib | 3.10.9 |
| rocketcea | 1.2.3 |
| pypropep | installed |
| json5 | 0.14.0 |
| app_version | 1.7 |
| git_commit | a1a8d6e |
| git_branch | dev-branch |
| git_dirty | yes |

## All tests

### Steady (58 configs)

| result | test | outcome | expected | time |
|---|---|---|---|---|
| PASS | 00_fuel_mass_convergence_baseline | success | success | 2.1s |
| PASS | 01_parametric_baseline | success | success | 25.6s |
| PASS | 02_hotfire_baseline | success | success | 0.2s |
| PASS | 03_hotfire_alt_diameter_only | success | success | 0.2s |
| PASS | 04_hotfire_high_chamber_pressure | success | success | 0.2s |
| PASS | 05_hotfire_low_chamber_pressure | success | success | 0.2s |
| PASS | 06_hotfire_high_ox_flow | success | success | 0.2s |
| PASS | 07_hotfire_low_ox_flow | success | success | 0.2s |
| PASS | 08_hotfire_short_grain | success | success | 0.2s |
| PASS | 09_hotfire_long_grain | success | success | 0.2s |
| PASS | 10_hotfire_fail_both_alt_filled | validation_error | validation_error | 0.0s |
| PASS | 11_hotfire_fail_missing_ox_type | validation_error | validation_error | 0.0s |
| PASS | 12_convergence_high_apogee | success | success | 2.0s |
| PASS | 13_convergence_low_apogee | success | success | 2.1s |
| PASS | 14_convergence_impossible_apogee | success | success | 0.5s |
| PASS | 15_convergence_off_vertical_launch | success | success | 2.0s |
| PASS | 16_convergence_high_drag | success | success | 1.8s |
| PASS | 17_convergence_heavy_dry_mass | success | success | 1.3s |
| PASS | 18_convergence_light_dry_mass | success | success | 2.0s |
| PASS | 19_convergence_fail_missing_kinematics | validation_error | validation_error | 0.0s |
| PASS | 20_parametric_sweep_fuel_length | success | success | 14.7s |
| PASS | 21_parametric_sweep_ox_flow | success | success | 12.7s |
| PASS | 22_parametric_sweep_chamber_pressure | success | success | 12.9s |
| PASS | 23_parametric_sweep_two_vars | success | success | 18.4s |
| PASS | 24_parametric_single_point | success | success | 1.9s |
| PASS | 25_parametric_fail_low_gt_high | validation_error | validation_error | 0.0s |
| PASS | 26_parametric_fail_missing_step_size | validation_error | validation_error | 0.0s |
| PASS | 27_parametric_fail_zero_step_size | validation_error | validation_error | 0.0s |
| PASS | 28_units_output_mrt_convergence | success | success | 2.2s |
| PASS | 29_units_output_mrt_hotfire | success | success | 0.2s |
| PASS | 30_units_output_mrt_parametric | success | success | 27.0s |
| PASS | 31_units_output_defaults_to_mrt | success | success | 2.2s |
| PASS | 32_units_output_imp_is_a_no_op | success | success | 2.2s |
| PASS | 33_units_input_imperial_equivalent | success | success | 2.2s |
| PASS | 34_units_input_metric_mixed_bag | success | success | 2.2s |
| PASS | 35_convergence_tight_tolerance | success | success | 3.0s |
| PASS | 36_convergence_loose_tolerance | success | success | 0.9s |
| PASS | 37_convergence_min_port_radius_binds | success | success | 0.6s |
| PASS | 38_convergence_vertical_launch | success | success | 2.4s |
| PASS | 39_convergence_steep_launch_angle | success | success | 2.0s |
| PASS | 40_convergence_very_low_apogee | success | success | 2.4s |
| PASS | 41_hotfire_high_regression_constant | success | success | 0.2s |
| PASS | 42_hotfire_low_regression_constant | success | success | 0.2s |
| PASS | 43_hotfire_dense_fuel | success | success | 0.2s |
| PASS | 44_hotfire_light_fuel | success | success | 0.2s |
| PASS | 45_hotfire_tight_initial_port | success | success | 0.2s |
| PASS | 46_hotfire_wide_initial_port | success | success | 0.2s |
| PASS | 47_parametric_three_variables | success | success | 24.9s |
| PASS | 48_parametric_sweep_kinematics_variable | success | success | 13.5s |
| PASS | 49_parametric_sweep_dry_mass | success | success | 8.6s |
| PASS | 50_parametric_non_integer_step_count | success | success | 5.2s |
| PASS | 51_parametric_mixed_units_sweep | success | success | 64.9s |
| PASS | 52_parametric_two_point_sweep | success | success | 5.1s |
| PASS | 53_fail_missing_regression_exponent | validation_error | validation_error | 0.0s |
| PASS | 54_fail_hotfire_neither_alt_filled | validation_error | validation_error | 0.0s |
| PASS | 55_fail_unknown_simulation_type | validation_error | validation_error | 0.0s |
| PASS | 56_fail_impossible_grain_geometry | validation_error | validation_error | 0.0s |
| PASS | 58_parametric_all_variables | success | success | 323.1s |

### Unsteady (125 configs)

| result | test | outcome | expected | time |
|---|---|---|---|---|
| PASS | 00_baseline | success | success | 4.0s |
| PASS | 01_no_warnings | success | success | 3.8s |
| PASS | 02_graphs | success | success | 18.2s |
| PASS | 03_stall_luminor_verbatim | engine_abort | engine_abort | 1.7s |
| PASS | 04_stress_high_regression_rate | engine_abort | engine_abort | 1.7s |
| PASS | 05_stress_small_throat | success | success | 3.7s |
| PASS | 06_stress_near_burnthrough_grain | success | success | 4.2s |
| PASS | 07_stress_low_feed_pressure_loss | success | success | 3.9s |
| PASS | 08_stress_high_injector_area | success | success | 4.2s |
| PASS | 09_stress_low_ullage | success | success | 3.8s |
| PASS | 100_fail_nozzle_both_divergence_inputs | validation_error | validation_error | 0.2s |
| PASS | 101_fail_nozzle_efficiency_above_one | validation_error | validation_error | 0.2s |
| PASS | 102_rail_button_height | success | success | 3.7s |
| PASS | 103_static_fire | success | success | 12.7s |
| PASS | 104_drag_curve | success | success | 3.9s |
| PASS | 105_cold_launch_day | success | success | 3.7s |
| PASS | 106_fail_rail_button_at_rail_top | validation_error | validation_error | 0.2s |
| PASS | 107_fail_malformed_drag_curve | validation_error | validation_error | 0.2s |
| PASS | 108_fail_launch_air_too_hot | validation_error | validation_error | 0.2s |
| PASS | 109_gravity_turn_60deg_launch | success | success | 3.1s |
| PASS | 10_stress_short_burn | success | success | 2.5s |
| PASS | 110_fail_drag_coefficient_and_curve | validation_error | validation_error | 0.2s |
| PASS | 111_fail_no_drag_input | validation_error | validation_error | 0.2s |
| PASS | 112_fail_unit_of_wrong_quantity | validation_error | validation_error | 0.2s |
| PASS | 113_fail_text_where_number_expected | validation_error | validation_error | 0.2s |
| PASS | 114_static_fire_with_flight_inputs | success | success | 2.5s |
| PASS | 115_steep_launch_hits_ground | engine_abort | engine_abort | 1.0s |
| PASS | 116_fail_feed_loss_blocks_ignition | validation_error | validation_error | 0.2s |
| PASS | 117_two_hole_injector_never_ignites | engine_abort | engine_abort | 1.1s |
| PASS | 118_physics_model_leo | success | success | 9.5s |
| PASS | 119_physics_model_joel | success | success | 3.5s |
| PASS | 11_stress_long_burn | success | success | 6.0s |
| PASS | 120_fail_joel_with_drag_curve_only | validation_error | validation_error | 0.2s |
| PASS | 121_fail_unknown_physics_model | validation_error | validation_error | 0.1s |
| PASS | 122_physics_model_joel_static_fire | success | success | 2.6s |
| PASS | 123_fail_leo_without_valve_time_constant | validation_error | validation_error | 0.2s |
| PASS | 124_joel_athos_design_point | success | success | 3.3s |
| PASS | 125_leo_model_athos_ignition | success | success | 7.4s |
| PASS | 126_generic_drag_mach_shape | success | success | 4.2s |
| PASS | 127_joel_explicit_losses | success | success | 4.0s |
| PASS | 128_legacy_joel_model_names | success | success | 3.3s |
| PASS | 129_drag_curve_import | success | success | 4.0s |
| PASS | 12_stress_instant_valve | success | success | 3.5s |
| PASS | 130_main_at_apogee | success | success | 6.6s |
| PASS | 13_fail_missing_cv3_injector | validation_error | validation_error | 0.2s |
| PASS | 14_fail_cv4_both_alt_filled | validation_error | validation_error | 0.2s |
| PASS | 15_fail_cv1_alt_neither | validation_error | validation_error | 0.2s |
| PASS | 16_fail_inner_gt_outer | validation_error | validation_error | 0.2s |
| PASS | 17_valve_linear | success | success | 4.1s |
| PASS | 18_phase4a_burnthrough_in_gas_blowdown | success | success | 3.7s |
| PASS | 19_tank_via_length_branch | success | success | 3.7s |
| PASS | 20_chamber_via_diameter_branch | success | success | 3.7s |
| PASS | 21_fuel_limited_burnout | engine_abort | engine_abort | 1.3s |
| PASS | 22_fast_ignition | success | success | 3.8s |
| PASS | 23_slow_ignition | success | success | 5.1s |
| PASS | 24_reaches_landing | success | success | 3.6s |
| PASS | 25_off_vertical_launch | success | success | 3.8s |
| PASS | 26_high_altitude_launch | success | success | 4.5s |
| PASS | 27_warn_short_fuel_grain | success | success | 4.2s |
| PASS | 28_phase4a_burnthrough_thinner_web | success | success | 4.2s |
| PASS | 32_phase4_large_chamber_volume | success | success | 2.6s |
| PASS | 33_nozzle_area_ratio_near_unity | success | success | 4.3s |
| PASS | 35_nozzle_very_high_area_ratio | success | success | 4.1s |
| PASS | 36_nozzle_large_throat_low_chamber_pressure | success | success | 3.8s |
| PASS | 37_nozzle_sea_level_launch | success | success | 3.9s |
| PASS | 38_nozzle_very_high_launch_site | success | success | 4.2s |
| PASS | 39_nozzle_tiny_throat_high_pressure | success | success | 4.7s |
| PASS | 40_injector_near_zero_feed_loss | success | success | 4.2s |
| PASS | 41_injector_huge_feed_loss | success | success | 4.0s |
| PASS | 42_injector_feed_loss_near_tank_pressure | engine_abort | engine_abort | 1.6s |
| PASS | 43_injector_very_low_discharge_coefficient | success | success | 4.3s |
| PASS | 44_injector_four_large_holes | success | success | 4.1s |
| PASS | 45_injector_many_tiny_holes | success | success | 3.8s |
| PASS | 46_thrust_floor_disabled | success | success | 3.5s |
| PASS | 47_thrust_floor_aggressive | success | success | 3.6s |
| PASS | 48_k_amb_raised | success | success | 3.8s |
| PASS | 51_cea_probe_low_of_ratio | engine_abort | engine_abort | 1.7s |
| PASS | 52_cea_probe_low_chamber_pressure | success | success | 3.7s |
| PASS | 53_cea_probe_extreme_pressure_tiny_throat | success | success | 5.4s |
| PASS | 54_n2o_cold_tank_start | validation_error | validation_error | 0.2s |
| PASS | 55_n2o_near_critical_tank | success | success | 3.8s |
| PASS | 56_n2o_floor_via_deep_blowdown | success | success | 3.1s |
| PASS | 57_terminal_phase_timeout | engine_abort | engine_abort | 0.7s |
| PASS | 58_terminal_quench_during_ignition | engine_abort | engine_abort | 1.4s |
| PASS | 59_apogee_during_burn_probe | success | success | 2.2s |
| PASS | 60_terminal_metadata_present_on_success | success | success | 3.8s |
| PASS | 61_units_imperial_equivalent | success | success | 3.9s |
| PASS | 62_units_metric_mixed_bag | success | success | 3.9s |
| PASS | 63_units_temperature_celsius_only | success | success | 3.8s |
| PASS | 64_units_fail_unknown_unit_string | config_error | config_error | 0.2s |
| PASS | 65_units_imperial_alternate_branches | success | success | 3.8s |
| PASS | 66_solver_tight_tolerances | success | success | 9.1s |
| PASS | 67_solver_loose_tolerances | success | success | 2.8s |
| PASS | 68_solver_bdf_method | success | success | 4.9s |
| PASS | 69_solver_large_max_step | success | success | 2.7s |
| PASS | 70_warn_tight_fuel_port | success | success | 4.7s |
| PASS | 71_warn_high_ullage | success | success | 4.5s |
| PASS | 72_warn_low_regression_exponent | success | success | 4.2s |
| PASS | 73_warn_high_regression_exponent | engine_abort | engine_abort | 2.4s |
| PASS | 74_warn_several_at_once | success | success | 4.4s |
| PASS | 75_trajectory_vertical_launch | success | success | 3.7s |
| PASS | 76_trajectory_steep_off_vertical | success | success | 4.5s |
| PASS | 77_trajectory_very_high_drag | success | success | 5.1s |
| PASS | 78_trajectory_low_drag_light_vehicle | success | success | 6.3s |
| PASS | 79_trajectory_tiny_drogue_fast_descent | success | success | 3.8s |
| PASS | 80_ullage_volume_fraction_input | success | success | 4.5s |
| PASS | 81_ullage_legacy_key | success | success | 4.5s |
| PASS | 82_fail_cv1_ullage_factor_and_volume_fraction | validation_error | validation_error | 0.2s |
| PASS | 83_fail_cv1_ullage_volume_fraction_one | validation_error | validation_error | 0.2s |
| PASS | 84_fail_cv1_legacy_and_new_ullage_key | validation_error | validation_error | 0.1s |
| PASS | 85_fail_cv1_ullage_factor_zero | validation_error | validation_error | 0.2s |
| PASS | 86_fail_cv1_ullage_volume_fraction_zero | validation_error | validation_error | 0.2s |
| PASS | 87_n2o_perry_table | success | success | 5.9s |
| PASS | 88_tank_conservation_and_outputs | success | success | 4.0s |
| PASS | 89_fail_unknown_n2o_table | validation_error | validation_error | 0.2s |
| PASS | 90_fail_tank_temperature_above_table | validation_error | validation_error | 0.2s |
| PASS | 91_nhne_injector_feed_loss_fraction | success | success | 8.7s |
| PASS | 92_smoothstep_valve | success | success | 4.7s |
| PASS | 93_spi_feed_loss_fraction | success | success | 4.9s |
| PASS | 94_joel_polytropic_tank | success | success | 4.2s |
| PASS | 95_fail_cv3_both_feed_losses | validation_error | validation_error | 0.2s |
| PASS | 96_fail_cv3_feed_loss_fraction_one | validation_error | validation_error | 0.2s |
| PASS | 97_nozzle_default_divergence | success | success | 4.0s |
| PASS | 98_nozzle_divergence_length | success | success | 5.6s |
| PASS | 99_nozzle_efficiency | success | success | 4.8s |

## Timing outliers

| test | elapsed | median for kind |
|---|---|---|
| 01_parametric_baseline | 25.6s | 1.8s |
| 20_parametric_sweep_fuel_length | 14.7s | 1.8s |
| 23_parametric_sweep_two_vars | 18.4s | 1.8s |
| 30_units_output_mrt_parametric | 27.0s | 1.8s |
| 47_parametric_three_variables | 24.9s | 1.8s |
| 51_parametric_mixed_units_sweep | 64.9s | 1.8s |
| 58_parametric_all_variables | 323.1s | 1.8s |


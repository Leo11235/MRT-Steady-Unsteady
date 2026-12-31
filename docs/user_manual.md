# MRT Steady-Unsteady User Manual

This guide is intended for those who want to use the MRT Steady-Unsteady program via the user interface. To run directly in the backend or make your own modifications to the program, see the [`Developer Manual`](https://github.com/Leo11235/MRT-Steady-Unsteady/blob/main/docs/developer_manual.md). 


## Contents

1. [Introduction](#1-Introduction)
2. [Installation](#2-Installation)
3. [Demonstration](#3-Demonstration)
4. [Steady](#4-Steady)
5. [Unsteady](#5-Unsteady)
6. [Unit systems](#6-Unit-systems)
7. [Warning system](#7-Warning-system)
8. [Program limitations](#8-Program-limitations)


---

## 1. Introduction

Every hot fire costs money and long days at the test site. Consequently, it is only possible to have a few per design cycle. The MRT Steady-Unsteady program is a custom, in-house tool that helps propulsion engineers iterate and compare engine designs. 

The program's inner workings are kept deliberately simple: quasi-steady thermodynamics, a one-dimensional fuel grain, a well-mixed chamber, a point-mass trajectory. Enough to compare and rank designs. The code assumes the engine is a hybrid powered by N<sub>2</sub>O and eicosane. 

As the name suggests, the program is split into its "Steady" and "Unsteady" components. Steady holds one operating point for the whole burn: constant flow, constant chamber pressure, constant thrust. These simulations are wildly optimistic, but are cheap enough to sweep hundreds of designs in minutes. Steady's `parametric study` simulation type does just that by taking in ranges of inputs such as chamber pressure and rate of N<sub>2</sub>O flow through the injector. 

Unsteady more accurately predicts the engine's burn parameters and final apogee, alebit at the cost of higher granularity and more inputs demanded to run the program. 

The recommended workflow is to first run a steady parametric study to decide rough fuel and nozzle geometry, then unsteady to see a better estimate of what that model actually does. Unsteady models typically have lower apogee for the same inputs. 

--- 

## 2. Installation

Download the latest [`MRT-Steady-Unsteady-Setup.exe`](https://github.com/Leo11235/MRT-Steady-Unsteady/releases) from the GitHub releases page and run it. It removes an older version first while preserving your past configs and runs. Files will be stored in `%APPDATA%\MRT-Steady-Unsteady\`.

---

## 3. Demonstration

1. Open the program and click **Steady** or **Unsteady**. This will take you to the inputs screen for either program.
2. Click **Load Preset** and open one of the files. Once you have opened one, it will appear in the **Recent Presets** dropdown. For Steady you should see `steady_example.jsonc` and `steady_parametric_example.jsonc`; for Unsteady you should see `unsteady_example.jsonc`. 
3. Click **Run Simulation** or press Ctrl+R. 
4. Explore the results page. You will have the option of generating graphs or saving output data. 
5. Go black to the inputs screen, select the same preset, and now change one of the inputs. Run the program again, and notice which outputs are different. 

---

## 4. Steady

<!---should include steady description--->

<details>
  <summary><h3>Steady inputs</h3></summary>
<table width="100%">
  <thead>
    <tr>
      <th>Input name</th>
      <th>Description</th>
    </tr>
  </thead>
  <tbody>
    <tr><th colspan="2" align="center">Simulation settings</th></tr>
    <tr>
      <td>Simulation name</td>
      <td>The name under which the config file (if "Auto-save inputs as new preset") and simulation file will be saved. If no name is given, the config and simulation file will instead be named <code>&lt;YYYY-MM-DD-HH-MM-SS&gt;.jsonc</code>.</td>
    </tr>
    <tr>
      <td>Simulation type</td>
      <td><b>Hotfire</b>: Only constant thrust and burntime are computed, with no rocket flight or apogee. <br /><b>Fuel mass convergence</b>: A constant thrust and burntime are computed, following which a rocket flight and final apogee are estimated. <br /><b>Parametric study</b>: Takes in ranges of inputs such as chamber pressure and rate of N<sub>2</sub>O flow through the injector. Chains together many fuel mass convergence simulations to visualize how a rocket will perform given the slight difference between each one. Useful to find a design point for unsteady.</td>
    </tr>
    <tr>
      <td>Description</td>
      <td>A description of the rocket config.</td>
    </tr>
    <tr><th colspan="2" align="center">Oxidizer &amp; Fuel</th></tr>
    <tr>
      <td>Oxidizer mass flow rate</td>
      <td>How much N<sub>2</sub>O passes from the tank through the feed system and into the combustion chamber each second. Typically 1-5 kg/s for MRT rockets.</td>
    </tr>
    <tr>
      <td>Chamber pressure</td>
      <td>Combustion chamber's stagnation pressure. Typically 400-800 psi.</td>
    </tr>
    <tr>
      <td>Fuel external diameter</td>
      <td>Outer diameter of the fuel grain, set by the inner bore of the chamber case. Typically 3-8 in.</td>
    </tr>
    <tr>
      <td>Fuel length</td>
      <td>Length of the fuel grain. Typically 20-30 in. Below 20 in the 1D regression model starts to lose accuracy and the program will warn you.</td>
    </tr>
    <tr>
      <td>Fuel grain density*</td>
      <td>Bulk density of the cast fuel. Paraffin is around 900 kg/m<sup>3</sup>.</td>
    </tr>
    <tr>
      <td>Regression coefficient (a)*</td>
      <td>The <code>a</code> in <code>r_dot = a·G_ox^n</code>. <br>While <code>a</code>'s true units are <code>L<sup>1+2n</sup>·M<sup>−n</sup>·T<sup>n−1</sup></code>, this <code>n</code>-dependence is clunky. (At the default <code>n = 0.555</code> that works out to m<sup>2.11</sup>·kg<sup>−0.555</sup>·s<sup>−0.445</sup>.) The convention is to leave <code>n</code> implicit and use a rate unit paired with a flux unit. The default of 0.132 in  <code>(mm/s)/(kg/m^2/s)^n </code> units is recommended. 
    </tr>
    <tr>
      <td>Regression exponent (n)*</td>
      <td>The <code>n</code> in <code>r_dot = a·G^n</code>. Around 0.555 for paraffin with N<sub>2</sub>O.</td>
    </tr>
    <tr>
      <td>Liquid oxidizer*</td>
      <td>Names the oxidizer species the program looks up in its PROPEP combustion tables. Currently, only <code>NITROUS OXIDE</code> is available.</td>
    </tr>
    <tr>
      <td>Solid fuel*</td>
      <td>Names the fuel species looked up in the same tables. Currently, only <code>EICOSANE (PARAFFIN)</code> is available. </td>
    </tr>
    <tr><th colspan="2" align="center">Hotfire only</th></tr>
    <tr>
      <td>Initial internal fuel diameter</td>
      <td>Diameter of the bore running down the centre of the fuel grain at t=0. Fill this <b>or</b> the fuel mass</td>
    </tr>
    <tr>
      <td>Fuel mass</td>
      <td>Total mass of solid fuel. Fill this <b>or</b> the initial port diameter.</td>
    </tr>
    <tr><th colspan="2" align="center">Rocket body (not used by hotfire)</th></tr>
    <tr>
      <td>Dry mass</td>
      <td>Mass of the rocket carrying no propellant: no oxidizer and no fuel grain. Typically 50-100 kg.</td>
    </tr>
    <tr>
      <td>Rocket external diameter</td>
      <td>Maximum airframe outer diameter, which sets the frontal area used for drag. Typically 6-8 in.</td>
    </tr>
    <tr>
      <td>Drag coefficient</td>
      <td>Rocket drag coefficient; constant for the entire flight. Usually around 0.5-0.7 for amateur rockets.</td>
    </tr>
    <tr>
      <td>Target apogee</td>
      <td>The altitude the fuel mass convergence solver iterates toward, measured above the launch pad rather than above sea level. IREC and Launch Canada entries usually aim for 10,000 - 30,000 ft.</td>
    </tr>
    <tr>
      <td>Launch site altitude</td>
      <td>Elevation of the pad above sea level, which sets the air density and nozzle backpressure the flight starts at. Usually 1,000 - 1,300 ft.</td>
    </tr>
    <tr>
      <td>Launch angle</td>
      <td>Rail angle measured from vertical (0° is straight up). Typically 5-10°.</td>
    </tr>
    <tr><th colspan="2" align="center">Parametric study</th></tr>
    <tr>
      <td>Low end</td>
      <td>First value in the swept range for the selected variable.</td>
    </tr>
    <tr>
      <td>High end</td>
      <td>Last value in the range. Must be above the low end.</td>
    </tr>
    <tr>
      <td>Step size</td>
      <td>Increment between runs. </br>Warning: the total number of simulations is every variable's step count multiplied together, so 3+ dimensional parametrizations tend to have long run times.</td>
    </tr>
  </tbody>
</table>

\* ≡ The preset value comes from research and does not depend on specific rocket configs. Unless you know what you're doing, don't touch it. 

</details>





---

## 5. Unsteady

Unsteady integrates the engine and the flight through time, from the moment the valve opens to touchdown. Six control volumes (tank, valve, injector, chamber, nozzle and rocket body) each run one physics model, and the run moves through eight phases:

| Phase | What happens |
|---|---|
| 1. Ignition | The chamber pressure climbs until it is 5 bar above ambient. |
| 2. Liquid blowdown | The tank's outlet draws liquid N<sub>2</sub>O. |
| 3. Liquid-vapour blend | The liquid level reaches the outlet and the flow turns into a two-phase mixture. |
| 4. Vapour blowdown | Only mixture leaves the tank until the burn ends. |
| 5. Purge | The fuel grain burned through while the tank still fed the chamber; the leftover oxidizer bleeds out. |
| 6. Coast | Engine off, rocket climbing to apogee. |
| 7. Drogue descent | From apogee to the main deployment height. An apogee at or below that height opens the main at apogee instead (with a caution), skipping this phase. |
| 8. Main descent | Down to the ground. |

The **Overall physics model** on the Sim settings tab picks every control volume's model at once:
* **Two-phase equilibrium** runs the program's own physics everywhere: saturated-equilibrium tank, smoothstep valve, NHNE/HEM injector, a chamber with a c* efficiency, a nozzle with frozen-chemistry expansion, divergence loss and an efficiency factor, and a flight with a launch rail, a gravity turn, Mach-dependent drag and the launch-day atmosphere. New configs start on it.
* **Polytropic incompressible** reproduces Jean-Philyppe's 2023 model for comparison: polytropic vapour tank, instant valve, SPI injector, no combustion efficiency, the frozen nozzle with no divergence loss or efficiency, and his 1-D flight: a straight line at the launch angle with a constant drag coefficient in the standard atmosphere, at the dry mass once the engine is off. His chamber and nozzle are the same 0D and 1D models with ideal values: the c* efficiency, divergence half-angle and nozzle efficiency start at 1, 0° and 1 (locked under Advanced on their tabs, where they can be unlocked and changed). His injector is SPI with a constant feed loss (the form also offers the feed loss as a fraction, which his model never had). The events and warnings are the same for every model, so a run of his model also purges after burnout (his own model stops there) and stops on a liquid quench (his code flew on with a warning). The Joel_Athos preset is his thesis design point with the inputs of his own saved run; given his chemistry table, this program reproduces his results to within 0.1%. On the CEA table used here the impulse comes out 2.5% lower and the apogee 4% lower, which is the chemistry alone.
* **Custom** lets each control volume's tab choose its own model. Configs from v1.6 or earlier load as Custom.

The two named models lock the model menus on the control-volume tabs, apart from the rocket body, which offers the model's own flight model and **Static fire**: it holds the rocket on a test stand and ends the run when the engine stops.

<details>
  <summary><h3>Unsteady inputs</h3></summary>
<table width="100%">
  <thead>
    <tr>
      <th>Input name</th>
      <th>Description</th>
    </tr>
  </thead>
  <tbody>
    <tr><th colspan="2" align="center">Simulation settings</th></tr>
    <tr>
      <td>Simulation name</td>
      <td>The name under which the config file (if "Auto-save inputs as new preset") and results folder will be saved. If no name is given, both are instead named <code>&lt;YYYY-MM-DD-HH-MM-SS&gt;</code>.</td>
    </tr>
    <tr>
      <td>Description</td>
      <td>A description of the rocket config.</td>
    </tr>
    <tr>
      <td>Overall physics model</td>
      <td><b>Two-phase equilibrium</b>, <b>Polytropic incompressible</b> or <b>Custom</b>; see above. Two-phase equilibrium uses the Lemmon-Span N<sub>2</sub>O properties and polytropic incompressible the Perry ones.</td>
    </tr>
    <tr>
      <td>Collect warnings</td>
      <td>Whether the run records physics warnings about the inputs and about what happened during the burn. Turning it off may marginally improve performance, but will disable detection of potential physics problems during the run. </td>
    </tr>
    <tr>
      <td>Generate PDF report</td>
      <td>Writes <code>run_report.pdf</code> into the run folder, holding every input, every output, the warnings and all graphs. Adds an extra ~30s of runtime. Generating one from the results page is recommended. </td>
    </tr>
    <tr>
      <td>Save graphs as PNGs</td>
      <td>Writes every graph as a separate PNG into the run folder. Adds an extra ~30s of runtime (overlapping with PDF report generation). Generating from the results page is recommended. </td>
    </tr>
    <tr><th colspan="2" align="center">Tank</th></tr>
    <tr>
      <td>Physics model: Saturated equilibrium</td>
      <td>Liquid and vapour N<sub>2</sub>O in phase equilibrium with adiabatic walls. Tank pressure follows the saturation curve, so the tank cools and loses pressure as it drains. The outlet draws liquid, then a blend of liquid and two-phase mixture as the level reaches it, then mixture alone until the tank is empty.</td>
    </tr>
    <tr>
      <td>Physics model: Polytropic vapour (Joel)</td>
      <td>The same liquid phase. Once the liquid is gone, the vapour expands along a polytropic process, with its compressibility factor and exponent fixed at that moment. Kept to reproduce Joel's results.</td>
    </tr>
    <tr>
      <td>Internal diameter</td>
      <td>Inner diameter of the oxidizer tank.</td>
    </tr>
    <tr>
      <td>Initial temperature</td>
      <td>N<sub>2</sub>O temperature at t=0. This sets tank pressure through the saturation curve; a warm tank on a hot pad will behave significantly differently from a cold but otherwise identical one. Typically 15-30°C unless you're at the testsite in -20°C weather. A tank too cold to push the chamber to ignition pressure is refused.</td>
    </tr>
    <tr>
      <td>Oxidizer mass</td>
      <td>Total N<sub>2</sub>O loaded into the tank. Typically 10-40 kg.</td>
    </tr>
    <tr>
      <td>Ullage factor</td>
      <td>Vapour volume divided by liquid volume at t=0. 0.10 means a tank that is 1/11 gas, or 9.1% of total volume. Fill this <b>or</b> the internal length. (Configs can also give the vapour share of the tank volume, <code>tank_ullage_volume_fraction</code>; a preset that does loads into this box as f/(1 − f).)</td>
    </tr>
    <tr>
      <td>Internal length</td>
      <td>Internal length of the tank including its end caps.</td>
    </tr>
    <tr><th colspan="2" align="center">Valve</th></tr>
    <tr>
      <td>Physics model: Smoothstep</td>
      <td>The valve opens along a smooth S-curve, closed at t=0 and fully open at the time constant, with zero slope at both ends.</td>
    </tr>
    <tr>
      <td>Physics model: Instant</td>
      <td>The valve is fully open at t=0, with no opening transient at all. Used by the polytropic incompressible model.</td>
    </tr>
    <tr>
      <td>Time constant</td>
      <td>How long the smoothstep valve takes to go from closed to fully open. (Configs can also name a <code>linear</code> valve, with this input, or a <code>sigmoid</code> one, with <code>sigmoid_half_time</code> and <code>sigmoid_steepness</code>; the form offers smoothstep and instant, and shows either of the others when a preset uses it.)</td>
    </tr>
    <tr><th colspan="2" align="center">Injector</th></tr>
    <tr>
      <td>Physics model: SPI</td>
      <td>Single-phase incompressible: each stream the outlet feeds (liquid, then two-phase mixture) passes the injector as an incompressible fluid at its own density. Ignores flashing in the orifice, so it overpredicts the flow of saturated liquid. Used by the polytropic incompressible model.</td>
    </tr>
    <tr>
      <td>Physics model: NHNE / HEM</td>
      <td>Two-phase injector flow. The liquid follows Dyer's non-homogeneous non-equilibrium model, between the incompressible limit and the homogeneous equilibrium limit, which chokes; the mixture drawn late in the burn flows as a homogeneous equilibrium fluid. A discharge coefficient fitted with SPI has to be refitted for it.</td>
    </tr>
    <tr>
      <td>Discharge coefficient</td>
      <td>Injector plate discharge coefficient, above 0 and at most 1. Typically 0.6-0.85, but should be measured rather than assumed.</td>
    </tr>
    <tr>
      <td>Number of holes</td>
      <td>Total orifice count in the injector plate (a whole number).</td>
    </tr>
    <tr>
      <td>Hole diameter</td>
      <td>Diameter of a single orifice. Typically 1-2 mm.</td>
    </tr>
    <tr>
      <td>Feed pressure loss</td>
      <td>Pressure lost upstream of the injector, across the feed lines and the main valve, as a fixed amount. Typically 20-60 psi. Fill this <b>or</b> the feed pressure loss fraction.</td>
    </tr>
    <tr>
      <td>Feed pressure loss fraction</td>
      <td>The same loss as a share of the tank-to-chamber pressure drop, from 0 up to (not including) 1. MRT's hot fires measured 0.21 to 0.34. It keeps the loss in proportion as the tank pressure falls.</td>
    </tr>
    <tr><th colspan="2" align="center">Chamber</th></tr>
    <tr>
      <td>Physics model: 0D quasi-steady</td>
      <td>Treats the chamber as one well-mixed control volume at instantaneous chemical equilibrium. Combustion properties come from NASA CEA at the current pressure and O/F, and fuel regresses radially as <code>r_dot = a·G^n</code>. Pre- and post-chamber volumes add gas storage that damps pressure transients. After the fuel is gone, the tank's leftover oxidizer purges through the chamber and nozzle.</td>
    </tr>
    <tr>
      <td>Fuel length</td>
      <td>Length of the fuel grain. Typically 20-30 in. Below 20 in the 1D regression model starts to lose accuracy and the program will warn you.</td>
    </tr>
    <tr>
      <td>Fuel external diameter</td>
      <td>Outer diameter of the fuel grain. Typically 3-8 in.</td>
    </tr>
    <tr>
      <td>Pre-chamber diameter</td>
      <td>Diameter of the empty volume upstream of the fuel grain.</td>
    </tr>
    <tr>
      <td>Pre-chamber length</td>
      <td>Length of that same volume. Together with the diameter it sets the pre-chamber volume, which is gas storage that damps the ignition transient. A chamber with almost none of it is stiffer and harder to integrate.</td>
    </tr>
    <tr>
      <td>Post-chamber diameter</td>
      <td>Diameter of the empty volume between the end of the grain and the nozzle throat.</td>
    </tr>
    <tr>
      <td>Post-chamber length</td>
      <td>Length of that same volume. Serves a damping role, same as the pre-chamber.</td>
    </tr>
    <tr>
      <td>Fuel mass</td>
      <td>Total solid fuel loaded. Fill this <b>or</b> the fuel internal diameter. It must be less than a solid grain of the same size would weigh.</td>
    </tr>
    <tr>
      <td>Fuel internal diameter</td>
      <td>Initial bore through the middle of the grain. Fill this <b>or</b> the fuel mass.</td>
    </tr>
    <tr>
      <td>Fuel density*</td>
      <td>Bulk density of the cast fuel. Paraffin is around 900 kg/m<sup>3</sup>.</td>
    </tr>
    <tr>
      <td>Regression coefficient (a)*</td>
      <td>The <code>a</code> in <code>r_dot = a·G_ox^n</code>. <br>While <code>a</code>'s true units are <code>L<sup>1+2n</sup>·M<sup>−n</sup>·T<sup>n−1</sup></code>, this <code>n</code>-dependence is clunky. (At the default <code>n = 0.555</code> that works out to m<sup>2.11</sup>·kg<sup>−0.555</sup>·s<sup>−0.445</sup>.) The convention is to leave <code>n</code> implicit and use a rate unit paired with a flux unit. The default of 0.132 in  <code>(mm/s)/(kg/m^2/s)^n </code> units is recommended. 
    </tr>
    <tr>
      <td>Regression exponent (n)*</td>
      <td>The <code>n</code> in <code>r_dot = a·G^n</code>. Around 0.555 for paraffin with N<sub>2</sub>O.</td>
    </tr>
    <tr>
      <td>C* efficiency</td>
      <td>Fraction of the theoretical characteristic velocity the chamber actually delivers, above 0 and at most 1. Typically around 0.85-0.95. Starts at 0.9 under two-phase equilibrium and 1 under polytropic incompressible.</td>
    </tr>
    <tr><th colspan="2" align="center">Nozzle</th></tr>
    <tr>
      <td>Physics model: 1D frozen</td>
      <td>One-dimensional isentropic expansion with the exhaust composition frozen at the chamber's, using CEA's frozen ratio of specific heats. Detects under-expanded, ideal and over-expanded flow, including a normal shock in the diverging section. The thrust includes the conical divergence loss and the nozzle efficiency.</td>
    </tr>
    <tr>
      <td>Throat diameter</td>
      <td>Sets the chamber pressure that a given mass flow produces. Most sensitive input in the program. Typically 1-1.5 in.</td>
    </tr>
    <tr>
      <td>Exit diameter</td>
      <td>Nozzle exit plane diameter, at least the throat's. With the throat it fixes the expansion ratio, and in turn the altitude the nozzle is best matched to. Typically 2-3 times the throat diameter (an expansion ratio, exit over throat area, of 4-8).</td>
    </tr>
    <tr>
      <td>Nozzle efficiency</td>
      <td>Locked under Advanced. Thrust multiplier for the nozzle losses the model doesn't cover (friction, heat transfer, two-phase flow), above 0 and at most 1. Starts at 1. Typically 0.95-0.99.</td>
    </tr>
    <tr>
      <td>Divergence half-angle</td>
      <td>Locked under Advanced. Half-angle of the conical diverging section; the share of the exhaust momentum that points backwards is (1 + cos α)/2. Starts at 15° (0° under polytropic incompressible). Fill this <b>or</b> the divergence length, not both.</td>
    </tr>
    <tr>
      <td>Divergence length</td>
      <td>Locked under Advanced, blank. Axial length of the diverging section, from which the half-angle is worked out.</td>
    </tr>
    <tr><th colspan="2" align="center">Rocket body</th></tr>
    <tr>
      <td>Physics model: 2-DOF</td>
      <td>Two-degree-of-freedom point mass, vertical and downrange. The rocket starts on the launch rail; once off it, the thrust follows the velocity, so gravity bends the path over (a gravity turn). Drag uses the drag coefficient, scaled with Mach number by a generic curve, or the drag curve, in the launch-day atmosphere; gravity weakens with altitude, the drogue opens at apogee and the main at its deployment height.</td>
    </tr>
    <tr>
      <td>Physics model: 1-DOF</td>
      <td>Joel's flight: the rocket moves along a straight line at the launch angle until apogee, then falls straight down under its parachutes, keeping its own drag. Once the engine is off it flies at the dry mass, as his code does. Constant drag coefficient, the standard atmosphere, gravity weakening with altitude. The rail length only sets where the rail departure speed is read. Used by the polytropic incompressible model.</td>
    </tr>
    <tr>
      <td>Physics model: Static fire</td>
      <td>The rocket is held at the test site: the engine runs in the site's ambient air and the run ends when it stops. Needs only the site altitude (and optionally the air temperature). Works with all three overall physics models.</td>
    </tr>
    <tr>
      <td>Dry mass</td>
      <td>Mass of the rocket carrying no propellant.</td>
    </tr>
    <tr>
      <td>Drag coefficient</td>
      <td>Rocket drag coefficient at low speed, such as OpenRocket's value near Mach 0.3; usually 0.4-0.7 for amateur rockets. The 2-DOF flight multiplies it by a generic Mach curve: Lee &amp; Aldredge's (2015) shape with its jump ratio refit to 12 university rockets, about 1.08 at Mach 0.8, 1.3 at Mach 1, a peak of 1.4 at Mach 1.2 and 1.23 at Mach 2. Across those rockets the curve leaves a spread of about ±10% in apogee near Mach 1.2; a drag curve of your own rocket removes it. Joel's flight holds the coefficient constant. Fill this <b>or</b> pick a drag curve in the dropdown beside it.</td>
    </tr>
    <tr>
      <td>Drag curve</td>
      <td>The dropdown beside the drag coefficient: "Import drag curve" (no curve), "Import new curve…", or a curve imported before (see "Drag curves" below). While a curve is picked, the drag coefficient is grayed out. Joel's flight model has no drag curve, so the dropdown hides under it.</td>
    </tr>
    <tr>
      <td>Outer diameter</td>
      <td>Maximum airframe outer diameter. Typically 6-8 in.</td>
    </tr>
    <tr>
      <td>Launch angle</td>
      <td>Rail angle measured from vertical (0° is straight up), between -90° and 90°. Typically 5-10°. With the gravity turn, a slow rocket launched far from vertical can come back down during the burn.</td>
    </tr>
    <tr>
      <td>Drogue parachute drag coefficient</td>
      <td>Drag coefficient of the drogue parachute. Around 1.2.</td>
    </tr>
    <tr>
      <td>Drogue parachute diameter</td>
      <td>The drogue deploys automatically at apogee.</td>
    </tr>
    <tr>
      <td>Main parachute deployment altitude AGL</td>
      <td>Height above the ground at which the main deploys. Typically 1000-1500 ft.</td>
    </tr>
    <tr>
      <td>Main parachute drag coefficient</td>
      <td>Drag coefficient of the main canopy. Around 1.5.</td>
    </tr>
    <tr>
      <td>Main parachute diameter</td>
      <td>Together with its drag coefficient, sets the landing speed.</td>
    </tr>
    <tr>
      <td>Launch site altitude ASL</td>
      <td>Elevation of the launch pad (or test stand) above sea level. Sets the air density and nozzle backpressure at t=0.</td>
    </tr>
    <tr>
      <td>Rail length</td>
      <td>Length of the launch rail. Starts at 5.2 m, the Spaceport America Cup rail.</td>
    </tr>
    <tr>
      <td>Rail button height</td>
      <td>Optional. Height of the upper rail button above the nozzle exit. The rocket leaves the rail when that button passes the top, so it travels the rail length less this. Starts at 0.</td>
    </tr>
    <tr>
      <td>Launch-day air temperature</td>
      <td>Air temperature at the site on the day, from -50 to 55°C. It shifts the whole standard-atmosphere temperature profile; warmer air is thinner, so the rocket flies higher (about 1% of apogee per 7-8 K). Starts at 20°C. Joel's flight model has no such input and uses the standard atmosphere.</td>
    </tr>
  </tbody>
</table>

\* ≡ The preset value comes from research and does not depend on specific rocket configs. Unless you know what you're doing, don't touch it. 

The rail, the launch-day air and the nozzle losses start filled in with the values a config that leaves them blank would use. An input given in a unit that measures the wrong quantity (a launch angle in metres, say), text where a number belongs, or a value outside its range is refused before the run, with the reason.

</details>

### Drag curves

A drag curve replaces the drag coefficient and the generic Mach curve with your rocket's own drag coefficient against Mach number. Pick **Import new curve…** in the dropdown beside the drag coefficient and choose a CSV:
* **An OpenRocket simulation export.** In OpenRocket, open the simulation's Plot / export, then Export data, and tick Mach number and Drag coefficient (tick Thrust too for separate motor-on and motor-off drag, and Altitude so the descent can be left out: a flight export without Altitude, Vertical velocity or the flight events is refused). The program keeps the climb up to apogee, averages the drag coefficient in Mach steps of 0.02, and uses the motor-on rows while the engine produces thrust.
* **A table**: Mach, then the drag coefficient with the motor off and, optionally, with it burning, with or without a header row, Mach numbers increasing. OpenRocket's drag lookup tables (Mach, AoA, Cd) work too; the zero angle-of-attack rows are used. Comma, semicolon (with decimal commas), tab or space separated; lines starting with `#` are comments.

```
Mach,Cd_power_off,Cd_power_on
0.10,0.657,0.572
0.30,0.640,0.556
...
```

Every imported curve is kept in `user_data/drag_curves` and listed in the dropdown from then on; a second curve with the same name gets "(2)" added. The curve itself is saved in the preset, so a preset runs on another computer, and opening it adds its curve to that computer's list. "Import drag curve", the dropdown's first entry, goes back to the drag coefficient.

The drag coefficient is interpolated linearly between Mach numbers and held at the end values beyond them, and used as given: the generic Mach curve does not apply. Drag force uses the area from **Outer diameter**, so make it match OpenRocket's reference diameter (by default the largest body diameter), or the drag is off by the ratio of the two areas.

### Results

Unsteady's results are spread across different tabs, each serving a different purpose: 
* **Overall** shows key outputs of the simulation such as apogee, burntime and the rail departure speed in a blue box, with further outputs (maximum speed and Mach number, among others) in a collapsible section below it. 
* **Hardware & Parameters** records the rocket's construction and some key calculated constants relating to the combustion and flight processes. 
* **Per phase** splits the rocket's performance by simulation phase, useful for seeing things such as the average thrust produced during liquid vs. gaseous blowdown. 
* **Events** shows how the simulation transitioned between each phase (`PHASE_TRANSITION`), plus events that don't end a phase (`EVENT`), such as the rocket leaving the rail. 
* **Warnings** document any warnings the program may have about the rocket's construction or performance. See Warning system section below. 

#### Terminal state

Every unsteady run records a terminal state, visible in the results.

| Terminal state | What it means |
|---|---|
| Success, landed | Nominal outcome: burn, coast, drogue, main, touchdown all happened successfully. |
| Static fire complete | Nominal outcome of a static fire: the engine ran until it stopped. There's no trajectory. |
| Liquid quench | The solid grain ran out while liquid oxidizer was still flowing. The program stops rather than modelling it. Lengthen the grain or load less oxidizer. |
| Ignition failed | The chamber never reached ignition pressure: the injector lets too little oxidizer through for this throat. |
| Phase timeout | A phase ran past its time budget without transitioning. If the burn is genuinely that long (a small injector), raise its entry in `phase_max_times`. |
| Failed to launch | The rocket never gained altitude. Thrust-to-weight was never enough to lift it, so the apogee and recovery figures describe a rocket that did not fly. |
| Apogee abort | Results from v1.6 or earlier only: apogee came during the burn and the run stopped. Since v1.7 the burn ends at apogee, the flight goes on under the parachutes, and a caution says so. |
| Hit the ground during the burn | The rocket left the rail too slowly, or too far from vertical, and the gravity turn brought it down while the engine fired. |


---

## 6. Unit systems

The program supports three unit types: International system (SI), Imperial units (IMP), and McGill Rocket Team units (MRT). The latter is a mix of SI and IMP catered to the preference of Montreal's finest engineers. The table below shows key default units in each system. 

| System | Hardware | Altitudes | Pressure | Mass | Temperature |
|---|---|---|---|---|---|
| **SI** | cm | m | kPa | kg | K |
| **MRT** | in | ft | psi | kg | K |
| **IMP** | in | ft | psi | lb | °F |

Every numeric input has its own unit dropdown, allowing for mixing of units within a configuration. The results pages have a `Units` button in which all values, graphs, and reports are displayed. The settings page also allows setting a preffered default unit system to work in. 

---

## 7. Warning system

Both Steady and Unsteady have an initialization warning system which alert the user to problematic inputs. This system catches and rejects impossible inputs, such as a fuel cell larger than what the rocket's frame can physically hold. It also catches physically possible but dangerous or inefficient inputs, such as a tank with ullage under 10% (risks exploding) or over 30% (make the tank smaller).  

<!---sloppy, rewrite: --->
The Unsteady model expects certain variables to stay within pre-tested operating ranges to ensure simulation fidelity. It tracks these parameters during runtime and highlights any irregularities in the results. The table below shows what the range is for all such variables: 

| Quantity | Trustworthy range | What happens outside it |
|---|---|---|
| O/F ratio | 1 to 12, best between 5.5 and 8.5 | The combustion table still covers O/F 0.5 to 40, but its equilibrium chemistry is less certain. The run gets an advisory if more than 1% of the impulse comes from outside this range or the pressure range below. Beyond the table's own edges, values are held at the edge, with another advisory. |
| Chamber pressure | Up to 100 bar | Same; the table goes to 172 bar |
| Tank temperature | Below 300 K | N<sub>2</sub>O's critical point is 309.5 K. Above roughly 300 K the saturated-equilibrium tank model degrades, and at the critical point it fails outright. The Perry property table (Joel's model) stops at 305 K |
| Flight Mach number | Below about 0.8 without a drag curve | Above it the generic Mach curve stands in for your rocket's own transonic drag rise, which varies from rocket to rocket (about ±10% in apogee near Mach 1.2); a drag curve covers it |
| Rail departure speed | At least 30 m/s | The Spaceport America Cup minimum. Slower, the fins may not stabilize the rocket; the run gets a caution |
| Fuel grain length | Above 20 in | The 1D regression model loses accuracy at low length-to-diameter ratios |
| Tank fill | Liquid must fit, and some vapour must remain | Checked before the run when you give a tank length. Neither phase can be negative, so an over- or under-filled tank is rejected rather than simulated |

When reading the results, warnings can appear in one of three severity categories: 
* **Advisory** warnings are worth knowing about but either not a physics problem, or unavoidable due to Unsteady's physics formulation. High ullage fraction; an unusually low c* efficiency; a tank warm enough to be worth watching.
* **Caution** indicates the config is outside the range where the model is trustworthy, or is physically questionable. A short fuel grain; a very tight port; ullage under 10%. 
* **Critical** warnings mean the program will almost certainly crash or show nonsense values. Fuel cell wider than the airframe's outer diameter; c* efficiency above 100%; a tank asked to hold more oxidizer than fits. This will not prevent the simulation attempting to run but is nevertheless an indicator that the config should be revised. 

---

## 8. Program limitations

Steady is wildly innacurate when it comes to predicting the burn characteristics and flight path of a single rocket. Total impulse and apogee values are 10-25% higher than in real life. But it is useful for comparing different configurations and for finding a design point for more thorough testing in Unsteady. 

Unsteady aims for higher accuracy, so knowing its precise limitations is more valuable. Below is a non-comprehensive list: 
* **Not calibrated.** The program's default fuel density, regression constant, regression exponent, and C* efficiency are for a generic paraffin and N<sub>2</sub>O hybrid. Comparing between designs is reliable, but absolute numbers are no guarantee. 
* **Quasi-steady combustion.** Chemistry is assumed to reach equilibrium instantly at the current pressure and O/F. No consideration of chugging, acoustic instability, or hard starts.
* **Uniformly regressing fuel grain.** One circular port opening radially at the same rate along its whole length. Real grains develop non-uniform profiles, can slump, and paraffin in particular sheds liquid droplets that a 1D law only approximates.
* **Simple regression law.** The regression constant `a` and regression exponent `n` come from published paraffin and N<sub>2</sub>O data. They are the single largest source of error in the program.
* **Point mass trajectory.** The thrust follows the velocity once off the rail (a gravity turn), but there is no angle of attack, wind, weathercocking into wind, fin effects or stability. Without a drag curve, drag rises with Mach number along a generic curve rather than your rocket's own.
* **No heat transfer through rocket body.** The rocket frame does not heat up, absorb energy, or deform. 
* **Parachutes deploy instantly and perfectly.** Drogue at apogee, main at the altitude you specify, both fully inflated the moment they appear. No deployment transient, no failure modes, no reefing.



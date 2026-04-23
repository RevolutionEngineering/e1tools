# E1Tools — Boat Race Support Tool: Specification

## Overview

A Python desktop application to support the engineering team at electric boat racing events. The tool helps visualise race track configurations, plan strategy, and analyse track distances and lap simulation.

The event organiser provides GPS coordinates of the buoys that define the track in **degrees decimal minutes (DDM)** format (e.g. `45° 50.680' N, 9° 04.935' E`). The app converts these internally to decimal degrees for all calculations and plotting.

---

## Track Configurations

Each event has several named track configurations made up of an ordered sequence of buoys:

| Config Name | Description |
|---|---|
| Start | The opening lap from the start line |
| Race | The standard repeating lap |
| Long | Extended variant |
| Short | Shortened variant |

Each configuration is defined by an ordered list of named buoys with GPS coordinates. The track is plotted by connecting the buoys in sequence, with the last buoy connecting back to the first to close the loop.

---

## Data Input

### Excel File Format

Track configurations are loaded from Excel files with a **two-sheet structure**:

**Sheet 1 — Buoy Definitions:**

| Marker | Side | Offset (m) | Lat Deg | Lat Min | Lon Deg | Lon Min |
|--------|------|------------|---------|---------|---------|---------|
| T | P | 20 | 45 | 50.680 | 9 | 4.935 |
| B | P |  | 45 | 50.474 | 9 | 4.810 |
| C | S |  | 45 | 50.451 | 9 | 4.835 |

- **Marker**: Buoy name
- **Side**: `P` (leave to port — boat passes to the RIGHT) or `S` (leave to starboard — boat passes to the LEFT)
- **Offset (m)**: Optional per-buoy racing line clearance override in metres. Leave blank to use the global clearance value (default 8 m)
- **Lat/Lon Deg/Min**: Coordinates in degrees + decimal minutes
- Assumes Northern Hemisphere (positive latitude) and Eastern Hemisphere (positive longitude)
- The `Offset (m)` column is optional — the loader falls back to 6-column format (no Offset) if not present

**Sheet 2 — Lap Configurations:**

| Start | Race | Long | Short |
|-------|------|------|-------|
| T | T | T | T |
| B | A | A | A |
| B1 | B | L | B |
| ... | ... | ... | ... |

- Each column is a track configuration
- Rows list marker names in order (will be connected in sequence)
- Rows can have different lengths for different lap configs
- All configurations share the same buoy definitions from Sheet 1

---

## Implemented Features

### UI Layout (PyQt6)

- **Dark Theme**: Dark colour scheme throughout for visibility in various lighting conditions
- **Menu Bar**: File → Open Track File... to load Excel track files
- **Tab Widget**: Six tabs — Track Layout, Racing Line, Lap Sim, Qualifying, Boost Map, Launches, Data Scrape

---

### Tab 1: Track Layout

**Two-Column Layout**:
- **Left**: Four individual track plots stacked vertically (Start, Short, Race, Long), each with a distance table alongside
- **Right**: Large overlay plot with controls spanning full height

**Main Plot Controls (Right Panel)**:
- **Toggle Checkboxes**: Show/hide each track configuration independently
- **Zoom Controls**: Zoom In / Zoom Out (±25%), Reset Zoom (fits all visible tracks)
- **Map Provider Selector**: OpenStreetMap, OpenTopoMap, Esri Satellite, CartoDB
- **Distance Table**: Shows track-following distance between two selected buoys (click to select)

**Track Visualization**:
- Consistent colours per configuration (Start: Red, Race: Blue, Long: Green, Short: Yellow)
- Individual plots (left): thin lines, colour-coded, with OSM background tile
- Overlay plot (right): thick lines, multiple configs, with OSM background tile
- Buoys plotted as circular markers with name labels
- No axes, ticks, gridlines, or titles — map-like appearance

**Distance Calculation**:
- Click two buoys on the overlay plot to measure track-following distance
- Uses haversine formula summed across intermediate segments
- Same-track constraint: both buoys must belong to the same configuration

---

### Tab 2: Racing Line

Generates a theoretical optimal racing line for each track configuration.

**Controls**:
- Per-configuration checkboxes to show/hide each racing line
- Global clearance spinbox (metres) — default 8 m
- Zoom In / Zoom Out / Reset Zoom
- Lap length table showing racing line arc length per configuration

**Racing Line Algorithm**:

1. **Apex computation** via parallel offset lines:
   - Each track leg (buoy-to-buoy) is offset laterally by the buoy clearance on the correct side
   - Consecutive offset legs are intersected to find the apex point for each buoy
   - This geometrically guarantees the buoy stays on the correct side of both the approach and exit legs
   - Per-buoy clearance override taken from the `Offset (m)` Excel column if present

2. **Smoothing** via scipy `splprep` B-spline (`s=0`, `per=True`, `k=3`):
   - Initial spline fit through n apex points
   - Side-check: for each buoy, verify the closest spline point has the buoy on the correct side
   - If wrong-side detected: insert waypoints before and after the apex (at 1/3 along the approaching and departing legs) to constrain the spline
   - Final spline fit through corrected control point set

3. **Port/Starboard convention**:
   - `P` (port) → boat passes to the **RIGHT** of the buoy
   - `S` (starboard) → boat passes to the **LEFT** of the buoy

4. **Start/finish point**: Racing line begins at the first buoy in the sequence (buoy T), offset to the correct side per its `Side` and `Offset (m)` values

**Known limitation**: Consecutive same-side buoys placed close together can produce a slight inflection in the spline. This is a known open issue.

---

### Tab 3: Lap Sim

Point-mass lap time simulation stepping along the racing line, ported and extended from the original MATLAB prototype (`LapSimDevV3_new_boost.m`).

**Race Setup Controls**:
- **Number of laps** spinbox (1–20)
- **Long lap #** spinbox — which lap number uses the Long configuration (0 = none)
- **Short lap #** spinbox — which lap number uses the Short configuration (0 = none)
- Lap 1 always uses the Start configuration; all others default to Race

**Boost Mode**:
- **No Boost**: boost system never activated
- **Straights Only**: boost activates automatically when the local curvature radius exceeds 200 m (i.e. the boat is on a straight)

**Physics Model** (per racing line segment):
- Thrust: `F_thrust = (2π × torque) / prop_pitch`
- Drag: `F_drag = 0.5 × Cd × A × ρ_water × v²` (water density 1022.5 kg/m³)
- Hydrofoil ride height model: height scales with speed and radius, adjusting frontal drag area between grounded (0.1155 m²) and foiling (0.0450 m²) values
- Cornering limit: if `v > √(lateral_accel_limit × R)`, apply drag-only deceleration (lift off throttle)
- Acceleration: `(F_thrust − F_drag) / mass`

**Vehicle Parameters (default)**:

| Parameter | Value |
|---|---|
| Mass | 1500 kg |
| Prop pitch | 16 inches (0.4064 m) |
| Torque (normal) | 120 Nm |
| Torque (boost) | 200 Nm |
| Max lateral accel (normal) | 8 m/s² |
| Max lateral accel (boost) | 20 m/s² |
| Water drag coeff | 0.3 |
| Max boost budget | 20 s |
| Boost recharge rate | 0.5× drain rate |
| Straight radius threshold | 200 m |

**Boost State Machine**:
- Budget depletes at 1 s/s while boost is active
- Recharges at 0.5 s/s when inactive
- 4-second delay penalty if budget reaches zero

**Outputs**:
- Speed trace plot (top subplot) with boost-active regions shaded amber
- Boost budget remaining trace (bottom subplot)
- X-axis toggle: vs Time (s) or vs Distance (m)
- Per-lap toggle checkboxes to show/hide individual laps (colour-coded by config)
- Lap times table (lap number, config name, time in seconds)

---

### Tab 4: Qualifying

Single-lap qualifying simulation using the Race configuration, with iterative boost optimisation.

**Setup Controls**:
- **Distance behind start (m)**: how far back the milling point is (10–500 m, default 100 m)
- **Starting speed (m/s)**: boat speed at the milling point (default 8 m/s)
- **Boost start offset (s)**: time relative to the start line crossing when boost first becomes eligible — negative = before the line, positive = after (range −10 to +30 s)
- **Min boost duration (s)**: shortest continuous boost window allowed; shorter windows are discarded to prevent rapid toggling (default 3 s)

**Priority Boost Zones**:
- User can define an ordered list of buoy-pair segments (e.g. T → A) that receive boost budget first
- From/To dropdowns are populated from Race config buoy names
- Zones are scheduled before any remaining straight segments; budget is exhausted in priority order
- Remaining budget after priority zones is distributed to straight segments (R > 200 m) not inside any priority zone
- Min boost duration applies to both priority zones and non-priority straight windows

**Buttons**:
- **Run Baseline (No Boost)**: runs the sim with no boost; displays the clean lap time
- **Optimise Boost Strategy**: runs the iterative optimiser then displays both results

**Timing**:
- Lap time is measured from the moment the boat crosses the start line to the moment it completes the full Race lap and crosses the start line again
- The milling approach (before the start line) is simulated but not counted in the lap time
- X-axis on the plot is **relative to the start line** (x = 0 at crossing; approach shows as negative values)

**Boost Optimisation Algorithm**:

The optimiser runs iteratively (up to 8 passes) to fully utilise the available boost budget:

1. **Pass 1**: run a baseline sim (no boost) to get the track timing and curvature radius profile
2. Build an initial boost schedule — two phases:
   - **Phase 1 (Priority zones)**: schedule user-defined buoy-pair ranges chronologically; each range must span ≥ min_duration seconds to be eligible
   - **Phase 2 (Remaining straights)**: fill straight segments (R > 200 m) outside priority zones that meet min_duration, chronologically, until budget exhausted; recharging between windows at 0.5× drain rate
3. Run the sim with this schedule; check remaining boost budget at lap end
4. **Subsequent passes**: use the actual boosted-sim timing to find additional unscheduled windows in both phases using the remaining budget; re-run
5. Repeat until remaining budget < 0.5 s or no further windows can be added

This iterative approach corrects the systematic underestimate that arises because the boat travels faster when boosting (shorter segment times = less budget consumed per segment than estimated from baseline timing).

**Result Display**:
- **No boost** lap time (blue)
- **Optimised boost** lap time (amber/yellow)
- **Time delta** — time saved by boost (green if positive)

**Plot layout** (left: time/distance traces; right: GPS boost map):

*Speed/boost subplots* (two stacked subplots):
- **Top**: speed trace — no-boost in blue, optimised in amber; boost-active regions shaded amber; approach in dashed grey; start/finish at x = 0 (red dashed line)
- **Bottom**: boost budget remaining (s) through the lap for both runs
- **Buoy markers**: dotted vertical lines at each buoy crossing, with buoy label at the top — positions computed by matching buoy GPS to nearest racing line point then looking up the timing from the baseline sim result
- X-axis toggles between vs Time (s) and vs Distance (m)

*GPS boost map* (right panel):
- Racing line segments coloured **amber** where boost is ON, **blue** where boost is OFF
- Buoy markers with labels overlaid; white star at start/finish
- OSM tile basemap background
- Updates automatically after each sim run; shows baseline (all-blue) or optimised boost zones

---

### Tab 5: Boost Map

GPS map view showing exactly where boost is active vs inactive on the racing line for any simulated lap.

**Controls**:
- Lap selector dropdown (populated after running Lap Sim)

**Visualization**:
- Racing line segments coloured **amber** where boost is ON
- Racing line segments coloured **blue** where boost is OFF
- Buoy markers with labels overlaid
- White star at start/finish point
- OSM tile basemap background

Requires Lap Sim to be run first. Updates automatically when a new simulation is run.

---

### Basemap Behaviour

- Uses `contextily` to add OSM tile background to all GPS plots
- Dynamic tile zoom level calculated from axis extent (range 1–18)
- Specifies EPSG:4326 (lat/lon) for coordinate alignment
- Graceful fallback: if tiles fail to load, plot continues without background

### Coordinate Handling

- **DDM to Decimal**: `decimal = degrees + (minutes / 60)`, negated for S/W
- **Haversine Formula**: All distance calculations, accounting for Earth's curvature, results in metres
- **Local XY projection**: Equirectangular projection used for racing line and lap sim physics calculations

---

## Tech Stack

| Component | Library | Version |
|---|---|---|
| UI framework | PyQt6 | Latest |
| Plot canvas | matplotlib | Latest |
| Excel input | pandas + openpyxl | Latest |
| Map tiles | contextily | Latest |
| Spline interpolation | scipy | Latest |
| Numeric computation | numpy | Latest |
| Distance calculation | Python math module | Built-in |

---

## Project Structure

```
E1Tools/
├── CLAUDE.md                   # Project guidelines
├── SPEC.md                     # This file
├── main.py                     # Entry point
├── requirements.txt            # Dependencies
├── data/
│   └── ComoLaps_updated.xlsx   # Track data file (with Side and Offset columns)
├── scripts/                    # Original MATLAB prototype scripts (reference)
│   ├── LapSimDevV3_new_boost.m
│   └── BoostMode.m
└── e1tools/                    # Main package
    ├── __init__.py
    ├── app.py                  # App initialisation
    ├── core/
    │   ├── __init__.py
    │   ├── data_loader.py      # Excel loading, TrackConfig NamedTuple
    │   ├── gps.py              # GPS utilities (haversine, Position)
    │   ├── racing_line.py      # Racing line generation algorithm
    │   └── lap_sim.py          # Lap sim, qualifying sim, boost optimiser, buoy_pair_to_step_range
    └── ui/
        ├── __init__.py
        └── main_window.py      # Main PyQt6 window, all tabs, PlotCanvas
```

---

## Running the Application

```bash
# Install dependencies
pip install -r requirements.txt

# Launch the app
python main.py
```

Then use **File → Open Track File...** to load your `.xlsx` track file.

---

## User Workflow

1. **Launch** the app (`python main.py`)
2. **Open** track file: File → Open Track File... → select `.xlsx`
3. **Track Layout tab**: View all configs, toggle visibility, switch map providers, measure distances
4. **Racing Line tab**: View theoretical racing lines, adjust global clearance, check lap lengths
5. **Lap Sim tab**: Set number of laps, assign long/short lap numbers, choose boost mode, run simulation, view speed traces and lap times
6. **Qualifying tab**: Run a no-boost baseline lap, then optimise boost strategy; compare lap times and view boost budget trace
7. **Boost Map tab**: Select a simulated lap to see exactly where boost was used on the GPS map

---

## Roadmap

| Feature | Description | Priority |
|---|---|---|
| Racing line smoothness | Fix inflection between closely-spaced same-side buoys (E/E1) | High |
| Qualifying boost sensitivity | Show how lap time varies with boost start offset and min-duration settings | High |
| Editable vehicle params | Expose vehicle parameters (mass, torque, drag) in UI for sensitivity analysis | Medium |
| Timing data scraping | Scrape live/historical race timing from web-based tools | Low |
| PDF import | Extract buoy coordinates from official event PDF | Low |
| Export | Export plots and results as image or PDF | Low |

---

## Known Limitations

- Racing line can show a slight inflection between consecutive same-side buoys placed close together
- Lap sim uses a simplified point-mass model; does not account for wind, waves, or driver variation
- Distance calculation (Track Layout tab) requires both points on the same track configuration
- Haversine assumes spherical Earth (fine for racing distances ~km scale)
- Basemap tiles require internet connection

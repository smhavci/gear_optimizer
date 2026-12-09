# Data sources

Every number used in this project must be traceable to an entry in this file.
All files were downloaded on 2026-12-06. Files under `raw/` are stored exactly
as published; nothing in `raw/` is edited by hand.

## 1. Engine fuel maps — `raw/engine_maps/`

Source: U.S. EPA, National Vehicle and Fuel Emissions Laboratory, "Combining
Data into Complete Engine ALPHA Maps".
Index page: https://www.epa.gov/vehicle-and-fuel-emissions-testing/combining-data-complete-engine-alpha-maps

Two files of each package are read by the code:

- `7- engine_*.m`: the engine definition used by EPA's own ALPHA vehicle
  simulation. It holds the fuel map on a regular speed/torque grid (g/s), the
  full-throttle and closed-throttle torque curves and the idle speed.
- `3- ... ALPHA Generation Process.html`: EPA's report on how the map was
  built. The description and density (kg/L at 15 °C) of the fuel the engine was
  measured with are taken from it and used to convert grams of fuel to litres.

The package also holds `6- ... Fuel Map Data.xlsx`, the same map as a list of
points; it is not read by the code.

| Local file | Engine | Fuel | Download URL |
|---|---|---|---|
| `mazda_2014_2_0l_skyactiv_tier2.zip` | 2014 Mazda 2.0L SKYACTIV (naturally aspirated) | Tier 2 gasoline | https://www.epa.gov/sites/default/files/2018-04/2014-mazda-2-0l-skyactiv-engine-lev-3-fuel-alpha-map-package-03-29-18.zip |
| `mazda_2018_2_5l_skyactiv_g_tier2.zip` | 2018 Mazda 2.5L SKYACTIV-G (naturally aspirated, cylinder deactivation) | Tier 2 gasoline | https://www.epa.gov/system/files/other-files/2023-09/2018-mazda-2.5l-skyactiv-g-engine-tier2-fuel-alpha-map-package-dated-08-14-23.zip |
| `mazda_2016_2_5l_turbo_skyactiv_g_tier2.zip` | 2016 Mazda 2.5L Turbo SKYACTIV-G | Tier 2 gasoline | https://www.epa.gov/sites/default/files/2019-03/2016-mazda-2-5-l-turbo-skyactiv-g-engine-tier-2-fuel-alpha-map-package-dated-03-13-19.zip |
| `toyota_2018_2_5l_a25a_fks_tier2.zip` | 2018 Toyota 2.5L A25A-FKS (naturally aspirated) | Tier 2 gasoline | https://www.epa.gov/sites/default/files/2020-08/2018-toyota-2.5l-a25a-fks-engine-tier2-fuel-alpha-map-package-dated-07-30-20.zip |
| `chevrolet_2013_2_5l_ecotec_lcv_e10.zip` | 2013 Chevrolet 2.5L Ecotec LCV (naturally aspirated) | Regular E10 gasoline | https://www.epa.gov/sites/default/files/2018-04/2013-chevrolet-2-5l-ecotec-lcv-engine-reg-e10-fuel-alpha-map-package-03-05-18.zip |
| `ford_2013_1_6l_ecoboost_tier2.zip` | 2013 Ford 1.6L EcoBoost (turbocharged) | Tier 2 gasoline | https://www.epa.gov/sites/default/files/2018-12/2013-ford-1.6l-ecoboost-engine-tier-2-fuel-alpha-map-package-10-25-18.zip |
| `bmw_2015_3_0l_n57_diesel.zip` | 2015 BMW 3.0L N57 (turbocharged diesel) | Diesel | https://www.epa.gov/sites/default/files/2018-12/2015-bmw-3-0-l-n57-engine-diesel-fuel-alpha-map-package-06-11-18.zip |

Known issues:

- On EPA's index page the two 2014 Mazda 2.0L links are swapped: the link whose
  file name says `tier-2-fuel` delivers the LEV III package and the one that says
  `lev-3-fuel` delivers the Tier 2 package. The file stored here was checked by
  its contents (all inner file names say "Tier 2 Fuel").
- The Chevrolet 2.5L map is only published for regular E10 fuel, while the EPA
  vehicle tests below were run on Tier 2 certification gasoline.

## 2. Drive cycles — `raw/drive_cycles/`

Source: U.S. EPA, "Dynamometer Drive Schedules".
Index page: https://www.epa.gov/vehicle-and-fuel-emissions-testing/dynamometer-drive-schedules

| Local file | Content | Download URL |
|---|---|---|
| `uddscol.txt` | Urban Dynamometer Driving Schedule (city), speed in mph at 1 Hz | https://www.epa.gov/sites/default/files/2015-10/uddscol.txt |
| `hwycol.txt` | Highway Fuel Economy Test (highway), speed in mph at 1 Hz | https://www.epa.gov/sites/default/files/2015-10/hwycol.txt |
| `epa_new_york_city_cycle.txt` | New York City Cycle (stop-and-go), speed in mph at 1 Hz; used for the rush-hour road of section 3j | https://www.epa.gov/system/files/other-files/2025-03/epa-new-york-city-cycle.txt |
| `ftp5spd.txt` | EPA standard 5-speed manual shift schedule for the FTP cycle (reference for the rule-based baseline) | https://www.epa.gov/sites/default/files/2015-10/ftp5spd.txt |

## 3. Vehicle test records — `raw/test_car_lists/`

Source: U.S. EPA, "Data on Cars used for Testing Fuel Economy".
Index page: https://www.epa.gov/compliance-and-fuel-economy-data/data-cars-used-testing-fuel-economy

Used fields: equivalent test weight, road-load target coefficients A/B/C, axle
ratio, N/V ratio (engine rpm per mph in top gear), number of gears, and the
measured city (FTP) and highway (HWY) fuel economy.

| Local file | Model year | Download URL |
|---|---|---|
| `13tstcar.csv` | 2013 | https://www.epa.gov/sites/default/files/2016-07/13tstcar.csv |
| `14tstcar.csv` | 2014 | https://www.epa.gov/sites/default/files/2016-07/14tstcar.csv |
| `15tstcar.csv` | 2015 | https://www.epa.gov/sites/default/files/2016-07/15tstcar.csv |
| `16tstcar.csv` | 2016 | https://www.epa.gov/sites/default/files/2016-07/16tstcar.csv |
| `18tstcar.xlsx` | 2018 | https://www.epa.gov/sites/default/files/2018-10/18tstcar-2018-10-24.xlsx |

## 3b. Transmission loss measurements — `raw/transmissions/`

Source: U.S. EPA, "Benchmarking Advanced Low Emission Light-Duty Vehicle
Technology".
Index page: https://www.epa.gov/vehicle-and-fuel-emissions-testing/benchmarking-advanced-low-emission-light-duty-vehicle-technology

| Local file | Content | Download URL |
|---|---|---|
| `toyota_2018_ub80e_transmission_test_data.zip` | 2018 Toyota UB80E eight-speed automatic (Camry), measured with its differential: efficiency points in every gear, idle torque in drive and neutral | https://www.epa.gov/sites/default/files/2020-08/2018-toyota-ub80e-transmission-test-data-package-dated-07-28-20.zip |

| `gm_2013_6t40_transmission_test_data.zip` | 2013 GM 6T40 six-speed automatic (Malibu), measured by FEV with its differential: efficiency tables per gear at 37 and 93 °C, torque converter characteristics, shift map | https://www.epa.gov/sites/default/files/2019-05/2013-gm-6t40-transmission-test-data-package-dated-05-09-19.zip |

| `fca_2014_845re_transmission_test_data.zip` | 2014 FCA 845RE eight-speed rear-wheel-drive automatic (ZF 8HP45 design, built under licence), measured by FEV without a differential: efficiency tables per gear at 35, 60 and 100 °C | https://www.epa.gov/sites/default/files/2019-05/2014-fca-hfe-845re-transmission-test-data-package-dated_04-09-19.zip |

From the 845RE package the code reads the 100 °C efficiency tables in `4c- ...
Loaded Efficiency`. It stands in for the ZF 8HP70 of the BMW 535d, which was not
measured. Because the 845RE was measured without a differential, a constant
1.5 % differential loss is added, the value the EPA uses for the same purpose
in SAE 2020-01-1286. The package has no torque converter stall measurement, so
the BMW's standstill load counts only the transmission's own drag.

From the 6T40 package the code reads the 93 °C efficiency tables in `4a- ...
Loaded Efficiency Results` and the stall K factor in `4d- ... Torque Converter
Test Results`. The 6T40 is the Malibu's own transmission. Following the EPA's
practice of representing untested transmissions by the closest tested one, it
is also used, unscaled, for the six-speed front-wheel-drive Mazda and Ford
vehicles, whose own transmissions were not measured (`transmission_test_is_own`
is false for them in `curated/vehicles.json`). The EPA additionally scales
losses by torque capacity; that scaling is not applied here.

From the UB80E package the code reads `4a- ... Efficiency Test Data.xlsx` (torque loss per gear) and
`4b- ... Idle Speed Test Data.xlsx` (engine torque at standstill in drive). The
test method is described in SAE Technical Paper 2020-01-1286 (same authors,
included in the package). The final drive ratio 2.802 used to refer the output
torque to the input shaft is from Table 2 of that paper.

The same EPA page also offers test data for the GM 6T40 and FCA 845RE
transmissions and second-by-second vehicle test data for the 2018 Camry, 2018
Mazda6 and 2013 Malibu; these are not used yet.

## 3c. Second-by-second vehicle test recordings — `raw/vehicle_tests/`

Source package: "2018 Toyota Camry LE Vehicle Tier 2 Fuel – Test Data Package",
version 2020-07, US EPA NVFEL / NCAT (222 MB, not stored in the repository):
https://www.epa.gov/sites/default/files/2020-08/2018-toyota-camry-le-vehicle-tier2-fuel-test-data-package-dated-07-30-20.zip

The CSV files here are extracts of that package made with
`scripts/extract_reference_drive.py`: twelve channels copied unchanged, at the
original 10 Hz, from one sheet each.

| File | Package file and sheet | Content |
|---|---|---|
| `toyota_camry_2018_hwfet_20180091010.csv` | `4b- ... HWFET Test Data.xlsx`, sheet `20180091010` | Highway test, warm engine |
| `toyota_camry_2018_udds_20180091008b.csv` | `4a- ... UDDS Test Data.xlsx`, sheet `20180091008b` | City test, second half of an FTP that was started warm (bags 3 and 4) |

`curated/recorded_tests.json` holds, for these tests, the benchmark vehicle's
test weight and target road-load coefficients (test report, Table 1) and the bag
fuel economy ("Gasoline MPG" in `4h- ... NVFEL Laboratory Test Data.xlsx`).
The benchmark vehicle was tested at 3625 lb with a higher road load than the
Camry configurations in the certification list (3500 lb), so its results are
not interchangeable with section 3.

## 3d. Electrical (accessory) load — constants in `gear_optimizer/powertrain/accessory_load.py`

| Value | Source |
|---|---|
| 390 W constant electrical load, 65 % alternator efficiency ("present vintage electrical systems") | Dekraker, Kargul, Moskalik, Newman, Doorlag, Barba (US EPA), "Fleet-Level Modeling of Real World Factors Influencing Greenhouse Gas Emission Simulation in ALPHA", SAE 2017-01-0899, SAE Int. J. Fuels Lubr. 10(1), 2017, p. 225, doi:10.4271/2017-01-0899. https://19january2021snapshot.epa.gov/sites/static/files/2017-06/documents/sae-2017-01-0899-fleet-level-modeling-real-world-factors-influencing-greenhouse-gas-emission-simulation-in-alpha.pdf |

The comparison with the recorded Camry tests (section 3c) does not use the
390 W constant; it uses the alternator output recorded in each second (mean
217–264 W) with the same 65 % efficiency.

Three vehicles carry their own measured load instead of the 390 W standard
(`measured_electrical_load` in `curated/vehicles.json`). The four other Mazdas
use the Mazda6 value as a stand-in (an assumption: same manufacturer, no own
measurement). The two Fords and the BMW keep 390 W because no measurement of
them or of a related vehicle was published:

| Vehicle | Value | Source |
|---|---|---|
| 2018 Toyota Camry | 234 W, 65 % (efficiency not measured) | Time-weighted mean of the recorded alternator power of the warm tests 20180091010 and 20180091008b (section 3c) |
| 2018 Mazda6 2.5 | 250 W, 65 % (efficiency not measured) | "2018 Mazda6 Sport Vehicle Tier 2 Fuel – Test Data Package", version 2020-11, US EPA NVFEL: alternator current × voltage, time-weighted mean of the warm tests 20190090015 (HWFET, 261 W) and 20190090021a (UDDS, 243 W) |
| 2013 Chevrolet Malibu | 491 W, 66 %, plus 50 W mechanical | Stuhldreher et al. (US EPA), SAE 2015-01-1140, p. 8–9 |

With the recorded gears and recorded alternator power the model reproduces the
Mazda6 benchmark tests within −0.8 % (city bag 1), 0.0 % (city bag 2) and
+3.9 % (highway) of the bag results (exploratory check, not part of the code).

The Mazda 2.5 L engine package also holds a fuel map measured with two
cylinders deactivated; the engine reader uses its values at the grid points
where the EPA measured them (section 1).

## 3e. Engine rotating inertia — constant in `gear_optimizer/powertrain/engine_inertia.py`

| Value | Source |
|---|---|
| 0.2 kg·m² for the engine, its attached components and the torque converter impeller | Newman, Kargul, Barba (US EPA), "Benchmarking and Modeling of a Conventional Mid-Size Car Using ALPHA", SAE 2015-01-1140, section "Inertia", p. 5: in-vehicle spin-down test of the 2013 Chevrolet Malibu 2.5 L. The paper is file `6a` of the EPA's 2013 Chevrolet Malibu vehicle test data package. |

This is the Malibu's own value. No such measurement was found for the other
engines, so the same value is used for all ten vehicles as a stand-in. It is
likely too low for the 3.0 L six-cylinder BMW diesel.

## 3f. Torque converter characteristics — read from the packages of section 3b

| Converter | Source | Used for |
|---|---|---|
| GM 6T40: torque ratio and K factor at speed ratios 0–0.96, all measured (93 °C) | `gm_2013_6t40_transmission_test_data.zip`, file `4d- ... Torque Converter Test Results`, sheet `Torque_Converter_Matrix` | Malibu (its own converter); stand-in for the Mazda and Ford vehicles |
| FCA 845RE (ZF 8HP45): "Final Value" table; measured at speed ratios 0.45–0.90, extrapolated below by FEV because those points could not be run | `fca_2014_845re_transmission_test_data.zip`, file `4h ... Torque Converter Efficiency`, sheet `Torque Converter Matrix` | stand-in for the BMW 535d |
| Toyota UB80E stall K factor 185.0 rpm/√Nm (mean of 185.1 and 184.9) | EPA, SAE 2020-01-1286, Table 4 | Camry: the 6T40 curve shapes scaled to this measured stall value, because only the stall point of the Camry's converter was measured |

The rule that the converter is open in first and second gear and locked from
third gear up is taken from the EPA's Camry recordings (section 3c) and assumed
for the other vehicles; see `gear_fuel_table_builder.py`.

## 3g. Lowest engine speed in a locked gear — constant in `gear_optimizer/powertrain/gear_fuel_table_builder.py`

1000 rpm, from two EPA benchmark vehicles:

- 2018 Camry recordings (section 3c): in third gear and above, with the engine
  driving, the engine speed is below 1010 rpm (city) / 1097 rpm (highway) for
  only 1 % of the samples.
- 2013 GM 6T40 shift map (`gm_2013_6t40_transmission_test_data.zip`, file
  `4b- ... Shiftmap Data`, sheet `Downshift`): with the pedal released the
  transmission downshifts at about 1125 rpm (5→4), 1180 rpm (4→3) and
  1010–1040 rpm (3→2).

The same limit is assumed for the vehicles without such data.

## 3h. Road speed below which fuel is no longer cut — `fuel_cut` in `curated/vehicles.json`

Share of 10 Hz samples with the fuel shut off while the car slows down
(deceleration stronger than 0.3 m/s²), by road speed:

| Vehicle, test | 15–20 km/h | 20–25 km/h | 25–30 km/h | 30–35 km/h | Value used |
|---|---|---|---|---|---|
| 2018 Camry, warm UDDS 20180091008b (injector fuel flow) | 39 % | 100 % | 100 % | 100 % | 18 km/h |
| 2018 Mazda6, warm UDDS 20190090021a (injected amount) | 32 % | 98 % | 99 % | 97 % | 18 km/h |
| 2013 Malibu, UDDS 2014-0207-002b, bag 4 (fuel meter) | 0 % | 0 % | 19 % | 88 % | 30 km/h |

Below that speed the fuel signal of the slowing car is 1.0–1.5 times its
standstill value in all three; the model uses the standstill (idle) fuel rate
as a lower limit there. Mazda6 and Malibu recordings come from the vehicle
test data packages "2018 Mazda6 Sport Vehicle Tier 2 Fuel – Test Data Package"
(version 2020-11) and "2013 Chevrolet Malibu 1LS Vehicle Tier 2 & 3 Fuels –
Test Data Package" (version 2018-09), US EPA NVFEL; they were analysed directly
from the packages and are not stored in the repository.

Stand-ins (assumptions, no measurement exists): the other four Mazdas use the
Mazda6 value; the two Fords use the Malibu value (they also borrow its
transmission measurements); the BMW uses the Camry value.

## 3i. Shift rules and factory-like shift schedule — step 3

Measured on the recordings of section 3c and on the two below (10 Hz gear signal):

| Recording | Gear changes per km | Changes skipping a gear | Holds shorter than 2 s (moving) |
|---|---|---|---|
| 2018 Camry, warm UDDS / HWFET | 19.0 / 6.8 | 0 of 228 / 1 of 113 | 33 % / 40 % |
| 2018 Mazda6, warm UDDS / HWFET | 10.5 / 1.5 | 0 of 126 / 0 of 24 | 15 % / 4 % |
| 2013 Malibu, UDDS 2014-0207-002b | 10.9 | 1 of 131 | 7 % |

From these: gear changes go to the neighbouring gear only; a gear is held at
least 2 s (the eight-speed Camry shifts faster than that); a penalty of 0.1 g
per change brings the optimizer's city shift count to 8–13 per km. The penalty
is a weight, not burned fuel, and is not part of any reported consumption.

Extra recordings, extracted unchanged with `scripts/extract_recorded_channels.py`
from the Mazda6 and Malibu vehicle test data packages named in section 3h:
`raw/vehicle_tests/mazda6_2018_udds_20190090021a.csv` (file 4a, sheet
20190090021a), `mazda6_2018_hwfet_20190090015.csv` (file 4b, sheet 20190090015)
and `chevrolet_malibu_2013_udds_20140207002b.csv` (file 4c, sheet 0207-002b).
Test weights and target coefficients: Mazda6 3750 lb, 33.516 / 0.06647 /
0.01894; Malibu 3625 lb, 28.62 / 0.1872 / 0.01828 (test reports in the packages).

The factory-like schedule (`factory_like_schedule` in `curated/vehicles.json`)
was fitted with `scripts/fit_shift_schedule.py` to these recordings; each
entry's `source` gives the match with the real gears and the fuel difference.
Known bias: on the Camry and Mazda6 city tests the schedule burns 2.2–2.5 %
more than the real gears, so gains against the schedule overstate the gain
against the real car by about that much; on the Malibu the two agree.
Optimal plan against the real gears on the recorded drives: Camry −0.9 % (city),
−1.2 % (highway); Mazda6 −0.9 %, −0.2 %; Malibu −5.0 % (city).
Stand-ins: other Mazdas ← Mazda6, Fords ← Malibu, BMW ← Camry.

## 3j. Real roads — step 4

Three roads, listed in `curated/routes.json` with their town-centre start and
end coordinates. Downloaded once on 2026-12-06 with
`uv run python -m scripts.download_route <route id>`; the answers are stored
unchanged in `raw/routes/`:

| File | Source | Content |
|---|---|---|
| `<route id>_osrm.json` | OSRM demo server, `router.project-osrm.org` (OpenStreetMap data, © OpenStreetMap contributors, ODbL) | road geometry, length, routing speed of every stretch |
| `<route id>_elevation.json` | Open Topo Data, `api.opentopodata.org/v1/srtm30m` (NASA SRTM v3, 30 m) | elevation every 100 m along the road |

Road lengths: Ankara–Niğde 324.5 km, Kaş–Kemer 139.6 km, Bursa–Kütahya 180.4 km.

The second-by-second drive is generated, not recorded
(`gear_optimizer/routes/route_drive_builder.py`): target speed = the lower of
the routing speed and the speed giving 0.25 g sideways acceleration in the bend
(published comfort range 0.2–0.3 g, Glaser et al., ACC 2010); acceleration no
higher than the largest seen at each speed in the EPA city and highway cycles
(1.48 m/s² up to 40 km/h, falling to 0.27 m/s² at 95 km/h), braking no harder
than their hardest (1.48 m/s²); slope from elevation averaged over 500 m.

Known limits: no traffic, junction stops or signals; routing speeds are OSRM's
own (about 112 km/h on the motorway), not posted limits; SRTM gives the height
of the terrain, not of the road, so cuttings, viaducts, tunnels and cliff-side
stretches show slopes the road does not have (up to 9.6 % on the motorway and
16 % on the coast road after smoothing). The 500 m averaging length is a
choice, not a measured value.

Slope limit (`maximum_grade_percent` in `curated/routes.json`,
`gear_optimizer/routes/road_grade_profile.py`): slopes steeper than the design
limit of the road's class are cut back to it.

| Road | Limit | Standard | Share of road cut back |
|---|---|---|---|
| Ankara–Niğde | 4 % | UNECE "TEM Standards and Recommended Practice", 3rd ed., maximum gradient at 120 km/h design speed | 6.7 % |
| Kaş–Kemer, Bursa–Kütahya | 7 % | UNECE AGR agreement (ECE/TRANS/SC.1/384), Annex II, maximum gradient at 80 km/h design speed | 8.4 %, 1.1 % |
| Şişli–Pendik | 6 % | TEM, as above, at 80 km/h design speed | 3.4 % |

OPEN: these limits were read only through a web search engine's summary of the
two UNECE documents (unece.org refuses automated reading); they must be checked
in the documents by hand before the paper. The Turkish handbook (KGM, Karayolu
Tasarım El Kitabı, Table 3.17) could not be read either. The choice of design
speed for each road is an assumption. Effect of the limit on the results is
small: gains with and without it differ by at most 0.2 points
(`--no-grade-limit`).

Rush-hour road: Istanbul, Şişli–Pendik, 37.8 km (downloaded as above). Its
speed is not taken from the map. `raw/drive_cycles/epa_new_york_city_cycle.txt`
(EPA New York City Cycle, low-speed stop-and-go, 600 s, 1.18 miles; from the
EPA index page of section 2,
https://www.epa.gov/system/files/other-files/2025-03/epa-new-york-city-cycle.txt)
is driven four times, then the EPA city cycle once, and this block repeats
until the road is covered (`gear_optimizer/routes/congested_drive_builder.py`).
The block's mean speed is 18.7 km/h; the TomTom Traffic Index 2025 gives
18.4 km/h for Istanbul's evening rush hour
(https://www.tomtom.com/traffic-index/istanbul-traffic/). The 4:1 mix was
chosen to meet that mean speed; the driving pattern is American, not recorded
in Istanbul.

## 3k. Speed optimization — assumptions

`gear_optimizer/optimization/speed_profile_optimizer.py`, run with
`uv run python -m scripts.optimize_speed [--band <share>]`. No new data is used.
Choices that are assumptions, not measurements:

- Speed band: the planned speed stays within ±10 % of the given drive's speed
  at the same place (±5 % reported as a sensitivity). In a bend +10 % raises
  the sideways acceleration from 0.25 g to 0.30 g, the top of the published
  comfort range. Whether traffic lets a driver run 10 % faster in the slow
  parts of a rush-hour drive is not established.
- The plan may not arrive later than the given drive; it stops where the given
  drive stops, for as long.
- Acceleration and braking limits are those of section 3j.
- Reference for the three open roads: the generated free-flow drive of section
  3j, which always accelerates and brakes as hard as the limits allow. Savings
  against it say what smoother driving gains over a brisk driver, not over a
  recorded one. On the Istanbul road the reference is made of recorded cycles.

Open roads under a ceiling (`scripts.optimize_speed --delay <share> ...`): the
generated free-flow drive already runs at the map speed and the bend comfort
speed, so the plan is never faster than it anywhere and may drop to half its
speed; in exchange it may arrive 2, 5 or 10 % later. The three values are
reported as a fuel-against-time curve; none is a measured tolerance. With no
delay allowed the plan is the given drive itself (checked: identical fuel).
Resolution uses coarse-to-fine corridor DP (controller settings, chosen, not
fitted): Pass 0 runs 31 uniform speed levels (21 in band mode); Passes 1 and 2
(`DEFAULT_REFINEMENT_PASSES = 2`, `REFINEMENT_LEVELS = (21, 15)`,
`CORRIDOR_HALF_WIDTH_STEPS = 2.5`) refine a local corridor around the previous
pass's optimal profile (preserving the previous solution as an exact grid point
and warm-starting the Lagrangian time-price bisection), reaching ~11× finer
effective speed resolution. The one-second sampler (`PlannedDriveSampler`,
`MINIMUM_CORRECTED_SPEED_MPS = 0.05`) clamps every second to the acceleration
envelope and (via 24-step bisection) to the speed ceiling, eliminating the
post-resampling ceiling and envelope violations of the single-pass baseline.
Smoothness note: finer speed discretization allows tighter grade-following
adjustments, increasing low-amplitude acceleration sign flips on flat motorways
(Camry `ankara_nigde`, 2 % delay: mean |jerk| 0.088 m/s³ vs. 0.076 m/s³ on the
reference drive); no explicit jerk penalty is applied.

Speed chosen together with the gears (`scripts.optimize_speed --gear-aware`,
`gear_optimizer/optimization/gear_aware_speed_profile_optimizer.py`): the plan
above prices every move at the cheapest gear; this variant carries the gear in
the plan and applies the shift rules of 3i per move (a move lasts about one
second) instead of per second, with `refinement_passes = 1` by default. It
introduces no new vehicle data. The reported fuel still comes from the
per-second gear plan with the exact rules.

Following the traffic (rush-hour road),
`gear_optimizer/optimization/traffic_following_speed_optimizer.py`, run with
`uv run python -m scripts.optimize_following [--lag <seconds> ...]`. This
replaces the ±% band on that road. Assumptions:

- The given drive is the vehicle in front and is known in advance for the
  whole trip (perfect preview; a real car would only know the next seconds).
- The planned car is never ahead of it and passes every decision point at most
  2, 5 or 10 s after it left; the three values are reported side by side
  because no measured value for an acceptable delay was found. A gap that large
  invites other cars to cut in, which is not modelled.
- It accelerates and brakes no harder than the given drive's own extremes and
  goes no faster than its top speed. `PlannedDriveSampler` enforces both
  `follower_pos <= leader_pos` (`0.000 m` ahead) and the braking limit
  simultaneously via multi-step braking-distance lookahead.
- Resolution (controller settings, chosen, not fitted): Pass 1 uses speed step
  `0.5 m/s` and delay step `0.25 s` at spatial decision points at least 2 m
  apart; Pass 2 (`refine=True`, `FINE_SPEED_FACTOR = 4`,
  `FINE_CORRIDOR_HALF_WIDTH_MPS = 1.5 m/s`, `FINE_LAG_FACTOR = 2`) refines a
  local speed corridor at `0.125 m/s` (forbidding sub-crawl speeds
  `0 < v < 0.5 m/s`) and delay step `0.125 s`.
- Delay bookkeeping vs. external 1 Hz check: at every DP decision point (spaced
  ≥ 2 m), the planned lag is strictly ≤ `maximum_lag_s` (e.g. 2.00 s). Between
  merged `< 2 m` low-speed leader creeps, the external 1 Hz 2 m-tolerance check
  `_gap` can read up to ~4.3 s (vs. ~3.6 s in the coarse baseline) because a
  gentler low-speed launch covers those 2 m more slowly before rejoining the
  ≤ 2.00 s bound at the next decision point.

Following with limited preview
(`gear_optimizer/optimization/limited_preview_following_optimizer.py`, run with
`scripts.optimize_following --preview <seconds> ...`). Same rules, but the car
only knows the leader's next 5, 10 or 30 s. The values are a sensitivity range,
not measured sensor ranges. Controller settings (chosen, not fitted):

- Multi-step fine MPC: speed step `MPC_SPEED_STEP_MPS = 0.25 m/s`, delay step
  `MPC_LAG_STEP_S = 0.25 s`, executing `replan_steps = max(1, min(4, int(preview_s // 6)))`
  moves per backward DP solve (1 step at 5–10 s preview, 4 steps at 30 s).
- Terminal safety set & physics-derived terminal cost-to-go: if the destination
  is in view or the leader is standing at the horizon edge, the plan ends at
  rest. If the leader is moving past the horizon edge `known`, terminal speed is
  bounded by the leader's speed at `known` (and visible braking/crawl rate over
  the remaining preview window, guaranteeing collision-free stopping under
  identical max braking), with a kinetic-energy terminal cost-to-go
  `gamma_KE * 0.5 * max(v_safe^2 - v_F^2, 0)` where `gamma_KE` is read from the
  vehicle's own fuel map at probe speeds `(6, 10, 14, 18) m/s`, acceleration
  `0.8 m/s^2`, zero grade (median). If any window is infeasible under this
  terminal set, the planner falls back for that step to the conservative
  worst-case full-stop tail (`_window`).
- Being later than the allowed delay is priced at `LATENESS_COST_G_PER_S = 100`
  g/s instead of forbidden (chosen large; not fitted).
- Within the preview the knowledge is exact (no sensor error is modelled).

Resolution check (`uv run python -m scripts.check_resolution --fresh`, run on
2026-12-09 for the Camry and the CX-9 on the coarse-to-fine optimizers, making
each base division twice as fine in turn; change of the planned drive's fuel
against the new standard):

- Fuel rate map twice as fine: within ±0.06 % on all three open roads and
  −0.19 % to +0.06 % on the rush-hour road.
- Open roads, base speed levels 31 -> 61 (with 2 corridor refinement passes):
  −0.03 % to +0.05 % (converged).
- Rush-hour road, base speed step 0.5 -> 0.25 m/s (fine corridor 0.125 -> 0.0625 m/s):
  −0.08 % (CX-9) to −0.23 % (Camry), down from −2.2…−2.3 % in the single-pass baseline.
- Rush-hour road, base delay step 0.25 -> 0.125 s (fine delay 0.125 -> 0.0625 s):
  −0.29 % (Camry) to −0.35 % (CX-9), down from −0.7…−1.0 % in the single-pass baseline.

The coarse-to-fine corridor refinement therefore recovers the ~0.5–1.0 point
open-road and ~2.0–2.7 point rush-hour discretization losses identified in the
2026-12-07 baseline check and brings all four roads within ~0.3 % of grid
convergence.

Motorway speed check (`uv run python -m scripts.check_motorway_speed --fresh`,
run on 2026-12-09 for all ten vehicles with the refined optimizer). The
free-flow drive uses OSRM's routing speeds (~112 km/h on the motorway, 3j),
below the posted limit. Rebuilding Ankara–Niğde with every motorway stretch
(routing speed ≥ 110 km/h, 84 % of the road) at 130 km/h and repeating the main
case (never faster, 2 % later) gives, mean over the ten vehicles (map speed ->
130 km/h limit):

- mean speed 104.6 -> 116.8 km/h, trip 186 -> 167 min;
- "today" 6.66 -> 7.79 L/100 km (+17 %);
- gain of the optimal gears alone 0.6 -> 0.7 %;
- gain of planned speed with optimal gears 5.4 -> 6.4 % (every vehicle gains
  more at the limit, by 0.4 to 1.4 points).

So the reported motorway saving is on the low side if drivers keep the posted
limit. The 130 km/h figure (cars, motorways run by the General Directorate of
Highways; 140 km/h on build-operate-transfer motorways) was read on 2026-12-07
in secondary sources that quote the Directorate, not in an official table:
https://www.turkiyesigorta.com.tr/blog/arac/2026-otoban-ve-otoyol-hiz-sinirlari
https://www.araclo.com/kgm-hiz-sinirlari
Which of the two limits applies to this motorway was not checked
(`--limit 140` repeats the check). Engine fuel maps are used at loads the EPA
cycles never reach at 130 km/h; the fuel model was validated only up to the
highway cycle's 96 km/h. The paper's results stay those of the map-speed drive.

## 3m. Multi-paradigm gear benchmarks (MILP & Online DE ECU policy)

`gear_optimizer/optimization/milp_gear_optimizer.py`,
`gear_optimizer/optimization/online_shift_policy.py`, run with
`uv run python -m scripts.benchmark_optimizers`. No new vehicle data is used.
Solver/controller settings (chosen, not fitted):

- MILP (`scipy.optimize.milp`, HiGHS): `mip_rel_gap = 1e-9`, `presolve = True`,
  benchmark `time_limit_s = 15.0` s. Used to verify exact global optimality of
  Bellman DP and compare runtime scaling.
- Online ECU shift policy (`OnlineShiftPolicy`): 6 continuous BSFC-hysteresis
  parameters optimized by `scipy.optimize.differential_evolution`
  (`PARAMETER_BOUNDS` in `online_shift_policy.py`, `seed = 42`, `maxiter = 30`,
  `popsize = 8`, `tol = 1e-4`, `polish = False`) on EPA `uddscol` + `hwycol`,
  minimizing the same penalized cost (`fuel + 0.1 g * shifts`). Out-of-sample
  evaluation holds strictly for the three open roads (`ankara_nigde`,
  `kas_kemer`, `bursa_kutahya`), while `sisli_pendik` shares 1 part `uddscol`
  to 4 parts `epa_new_york_city_cycle` (3j), and the open-road acceleration
  envelope is derived from `uddscol` + `hwycol`. Its benefit over the greedy
  myopic selector is drivability (40–50 % fewer gear changes at essentially
  identical fuel consumption).

## 3l. Engine off at standstill — supplementary estimate

Constant `RESTART_COST_IDLE_S = 10` in
`gear_optimizer/optimization/engine_stop_at_standstill.py`: restarting a warm
engine is taken to cost the fuel of 10 s of idling.

- Source: L. Gaines, E. Rask, G. Keller, "Which Is Greener: Idle, or Stop and
  Restart? Comparing Fuel Use and Emissions for Short Passenger-Car Stops",
  Argonne National Laboratory, DEER 2012 (poster P-09, 17 Oct 2012) and the
  fact sheet of the same title (read on 2026-12-07):
  https://afdc.energy.gov/files/u/publication/which_is_greener.pdf
  https://www.energy.gov/sites/prod/files/2014/03/f8/p-09_gaines.pdf
- What it measured: one 2011 Ford Fusion, 2.5 L four-cylinder, 6-speed
  automatic, at 21 °C: "idling for more than 10 seconds uses more fuel and
  emits more CO2 than engine restarting". Its measured idle fuel, 0.279 cc/s
  (about 0.21 g/s), is close to this project's model (0.18 g/s Camry 2.5 L,
  0.22 g/s Malibu 2.5 L).
- The source's own limits: "one vehicle at one temperature, with a small
  number of runs ... generalizations are unwarranted"; "older vehicles and
  diesels are both likely to behave differently". Using 10 s for all ten
  vehicles, including the diesel, is therefore an extrapolation.
- Not modelled: cabin climate, battery charge, starter wear, restart delay.
  Whether each study vehicle was sold with a stop-start system was not
  established (2013 Fusion 1.6 L: optional; 2013 Malibu 2.5 L: apparently not).
- The lengths of the stops come from the EPA cycles the rush-hour drive is
  built from (3j), not from Istanbul; the estimate depends directly on them.
- Reported only as extra columns of `scripts.optimize_following`, never inside
  the gear and speed results.

## 4. Transmission gear ratios

Individual gear ratios are not part of the EPA test records. The final drive
ratio in every source below was compared with the axle ratio in the EPA record.
Copyrighted documents are kept locally in `reference_documents/` (not committed)
and cited here by URL.

| Vehicle | Gear ratios 1st → top | Final drive (source / EPA record) | Source | Status |
|---|---|---|---|---|
| 2014 Mazda3 2.0L, 6AT | 3.552 / 2.022 / 1.452 / 1.000 / 0.708 / 0.599 | 3.591 / 3.59 | Mazda USA, 2014 Mazda3 spec deck: https://news.mazdausa.com/download/MAZDA3-14MY-SpecDeck-082613-v2014.6-for-press.pdf | Manufacturer document |
| 2018 Mazda6 2.5L, 6AT | 3.552 / 2.022 / 1.452 / 1.000 / 0.708 / 0.599 | 3.812 / 3.81 | Mazda USA, 2021 Mazda6 spec deck: https://news.mazdausa.com/download/2021+Mazda6+Spec+Deck.pdf | Manufacturer document, later model year |
| 2018 Mazda6 2.5L Turbo, 6AT | 3.487 / 1.992 / 1.449 / 1.000 / 0.707 / 0.600 | 4.090 / 4.09 | Same 2021 Mazda6 spec deck | Manufacturer document, later model year |
| 2018 Mazda CX-5 2.5L, 6AT | 3.552 / 2.022 / 1.452 / 1.000 / 0.708 / 0.599 | 4.325 FWD, 4.624 AWD / 4.33, 4.62 | Mazda USA, 2018 CX-5 features & specs: https://www.mazdausa.com/siteassets/pdf/owners-optimized/2018/cx5/2018-cx-5-features-specs.pdf | Manufacturer document |
| 2016 Mazda CX-9 2.5L Turbo, 6AT | 3.487 / 1.992 / 1.449 / 1.000 / 0.707 / 0.600 | 4.411 / 4.41 | Mazda USA, 2018 CX-9 features & specs: https://www.mazdausa.com/siteassets/pdf/owners-optimized/2018/cx9/2018-cx-9-features-specs.pdf | Manufacturer document, later model year |
| 2018 Toyota Camry 2.5L, 8AT (UB80E) | 5.250 / 3.028 / 1.950 / 1.456 / 1.220 / 1.000 / 0.808 / 0.673 | 2.802 / 2.8 | EPA, SAE Technical Paper 2020-01-1286, Table 2: https://www.epa.gov/sites/default/files/2020-05/documents/sae-2020-01-1286-benchmark-2018-toyota-camry-ub80e-eight-speed-auto-trans.pdf | EPA publication |
| 2013 Chevrolet Malibu 2.5L, 6AT (GM 6T40) | 4.584 / 2.964 / 1.912 / 1.446 / 1.000 / 0.746 | 2.89 / 2.89 | Same SAE paper, Table 6 (GM 6T40 column) | EPA publication; the primary 6T40 reference cited there has not been read yet |
| 2013 Ford Fusion 1.6L, 6AT (6F35) | 4.584 / 2.964 / 1.912 / 1.446 / 1.000 / 0.746 | 3.07 / 3.07 | Secondary: https://www.thecarconnection.com/specifications/ford_fusion_2013 and https://gearboxlist.com/ford/6f35/ | Secondary sources only |
| 2013 Ford Escape 1.6L, 6AT (6F35) | 4.584 / 2.964 / 1.912 / 1.446 / 1.000 / 0.746 | 3.51 AWD / 3.51 AWD, 3.21 FWD | Secondary: https://gearboxlist.com/ford/6f35/ (European Kuga 1.6 EcoBoost) | Secondary sources only |
| 2015 BMW 535d, 8AT (ZF 8HP) | 4.714 / 3.143 / 2.106 / 1.667 / 1.285 / 1.000 / 0.839 / 0.667 | — / 2.47 | Secondary: https://en.wikipedia.org/wiki/ZF_8HP_transmission and https://gearboxlist.com/zf/8hp70/ | Secondary sources only |

Open points:

- Ford and BMW retired their old press sites (media.ford.com and
  press.bmwgroup.com now redirect to a home page), so no manufacturer document
  could be obtained for the Fusion, Escape and 535d. Their final drive ratios
  come from the EPA test record.
- For the 535d, secondary sources also quote a 2.65 final drive (European
  model). The EPA record for the U.S. test vehicle says 2.47.
- Engine speed in the model is derived from the EPA N/V ratio (measured rpm per
  mph in top gear) and the ratio between gears, so tire size is not an input.
  Tire sizes are only used for an independent plausibility check.

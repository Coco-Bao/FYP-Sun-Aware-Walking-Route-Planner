# Mid-term Progress Report

Sun-Aware Walking Route Planner for High-Density Urban Environments: A Hong Kong Case Study

**Team Members:** Bao Jingke, Shui Xinyu

## Research Objectives and Questions

The project aims to develop a practical sun-aware routing method for Hong Kong's multilevel pedestrian network and evaluate how much direct-sun exposure can be reduced for a given increase in walking distance. The next phase will address three connected research questions:

1. **Routing effectiveness:** How do the benefits of sun-aware routing vary across origin–destination pairs, sun-avoidance weights, times of day and seasons?
2. **Parameter selection and uncertainty:** How do sampling resolution, temporal resolution, modelling assumptions and missing building heights affect exposure estimates and route recommendations, and what evidence supports the selected settings?
3. **Field validity:** How closely do predicted sunlit and shaded conditions agree with observations in the study area, and which site characteristics explain differences?

Together, these questions connect exposure modelling, route optimisation and empirical evaluation.

## 1. Completed Work

1. **Building data preparation and pilot-area selection**\
   Completed an initial inspection of Hong Kong's public building data, extracting building footprints and base and top elevations and identifying issues such as missing heights. Using the Central pilot walking network, determined the potential shadow-casting region from the sun direction and building heights to account for shadows cast by buildings outside the study area.

2. **A building-occlusion model that accounts for road elevation**\
   Approximated buildings as vertical prisms and calculated the sun position for a specified date and time. Divided roads into equal intervals of no more than 5 metres along their 3D arc length, sampled at 1.5 metres above the road surface, and tested rays towards the sun for building obstruction, allowing roads at different elevations to receive different direct-sun classifications.

3. **Segment exposure data and uncertainty records**\
   Aggregated sample classifications into direct-sun length fractions for physical road segments, aligned with the network's `segment_id`. Where missing building heights cause uncertainty, retained the uncertain status and exposure bounds rather than treating unknown exposure as zero.

4. **A real-data pilot and system integration**\
   Processed **7,412 physical segments and 22,243 samples** in the snapshot for **13 October 2026 at 10:00 a.m.**, obtaining complete model results for 5,820 segments while 1,592 remained uncertain. Integrated the exposure snapshot into the route-planning service to support comparisons between the shortest route and a sun-aware candidate route.

5. **Visual inspection tools**\
   Added building footprints and a three-colour road layer for direct sun, shade and uncertainty to the web interface, with both planned routes overlaid. This supports inspection of the relationship between buildings, road elevations and shade results, and helps explain route differences.

6. **Reproducibility, testing and delivery procedures**\
   Added the B module's source code, command-line entry points, tests and operating instructions to the shared repository and committed the code. A complete recalculation reproduced the six original outputs byte for byte. The project has passed 148 Python tests and 5 JavaScript tests. One offline run over the full pilot area took approximately **22.65 seconds** on the local machine; phase timings and the runtime environment were recorded.

7. **An interactive visualisation demo**\
   Completed an interactive walking-route planning webpage supporting place-name search, origin and destination selection, Hong Kong time and sun-avoidance weight settings, and comparisons between the shortest route and a sun-aware candidate. The page provides building footprints, road direct-sun classifications, route metrics and map controls, with display-language switching between English, Traditional Chinese and Simplified Chinese.

## 2. Pilot Scope and Technical Methods

### 2.1 Study Area and Coordinate Systems

The pilot focuses on Central, Hong Kong. The core study area uses the following rectangular boundary in WGS84 longitude and latitude:

| Boundary | Coordinate |
|---|---:|
| West | 114.1540° E |
| East | 114.1625° E |
| South | 22.2795° N |
| North | 22.2870° N |

The core rectangle is approximately 876 metres east-west and 830 metres north-south, covering about 0.73 square kilometres. A **250-metre buffer** is added around the core when extracting the walking network, allowing recommended routes to make modest detours beyond the core rectangle. Source roads intersecting the buffer retain their full geometry, so the resulting network may extend beyond the selection boundary.

The current network contains 7,412 physical road segments. Horizontal calculations use EPSG:2326, the Hong Kong 1980 Grid System, with coordinates ordered as easting X and northing Y in metres. Road Z uses EPSG:5738, or HKPD elevation, also in metres. Z represents elevation and must not uniformly be interpreted as height above the local ground.

Road lengths retain their 3D arc length:

\[
L_e=\sum_{k=1}^{m-1}\sqrt{
(x_{k+1}-x_k)^2+(y_{k+1}-y_k)^2+(z_{k+1}-z_k)^2
}.
\]

This preserves the lengths of ramps, stairs and near-vertical connections, avoiding the treatment of roads on different levels as coplanar when Z is removed.

### 2.2 Building Data and Geometric Modelling

The building input is the `Building` layer in `Building_Outline.gdb`. The main inputs are building footprints, `BuildingID`, `BaseHeight` and `TopHeight`; attributes such as `BuildingBlockType` and `Status` are also retained.

For a footprint polygon \(P_i\), a building is approximated as a vertical solid:

\[
B_i=\{(x,y,z)\mid (x,y)\in P_i,\ b_i\leq z\leq t_i\},
\]

where \(b_i\) and \(t_i\) are the building's base and top elevations. This extrudes the footprint vertically and assumes that the building solid is opaque to direct sunlight. The model preserves concave footprint sections, internal holes and multipart geometry. Invalid geometry is passed to `make_valid` for attempted repair. None of the currently selected building records required geometry repair.

Occlusion tests use the base-to-top elevation interval rather than only the relative building height \(t_i-b_i\). Evaluating obstruction for elevated or underground roads requires the vertical relationship between the building and the road. Building heights are considered usable only when both values are finite and `TopHeight > BaseHeight`; all other buildings are retained as potential obstructions with unknown heights.

The compatibility of the building elevation fields with the roads' HKPD datum still requires verification against official field documentation. No vertical datum transformation is currently applied. This is a key outstanding model-validation task.

### 2.3 Determining the Shadow-Casting Building Region

The core study area, routing area and shadow-casting building region are handled separately. Buildings outside the study area may obstruct sunlight reaching roads within it, so building selection starts from **the XY bounding rectangle of the entire actual walking network** and extends towards the sun.

Let \(H_{\max}\) be the maximum known building top elevation in the territory-wide dataset, \(z_{\min}\) the lowest receiver elevation in the network, and \(\theta\) the solar elevation angle. The maximum horizontal search distance is:

\[
d_{\max}=\max\left(0,\frac{H_{\max}-z_{\min}}{\tan\theta}\right).
\]

The program combines the original network rectangle with a copy translated towards the sun and takes their convex hull as the candidate building search region. This convex hull is used only to construct the search region; occlusion calculations for individual buildings still use their original polygon shapes.

| Building-selection parameter | Current pilot value |
|---|---:|
| Territory-wide maximum known building top elevation | 957.4 m |
| Maximum extension towards the sun | Approximately 906.68 m |
| Building records included | 3,237 |
| Polygon parts with usable heights | 3,017 |
| Polygon parts with missing or invalid heights | 220 |

The value of 957.4 metres is a top elevation in the dataset, not the relative height of a particular building. For the selected buildings with complete heights, the program further shortens the actual test rays using the local maximum top elevation. Buildings with unknown heights use the search limit above; this region may still be insufficient if their actual tops exceed every known top elevation.

Separate `STRtree` spatial indexes are built for buildings with known and unknown heights. Potential ray-intersection candidates are selected before geometric intersection tests, reducing the cost of examining every building for every sample.

### 2.4 Solar Position and Time Model

The first pilot uses **13 October 2026 at 10:00 a.m., Hong Kong time (UTC+8)**. The program calculates solar elevation and azimuth using the NOAA approximate solar-position equations, based on the date, time and centre coordinates of the core area.

| Parameter | Current value |
|---|---:|
| Area-centre longitude | 114.15825° E |
| Area-centre latitude | 22.28325° N |
| Solar elevation angle \(\theta\) | Approximately 46.55° |
| Solar azimuth \(\phi\) | Approximately 129.49° |

Azimuth is measured clockwise from north: north is 0°, east is 90° and south is 180°. At this time, the sun is in the southeast.

The current model uses a fixed-time snapshot: all segments in a route search use exposure results for the same instant. Solar position is not yet updated according to arrival times along the route. The program currently handles only periods when the sun is above the horizon.

### 2.5 3D Road Sampling and Pedestrian Receivers

For a segment with 3D length \(L_e\), the maximum interval length is \(\delta=5\) metres. The interval count and actual interval length are:

\[
n_e=\max\left(1,\left\lceil\frac{L_e}{\delta}\right\rceil\right),
\qquad \Delta s_e=\frac{L_e}{n_e}\leq5\text{ m}.
\]

The program divides each segment into equal 3D arc-length intervals and samples their midpoints. For example, a 12-metre road is divided into three 4-metre intervals, with samples at cumulative arc lengths of 2, 6 and 10 metres.

Sample positions are interpolated along the complete XYZ polyline, preserving road bends and elevation changes. For a road-surface point \((x,y,z_{\mathrm{road}})\), the pedestrian receiver is:

\[
p=(x,y,z_{\mathrm{road}}+1.5).
\]

The current receiver-height assumption is 1.5 metres. Ground-level and elevated roads at the same XY position can therefore receive different shade results. Finite-spacing sampling approximates a continuous segment and may miss short sunlit or shaded intervals; a sampling-sensitivity analysis is required.

### 2.6 Solar Rays and Building-Occlusion Tests

The algorithm tests a ray towards the sun from each road receiver. Let the receiver be \((x,y,z_r)\), the solar elevation angle be \(\theta\), and the azimuth be \(\phi\). Parameterising the ray by horizontal distance \(d\) gives:

\[
r(d)=\left(x+d\sin\phi,\ y+d\cos\phi,\ z_r+d\tan\theta\right),
\qquad d\geq0.
\]

The implementation proceeds as follows:

1. Construct the ray's XY projection and use the spatial index to identify potentially intersecting buildings.
2. Find the distance interval \([d_{\mathrm{near}},d_{\mathrm{far}}]\) over which the XY ray passes through a building footprint. Concave buildings may produce multiple intervals, which are checked separately.
3. Calculate the distance interval over which the ray elevation lies within the building interval \([b_i,t_i]\).
4. Classify the building as obstructing the sun if the horizontal and elevation intervals overlap over a positive length.

The core condition is:

\[
\max\left(0,d_{\mathrm{near}},\frac{b_i-z_r}{\tan\theta}\right)
<
\min\left(d_{\mathrm{far}},\frac{t_i-z_r}{\tan\theta}\right).
\]

For example, with a solar elevation of 45° and a receiver elevation of 1.5 metres, suppose the ray passes through a building footprint at horizontal distances of 4-6 metres, and the building has a base elevation of 0 and a top elevation of 10 metres. The ray elevation over this interval is 5.5-7.5 metres, within the building solid, so the sample is classified as shaded. If the road is raised so that the receiver is above the building top, the ray may instead pass over the building.

| Sample status | Classification criterion |
|---|---|
| `shaded` | A building with known heights definitely obstructs the solar ray. |
| `uncertain` | No definite obstruction is found, but the ray passes through a building with unknown heights within the search region. |
| `sunlit` | No obstruction is found within the current geometric model and search region. |

Once a building establishes definite obstruction, the sample can be classified as shaded; other buildings with unknown heights do not invalidate that definite obstruction. The method directly intersects rays with footprints rather than replacing each building with its convex hull. Footprint simplification is used only for some visual outputs and is not a necessary step in the current ray calculations.

### 2.7 Segment Exposure Fractions and Uncertainty Propagation

Because the sampling intervals within each segment have equal 3D lengths, sample counts estimate the direct-sun length fraction:

\[
\widehat f_e=\frac{n_{\mathrm{sunlit}}}{n_e},
\qquad \widehat S_e=L_e\widehat f_e.
\]

If uncertain samples are present, the bounds are:

\[
f_e^{\mathrm{lower}}=\frac{n_{\mathrm{sunlit}}}{n_e},
\qquad
f_e^{\mathrm{upper}}=
\frac{n_{\mathrm{sunlit}}+n_{\mathrm{uncertain}}}{n_e}.
\]

These bounds describe the range obtained by treating all uncertain samples in the current sampling results as either shaded or sunlit. They are not statistical confidence intervals and do not account for missed sampling features or geometric error. They are stored in `segments.csv`.

When there are no uncertain samples, the exchange snapshot outputs `computed` and a `sun_fraction` between 0 and 1. If any uncertain sample is present, the current implementation marks the entire segment as `missing` with `sun_fraction=null`, avoiding the treatment of unknown exposure as zero.

Snapshots are aligned by physical `segment_id`. Forward and reverse edges of the same physical segment share exposure results. Matching is checked through `network_version`, `exposure_version` and `timestamp`.

### 2.8 Route Integration, Results and Reproducibility

The shared routing module converts each edge's length and direct-sun fraction into a cost:

\[
c_e=L_e(1+\alpha f_e),
\qquad C(P)=D(P)+\alpha S(P).
\]

Here, \(D(P)\) is the route's total 3D length, \(S(P)\) is its estimated direct-sun distance, and \(\alpha\) is the sun-avoidance preference weight.

Segments with unknown exposure retain `status=missing` and `sun_fraction=null` in the data. In development mode, routing assigns these segments a distance-only cost \(c_e=L_e\), so they receive no sunlight penalty during search, although their recorded exposure remains unknown. Routes containing such segments are returned with their total distance and an incomplete-exposure flag; total direct-sun distance and exposure-reduction metrics are left null, while exposure over known segments is reported separately. Evaluation mode rejects this distance-only fallback.

| Results across the pilot area | Count |
|---|---:|
| Physical segments | 7,412 |
| Sampling intervals | 22,243 |
| Sunlit samples | 4,709 |
| Shaded samples | 13,191 |
| Uncertain samples | 4,343 |
| Segments with complete numerical results | 5,820 |
| Segments containing uncertainty | 1,592 |

Outputs include the exposure snapshot, sample-level and segment-level CSV files, elevation and shade SVGs, a computation summary, and an execution record containing dependencies, source-code fingerprints, output hashes and phase timings.

The web demo currently displays building footprints and a three-colour road shade-status layer, which can be inspected with the two planned routes overlaid.

For one development example, **Lee Kee Commercial Building → Central Market**, at this snapshot with \(\alpha=5\), the shortest route is approximately 515.24 metres and the sun-aware candidate is approximately 575.63 metres, an increase of about 60.38 metres. The model estimates a reduction in direct-sun distance of approximately 131.15 metres.

### 2.9 Interactive Route-Planning Demo

Developed an interactive user-facing webpage connecting place-name input, route calculations, exposure metrics and map visualisation. Users can enter Chinese or English place names to select an origin and destination. The system resolves the corresponding 3D network access points in the backend while retaining place names in the interface. Users can set Hong Kong time and the sun-avoidance weight, and compare the shortest route with the sun-aware candidate in terms of distance, direct-sun fraction, detour and change in direct-sun exposure.

The map supports zooming, panning and toggling the building and road direct-sun layers. Place labels are displayed at different levels of detail according to zoom level to reduce overlap. The page supports immediate switching between English, Traditional Chinese and Simplified Chinese while preserving selected places and route results.

![Interactive walking-route planning demo: place-name input, map layers and route comparison](https://github.com/Coco-Bao/FYP-Sun-Aware-Walking-Route-Planner/blob/main/docs/figures/lee-kee-central-market-demo.png?raw=true)

## 3. Current Achievements and Limitations

The end-to-end development workflow is now complete: real 3D walking network → estimated building obstruction → segment exposure snapshot → route comparison → visualisation.

However, the model still uses a fixed time and simplified building geometry. The building elevation datum remains to be confirmed, covered passages have not yet been classified directly as shaded using semantic attributes, and sampling accuracy and field accuracy have not yet been systematically validated.

## 4. Next Steps

| Priority | Task |
|---|---|
| 1 | Verify the meaning of the building elevation fields and address missing building heights. |
| 2 | Verify fixed-cover attributes for indoor passages, covered footbridges and similar facilities, establish classification rules and incorporate them into the calculations. |
| 3 | Compare results at sampling spacings of 1, 2 and 5 metres, and under different solar angles and road elevations. |
| 4 | Extend calculations to multiple times. Within a small area, investigate differences in road direct-sun exposure at the same time of day across dates and seasons, and determine the final precomputation interval. |
| 5 | Expand the pilot area and estimate computation and storage costs. |
| 6 | Further optimise the shadow-computation algorithm, discuss length limits on the detours introduced by sun-aware routes, and improve user-friendly design. |

### 4.1 Routing Effectiveness and Scenario Analysis

The next phase will extend the current route example to a systematic comparison across multiple origin–destination (OD) pairs. The OD set will cover different walking distances, road orientations and combinations of ground-level and elevated infrastructure. The same endpoints and network access nodes will be used across comparable experiments so that changes in route choice can be attributed to the experimental settings.

Experiments will vary the sun-avoidance weight \(\alpha\), date and time of day. The initial weight sweep will include \(\alpha=0\) as the shortest-route baseline and values such as 1, 2, 3, 4 and 5, with the range refined after preliminary experiments. Representative dates across seasons and morning, midday and afternoon periods will be selected to examine different solar elevations and azimuths. The final OD sample size and temporal coverage will be determined during experiment design.

Let \(P_0\) denote the shortest route and \(P_\alpha\) the sun-aware route. With route length \(D(P)\) and direct-sun distance \(S(P)\), the main evaluation measures will be:

| Measure | Definition or purpose |
|---|---|
| Direct-sun distance reduction | \(S(P_0)-S(P_\alpha)\): how many metres of direct-sun exposure are avoided. |
| Relative direct-sun reduction | \([S(P_0)-S(P_\alpha)]/S(P_0)\), for baselines with positive direct-sun distance. |
| Detour ratio | \([D(P_\alpha)-D(P_0)]/D(P_0)\): the additional walking distance relative to the shortest route. |
| Shaded fraction | \(1-S(P_\alpha)/D(P_\alpha)\): the proportion of the recommended route estimated to be shaded. |
| Route-change and improvement rates | The proportions of OD cases with a changed recommendation or reduced direct-sun exposure. |
| Exposure-data coverage | The extent to which route exposure can be evaluated from available data. |
| Query time | The time required to produce a route recommendation. |

Shaded fraction will be interpreted alongside absolute exposure reduction and detour, allowing the analysis to distinguish a genuine reduction in direct-sun distance from an increase in shaded walking distance. Cases where the shortest route already has zero direct-sun exposure will be reported separately.

Results will be presented through detour–exposure trade-off curves, comparisons across weights, and time-of-day and seasonal summaries. The analysis will examine both beneficial cases and cases with little or no improvement. For example, it will investigate whether high solar elevations leave fewer useful alternatives for some OD pairs, and whether covered infrastructure provides benefits at those times. These are questions to be tested through the experiments.

To assess the contribution of individual model components, planned comparisons will consider distance-only routing, routing using verified fixed-cover information, and routing that additionally incorporates time-dependent building shade. A further comparison will examine the contribution of road elevation to exposure estimates and route selection. The detailed comparison settings will be established as these components become available.

The experiments will also inform the treatment of acceptable detours: which weights provide useful trade-offs, and whether an explicit detour constraint should be incorporated into the routing formulation.

### 4.2 Parameter Selection and Uncertainty Analysis

The project will develop an evidence-based rationale for numerical settings and data-processing choices. User preference, numerical resolution and physical modelling assumptions will be considered separately, since they serve different purposes.

| Setting or decision | Planned investigation |
|---|---|
| Sun-avoidance weight \(\alpha\) | Examine how preference weights change direct-sun exposure, detours and route choice. |
| Spatial sampling interval | Compare the existing 5-metre setting with 1- and 2-metre sampling, measuring changes in exposure estimates, selected routes and computation time. |
| Exposure precomputation interval | Compare candidate intervals between shadow snapshots to determine the temporal resolution needed for useful route recommendations. |
| Seasonal representation | Investigate how exposure changes across dates and how densely dates need to be represented in the precomputed data. |
| Daily calculation period | Use sunrise, sunset and solar position to define the relevant daylight period, and investigate computation near low solar elevations. |
| Receiver height | Examine the rationale for the current 1.5-metre receiver and the sensitivity of selected cases to this assumption. |
| Missing building heights | Investigate suitable recovery or estimation methods and their effects on shade and routing results. |
| Uncertain segment exposure | Determine how exposure uncertainty should enter route costs and comparisons. |

For spatial and temporal resolution, finer calculations will provide a common numerical reference for comparing candidate settings. Routes selected under different resolutions will be evaluated against that reference to examine whether computational savings materially affect route quality. Field observations will provide a separate assessment of agreement with real conditions.

Seasonal analysis will use date-specific solar positions. An open design question is how to represent the year efficiently: for example, through representative dates or a denser date schedule. Similarly, the precomputation study will determine how frequently exposure snapshots should be generated and how a query time should be matched to the available snapshots. The resulting choices will be supported by exposure error, route stability, computation time and storage requirements.

For missing building heights, the first step will be to inspect the missing records and available supporting attributes. Candidate approaches may include recovering heights from related records, spatial or attribute-based estimation, and retaining exposure ranges where a single estimate is not justified. The choice of method remains part of the research. Where estimation is tested, held-out known-height buildings can support evaluation of both height error and its downstream effects on shade classification and route choice.

The routing treatment of uncertain exposure will be examined alongside height estimation. Candidate approaches include using exposure bounds or estimated values with an explicit treatment of uncertainty. Their effects on recommended routes and exposure-data coverage will be compared before selecting a final approach.

The deliverable will be a parameter and data-treatment record specifying the selected settings, supporting experiments and reasons for each choice.

### 4.3 Field Validation and Error Analysis

Field observations will be collected in Central to compare predicted direct-sun conditions with actual conditions at known locations and times. A small preliminary visit will first be used to refine the observation procedure and assess the practicality of the sampling plan.

The intended sampling design will cover open streets, streets between tall buildings, slopes or stairs, elevated walkways and covered passages. Locations will be selected within these categories to represent different conditions in the pilot area. The final number of sites, repeat visits and observation times will be determined after the preliminary visit.

Each observation will record:

- The location and corresponding network segment or sample point.
- The road level and observation height, aligned with the modelled receiver.
- The actual date and local time.
- Observed sunlit or shaded status, supported by photographs.
- Weather conditions and the identifiable source of shade.
- Notes needed to interpret the site, such as a canopy, tree or multilevel connection.

Predictions will be generated for the recorded observation times. The comparison will use a confusion matrix and classification measures such as accuracy, precision and recall, together with the proportion of observations for which the model provides a definite prediction. Results will also be examined by site category to identify recurring sources of disagreement.

The initial observations will focus on point-level classification. Selected short road sections or route pairs may subsequently be observed to assess segment exposure fractions and route-level benefits. The detailed protocol for these observations, including how to sample shade along a route, remains to be designed.

Observations used to refine the procedure or modelling choices will be distinguished from those used for the final assessment. The fieldwork will produce an observation dataset, photographic evidence and an analysis linking prediction errors to site conditions.

### 4.4 Work Allocation and Planned Deliverables

The next phase will build on the existing division between the network/routing module and the exposure-modelling module.

| Work package | Lead responsibility | Planned deliverable |
|---|---|---|
| Multi-OD routing experiments and preference-weight analysis | Bao Jingke, with joint interpretation | Reproducible batch comparisons, route metrics and detour–exposure trade-off plots. |
| Spatial and temporal resolution studies | Shui Xinyu | Comparisons of exposure error, route stability and computational requirements, with a rationale for selected settings. |
| Building-height data treatment and exposure uncertainty | Shui Xinyu, with Bao Jingke integrating routing strategies | Evaluated data-treatment approaches and their effects on route recommendations. |
| Field sampling and observations | Joint | An agreed observation protocol, recorded observations and photographic evidence. |
| Field accuracy and error analysis | Shui Xinyu, with joint review | Classification results and analysis by site type and error source. |
| Routing efficiency and system integration | Bao Jingke | Timing results and integration of the selected exposure and routing settings. |

Work will begin with data checks, the preliminary field visit and the experimental framework. Parameter studies and observations will then support the broader OD and seasonal comparisons. The existing tasks on area expansion, computational optimisation and interface improvements will be developed alongside the findings from this evaluation.

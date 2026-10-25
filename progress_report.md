# Mid-term Progress Report

Sun-Aware Walking Route Planner for High-Density Urban Environments: A Hong Kong Case Study

**Team Members:** Bao Jingke, Shui Xinyu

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

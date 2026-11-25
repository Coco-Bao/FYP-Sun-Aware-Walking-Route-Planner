"""Bounded, on-demand horizon snapshots shared by map display and routing."""
from collections import OrderedDict
from datetime import datetime
from threading import RLock

import numpy as np

from .contracts import ContractError, ExposureRecord, aware_utc
from .exposure_io import ExposureSnapshot
from .horizon import MODEL_VERSION, make_samples
from .shade_map import _interval_geometry
from .shadow import HK_TIME, solar_position
from .shelter import FIXED_COVER_POLICY


class HorizonFrames:
    def __init__(self, package, network, cache_size=4):
        if not isinstance(cache_size, int) or cache_size < 1:
            raise ContractError('horizon cache size must be positive')
        m = package.manifest
        if (m['network_version'] != network.version or not m.get('full_network')
                or m.get('fixed_cover_policy') != FIXED_COVER_POLICY):
            raise ContractError('map requires a complete horizon package for this network and shelter policy')
        expected, segments = make_samples(network, m['sample_spacing_max_3d_m'], m['receiver_offset_m'])
        if (segments != package.segments or expected.shape != package.samples.shape
                or not np.allclose(expected, package.samples, atol=1e-8, rtol=0)):
            raise ContractError('horizon samples or shelter attribution disagree with network')
        self.package, self.network = package, network
        self.version = MODEL_VERSION + '-' + m['file_sha256']['horizon.npy'][:16]
        self.cache_size, self.cache = cache_size, OrderedDict()
        self.lock = RLock()
        self.geometry = []
        by_id = {s.segment_id: s for s in network.segments}
        for s in package.segments:
            segment = by_id[s['segment_id']]
            n = s['stop'] - s['start']
            for j in range(n):
                self.geometry.append(_interval_geometry(segment.geometry_3d, segment.length_m*j/n,
                                                        segment.length_m*(j+1)/n))

    def frame(self, when: datetime):
        key = aware_utc(when)
        with self.lock:
            if key in self.cache:
                self.cache.move_to_end(key)
                return self.cache[key]
            # Canonical Hong Kong representation; identity is the UTC instant.
            when = key.astimezone(HK_TIME)
            elevation, azimuth = solar_position(when, 22.28325, 114.15825)
            states = self.package.sunlit(elevation, azimuth)
            counts = {'sunlit': int(states.sum()), 'shaded': int((~states).sum()), 'uncertain': 0}
            records, pieces = {}, []
            for s in self.package.segments:
                sid, start, stop = s['segment_id'], s['start'], s['stop']
                cover = s['fixed_cover_source']
                fraction = float(np.count_nonzero(states[start:stop]) / (stop-start))
                status = 'confirmed_covered' if cover else 'computed'
                records[sid] = ExposureRecord(self.network.version, self.version, sid, when, status, fraction)
                for i in range(start, stop):
                    pieces.append(dict(segment_id=sid, status='sunlit' if states[i] else 'shaded',
                                       fixed_cover_source=cover, geometry_2d=self.geometry[i]))
            exposure = ExposureSnapshot(self.network.version, self.version, when, records, frozenset(records))
            shade = dict(network_version=self.network.version, exposure_version=self.version,
                         timestamp=when.isoformat(), sample_spacing_max_3d_m=self.package.manifest['sample_spacing_max_3d_m'],
                         receiver_offset_above_route_m=self.package.manifest['receiver_offset_m'],
                         azimuth_step_deg=self.package.step, solar_elevation_deg=elevation, solar_azimuth_deg=azimuth,
                         model_version=MODEL_VERSION, counts=counts, pieces=pieces)
            self.cache[key] = (exposure, shade)
            while len(self.cache) > self.cache_size:
                self.cache.popitem(last=False)
            return self.cache[key]

    def metadata(self):
        return dict(kind='horizon', model_version=MODEL_VERSION, exposure_version=self.version,
                    time_selection='arbitrary_instant', routing_time_semantics='snapshot',
                    azimuth_step_deg=self.package.step, cache_frames=self.cache_size)

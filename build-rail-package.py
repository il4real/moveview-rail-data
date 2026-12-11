"""Build the offline Latvia rail/station asset from a dated Geofabrik OSM extract."""

import argparse
import gzip
from hashlib import file_digest
from itertools import pairwise
import math
from pathlib import Path
import re
from statistics import median
from struct import pack
import unicodedata

import osmium


VERSION = 2
LATITUDE, LONGITUDE = 56.75, 24.5
METRES_PER_DEGREE = math.pi * 6_371_008.8 / 180
RAIL, TRAM, SERVICE = 1, 2, 16


def coordinates(lon, lat):
    return (round((lon - LONGITUDE) * METRES_PER_DEGREE * math.cos(math.radians(LATITUDE)) * 10),
            round((lat - LATITUDE) * METRES_PER_DEGREE * 10))


def digest(path):
    with path.open('rb') as stream:
        return file_digest(stream, 'sha256').hexdigest()


def describe(tags):
    railway = tags.get('railway')
    train, tram = tags.get('train'), tags.get('tram')
    kind = {'station': 0, 'halt': 1, 'tram_stop': 2}.get(railway)
    if kind is None:
        if tags.get('public_transport') != 'stop_position' or 'yes' not in (train, tram):
            return None
        kind = 3
    by_tram = kind == 2 or tram == 'yes'
    by_train = train == 'yes' or (kind in (0, 1) and
        tags.get('station') not in ('subway', 'light_rail', 'monorail') and (not by_tram or train != 'no'))
    modes = [mode for mode, present in ((RAIL, by_train), (TRAM, by_tram)) if present]
    return tags.get('name') or tags.get('name:lv') or '', kind, modes


def center(points):
    return tuple(median(axis) for axis in zip(*points))


def extract(source):
    nodes, edges, features = {}, {}, []
    relations = []
    for relation in osmium.FileProcessor(str(source), entities=osmium.osm.RELATION):
        station = describe(relation.tags)
        if station is not None:
            members = {(member.type, member.ref) for member in relation.members if member.type in ('n', 'w')}
            relations.append((relation.id, station, members))
    related = set().union(*(row[2] for row in relations))
    member_positions = {}
    for obj in osmium.FileProcessor(str(source)).with_locations():
        if obj.is_relation():
            continue
        station = describe(obj.tags)
        key = ('n' if obj.is_node() else 'w', obj.id)
        if obj.is_way():
            mode = {'rail': RAIL, 'tram': TRAM}.get(obj.tags.get('railway'))
            if mode:
                if obj.tags.get('service') in ('yard', 'siding', 'spur', 'crossover'):
                    mode |= SERVICE
                for a, b in pairwise(obj.nodes):
                    if not a.location.valid() or not b.location.valid():
                        continue
                    nodes[a.ref], nodes[b.ref] = coordinates(a.lon, a.lat), coordinates(b.lon, b.lat)
                    if nodes[a.ref] != nodes[b.ref]:
                        edge = tuple(sorted((a.ref, b.ref)))
                        edges[edge] = mode | (edges.get(edge, (0, None))[0] & (RAIL | TRAM)), obj.id
        if station is None and key not in related:
            continue
        if obj.is_node():
            values = [(obj.location.lon, obj.location.lat)] if obj.location.valid() else []
        else:
            values = list(dict.fromkeys((n.lon, n.lat) for n in obj.nodes if n.location.valid()))
        if not values:
            continue
        xy = center(values)
        if key in related:
            member_positions[key] = xy
        if station is not None:
            features.append((key, station, xy))
    for osm_id, station, members in relations:
        values = [member_positions[member] for member in sorted(members) if member in member_positions]
        if values:
            features.append((('r', osm_id), station, center(values)))
    return nodes, edges, features


def normalized(name):
    flat = ''.join(c for c in unicodedata.normalize('NFKD', name.lower()) if not unicodedata.combining(c))
    return re.sub(r'[^a-z0-9]+', ' ', flat).strip()


def stations(features):
    groups = []
    for (kind, osm_id), (name, rank, modes), lonlat in sorted(
        features, key=lambda row: (not bool(row[1][0]), row[1][1], row[0][0] != 'n', row[0][1]),
    ):
        xy = coordinates(*lonlat)
        for mode in modes:
            near = [group for group in groups if group[0] == mode and math.dist(group[3][0], xy) <= 1550]
            group = next((item for item in near if name and normalized(item[2]) == normalized(name)), None)
            if group is None and not name:
                group = min((item for item in near if item[2] and math.dist(item[3][0], xy) <= 850),
                            key=lambda item: math.dist(item[3][0], xy), default=None)
            if group is None:
                group = mode, f'{kind}{osm_id}', name, []
                groups.append(group)
            if xy not in group[3]:
                group[3].append(xy)
    return groups


def polygon(path):
    rings, vertices = [], None
    for row in path.read_text(encoding='ascii').splitlines()[1:]:
        fields = row.split()
        if fields == ['END']:
            if vertices is not None:
                assert len(vertices) >= 4 and vertices[0] == vertices[-1]
                vertices.pop()
            vertices = None
        elif vertices is None:
            vertices = []
            rings.append((fields[0].startswith('!'), vertices))
        else:
            vertices.append(coordinates(*map(float, fields)))
    assert rings and vertices is None
    return rings


def write_package(destination, nodes, edges, stops, coverage):
    ids = sorted({node for edge in edges for node in edge}, key=lambda node: (nodes[node], node))
    index = {node: i for i, node in enumerate(ids)}
    rows = sorted((*sorted((index[a], index[b])), mode, way) for (a, b), (mode, way) in edges.items())
    ways, at_node = {}, [-1] * len(ids)
    payload = bytearray(pack('>4sIddII', b'MVRG', VERSION, LONGITUDE, LATITUDE, len(ids), len(rows)))

    def uint(value):
        while value >= 128:
            payload.append((value & 127) | 128)
            value >>= 7
        payload.append(value)

    def sint(value):
        uint(2 * value if value >= 0 else -2 * value - 1)

    def positions(points):
        last_x = last_y = 0
        for x, y in points:
            sint(x - last_x)
            sint(y - last_y)
            last_x, last_y = x, y

    def string(value):
        raw = value.encode('utf-8')
        uint(len(raw))
        payload.extend(raw)

    positions(nodes[node] for node in ids)
    last_a = 0
    for a, b, mode, way in rows:
        uint(a - last_a)
        uint(b - a)
        payload.append(mode)
        # A way normally continues at a shared node. Encode the uncommon cases explicitly.
        if way not in ways:
            ways[way] = len(ways)
            uint(2)
        elif ways[way] == at_node[a]:
            uint(0)
        elif ways[way] == at_node[b]:
            uint(1)
        else:
            uint(ways[way] + 3)
        at_node[a] = at_node[b] = ways[way]
        last_a = a
    uint(len(stops))
    for mode, ref, name, members in stops:
        payload.append(mode)
        string(ref)
        string(name)
        uint(len(members))
        positions(members)
    uint(len(coverage))
    for hole, ring in coverage:
        payload.append(hole)
        uint(len(ring))
        positions(ring)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open('wb') as stream:
        with gzip.GzipFile(filename='', mode='wb', fileobj=stream, compresslevel=6, mtime=0) as zipped:
            zipped.write(payload)
    return len(ids), len(rows), len(ways), len(payload)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('source', type=Path)
    cli.add_argument('coverage', type=Path)
    cli.add_argument('asset', type=Path)
    cli.add_argument('--source-sha256', required=True)
    cli.add_argument('--coverage-sha256', required=True)
    args = cli.parse_args()
    for path, expected in ((args.source, args.source_sha256), (args.coverage, args.coverage_sha256)):
        if digest(path) != expected.lower():
            cli.error(f'SHA256 mismatch: {path}')
    with osmium.io.Reader(str(args.source)) as reader:
        print(args.source.name, reader.header().get('osmosis_replication_timestamp'), digest(args.source))
    nodes, edges, features = extract(args.source)
    stops = stations(features)
    n, e, w, raw = write_package(args.asset, nodes, edges, stops, polygon(args.coverage))
    print(f'v{VERSION}: {n} nodes, {e} edges, {w} ways, {len(stops)} stations, {raw} raw bytes')
    print(f'{args.asset.stat().st_size} bytes, SHA256 {digest(args.asset)}')


if __name__ == '__main__':
    main()

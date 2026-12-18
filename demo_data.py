"""Small, fictional campus dataset for the classroom demonstration."""

import base64
import json
import struct
import zlib

from storage import transaction, write_row


def sample_tile():
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    width = 32
    rows = []
    for y in range(width):
        row = bytearray([0])
        for x in range(width):
            color = (60, 112, 92) if x in (10, 11) or y in (20, 21) else (219, 236, 217)
            row.extend(color)
        rows.append(row)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, width, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(b"".join(rows)))
        + chunk(b"IEND", b"")
    )


def seed(db):
    with transaction(db):
        if db.execute("SELECT 1 FROM app_meta WHERE key='sample_seeded'").fetchone():
            return
        insert = lambda table, **data: write_row(db, table, "insert", data=data)
        main = insert("roads", name="博学大道", road_class="primary", speed_kmh=35)
        west = insert("roads", name="湖畔步道", road_class="path", speed_kmh=8)
        east = insert("roads", name="青桐路", road_class="local", speed_kmh=25)
        locations = (
            ("西门", 114.3554, 30.5378, 28),
            ("博学路口", 114.3580, 30.5378, 30),
            ("东门", 114.3613, 30.5381, 32),
            ("湖畔平台", 114.3562, 30.5403, 24),
            ("实验楼路口", 114.3595, 30.5401, 30),
            ("北门", 114.3608, 30.5422, 34),
        )
        nodes = [insert("nodes", name=name, lon=lon, lat=lat, elevation_m=elev)
                 for name, lon, lat, elev in locations]
        for road, start, end, access in (
            (main, 0, 1, "all"), (main, 1, 0, "all"), (main, 1, 2, "all"),
            (west, 0, 3, "foot"), (west, 3, 4, "foot"), (west, 4, 3, "foot"),
            (east, 1, 4, "all"), (east, 4, 5, "all"),
        ):
            points = None
            if (start, end) == (0, 3):
                points = [list(locations[0][1:3]), [114.3549, 30.5394], list(locations[3][1:3])]
            insert("edges", road_id=road, from_node_id=nodes[start], to_node_id=nodes[end],
                   geometry=points, access=access)
        locations = (
            ("图书馆", "教育", "博学大道 18 号", 114.3578, 30.5383, 1),
            ("校园服务中心", "服务", "青桐路 1 号", 114.3591, 30.5387, 1),
            ("湖畔咖啡", "餐饮", "湖畔步道 3 号", 114.3559, 30.5404, 3),
            ("地理信息实验楼", "教育", "青桐路 12 号", 114.3594, 30.5403, 4),
            ("东门停车场", "停车", "东门南侧", 114.3610, 30.5376, 2),
            ("校医院", "医疗", "青桐路 22 号", 114.3606, 30.5413, 5),
            ("校史馆", "文教", "湖畔步道 8 号", 114.3576, 30.5405, None),
            ("西门公交站", "交通", "西门外", 114.3548, 30.5375, 0),
        )
        pois = [insert("pois", name=name, category=kind, address=address, lon=lon, lat=lat,
                       node_id=nodes[node] if node is not None else None)
                for name, kind, address, lon, lat, node in locations]
        tile_data = base64.b64encode(sample_tile()).decode("ascii")
        for x, y in ((1674, 841), (1675, 841)):
            insert("tiles", layer="campus-preview", z=11, x=x, y=y, format="png", tile_data=tile_data)
        insert("user_data", kind="favorite", label="图书馆", poi_id=pois[0], payload={"source": "demo"})
        insert("user_data", kind="history", label="湖畔咖啡", poi_id=pois[2])
        insert("user_data", kind="search", label="停车场", payload={"query": "停车场"})
        db.execute("INSERT INTO app_meta VALUES ('sample_seeded', ?)", (json.dumps(True),))

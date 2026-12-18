# 武汉城区 OpenStreetMap 数据

**© OpenStreetMap contributors · ODbL 1.0**。武汉城区文件由 Geofabrik 的湖北快照提取。地图展示和再分发时请保留署名及许可信息。[OpenStreetMap 版权与许可](https://www.openstreetmap.org/copyright) · [Geofabrik 湖北下载页](https://download.geofabrik.de/asia/china/hubei/)

| 文件 | 内容 | 校验 |
|---|---|---|
| `hubei-261123.osm.pbf` | 湖北原始快照，56,620,815 字节。PBF 头中的快照时间为 2026-11-23 21:21:17 UTC。 | 发布方 MD5 `5c78db52b2df5ecbe158127f61aa1d03` |
| `wuhan-core-261123.osm.pbf` | 武汉部分城区，2,791,637 字节。范围按西、南、东、北为 114.285°、30.492°、114.438°、30.621°。 | SHA-256 `7fb7287309e170a4f01c44824d500f995c0c89cb15c1bde491c22dfeef25318c` |

城区文件保留框内节点、引用至少一个框内节点的 OSM way、入选 way 的全部引用节点，以及成员均入选的本地多边形和转向限制关系。已逐条检查全部 44,200 条 way 的节点引用。城区文件含 18,190 条带 `highway` 标签的 way、14,874 条带 `building` 标签的 way、80 条带 `waterway` 标签的 way、415 条入选关系及 3,046 个带常用 POI 标签的框内节点。一条 OSM way 可在导入后拆成多个有向边。

文件为原始矢量要素。后续可导入独立的 NavStore SQLite 数据库，并用矢量要素生成离线地图瓦片。[OSM 公共瓦片服务政策](https://operations.osmfoundation.org/policies/tiles/)

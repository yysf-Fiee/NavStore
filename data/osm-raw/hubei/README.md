# 湖北省 OpenStreetMap 数据

- 数据来自 [Geofabrik 湖北省提取页](https://download.geofabrik.de/asia/china/hubei.html)，下载文件为 [hubei-261206.osm.pbf](https://download.geofabrik.de/asia/china/hubei/hubei-261206.osm.pbf)，提取边界文件为 `hubei.poly`。
- PBF 标头时间为北京时间 2026 年 12 月 7 日 05:21:20（UTC 2026-12-06 21:21:20），复制序号 867，文件大小 56,853,006 字节。
- 与发布方匹配的 MD5 为 `580a761e80e205d37d71e87c5c239e86`。本地 SHA-256 为 `52f5b0ad65acd426e2a52a1143d6049587fdae3af9f51ca17192620d8e2955ac`。
- © OpenStreetMap contributors。数据依据 [ODbL 1.0](https://www.openstreetmap.org/copyright) 提供。

项目已包含 `data/hubei-osm.sqlite`，双击根目录 `hubei.cmd` 即可使用。需要重新导入时，从项目根目录运行以下命令，输出至另一文件。

```powershell
py -3.11 -m pip install osmium==4.3.1
py -3.11 osm_import.py --source data/osm-raw/hubei/hubei-261206.osm.pbf --output data/hubei-osm-rebuilt.sqlite --snapshot 2026.12.06 --region hubei --name "湖北省 · OpenStreetMap" --bounds 108.359699 29.030057 116.136131 33.273426
```

SQLite 库导入 NavStore 使用的道路、路网节点、有向边、兴趣点、建筑和水系。省域预览按道路等级、图层和数量上限绘制。空间检索可单独查询库内要素。

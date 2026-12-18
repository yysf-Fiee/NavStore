# NavStore 湖北省地图数据工作台

NavStore 是面向导航地图数据的本地管理与离线工作台，包含湖北省 OpenStreetMap 全域快照、空间检索、POI 数据交换、离线地图包、差量更新、数据库维护和加密同步功能。Windows 桌面版以湖北省数据为默认场景，网页开发版也可以连接同一数据库。

![NavStore 湖北版工作台](docs/screenshots/navstore-hubei-dashboard.png)

## 快速开始

### Windows 桌面版

在 GitHub 项目页的 **Releases** 下载最新的 `NavStore-Setup.exe` 并安装。也可下载 `NavStore-Windows-x64.zip`，解压后运行 `NavStore.exe`。桌面发行包自带运行环境、WebView2 界面和湖北省数据库。电脑需要安装 Microsoft Edge WebView2 Runtime。当前安装程序未进行代码签名，Windows 可能提示未知发布者。更多信息见[Windows 桌面版说明](docs/windows-desktop.md)。

### 从源码运行

1. 安装 64 位 Python 3.11 或更新的 Python 版本。
2. 从 GitHub **Releases** 下载 `hubei-osm.sqlite` 数据附件，保存到 `data/hubei-osm.sqlite`。若仓库发布页面尚无该附件，可依照[湖北数据说明](data/osm-raw/hubei/README.md)从公开 OSM 源数据重新构建。
3. 在 Windows 文件资源管理器双击 `hubei.cmd`，或在 PowerShell 项目目录运行：

```powershell
.\hubei.cmd
```

也可以直接启动本地 Python 服务：

```powershell
py -3.11 app.py --db data/hubei-osm.sqlite
```

应用会打开本机浏览器。若端口被占用，NavStore 会选择其他可用端口，并在控制台显示地址。按 Ctrl+C 关闭服务。数据库修改保存在本地。

缺少湖北数据库时，可以先查看 `docs/*.html` 中的项目演示和测试报告。源码仓库不会包含数据库、PBF 原始数据或离线地图包，因为这些大文件通过 Release 附件单独分发。

## 界面截图

**湖北省空间检索**

![空间检索界面](docs/screenshots/navstore-spatial-search.png)

**湖北省离线地图包**

![离线地图包界面](docs/screenshots/navstore-offline-map.png)

## 主要功能

- SQLite 数据浏览、表结构查看、CRUD、事务、SQL 查询和执行计划
- POI 空间查询、CSV/GeoJSON 导入预览、查询结果导出和已保存查询
- 湖北省 OSM 道路、节点、建筑、水系和兴趣点数据
- 离线地图包创建、缓存管理、MBTiles 导出和任务续传
- 离线地图版本检查、增量更新、路网差量及压缩归档
- AES-GCM/SQLCipher 加密库、数据迁移和设备同步
- 数据库优化诊断、存储监控和本地基准测试
- Windows 原生窗口版，另有 Android 离线样机工程

## 数据说明与署名

湖北省地图数据来自 OpenStreetMap，依据 ODbL 1.0 提供。地图数据版权属于 OpenStreetMap 贡献者。数据快照日期、来源、校验和及重建方法见[湖北 OSM 数据说明](data/osm-raw/hubei/README.md)。使用地图数据时应保留适当的 OpenStreetMap 署名。

项目源码不含许可证文件，因此目前没有授予第三方使用、修改或再分发项目源码的开源许可。地图数据的 ODbL 许可与 NavStore 项目源码许可相互独立。

## 测试

在 Windows 环境安装 Python 3.11 后，从项目根目录运行：

```powershell
py -3.11 -m unittest discover -s tests -v
```

测试在临时数据库中覆盖数据库操作、空间索引、POI 导入导出、查询管理、离线包、增量更新、加密和同步等主要流程。基准测试会生成独立结果文件，可按需运行：

SQLCipher 专项测试依赖可选组件。需要运行该项时，可执行 `py -3.11 -m pip install -r requirements-stage3.txt`。未安装时，该测试会自动跳过。

```powershell
py -3.11 benchmark_hubei.py
py -3.11 benchmark_offline.py
py -3.11 benchmark_stage3.py
```

已有的湖北性能数据和测试限制见[湖北省性能报告](docs/hubei-performance.html)及[测试结果](docs/hubei-benchmark-results.json)。基准结果依赖运行设备和数据库快照，不应直接视为其他设备的性能保证。

## 文档

- [Windows 桌面版安装、数据位置和构建方法](docs/windows-desktop.md)
- [湖北 OSM 数据来源和导入步骤](data/osm-raw/hubei/README.md)
- [数据库结构设计](docs/database-design.md)
- [离线地图包设计](docs/offline-design.md)
- [更新与同步设计](docs/stage3-design.md)
- [项目变更记录](CHANGELOG.md)

## 许可和第三方组件

NavStore 项目源码尚未附带开源许可证，公开可见不代表自动授予第三方使用、修改或再分发项目源码的许可；如需开放复用，请由项目维护者在确认项目权属后添加合适的许可证。第三方地图数据及组件各自遵循其对应许可，详见各自随附的说明文件。

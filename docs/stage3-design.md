# NavStore 阶段三设计与验收

在现有 NavStore 中选择**更新与同步**。数据库、离线包、地图检索和监控使用同一启动入口。

| 模块 | 实现文件 |
|---|---|
| 差异计算、发布、校验与应用 | incremental.py 和 offline.py |
| 路网整数化、差分及瓦片压缩 | road_compression.py |
| 加密库、密钥管理、同步与冲突 | private_data.py 和 vault_crypto.py |
| 更新管理界面 | web/updates.js 和 web/updates.css |
| 评估与验收 | benchmark_stage3.py 和 tests/test_stage_three.py |

## 1. 增量更新

发布端通过瓦片键 (z, x, tile_row) 与 BLOB 的 SHA-256 计算新增、替换和删除，产生包含基准与目标摘要的 gzip 差量包。应用端只接收差量，在旧包的本地暂存副本中提交事务，校验目标摘要和 SQLite 完整性后替换正式文件。版本、接收字节、校验与应用时间及前后空间记录到更新日志。下载失败或暂停时保留旧包；继续操作重新接收差量。

两版使用同一份武汉 OSM 快照及固定选区（Z13–16）。r1 暂缺武汉大学图书馆和万林艺术博物馆两个 POI，r2 补入快照中的原始记录。这是同一快照的两次教学发布。39 张 PBF 瓦片中有 4 张变化。两个完整版本、发布清单和预计算差量随项目保存在 releases/luojiashan。客户端匹配旧包摘要并校验差量 SHA-256 后应用。

### 发布远程差量

准备两个版本且范围、缩放、瓦片格式一致的 MBTiles。各文件的 metadata.version 写入对应版本，然后执行下方命令。

    py -3.11 incremental.py .\base.mbtiles .\target.mbtiles .\release.delta.gz

发布命令输出 from、to、base_hash 和 sha256。将归档放在已配置、具备离线授权的 HTTPS 瓦片源上，在目标版本清单增加 deltas 数组。每个条目包含 from、base_hash、sha256、url。应用通过已安装瓦片摘要找到对应差量，并使用清单中的 SHA-256 检查实际接收包。可信的源清单和 TLS 负责分发信任，摘要负责内容核对。[远程源配置](offline-design.md)

## 2. 压缩

路网快照包括道路、节点、边及折线坐标。经纬度乘以 10⁷ 后取整，记录相邻差值，用 ZigZag 转为非负值并以变长整数编码。节点按 ID 顺序差分，边内按折线顺序差分。归档使用 gzip，restore_archive 可解码回标准坐标。单轴最大量化误差约为 0.00000005°。

MBTiles 中的 PNG 和 gzip PBF 保留标准编码。压缩页导出可逆的 .mbtiles.gz，在本机 zstd 可用时也可导出 .mbtiles.zst。可直接比较原文件、归档文件与节省比例。压缩归档可以与工作库并存，测量不会改写工作库。

## 3. 加密库与密钥管理

加密库独立于地图和阶段一公开数据表。设定至少 12 字符的口令后，应用以随机盐经 scrypt 派生独立的 SQLCipher 和 AES-256-GCM 密钥。配置保存盐与认证校验块，服务仅在解锁期间保留密钥。每条加密记录使用独立随机 nonce，认证范围绑定记录 ID 与版本。

驱动可用时，新库采用 SQLCipher 页级加密。已创建的字段加密库解锁后可使用**启用 SQLCipher**迁移，验证新库后切换配置。旧字段加密文件作为迁移前备份保留。当前环境也可用 Windows CNG 对标题和内容执行 AES-256-GCM 字段加密。阶段一已有的公开示例 user_data 独立保留。[SQLCipher Key API](https://www.zetetic.net/sqlcipher/sqlcipher-api/#pragma-key) · [Windows CNG](https://learn.microsoft.com/en-us/windows/win32/api/bcrypt/nf-bcrypt-bcryptencrypt)

Windows CPython 3.11 x64 用户可以任选下方第一或第二条命令安装官方 wheel。脚本只向项目目录安装摘要匹配的驱动，之后重启程序。

    .\setup-sqlcipher.ps1
    .\setup-sqlcipher.ps1 -Wheel .\sqlcipher3-0.6.5-cp311-cp311-win_amd64.whl
    py -3.11 -m unittest discover -s tests -p "test_stage_three.py" -v

页面会显示实际的 cipher 版本。验收用例检查已加密文件、标准 SQLite 读取拒绝和 SQLCipher 错钥拒绝。[Windows wheel 下载页](https://pypi.org/project/sqlcipher3/0.6.5/#files)

## 4. 多设备同步

用独立同步口令加密 .nsync 文件，通过文件交换在设备间双向同步。每台设备保存自己的 ID、单调变更序号，以及每个对端的接收、确认位置及冲突数。首次导出携带当前记录，收到对端回传确认后，后续导出按序号选择新增变化。重复导入保持幂等，文件认证失败、接收设备不符或序号缺口会拒绝导入。

冲突取更高修订号。同修订号时优先删除，再按设备 ID 确定唯一结果。直接父修订用于识别接续修改，其他跨设备的版本分歧会记入冲突统计。删除保留墓碑。记录合并与接收游标在同一事务提交。各设备用各自的加密库口令，交换文件使用配对双方共有的同步口令。

## 5. 课堂演示

1. 在**离线地图包**选择“武汉珞珈山 双版本离线包”，使用默认 r1 下载固定选区的 PBF 包。
2. 打开**更新与同步 → 增量更新**，点击**检查更新 → 下载并应用差量**，观察目标 r2、变更瓦片数、接收字节和日志。
3. 选择**存储压缩**，分别测量路网与瓦片包，切换 gzip 和 zstd 对照。
4. 选择**加密与设备同步**创建加密库并保存演示条目。用第一条命令打开独立设备实例。在 A 导出文件，在 B 用同一同步口令导入，再由 B 向 A 回传文件确认进度。
5. 在两台设备各自改写同一条记录，互换文件，检查冲突次数和最终值。对同一文件重复导入可验证幂等。

    .\start.cmd --db .\data\sync-device-b.sqlite --port 8766
    py -3.11 benchmark_stage3.py

性能报告列出差量体积、速度、量化误差与压缩比例。[评估报告](stage3-evaluation.html)

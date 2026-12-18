# NavStore Android 离线样机

这是优先级 3 的手机验收工程。手机窄屏优先覆盖珞珈山地图、框选兴趣点、SQLCipher 私密记录和离线差量更新。地图使用真实武汉 OSM 矢量瓦片，随包提供 1012 个珞珈山兴趣点、基础版 MBTiles 和 r1→r2 差量。电子地图数据著作权标注为 © OpenStreetMap contributors，ODbL 1.0。[来源与许可](https://www.openstreetmap.org/copyright)

## 在 Android Studio 打包

需要 JDK 17、Android SDK Platform 36、Build Tools 35.0.0 和 Gradle 8.11.1。首次构建需要获取 Android Gradle Plugin、AndroidX WebKit、AndroidX SQLite 和 SQLCipher for Android，或已有对应离线缓存。

1. 用 Android Studio 打开此 `android` 工程，选择本机 Android SDK 并完成 Gradle Sync。
2. 执行 `gradle :app:assembleDebug`，或者在 Android Studio 的 Gradle 面板运行 `app → assembleDebug`。输出是调试签名 APK，默认路径为 `app/build/outputs/apk/debug/app-debug.apk`。
3. 连接允许 USB 调试的 Android 8.0+ 手机，执行 `adb install -r app/build/outputs/apk/debug/app-debug.apk`。手机还需要支持 WebView 本地消息功能的系统 WebView。

工程归档已包括地图、字体和数据库资产。重新从完整 NavStore 工程生成地图资产时，在 NavStore 根目录运行 `py -3.11 android/prepare_assets.py`。源归档中的 `prepare_assets.py` 和 `verify_assets.py` 依赖完整的 NavStore 工程，构建 APK 使用已经生成好的资产。

## 在手机上验收

1. 打开飞行模式，断开电脑连接。启动 NavStore，核对地图版本为 `2026.11.23-r1`，能看到矢量地图。
2. 点击“框选范围”，在地图上拖出矩形，再点击“查询兴趣点”。检查结果和地图命中点。设备启用 R*Tree 时会显示“R*Tree + 坐标复核”。使用坐标扫描的设备会显示“坐标筛选”，该设备仍须单独核验索引能力。
3. 在“私密记录”创建加密库，保存记录并锁定。从系统设置强行停止应用再打开，输入原口令并读回记录。
4. 回到地图点击“应用内置差量”。核对 `2026.11.23-r2`、4 张变更瓦片和更新日志。再停止并打开一次，确认 r2 和日志仍在。
5. 连接 USB 后可用 `gradle :app:connectedDebugAndroidTest` 运行设备测试。测试覆盖指定范围 61 个兴趣点、R*Tree、本地差量与重开、SQLCipher 错误口令后复读。

## 实现范围与验收状态

- 采用 AndroidX WebViewAssetLoader 和可信本地来源的消息桥，数据库和已应用差量保存在手机应用私有目录。应用没有声明网络权限。Android 样机只使用随包发布的珞珈山基础数据和差量。
- 复用 NavStore 的真实 OSM 数据、MBTiles 发布物、PBF 矢量绘制逻辑、Inter 字体和明暗层次。Android 原生 SQLite 读取地图和 POI，SQLCipher for Android 管理独立私密库。
- 本轮范围是截图中的首轮飞行模式验收路线。Windows 其余管理页面、真实联网下载与跨设备同步仍属于下一轮功能扩展。
- 本机已检查随包数据、桌面和手机资产的范围查询结果、差量校验及 r2 瓦片一致性。当前工作环境缺少 Android SDK 和可用真机，APK 编译、签名与真机验收需要在具备工具链后完成。

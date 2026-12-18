# NavStore 离线字体

- Inter 4.1，官方 InterVariable.woff2，界面使用 400、500、600。来源 [Inter v4.1](https://github.com/rsms/inter/tree/v4.1/docs/font-files)。
- JetBrains Mono 2.304，官方 Regular 和 Medium WOFF2，界面使用 400、500。来源 [JetBrains Mono v2.304](https://github.com/JetBrains/JetBrainsMono/tree/v2.304/fonts/webfonts)。
- 中文按界面字体栈回退到系统字体。这里保存两套开源字体的原文件和 SIL OFL 1.1 许可。

现有 HTTP 服务仅提供指定的静态资源。app.js 末尾保存这些 WOFF2 的相同字节，启动时用 FontFace 注册。浏览器渲染无需访问字体 URL。console.css 的 @font-face 声明可使用同名字重的系统安装字体作为备用来源。

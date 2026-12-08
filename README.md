# 🎬 MoviePilot-Plugins

![MoviePilot](https://img.shields.io/badge/MoviePilot-%3E%3D3.0.0-007ec6?logo=python&logoColor=white)
![Active Plugins](https://img.shields.io/badge/%E5%9C%A8%E7%BB%B4%E6%8A%A4%E6%8F%92%E4%BB%B6-24-2ea44f)
![Archived Plugins](https://img.shields.io/badge/%E5%B7%B2%E5%BA%9F%E5%BC%83%E5%BD%92%E6%A1%A3-5-9e9e9e)
![License](https://img.shields.io/badge/License-MIT-f59e0b)

MoviePilot 第三方个人维护插件库，提供站点辅助、网络监控、云盘存储、图床与工具同步等扩展功能。部分代码结构参考了开源社区项目，日常使用推荐优先选择 [MoviePilot 官方插件库](https://github.com/jxxghp/MoviePilot-Plugins)。

> [!IMPORTANT]
> **版本维护说明**：仓库所有插件均已适配 **V3** 版本，**V2 版本及以前版本无特殊需求将不再进行维护（仅保留存档）**。

## 📦 插件列表（V3 在维护 · 24）

| # | 插件名称 | 插件 ID | 最新版本 | 功能简介 | 标签 |
|:---:|---|---|:---:|---|---|
| 1 | <img src="./icons/MsgNotify.png" width="18" height="18" align="absmiddle" /> **外部消息转发** | `MsgNotify` | `v3.0.1` | 接收外部应用自定义消息并推送 | 消息通知 |
| 2 | <img src="./icons/Lucky_B.png" width="18" height="18" align="absmiddle" /> **Lucky助手** | `LuckyHelper` | `v3.0.0` | 定时备份Lucky配置文件 | 备份 |
| 3 | <img src="./icons/Octopus.png" width="18" height="18" align="absmiddle" /> **群聊区** | `GroupChatZone` | `v3.0.0` | 执行站点喊话、获取反馈、定时任务 | 站点 |
| 4 | <img src="./icons/zhuquehelper.png" width="18" height="18" align="absmiddle" /> **朱雀助手** | `ZhuqueHelper` | `v3.0.0` | 技能释放、一键升级、获取执行记录 | 站点 |
| 5 | <img src="./icons/Cloudflare_C.png" width="18" height="18" align="absmiddle" /> **Cloudflare订阅** | `CloudflaresSubscribe` | `v3.0.0` | 自动订阅Cloudflare免费DNS服务 | 网络 |
| 6 | <img src="./icons/LocalPluginRepo.png" width="18" height="18" align="absmiddle" /> **本地插件仓库扩展** | `LocalPluginRepo` | `v1.0.0` | 原生本地插件仓库扩展，上传安装、多仓管理、元数据编辑等实用功能 | 工具 |
| 7 | <img src="./icons/ZmedalRwd.png" width="18" height="18" align="absmiddle" /> **织梦勋章套装奖励** | `ZmedalRwd` | `v3.0.0` | 领取勋章套装奖励 | 站点 |
| 8 | <img src="./icons/natdetect.png" width="18" height="18" align="absmiddle" /> **NAT类型检测** | `NATdetect` | `v3.0.0` | 检测MP所在环境的网络NAT类型 | 站点 |
| 9 | <img src="./icons/ExploreServices.png" width="18" height="18" align="absmiddle" /> **探索服务聚合** | `ExploreServices` | `v3.0.1` | 统一管理和配置所有探索数据源插件 | 探索 |
| 10 | <img src="./icons/playletfram.png" width="18" height="18" align="absmiddle" /> **Vue-开心农场** | `PlayletFram` | `v3.0.0` | 支持PlayLet站点开心农场一键收获、种植、养殖，定时自动化任务 | 站点 |
| 11 | <img src="./icons/novahdfram.png" width="18" height="18" align="absmiddle" /> **Vue-魔力农场** | `NovahdFram` | `v3.0.0` | 支持 NovaHD 魔力农场一键收获、种植、养殖，定时自动化任务 | 站点 |
| 12 | <img src="./icons/siqi.png" width="18" height="18" align="absmiddle" /> **Vue-思齐农场** | `SiqiFram` | `v3.0.0` | 农场管理、种植、收获、偷菜、点赞 | 站点 |
| 13 | <img src="./icons/Medal.png" width="18" height="18" align="absmiddle" /> **Vue-勋章墙Pro** | `MedalWallPro` | `v3.0.0` | 站点勋章购买提醒、统计、展示 | 站点 |
| 14 | <img src="./icons/sun-panel.png" width="18" height="18" align="absmiddle" /> **Sun-Panel助手** | `SpanelHelper` | `v3.0.0` | 同步MP中已启用的站点到Sun-Panel指定分组 | 工具 |
| 15 | <img src="./icons/AutoSpeed.png" width="18" height="18" align="absmiddle" /> **Vue-网络测速** | `AutoSpeed` | `v3.0.0` | 使用Speedtest.net定时自动测速，支持手动触发，记录历史趋势 | 网络 |
| 16 | <img src="./icons/skitfarm.png" width="18" height="18" align="absmiddle" /> **Vue-拾刻农场** | `SkitFarm` | `v3.0.0` | 支持Skit站点一键收获、种植、养殖，定时自动化任务 | 站点 |
| 17 | <img src="./icons/noproxy.png" width="18" height="18" align="absmiddle" /> **直连模式** | `NoProxy` | `v3.0.1` | 对指定域名的请求强制直连，绕过 MoviePilot 全局代理 | 网络 |
| 18 | <img src="./icons/PT_Depiler.png" width="18" height="18" align="absmiddle" /> **Vue-PTD站点导入** | `PtdImporter` | `v3.0.0` | 上传 PTD 备份并按 MoviePilot 标准站点批量导入/更新 | 站点,工具 |
| 19 | <img src="./icons/ZTEHosts.png" width="18" height="18" align="absmiddle" /> **中兴问天Hosts** | `ZTEHosts` | `v3.0.0` | 定时将本地Hosts同步至中兴问天路由自定义Hosts | 网络 |
| 20 | <img src="./icons/GuangyaDisk.png" width="18" height="18" align="absmiddle" /> **Vue-光鸭云盘储存** | `GuangyaDisk` | `v3.1.1` | 使存储支持光鸭云盘 | 存储,工具 |
| 21 | <img src="./icons/Photoview_A.png" width="18" height="18" align="absmiddle" /> **Vue-Zpic图床** | `Zpic` | `v3.0.0` | 上传、阅览、管理 Zpic 图床 | 图片,工具 |
| 22 | <img src="./icons/savept.png" width="18" height="18" align="absmiddle" /> **Vue-PT监护室** | `Savept` | `v3.0.0` | 展示PT站点运行状态、病危通知与站庆预告 | 站点,工具 |
| 23 | <img src="./icons/LocalPluginInstall.png" width="18" height="18" align="absmiddle" /> **MoviePilot Tools 同步** | `MoviePilotTools` | `v3.0.0` | 为 MoviePilot-Tools 扩展提供服务端文件同步、备份管理 | 工具,同步 |
| 24 | <img src="./icons/RackNerdServer.png" width="18" height="18" align="absmiddle" /> **RackNerd 服务器状态** | `RackNerdServer` | `v3.0.0` | 显示 RackNerd VPS 的运行状态与资源占用 | 监控,服务器 |

## 🧩 功能详情与更新日志

点击下方分类面板展开查看对应插件的功能特点与版本历史：

<details>
<summary><b>🌾 站点辅助、勋章与监护</b>（共 6 个插件，点击展开详情与更新日志）</summary>

<details>
<summary><img src="./icons/Octopus.png" width="16" height="16" align="absmiddle" /> <b>群聊区</b> <code>GroupChatZone</code> — <code>v3.0.0</code> · <i>执行站点喊话、获取反馈、定时任务</i></summary>

- **核心特点**：🌐 支持多站点喊话管理 · 🤖 智能识别特殊喊话内容 · 📊 自动获取站点反馈 · ⏱️ 动态注册定时任务 · ⏭️ 支持消息跳过机制
- **V3 更新记录**：
  - v3.0.0: 迁移至 V3：本体与全部 13 个站点处理器改走稳定 SDK 入口，移除已淘汰的 pytz 改用标准库 ZoneInfo；浏览器仿真切换至 launch_browser_context 并支持附加 URL 参数，兼容 FlareSolverr；一次性执行与重试改交宿主调度 SDK，按需创建临时 SiteOper 而不再跨任务长期持有，通知类型切换为 MessageType，表单固定使用 VCronField。

  <details>
  <summary>查看 V1 / V2 历史归档记录（9 条）</summary>

  - v2.3.3: 修复藏宝阁与PTLGS站点喊话反馈获取逻辑，适配13City勋章检查/自动购买与反馈展示，移除独立织梦喊话开关并改为自动启用独立织梦喊话逻辑。
  - v2.3.2: 修复Ptskit站点获取反馈消息逻辑。
  - v2.3.1: 调整[启用重试通知]使用下拉选项，优化使用说明格式。
  - v2.3.0: 新增适配 FlareSolverr，支持开启渲染的站点绕过 Cloudflare 验证（需在站点编辑中开启浏览器仿真）。
  - v2.2.9: 优化Ptskit站点获取反馈消息逻辑。
  - v2.2.8: 新增在自定义消息配置末尾添加消息发送间隔，具体设置请查看设置页面下方【自定义消息间隔说明】。
  - v2.2.7: 修复好学正确获取反馈消息，优化部分站点通知输出样式。
  - v2.2.5: 修复ptskit无站点处理器问题、适配幸运反馈消息获取。
  - v1.3.0: 感谢@madrays大佬添加喊话反馈功能！

  </details>

</details>

<details>
<summary><img src="./icons/zhuquehelper.png" width="16" height="16" align="absmiddle" /> <b>朱雀助手</b> <code>ZhuqueHelper</code> — <code>v3.0.0</code> · <i>技能释放、一键升级、获取执行记录</i></summary>

- **核心特点**：⚡ 支持技能自动释放 · ⬆️ 一键角色升级功能 · 📈 收益统计图表展示 · ⏲️ 支持释放时间微调 · 📱 移动端优化显示 · 📋 完整的执行记录追踪
- **V3 更新记录**：
  - v3.0.0: 迁移至 V3：全部宿主导入改走稳定 SDK 入口，站点查询改为按需临时 SiteOper；修复开启使用站点 Cookie 时将快照回写配置以及站点 Cookie 轮换后不更新的问题；立即运行一次改为宿主调度器异步触发不再阻塞请求，动态技能释放时间持久化并在任务退出后延迟重注册避免任务状态残留运行中；通知类型切换为 MessageType，表单固定使用 VCronField，修复单条或全零收益下趋势图坐标轴重合问题。

  <details>
  <summary>查看 V1 / V2 历史归档记录（6 条）</summary>

  - v1.3.3: 修复新版本MP无法显示数据详情页面的问题。
  - v1.3.2: 新增使用代理开关，新增使用站点Cookie开关，优化推送消息输出格式，优化配置UI新增定时框根据版本动态切换
  - v1.3.1: 修复用户信息获取失败问题
  - v1.3.0: 简化移动端图表显示
  - v1.2.9: 修复释放收益统计图表显示异常
  - v1.2.8: 新增下次释放微调时间最大300秒，新增平滑曲线统计图表

  </details>

</details>

<details>
<summary><img src="./icons/ZmedalRwd.png" width="16" height="16" align="absmiddle" /> <b>织梦勋章套装奖励</b> <code>ZmedalRwd</code> — <code>v3.0.0</code> · <i>领取勋章套装奖励</i></summary>

- **核心特点**：🎖️ 支持勋章系列开关 · ⏰ 动态定时器组件 · 📱 适配V1/V2版本
- **V3 更新记录**：
  - v3.0.0: 迁移至 V3：使用稳定 SDK 入口；「立即运行一次」改由宿主调度器执行，不再自建调度器；站点查询改用临时 Oper，不跨任务长期持有；通知类型使用 MessageType；站点表单固定使用 VCronField。

  <details>
  <summary>查看 V1 / V2 历史归档记录（4 条）</summary>

  - v1.2.1: 修复定时器注册缺少kwargs参数可能导致注册错误的问题
  - v1.2: 新增使用代理开关，新增使用站点Cookie开关
  - v1.1: 新增勋章系列开关，新增定时框根据版本动态切换
  - v1.0: 初始版本

  </details>

</details>

<details>
<summary><img src="./icons/Medal.png" width="16" height="16" align="absmiddle" /> <b>Vue-勋章墙Pro</b> <code>MedalWallPro</code> — <code>v3.0.0</code> · <i>站点勋章购买提醒、统计、展示</i></summary>

- **核心特点**：🔔 勋章购买提醒 · 📊 勋章统计展示 · ⏰ 定时任务自动执行 · 🔄 支持多站点管理 · 📱 移动端优化显示
- **V3 更新记录**：
  - v3.0.0: 迁移至 V3：本体与全部站点处理器改走稳定 SDK 入口，PHP 站点浏览器抓取切换至 launch_browser_context 并兼容 FlareSolverr，织梦处理器移除已淘汰的 pytz 改用标准库 ZoneInfo；站点查询改为按需临时 SiteOper，缓存区域与定时任务按实例隔离，通知类型切换为 MessageType；全部 JSON 接口显式声明 response_model，图片代理显式声明原生二进制响应协议并支持插件分身实例路径；同步重试参数至站点处理器并修复非数值价格格式化异常。

  <details>
  <summary>查看 V1 / V2 历史归档记录（9 条）</summary>

  - v1.2.7: 修复 MoviePilot 重启或更新后计划任务可能停止的问题。
  - v1.2.6: 添加 AGSVPT 站点勋章支持。
  - v1.2.5: 新增 13City 勋章商店与用户勋章解析，支持购买、佩戴和取下操作。
  - v1.2.4: 优化勋章图片加载方式，移除图片 Base64 转换，改为通过插件图片代理加载，并增强缓存兼容与部分站点适配。
  - v1.2.3: PlayLet站点域名变更。
  - v1.2.1: 修复了部分站点勋章数据无法完全获取的问题，新增siqi站点勋章获取。
  - v1.2.0: 适配新版Rousipro站点，适配该站点勋章购买佩戴取下等操作，优化页面显示。
  - v1.1: 修复了部分站点勋章数据无法完全获取的问题。
  - v1.0: 初始版本。

  </details>

</details>

<details>
<summary><img src="./icons/savept.png" width="16" height="16" align="absmiddle" /> <b>Vue-PT监护室</b> <code>Savept</code> — <code>v3.0.0</code> · <i>展示PT站点运行状态、病危通知与站庆预告</i></summary>

- **核心特点**：🩺 聚合展示PT站点运行状态与风险信息 · 🔔 支持病危通知和站庆预告 · 🎉 今天站庆卡片提供庆祝动画效果
- **V3 更新记录**：
  - v3.0.0: 迁移至 V3：全部宿主导入改走稳定 SDK 入口，浏览器仿真切换至 launch_browser_context 并兼容 FlareSolverr；已有站点查询改为临时 SiteOper，定时任务切换至宿主调度 SDK，通知类型切换为 MessageType；全部 API 显式声明 response_model，补齐 get_render_mode 静态签名，远程 Vue 组件对齐宿主注入客户端与 V3 响应合同。

  <details>
  <summary>查看 V1 / V2 历史归档记录（3 条）</summary>

  - v1.1.1: 今天站庆卡片增加庆祝动画效果。
  - v1.1.0: 新增已拥有站点匹配与显示、代理开关、浏览器仿真开关，优化卡片标签和状态图标布局。
  - v1.0.0: 初始版本。

  </details>

</details>

<details>
<summary><img src="./icons/PT_Depiler.png" width="16" height="16" align="absmiddle" /> <b>Vue-PTD站点导入</b> <code>PtdImporter</code> — <code>v3.0.0</code> · <i>上传 PTD 备份并按 MoviePilot 标准站点批量导入/更新</i></summary>

- **核心特点**：📦 支持解析 PTD 备份并生成导入预览 · 🔍 支持按 MoviePilot 标准站点进行智能匹配 · ♻️ 支持站点批量导入与更新认证信息 · 📱 已适配移动端页面显示与交互
- **V3 更新记录**：
  - v3.0.0: 迁移至 V3：站点查询与写入改为按需临时 SiteOper，全部宿主导入改走稳定 SDK 入口；6 个接口全部显式声明 response_model，备份解析与预览响应剥离明文敏感凭据并忽略 macOS 资源分叉文件；修复保存配置时清空已上传备份预览的问题，导入成功后实时同步预览站点状态，远程 Vue 组件统一对齐宿主注入客户端合同。

  <details>
  <summary>查看 V1 / V2 历史归档记录（2 条）</summary>

  - v1.0.1: 优化了用户界面。
  - v1.0.0: 初始版本，支持 PTD 备份解析、标准站点匹配、批量导入/更新及移动端界面适配。

  </details>

</details>

</details>

<details>
<summary><b>🌱 站点农场自动化</b>（共 4 个插件，点击展开详情与更新日志）</summary>

<details>
<summary><img src="./icons/playletfram.png" width="16" height="16" align="absmiddle" /> <b>Vue-开心农场</b> <code>PlayletFram</code> — <code>v3.0.0</code> · <i>支持PlayLet站点开心农场一键收获、种植、养殖，定时自动化任务</i></summary>

- **核心特点**：🌱 农场信息监控 · 📊 数据统计分析 · ⏰ 定时任务执行 · 🔄 自动操作功能
- **V3 更新记录**：
  - v3.0.0: 迁移至 V3：Cookie 支持留空每次实时读取站点管理中的最新 Cookie，移除留空 Cookie 时强制停用插件的限制，避免站点 Cookie 轮换后失效及快照污染配置；拦截登录页重定向与未登录空结构；动态智能调度改用标准库 ZoneInfo 与宿主调度 SDK；全部宿主导入改走稳定 SDK 入口，站点查询改为临时 Oper，接口与远程 Vue 组件统一适配 V3 响应合同。

  <details>
  <summary>查看 V1 / V2 历史归档记录（8 条）</summary>

  - v1.1.1: 修复 MoviePilot 重启或更新后计划任务可能停止的问题。
  - v1.1.0: 新增自动出售盈利百分比区间设置，优化一键出售盈亏显示。
  - v1.0.6: 统一任务通知格式，支持自动出售成功/失败/未盈利跳过明细展示。
  - v1.0.5: 修复PlayLet站点域名变更导致无法使用的错误。
  - v1.0.3: 调整图表刷新显示逻辑。
  - v1.0.2: 修复仓库显示错误、智能调度注册失败问题，增强代码健壮性。
  - v1.0.1: 修复自动任务调度失败的问题。
  - v1.0.0: 初始版本。

  </details>

</details>

<details>
<summary><img src="./icons/novahdfram.png" width="16" height="16" align="absmiddle" /> <b>Vue-魔力农场</b> <code>NovahdFram</code> — <code>v3.0.0</code> · <i>支持 NovaHD 魔力农场一键收获、种植、养殖，定时自动化任务</i></summary>

- **核心特点**：🌱 农场信息监控 · 📊 数据统计分析 · ⏰ 定时任务执行 · 🔄 自动操作功能
- **V3 更新记录**：
  - v3.0.0: 迁移至 V3：Cookie 支持留空每次实时读取站点管理中的最新 Cookie，避免站点 Cookie 轮换后持续使用过期快照及回写污染配置；拦截登录页重定向与未登录空结构，修复 Cookie 失效时静默覆盖缓存并推送全 0 农场通知的问题；全部宿主导入改走稳定 SDK 入口，站点查询改为临时 Oper，接口与远程 Vue 组件统一适配 V3 响应合同。

  <details>
  <summary>查看 V1 / V2 历史归档记录（3 条）</summary>

  - v1.0.2: 修复 MoviePilot 重启或更新后计划任务可能停止的问题。
  - v1.0.1: 新增自动出售盈利百分比区间设置，优化一键出售盈亏显示。
  - v1.0.0: 初始版本。

  </details>

</details>

<details>
<summary><img src="./icons/siqi.png" width="16" height="16" align="absmiddle" /> <b>Vue-思齐农场</b> <code>SiqiFram</code> — <code>v3.0.0</code> · <i>农场管理、种植、收获、偷菜、点赞</i></summary>

- **核心特点**：🌱 支持种植、收获、偷菜和点赞操作 · ⏰ 按作物成熟时间动态安排自动收获与补种 · 🕰️ 支持配置收获执行延迟与低频 Cron 兜底 · 🔄 数据页缓存优先，支持手动刷新同步站点数据
- **V3 更新记录**：
  - v3.0.0: 迁移至 V3：修复留空自动读取站点 Cookie 时将快照写回内存导致站点 Cookie 轮换不生效及保存配置时污染配置的问题，补齐作物阶段图片代理与验证码识别请求的实时站点 Cookie 注入；拦截登录页重定向并明确标记任务同步异常；全部宿主导入改走稳定 SDK 入口，站点查询改为临时 Oper，全部 25 个接口与远程 Vue 组件统一适配 V3 响应合同，缓存未命中不再按业务失败处理。

  <details>
  <summary>查看 V1 / V2 历史归档记录（4 条）</summary>

  - v1.0.3: 按最早成熟时间动态安排收获和补种，Cron 仅作低频兜底；新增收获执行延迟；数据页改为缓存优先，种子商店同步配置中的默认种子。
  - v1.0.2: 修复 MoviePilot 重启或更新后计划任务可能停止的问题。
  - v1.0.1: 修复自动任务调度失败的问题。
  - v1.0.0: 初始版本。

  </details>

</details>

<details>
<summary><img src="./icons/skitfarm.png" width="16" height="16" align="absmiddle" /> <b>Vue-拾刻农场</b> <code>SkitFarm</code> — <code>v3.0.0</code> · <i>支持Skit站点一键收获、种植、养殖，定时自动化任务</i></summary>

- **核心特点**：🌱 农场信息监控 · 📊 数据统计与市场趋势分析 · ⏰ 定时任务自动执行 · 🔄 一键/全自动种植、养殖及出售拦截
- **V3 更新记录**：
  - v3.0.0: 迁移至 V3：Cookie 支持留空每次实时读取站点管理中的最新 Cookie，避免站点 Cookie 轮换后持续使用过期快照及回写污染配置；拦截登录页重定向与未登录空结构，修复 Cookie 失效时静默覆盖缓存并推送全 0 农场通知的问题；全部宿主导入改走稳定 SDK 入口，站点查询改为临时 Oper，接口与远程 Vue 组件统一适配 V3 响应合同。

  <details>
  <summary>查看 V1 / V2 历史归档记录（4 条）</summary>

  - v1.1.1: 修复 MoviePilot 重启或更新后计划任务可能停止的问题。
  - v1.1.0: 适配新版仓库字段，新增自动出售盈利百分比区间设置，优化一键出售盈亏显示。
  - v1.0.1: 统一任务通知格式，支持自动出售成功/失败/未盈利跳过明细展示。
  - v1.0.0: 初始版本。

  </details>

</details>

</details>

<details>
<summary><b>🌐 网络、路由、监控与通知</b>（共 7 个插件，点击展开详情与更新日志）</summary>

<details>
<summary><img src="./icons/MsgNotify.png" width="16" height="16" align="absmiddle" /> <b>外部消息转发</b> <code>MsgNotify</code> — <code>v3.0.1</code> · <i>接收外部应用自定义消息并推送</i></summary>

- **核心特点**：🔄 支持POST/GET两种API接口方式 · 🔐 内置API令牌校验机制 · 📝 支持自定义消息格式 · 🔌 适配多种外部应用（群晖、QD框架、Lucky等）
- **V3 更新记录**：
  - v3.0.1: 修复无详情页时 get_page 返回 None 被宿主识别为已实现详情页，导致点击插件卡片显示「此插件没有详情页面」而非直接进入设置页面的问题。
  - v3.0.0: 迁移至 V3：全部宿主导入改走稳定 SDK 与 V3 消息契约（Message / MessageType / NotificationChannel），按需创建 NotificationHelper 而不再跨请求长期持有；两个 Webhook 接口显式声明 Response[None] 响应模型，兼容 Bearer、X-API-KEY 请求头与 URL 参数 apikey 鉴权并采用常量时间令牌比对；修复 Pydantic v2 下缺省 url 字段校验报错与并发请求共享匹配状态的竞争风险，兼容 V3 企业微信双模式并支持转发至其他已启用通知渠道。

  <details>
  <summary>查看 V1 / V2 历史归档记录（16 条）</summary>

  - v1.4.4: 支持增加 url 参数，例如：关键词|图片URL|card|http://跳转链接。
  - v1.4.3: 修复新版本背景壁纸类导入路径错误问题。
  - v1.4.2: 新增使用MoviePilot登陆页背景壁纸作为卡片消息通知图片，如何配置请查看自定义说明示列。
  - v1.4.1: 移除主程序消息模块挟持，避免消息重复发送问题。
  - v1.3.9: 修复已知问题，优化代码结构。
  - v1.3.8: 修复通知类型识别、消息发送异常问题。
  - v1.3.6: 简化了自定义通知样式配置方法，Card样式支持无图推送。
  - v1.3.5: 支持配置多个URL随机选择，添加style字段控制通知样式。
  - v1.3.4: 新增卡片通知样式自定义图片。
  - v1.3.3: 新增卡片通知样式，优化设置界面UI。
  - v1.3.2: 添加使用示列：README.md
  - v1.3.1: 增加GET_API请求接口，添加API令牌校验以及相关提示说明。
  - v1.3: 修复显示异常。
  - v1.2: 更新主页链接适配UI。
  - v1.1: 更新描述文档。
  - v1.0: 接收外部应用自定义消息并推送。

  </details>

</details>

<details>
<summary><img src="./icons/Cloudflare_C.png" width="16" height="16" align="absmiddle" /> <b>Cloudflare订阅</b> <code>CloudflaresSubscribe</code> — <code>v3.0.0</code> · <i>自动订阅Cloudflare免费DNS服务</i></summary>

- **核心特点**：📦 支持批量订阅管理 · 🔄 自动DNS服务更新 · 🔁 订阅失败自动重试 · ⏰ 定时任务自动执行 · 🌐 支持自定义Hosts配置
- **V3 更新记录**：
  - v3.0.0: 迁移至 V3：全部宿主导入改走稳定 SDK 入口，移除已淘汰的 pytz 与私有调度器，立即运行一次接入宿主调度 SDK 并同步复位内存开关状态；通知类型切换为 MessageType，表单固定使用 VCronField；IPv4/IPv6 校验改用标准库 ipaddress，单个订阅临时请求失败时保留上次有效订阅区块并完整保留 CustomHosts 其余配置字段。

  <details>
  <summary>查看 V1 / V2 历史归档记录（6 条）</summary>

  - v1.0.5: 新增使用代理开关，新增定时框根据版本动态切换(V2版本使用VCronField组件,V1版本使用VTextField组件)。
  - v1.0.4: 调整消息类型为插件。
  - v1.0.3: 优化【自定义Hosts插件】空值判断，添加订阅失败重试机制。
  - v1.0.2: 优化立即运行一次定时器注册逻辑。
  - v1.0.1: 版本优化。
  - v1.0: 初始版本。

  </details>

</details>

<details>
<summary><img src="./icons/natdetect.png" width="16" height="16" align="absmiddle" /> <b>NAT类型检测</b> <code>NATdetect</code> — <code>v3.0.0</code> · <i>检测MP所在环境的网络NAT类型</i></summary>

- **核心特点**：🔍 独立检测方法，不依赖外部服务 · 🎯 精准识别网络NAT类型 · 📱 优化的界面显示 · ⚡ 快速检测响应
- **V3 更新记录**：
  - v3.0.0: 迁移至 V3：全部宿主导入改走稳定 SDK 入口，两个检测接口显式声明类型化 Response 模型并改用登录令牌鉴权与宿主注入的 window.MoviePilotAPI 客户端（移除前端明文 API 令牌内联与未转义 HTML 拼接）；同步 UDP STUN 探测下沉至工作线程避免阻塞宿主事件循环，修复 Vuetify 3 下拉框取值、跨分块结果解析及全局深色样式污染问题，任务与日志按实例隔离并在停用时主动取消清理。

  <details>
  <summary>查看 V1 / V2 历史归档记录（3 条）</summary>

  - v2.1: 优化深色模式UI，优化代码结构。
  - v2.0: 重构检测方法，不在依赖Lucky请求。优化界面显示。
  - v1.0: 初始版本

  </details>

</details>

<details>
<summary><img src="./icons/AutoSpeed.png" width="16" height="16" align="absmiddle" /> <b>Vue-网络测速</b> <code>AutoSpeed</code> — <code>v3.0.0</code> · <i>使用Speedtest.net定时自动测速，支持手动触发，记录历史趋势</i></summary>

- **核心特点**：🏃‍♂️ 自动节点选择与多线程测速 · 🕰️ 定时自动测速并记录历史数据 · 📊 提供测速历史可视化图表 · ⚙️ 支持固定节点直连与代理配置
- **V3 更新记录**：
  - v3.0.0: 迁移至 V3：全部宿主导入改走稳定 SDK 入口，定时测速与手动立即测速统一接入宿主调度器，通知类型切换为 MessageType；7 个接口全部显式声明 response_model，动作接口统一改为标准三段式 Response；修复配置页同时触发宿主保存与插件接口导致的并发双写以及测速进行中重复触发时前端误报成功的问题。

  <details>
  <summary>查看 V1 / V2 历史归档记录（2 条）</summary>

  - v1.1.0: 修复Speedtest接口403问题；智能识别运营商；新增16线程高并发；优化体验等。
  - v1.0.0: 初始版本。

  </details>

</details>

<details>
<summary><img src="./icons/noproxy.png" width="16" height="16" align="absmiddle" /> <b>直连模式</b> <code>NoProxy</code> — <code>v3.0.1</code> · <i>对指定域名的请求强制直连，绕过 MoviePilot 全局代理</i></summary>

- **核心特点**：🎯 自动将 `MP_SERVER_HOST` 加入直连白名单 · 🌍 支持额外域名、完整 URL 与通配符域名配置 · 🔀 支持兼容模式，直连失败后自动回退系统代理 · 🐞 支持输出白名单命中、补丁注入、直连失败与回退流程等 debug 日志 · ♻️ 支持热切换，启用或禁用后补丁实时注入或回滚 · 🧩 适用于全局代理环境下少量站点仍需直连的场景
- **V3 更新记录**：
  - v3.0.1: 修复无详情页时 get_page 返回 None 被宿主识别为已实现详情页，导致点击插件卡片显示「此插件没有详情页面」而非直接进入设置页面的问题。
  - v3.0.0: 迁移至 V3：全部宿主导入改走稳定 SDK 入口；异步直连与兼容回退补丁适配 V3 httpx2 传输层并保留实例级 HTTP/2、TLS 校验与重定向设置；修复默认 raise_exception=False 场景下异步请求错误被底层吞掉导致兼容模式无法回退系统代理的问题；同步直连与兼容回退在非流式请求结束后主动关闭临时 Session 释放连接池。

  <details>
  <summary>查看 V1 / V2 历史归档记录（4 条）</summary>

  - v1.1.2: 修复直连补丁未将字符串 Cookie 转为字典，导致 Cookie 认证站点用户数据刷新失败的问题。
  - v1.1.1: 修复日志输出问题。
  - v1.1.0: 新增兼容模式开关；修复 bridge 网络场景下直连可能仍受环境代理影响的问题；新增真正的 debug 日志输出；优化设置界面与使用说明。
  - v1.0.0: 初始版本：支持对 MP_SERVER_HOST 和额外配置主机强制直连，支持通配符域名匹配，绕过 MoviePilot 全局代理。

  </details>

</details>

<details>
<summary><img src="./icons/ZTEHosts.png" width="16" height="16" align="absmiddle" /> <b>中兴问天Hosts</b> <code>ZTEHosts</code> — <code>v3.0.0</code> · <i>定时将本地Hosts同步至中兴问天路由自定义Hosts</i></summary>

- **核心特点**：🛜 支持自动登录中兴问天路由后台并同步自定义 Hosts · 🔐 支持管理密码密文输入与浏览器仿真登录 · ⏰ 支持定时同步与立即运行一次 · 📨 支持统一收口的任务通知消息
- **V3 更新记录**：
  - v3.0.0: 迁移至 V3：全部宿主导入改走稳定 SDK 入口，移除已淘汰的 pytz；路由器登录抓取从 PlaywrightHelper 迁移至 launch_browser_context 隔离浏览器上下文；立即运行一次接入宿主调度 SDK，通知类型切换为 MessageType，表单固定使用 VCronField。

  <details>
  <summary>查看 V1 / V2 历史归档记录（1 条）</summary>

  - v1.0: 初始版本。

  </details>

</details>

<details>
<summary><img src="./icons/RackNerdServer.png" width="16" height="16" align="absmiddle" /> <b>RackNerd 服务器状态</b> <code>RackNerdServer</code> — <code>v3.0.0</code> · <i>显示 RackNerd VPS 的运行状态与资源占用</i></summary>

- **核心特点**：🖥️ 定时采集服务器电源状态（online/offline/disabled） · 📊 流量、硬盘、内存占用进度展示 · 🌐 展示主机名、IP、操作系统与系统模板 · 📈 仪表板组件，默认 60 秒刷新 · 🛡️ 只读采集，不调用开机、重启、关机接口 · 🕶️ 隐私模式，隐藏主机名后缀，IP 地址只保留第一段 · 🔐 API Key / API Hash 仅保存在插件配置，不写入日志与接口响应
- **V3 更新记录**：
  - v3.0.0: 首个 V3 版本：定时采集 RackNerd 服务器电源状态与流量、硬盘、内存占用，提供紧凑双栏详情页与无边框自适应仪表板展示（支持状态呼吸动画与主动刷新），支持隐私模式掩码主机名与 IP，采集失败保留上一次成功快照。

</details>

</details>

<details>
<summary><b>🛠️ 系统工具、存储、备份与探索</b>（共 7 个插件，点击展开详情与更新日志）</summary>

<details>
<summary><img src="./icons/LocalPluginRepo.png" width="16" height="16" align="absmiddle" /> <b>本地插件仓库扩展</b> <code>LocalPluginRepo</code> — <code>v1.0.0</code> · <i>原生本地插件仓库扩展，上传安装、多仓管理、元数据编辑等实用功能</i></summary>

- **核心特点**：📦 支持 `.zip`（平铺 / 单层包裹 / 仓库切片）与单文件 `.py` 插件拖拽上传 · 🛡️ 零执行沙箱解压、AST 静态预检、`pyproject.toml` 依赖解析与 Vue 前端产物完整性拦截 · 🚀 100% 经宿主原生本地插件仓库流程落盘安装，完整保留事务回滚与容器更新自愈 · 🗂️ 多本地插件仓库目录登记、初始化、优先级排序、安全删除与热重载监听联动 · 📝 支持单插件元数据可视化与 `package.v3.json` 全量源码双模编辑及 AST 批量补全 · 🔍 SHA-256 目录树实时比对同步状态 · 📥 支持宿主已安装插件一键导入本地仓库及一键导出标准 Release / 纯产物 ZIP · ⭐ 独立多版本调试快照中心（支持备注、星标锁定、跨插件批量删除与原生一致性恢复） · 🎨 Vue 3 模块联邦现代化响应式工作台
- **V3 更新记录**：
  - v1.0.0: 全新重构（替代原 LocalPluginInstall）：基于 MoviePilot V3 原生本地插件仓库流程与 Vue 3 模块联邦全面重写；支持 .zip（平铺/单目录包裹/仓库切片）及单文件 .py 插件零执行沙箱 AST 预检、pyproject.toml 依赖解析与 Vue 联邦前端产物缺失拦截；新增多本地仓库登记/排序/安全删除与热重载目录监控联动、单插件元数据与 package.v3.json 全量双模编辑、SHA-256 目录树同步差异比对、宿主已装插件一键导入本地仓库与 Release ZIP 导出，以及支持自定义备注、星标锁定、跨插件批量删除和原生一致性恢复的多版本独立快照备份中心。

</details>

<details>
<summary><img src="./icons/LocalPluginInstall.png" width="16" height="16" align="absmiddle" /> <b>MoviePilot Tools 同步</b> <code>MoviePilotTools</code> — <code>v3.0.0</code> · <i>为 MoviePilot-Tools 扩展提供服务端文件同步、备份管理</i></summary>

- **核心特点**：📤 提供 upload / upload_chunk / download / download_chunk / list / delete / health 文件端点 · 💾 提供 backup/list、backup/download、backup/delete 备份快照端点，按用户分组解析 manifest.json · 📋 插件详情页内置备份管理页面：打开自动加载、按用户分组展示快照、查看文件清单（backup.mpt2 + manifest.json）、拟态确认删除弹窗、深色模式适配 · 🧲 支持直接提交磁力或种子文件到 MoviePilot 下载器（跳过媒体识别） · 📁 数据落盘插件数据目录，按用户隔离存放 · 🔒 Token / PIN / 密钥等敏感项由扩展本地加密，永不同步到本插件 · 🔐 使用登录 JWT（Authorization: Bearer），亦可回退 API Token
- **V3 更新记录**：
  - v3.0.0: 迁移至 V3：全部宿主导入改走稳定 SDK 与 V3 应用入口；备份管理详情页改为通过宿主注入的 window.MoviePilotAPI 调用接口，不再把 API 令牌内联进前端 JS，并对动态文本做 HTML 转义并支持插件分身实例路由；全部 11 个接口显式声明类型化 response_model，修复软链接或短路径数据目录下 /list 相对路径解析为空的问题，同时完整保留 MoviePilot-Tools 2.0 外部扩展协议兼容性。

  <details>
  <summary>查看 V1 / V2 历史归档记录（2 条）</summary>

  - v1.1.0: 新增备份管理：提供 backup/list、backup/download、backup/delete 端点，解析快照 manifest.json 并按用户分组返回；插件详情页新增备份管理页面，打开自动加载备份快照列表，支持查看文件清单、删除快照，内置拟态确认弹窗与深色模式适配。
  - v1.0.0: 初始版本：提供 upload/download/list/delete/health 文件端点，落盘插件数据目录，供 MoviePilot-Tools 扩展可选同步。

  </details>

</details>

<details>
<summary><img src="./icons/Lucky_B.png" width="16" height="16" align="absmiddle" /> <b>Lucky助手</b> <code>LuckyHelper</code> — <code>v3.0.0</code> · <i>定时备份Lucky配置文件</i></summary>

- **核心特点**：⏰ 支持定时自动备份 · 📁 智能备份文件管理 · 📨 备份状态实时通知 · ⚙️ 支持自定义备份周期 · 💾 新增本地备份开关，支持WebDAV备份
- **V3 更新记录**：
  - v3.0.0: 迁移至 V3：全部宿主导入改走稳定 SDK 入口，移除已淘汰的 pytz 与私有调度器，立即运行一次接入宿主调度 SDK；通知类型切换为 MessageType，表单固定使用 VCronField 并优化深色模式文字可读性；净化备份文件名防止路径越界并提供兜底时间戳命名，仅开启 WebDAV 备份时改用独立临时目录避免污染宿主工作目录。

  <details>
  <summary>查看 V1 / V2 历史归档记录（9 条）</summary>

  - v1.2.6: 移除开关前面的图标，优化界面显示，更新使用说明。
  - v1.2.5: 修复移动端UI显示异常。
  - v1.2.4: 新增本地备份开关，新增WebDAV备份设置，优化备份通知消息输出格式。(感谢M.Jinxi大佬提供WebDAV备份功能和美化方案)
  - v1.2.3: 新增定时框根据版本动态切换(V2版本使用VCronField组件,V1版本使用VTextField组件)。
  - v1.2.2: 调整消息类型为插件。
  - v1.2.1: 优化消息推送结构。
  - v1.2: 修复备份删除逻辑。
  - v1.1: 适配VCronField、修复显示异常。
  - v1.0: 初始版本。

  </details>

</details>

<details>
<summary><img src="./icons/sun-panel.png" width="16" height="16" align="absmiddle" /> <b>Sun-Panel助手</b> <code>SpanelHelper</code> — <code>v3.0.0</code> · <i>同步MP中已启用的站点到Sun-Panel指定分组</i></summary>

- **核心特点**：🔄 一键同步站点 · 📂 指定分组管理 · 🔗 支持站点链接跳转
- **V3 更新记录**：
  - v3.0.0: 迁移至 V3：全部宿主导入改走稳定 SDK 入口，站点查询改为按需临时 SiteOper；立即运行一次接入宿主调度 SDK，通知类型切换为 MessageType，表单固定使用 VCronField；加固图标压缩包解压路径越界防护（Zip-Slip）与站点加入时间/流量数据空值容错。

  <details>
  <summary>查看 V1 / V2 历史归档记录（3 条）</summary>

  - v1.2: 改用站点域名作为卡片唯一标识，新增卡片描述配置和同步排序，修复无效 API 调用。
  - v1.1: 新增自定义域名设置。
  - v1.0: 初始版本。

  </details>

</details>

<details>
<summary><img src="./icons/GuangyaDisk.png" width="16" height="16" align="absmiddle" /> <b>Vue-光鸭云盘储存</b> <code>GuangyaDisk</code> — <code>v3.1.1</code> · <i>使存储支持光鸭云盘</i></summary>

- **核心特点**：☁️ 支持光鸭云盘扫码登录与存储接入 · 📁 支持文件管理、整理与刮削场景使用 · 🔄 支持 Token 刷新与登录态维护 · 📱 优化页面交互与二维码登录体验 · 🧹 优化文件管理、删除与彻底删除流程 · 🛡️ 适配新版 MoviePilot 严格查询接口，避免媒体整理时误覆盖
- **V3 更新记录**：
  - v3.1.1: 修复目录条目数超过单页上限时后段条目不可见导致的媒体整理失败、按路径删除失败及目录重复创建（code:159）问题：目录列举、路径解析、上传确认与严格查询统一改为全量分页，并保留显式 0 基单页查询语义；新增严格分页列举 list_strict 与最新 V3 宿主 get_file_item_strict（FileItemQueryResult）适配，修复目标不存在时严格查询报错以及分页中途故障被误判为「文件不存在」或「空目录」的风险；并发创建同名目录返回 159 时自动回查复用已有目录；兼容前端文件管理器根目录 root 占位符，并改为按实例隔离与递归失效路径缓存。
  - v3.1.0: 补齐 V3 存储适配：新增 get_folder 能力，并把 storage_manage 与 get_folder 一并登记进插件模块声明（宿主只分派声明过的方法），存储设置页的光鸭云盘不再显示「未配置」，依赖目录复建的流程不再失败；list_files / any_files 未初始化时改返回 None，避免被宿主当成「目录确实为空」而误删；快照条目补齐 fileid，同大小同时间戳的替换文件可被识别；接口按 V3 响应合同改造：五个端点全部声明 response_model，配置读取返回业务模型，其余改用统一三段式 envelope 并把业务字段移入 data，扫码等待不再按业务失败处理（此前每轮轮询都会误报错误）；另补齐 get_render_mode 静态方法签名、复用宿主自身的 StorageQueryError、宿主进度回调缺失时降级而不影响插件加载。
  - v3.0.0: 迁移至 V3：全部宿主导入改走稳定 SDK 入口；get_file_item 改用严格查询以符合 V3 合同（宽松与严格两个入口共用该方法，静默返回空会被误判成文件不存在）；快照接口补齐 V3 模块合同要求的 previous_snapshot 参数，并去掉对插件类上并不存在的属性引用，目录监控快照不再恒为空；重复初始化、退出登录与停用时释放 HTTP 会话。

  <details>
  <summary>查看 V1 / V2 历史归档记录（7 条）</summary>

  - v1.1.2: 修复光鸭云盘作为「目标存储」时媒体整理报错。
  - v1.1.1: 优化设置页面样式。
  - v1.1.0: 优化文件管理、删除、彻底删除流程，提升整理刮削性能。
  - v1.0.3: 修复首次打开页面二维码扫码无反应的问题；修复登录成功后页面未切换到已登录状态的问题；修复宿主系统存储空间统计显示问题。
  - v1.0.2: 精简高频日志输出，保留初始化与 Token 刷新关键日志，减少宿主开启 DEBUG 时的日志噪音。
  - v1.0.1: 优化 token 刷新与登录态处理，修复二维码重复刷新问题，增强扫码轮询与状态请求并发保护并降低自动提示噪音。
  - v1.0.0: 初始版本，支持光鸭云盘扫码登录、文件管理、整理刮削等操作。

  </details>

</details>

<details>
<summary><img src="./icons/Photoview_A.png" width="16" height="16" align="absmiddle" /> <b>Vue-Zpic图床</b> <code>Zpic</code> — <code>v3.0.0</code> · <i>上传、阅览、管理 Zpic 图床</i></summary>

- **核心特点**：🔐 支持验证码登录与登录态管理 · 🖼️ 支持图片上传、分页浏览与批量删除 · 📚 支持相册列表获取、创建、编辑与删除 · ⚙️ 支持系统配置、存储域名与开放令牌配置
- **V3 更新记录**：
  - v3.0.0: 迁移至 V3：全部宿主导入改走稳定 SDK 入口，16 个接口全部显式声明 response_model，补齐 get_render_mode 静态签名；状态与登录响应移除明文登录令牌回传，支持部分配置更新时保留登录态并在重载与停用时释放 HTTP 会话；补全图片上传相册与压缩/水印/去重表单参数转发，修复未登录打开配置页时误触发错误提示的问题。

  <details>
  <summary>查看 V1 / V2 历史归档记录（2 条）</summary>

  - v1.0.1: 优化设置页面样式，增加注册访问链接。
  - v1.0.0: 初始版本，支持验证码登录、用户状态查看、相册管理与图片分页浏览。

  </details>

</details>

<details>
<summary><img src="./icons/ExploreServices.png" width="16" height="16" align="absmiddle" /> <b>探索服务聚合</b> <code>ExploreServices</code> — <code>v3.0.1</code> · <i>统一管理和配置所有探索数据源插件</i></summary>

- **核心特点**：📺 支持多个视频平台 · 🔄 自动更新内容 · 📱 移动端优化显示 · 🎯 精准资源推荐
- **V3 更新记录**：
  - v3.0.1: 补齐全部 7 个探索源接口的 response_model（Response[List[schemas.MediaInfo]]）并修正爱奇艺原先误绑领域 MediaInfo 的问题；探索结果统一构造校验过的 schemas.MediaInfo DTO，规范化字符串类型、年份、评分与非零媒体 ID，消除上游空值或类型抖动导致的响应校验异常；同步爱奇艺单集条目过滤、后台 Cookie 预热刷新并移除 depends 中的 page/count 防止切换频道 422；修复咪咕少儿性别/年龄筛选绑定与海报空值异常、B 站国创版权筛选参数及识别结果原地修改缓存对象问题。
  - v3.0.0: 迁移至 V3：腾讯视频、哔哩哔哩、CCTV、芒果TV、Bangumi 每日放送与咪咕视频改用 DDSRem-Dev 的 plugins.v3 实现，并新增聚合 LLL001a 的爱奇艺探索；媒体身份统一为 media_source 与原生 media_id，探索源登记与返回结果同源；数据源接口返回统一 Response 封套；各探索源配置与数据按模块前缀隔离，不再共用媒体身份缓存；探索源以普通模块挂载，事件、媒体识别与定时服务由聚合插件统一分派；腾讯视频、芒果TV 与爱奇艺筛选 UI 改为懒加载，避免插件初始化时串行请求；爱奇艺 Cookie 自动获取与定时刷新由宿主调度器执行。

  <details>
  <summary>查看 V1 / V2 历史归档记录（4 条）</summary>

  - v1.1: 同步适配@DDSRem大佬探索源插件的最新版本。
  - v1.0.2: 模块化处理，适配新插件加载机制。
  - v1.0.1: 修复咪咕视频封面图片加载错误。
  - v1.0: 初始版本。

  </details>

</details>

</details>

## 📖 使用与注意事项

- **安装与配置**：在 MoviePilot V3「插件市场」中添加本仓库地址后按需安装；启用前请先阅读插件配置页内的说明并按需设置代理或定时任务。
- **问题反馈**：本库插件均为个人维护，使用异常请先检查站点 Cookie / 网络连通性，仍无法解决欢迎提交 Issue 或 Pull Request。
- **开源许可**：本项目采用 MIT 许可证，详见 [LICENSE](LICENSE) 文件。

## 🗄️ 已废弃插件（不再维护 · 5）

| # | 插件名称 | 插件 ID | 归档版本 | 原功能简介 | 标签 |
|:---:|---|---|:---:|---|---|
| 25 | <img src="./icons/Vicomovs.png" width="18" height="18" align="absmiddle" /> ~~象岛传说竞技场~~ | ~~`VicomoVS`~~ | `v1.2.6` | 象岛传说竞技场，对战boss | 站点 |
| 26 | <img src="./icons/Medal.png" width="18" height="18" align="absmiddle" /> ~~勋章墙~~ | ~~`MedalWall`~~ | `v1.1` | 站点勋章购买提醒、统计、展示 | 站点 |
| 27 | <img src="./icons/Vicomofarm.png" width="18" height="18" align="absmiddle" /> ~~Vue-象岛农场~~ | ~~`VicomoFarm`~~ | `v1.3.0` | 监听象岛农场相关信息，我在PT学卖菜 | 站点 |
| 28 | <img src="./icons/magicfram.png" width="18" height="18" align="absmiddle" /> ~~Vue-好学农场~~ | ~~`MagicFram`~~ | `v1.0.5` | 支持一键收获、种植、养殖，定时自动化任务 | 站点 |
| 29 | <img src="./icons/LocalPluginInstall.png" width="18" height="18" align="absmiddle" /> ~~本地插件安装~~ | ~~`LocalPluginInstall`~~ | `v3.1.0` | 上传本地 ZIP 插件包进行安装（已由 `LocalPluginRepo` 重构替代） | 工具 |

<details>
<summary>📜 查看已废弃插件历史归档说明（共 5 个）</summary>

<details>
<summary><img src="./icons/Vicomovs.png" width="16" height="16" align="absmiddle" /> <del>象岛传说竞技场 (VicomoVS)</del> — <code>v1.2.6</code> · 已废弃 · <i>象岛传说竞技场，对战boss</i></summary>

- **核心特点**：🎯 对战次数统计 · 📜 历史记录追踪 · 📤 优化的消息输出 · 🤖 自动对战功能 · 🔄 失败重试机制 · ⚙️ 代理启用开关
- **历史更新记录**：
  - v1.2.6: 修复对战问题，优化网络连接、对战结果提取方法。
  - v1.2.4: 修复对战失败问题，优化失败重试。
  - v1.2.3: 新增使用站点Cookie开关，新增对战失败达重试上限后执行定时重试失败场次，将在2小时后重试失败场次(未测试)。
  - v1.2.2: 优化对战逻辑。
  - v1.2.1: 优化对战次数判断，修复历史记录显示。
  - v1.2: 新增代理启用开关，新增失败重试机制，优化场次计数逻辑，移除数据页面图表。
  - v1.1: 修复历史记录页面显示，新增角色池判断、对战次数判断，优化消息输出格式。
  - v1.0: 初始版本。

</details>

<details>
<summary><img src="./icons/Medal.png" width="16" height="16" align="absmiddle" /> <del>勋章墙 (MedalWall)</del> — <code>v1.1</code> · 已废弃 · <i>站点勋章购买提醒、统计、展示</i></summary>

- **核心特点**：🔔 勋章购买提醒 · 📊 勋章统计展示 · ⏰ 定时任务自动执行 · 🔄 支持多站点管理
- **历史更新记录**：
  - v1.1: 新增适配多个站点，优化消息推送结构

</details>

<details>
<summary><img src="./icons/Vicomofarm.png" width="16" height="16" align="absmiddle" /> <del>Vue-象岛农场 (VicomoFarm)</del> — <code>v1.3.0</code> · 已废弃 · <i>监听象岛农场相关信息，我在PT学卖菜</i></summary>

- **核心特点**：🌱 农场信息监控 · 📊 数据统计分析 · ⏰ 定时任务执行 · 🔄 自动操作功能
- **历史更新记录**：
  - v1.3.0: 修复移动端自动交易设置中的开关显示问题。
  - v1.2.9: 新增到期出售功能，优化代码。
  - v1.2.7: 修复定时任务重复执行问题，适配进货、出售弹窗深色主题。
  - v1.2.6: 适配深色主题、优化页面UI显示。
  - v1.2.5: 新增出售盈利百分比阈值、优化页面UI显示。
  - v1.2.4: 修复进货、出售浮点计算问题。
  - v1.2.2: 优化进货、出售功能，增加空值检查。
  - v1.2.1: 新增自动进货、出售功能(待测试)、优化页面UI显示。
  - v1.2: 修复说明获取显示，优化进货、出售弹窗显示。
  - v1.1: 修复农场信息数据显示异常、修复了数据刷新问题、修复下次执行时间显示调度器未运行，优化页面显示、弹窗显示。
  - v1.0: 初始版本。

</details>

<details>
<summary><img src="./icons/magicfram.png" width="16" height="16" align="absmiddle" /> <del>Vue-好学农场 (MagicFram)</del> — <code>v1.0.5</code> · 已废弃 · <i>支持一键收获、种植、养殖，定时自动化任务</i></summary>

- **核心特点**：🌱 农场信息监控 · 📊 数据统计分析 · ⏰ 定时任务执行 · 🔄 自动操作功能
- **历史更新记录**：
  - v1.0.5: 修复 MoviePilot 重启或更新后计划任务可能停止的问题。
  - v1.0.4: 新增自动出售盈利百分比区间设置，优化一键出售盈亏显示。
  - v1.0.3: 统一任务通知格式，支持自动出售成功/失败/未盈利跳过明细展示。
  - v1.0.2: 优化仓库排序方法、添加分页阅览。
  - v1.0.1: 优化页面UI显示。
  - v1.0.0: 初始版本。

</details>

<details>
<summary><img src="./icons/LocalPluginInstall.png" width="16" height="16" align="absmiddle" /> <del>本地插件安装 (LocalPluginInstall)</del> — <code>v3.1.0</code> · 已废弃 · <i>上传本地 ZIP 插件包进行安装（已由 LocalPluginRepo 本地插件仓库扩展替代）</i></summary>

- **归档说明**：该插件系 V1/V2 时期产物，已由面向 MoviePilot V3 原生本地插件仓库网关与 Vue 3 模块联邦全新重构的 **本地插件仓库扩展（`LocalPluginRepo`）** 正式替代；`plugins/localplugininstall` 仅作 V1/V2 历史存档保留。
- **历史更新记录**：
  - v3.1.0: 新增「本地插件仓库路径」配置项，支持写入本地插件仓库索引并交由宿主安装网关完成安装。
  - v3.0.0: 迁移至 V3 基础兼容版本。
  - v1.4.2: 修复 MoviePilot 容器更新或重构后本地插件未保留的问题。
  - v1.4.1: 限制本地 ZIP 插件包上传大小为 20 MB。
  - v1.4.0: 新增从备份恢复安装与备份删除功能。
  - v1.3.0: 新增 ZIP 备份与备份保留份数设置，支持 Vue 联邦插件 ZIP 结构安装。
  - v1.2: 新增智能依赖处理功能。
  - v1.1: 优化插件性能，新增插件安装前备份旧插件设置。
  - v1.0: 初始版本。

</details>

</details>

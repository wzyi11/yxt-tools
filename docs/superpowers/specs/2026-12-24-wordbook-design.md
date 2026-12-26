# 阅星曈「生词本」InkApp 设计文档

日期：2026-12-24　状态：待批准（批准前不写产品代码）

## 1. 意图与为什么

用户要在阅星曈 X4 Pro（XTOS Licorice 固件，480×800 黑白墨水屏、触屏 + 侧键）上拥有一个自己的
**英语生词本小工具**：查一个英语单词，看到**音标 + 中文释义 + 双语例句**；查过的词自动
记到**当天的日期**下，之后可以按日期回看。核心要求：

- **内嵌一本离线英汉词典**（常用 2–3 万词），没网也能即查即得。
- **联网作为增强**：有网时补充/获取例句与更完整释义，也能查离线词典没收的词。
- 用户**不会实时在线**，设备大多是离线状态；网随时可能通/断。
- **不接欧路开放平台、不做账号云同步**（用户明确拒绝）。所有数据只存在设备本地。
- 用户选定的在线词源方案：**有道 + 欧路网页版两个都配，一个失败换另一个**。

## 2. 目标 / 非目标 / 反目标

**目标（MVP）**
1. 查词页：输入英语单词 → 立即显示离线词典结果（单词、音标、中文释义）。
2. 有网时自动向在线词源取例句（以及必要时的释义），结果存入该词的本地记录。
3. 每次查过的词自动加入当天日期下的生词本；同词重复查不重复、只加次数。
4. 生词本页按日期倒序分组浏览；可点进详情、可删除。
5. 离线时产生的「待补全」（缺例句/离线没收录的词）记录在本地，之后有网时自动或手动补全。
6. 电脑模拟器（harness）可测试；真机上可安装运行。

**非目标（本版不做）**
- 欧路/有道账号登录、生词本云端同步、欧路 OpenAPI（不调用 `api.frdic.com`）。
- 发音/朗读（设备无音频输出）。
- 复习/背诵算法（间隔重复、卡片、测验）、词根词缀、导出。
- 多语言（仅英→中）；不处理音标以外的语法变形表（变形词不在离线词典时走在线查询）。

**反目标（即使实现也不接受）**
- 查一次词就必须等网络才显示内容。
- 静默失败：界面必须明确显示「离线/在线来源/待补全/失败」等状态。
- 数据写到设备 sandbox 之外或依赖 `F:\dictionaries`（沙箱外读不到）。

## 3. 约束（已核实，来自 `XteinkStuff/docs/device-notes.md` 等）

- 平台：X4 Pro，Lua 5.5，入口 `on_load(ctx)` / `on_draw(ctx, gg)` / `on_input(ctx, ev)` / `on_leave()`；
  `ctx` 和 `kit`（gamekit）是全局；`ctx.*` 一律冒号调用。
- 代码段（`build/index.lua`）≤ **512 KB**；**数据段**（`app/data/*.txt|tsv|csv`）文件数 1..128、
  每个文件**已知能打开的都 < 45 KB**（1.2 MB 单文件在真机上读失败）→ 必须切块并传 `max_bytes`。
  安装包 > 34 MB 被拒绝。
- 数据文件读 API：`ctx.data` / `ctx.package` 有 `exists / open_text / read / read_text / size`；
  定长记录文件可用 `r:seek(record * stride)`；`banks.tsv` 自动生成（`name\t行数\tstride\tlabel`）。
- `ctx.storage` 沙箱 = 设备的 `XTApps/<app_id>/files/`：`write/read/exists/size/remove/list/usage`，
  纯文件名（无 `/` 无空格），配额 128 MB / 512 文件；升级保留，卸载删除。
- 联网：manifest `"permissions": ["net"]`；`ctx.net:request({url, method='GET'|'POST', headers, body,
  timeout_ms}, function(ctx, resp) end)`，仅 GET/POST，支持 HTTPS；首次 Wi-Fi 唤醒 7–8 秒，之后 HTTPS ~1.4 秒；
  `ctx.net:keep_wifi(ms)`（毫秒；用完 `keep_wifi(1)`）；`ctx.url` 可做 URL 编码。
- 时间：`ctx.clock:now()` 返回含 `epoch_sec` / `local_sec` 等字段的表（取本地日期）。
- 输入：`ctx.input:text({title, text}, fn)` 全屏键盘；`ctx.dialog:confirm({title, text}, fn)`；
  `ctx.dialog:toast(s)`；`ctx.after(ms, fn)` 定时器；刷新用 `ctx:invalidate()`（gamekit `kit.refresh()`）。
- 屏幕 480×800 黑白；字体 `ctx.fonts.small/medium/large`（行高 20/24/30）；
  每帧绘制指令 < ~1000；一次点击预算 ≤ ~150,000 Lua steps；Lua 堆约 1 MB；无 `collectgarbage`（用 `ctx.gc`）。
- 开发环境：`E:\xteink\ToolBcs\.venv\Scripts\python.exe`（Python 3.12 + lupa 2.9 + cryptography/pillow/numpy），
  工具链在 `E:\xteink\ToolBcs\XteinkStuff`（稀疏克隆：template/tools/docs/vendor/assets/examples）。
- 词典源数据：`E:\xteink\ToolBcs\data-src\ecdict.csv`（ECDICT，MIT，770,611 行，66 MB，不入 git）。

## 4. 方案对比与决定

### 4.1 离线/在线组合
| 方案 | 说明 | 结论 |
|---|---|---|
| **A 离线为主 + 在线增强（选定）** | 内嵌 ECDICT 精选词库；有网取例句/补充释义 | 用户选了 A |
| B 纯在线 | 全部靠在线接口 | 否：没网查不了，接口挂了全挂 |
| C 纯离线 | 只内嵌词典 | 否：没有例句，不满足要求 |

### 4.2 在线词源
- **选定：有道 jsonapi 首选，欧路网页版备用，一个失败换另一个。**
  - 有道：`GET https://dict.youdao.com/jsonapi?q=<word>`（实测 0.2s，50–80 KB JSON）：
    - 音标：`ec.word[0].usphone` / `ukphone`
    - 中文释义：`ec.word[0].tr[i].tr[0].l.i`
    - 双语例句：`blng_sents_part.sentence-pair[]` 的 `sentence-eng`（去 `<b>` 标签）与 `sentence-translation`
    - 简单词（如 hello）可能没有例句（列表为空）→ 视为「已查询、无例句」，不是失败。
  - 欧路网页：`GET https://dict.eudic.net/dicts/en/<urlencoded word>`（实测 200，~40 KB HTML，匿名无登录）：
    - 含音标（英/美）与中文释义；**不含**例句（例句 tab 用服务端 pagestatus 令牌，不可直接请求）。
    - 定位为兜底：有道失败时补「音标 + 中文释义」；例句仍留待补全。
  - 都不稳定/非官方：必须带 timeout、保留上次成功内容、失败不改坏已有数据。
- 拒绝：欧路 OpenAPI 生词本推送（用户明确不用）；不存储用户给的任何欧路授权码。

### 4.3 被拒绝/淘汰的其它做法
- 直接读设备 `F:\dictionaries\wikdict-*`：app 沙箱读不到该目录，且它是英→加泰词典，与需求不符。
- 单文件大词库：真机对大数据文件有失败先例（1.2 MB），改为分块。

## 5. 设计

### 5.1 目录结构（仓库 `E:\xteink\ToolBcs\yxt-tools`，git 初始化，以后推 GitHub）

```
yxt-tools/
├─ README.md                项目说明、依赖、构建命令、数据来源与许可证（ECDICT MIT、touch-licorice-apps MIT）
├─ docs/superpowers/specs/2026-12-24-wordbook-design.md
├─ apps/wordbook/
│   ├─ app/
│   │   ├─ manifest.json    app_id "wordbook", display_name "生词本", version, api "2.26", permissions ["net"]
│   │   │                   （注意 build_app.py 生成包文件名时会去掉非 ASCII 字符，产出为 `wordbook <ver>.xtapp`，设备上显示名仍是 manifest 里的中文；这是预期行为）
│   │   ├─ icon.png         96×96 1-bit（按 docs/icon-style.md）
│   │   └─ src/
│   │       ├─ main.lua     状态机 + 各页面绘制 + 输入处理（on_load/on_draw/on_input/on_leave）
│   │       ├─ dict.lua     离线词典查询（读 ctx.data 分块 + 二分）
│   │       ├─ vocab.lua    生词本存储（按月文件读写、去重、状态）
│   │       ├─ online.lua   有道/欧路请求、解析、回退、队列补全
│   │       ├─ json.lua     极简 JSON 解码器（只给有道响应用）
│   │       └─ ui.lua       共用绘制辅助（行、按钮、分页、状态条）
│   ├─ prebuild.py          由 build_app.py 自动调用（参数是 build 目录）：ecd子集 → build/data/dict-XXX.txt + build/src/dict_index.lua
│   └─ tests/               harness 测试脚本 + 预存 JSON/HTML 样本（有 道/欧路 测试夹具）
└─ tools/                   可选：环境自检/批量截图脚本（不留外部大文件）
```

- 大文件 `ecdict.csv` 留在 `E:\xteink\ToolBcs\data-src\`，**不进仓库**；`prebuild.py` 按以下顺序找：
  环境变量 `ECDICT_CSV` → `apps/wordbook/ecdict.csv` → 相对路径 `../../../data-src/ecdict.csv`。
- 生成缓存：`apps/wordbook/.cache/`（可 gitignore），若 ecdict.csv 时间戳/大小不变则直接复用上次生成的
  `dict-*.txt` 与 `dict_index.lua`（复制进 build），否则重新生成。
- 注意 `build_app.py` 每次重新复制 `app/` → `build/` 并重新跑 `prebuild.py`；所以生成物总是写进 `build/`。

### 5.2 离线词典数据（`prebuild.py` 生成）

**选词规则（从 ecdict.csv 790k 行筛出约 29.5k）**
- `word`：全小写、纯字母（a-z）、长度 ≤ 20（剔除带空格/连字符/大写/变形的词条）。
- `phonetic` 非空，`translation` 非空。
- 常用词条件：`collins > 0` 或 `oxford == "1"` 或 `tag` 非空（zk/gk/cet4/cet6/ky/toefl/ielts/gre）或
  (`0 < frq <= 60000` 且 `bnc > 0`)。
- 结果约 29,529 词（实测统计）。若超出分块容量，按 `(collins desc, oxford desc, bnc/frq 升序)` 截断到容量上限。

**记录格式（定长 160 字节 + 换行 = stride 161）**
- 每行恰好 160 字节 UTF-8：`word \t phonetic \t translation`，后面用空格补到 160；
  `translation` 里原 ECDICT 的换行替换为 ` / `；所有字段去除 `\t\r\n`。
- `phonetic` ≤ 24 字节，`translation` ≤ 100 字节（按 UTF-8 字符边界截断，超长时末尾放 `…`；实测 96.6% 词条 ≤ 160 字节，剩余 3.4% 截断释义）。
- 字段总长 > 160 时再次截断释义；不足补空格。空行/超长行会让 xtpack 丢行，prebuild 必须断言每行 160 字节。
- 词条按 `word` 的字节序升序排列（Lua 字符串比较即可）。

**分块**
- 每块 240 条记录：240 × 161 = 38,640 字节 < 40 KB（< 45 KB 安全线）。29,529 词 → 124 个文件
  `data/dict-001.txt … dict-124.txt`（文件数 ≤ 128 限制，含 xtpack 自动加的 `banks.tsv` 共 125 个）。
- `build/src/dict_index.lua` 由 prebuild 生成：一个按块有序的表 `{ {file="dict-001.txt", first="a", last="buzz"}, ... }`（约 124 项、~5 KB 代码）；注释标明来源与生成时间。

**查询算法（`dict.lua`）**
1. 规范化输入：去首尾空白、转小写；不合法（空/含非 a-z 字符）→ 不查离线（交给在线或提示）。
2. 在 `dict_index` 上按 `last` 二分找到目标块（`word <= last` 的第一个块）。
3. 打开块：`ctx.data:open_text(file, {max_bytes = 45000})`（字段名/参数按真机 API 确认；参考 Rim Runner 0.18.1
   的回退模式：先 seek 再扫描再 `read_text`，失败时把原因显示在页面上而不是静默）。读整块 38 KB 文本，按 `\n` 切行
   （240 行进内存可接受，用完即弃）。
4. 在块内按行首 `word\t` 匹配（块内线性或二分，240 行线性即可，注意 Lua 5.5 循环变量是常量）。
5. 命中 → 解析出 `{word, phonetic, translation}`；未命中 → 返回 nil（走在线）。

**UI 显示音标**：ECDICT 的 phonetic 不带斜杠，显示时包上 `/…/`。

### 5.3 生词本存储（`vocab.lua`）

- 沙箱按月一个文件：`vYYYYMM.txt`（如 `v202612.txt`），首次查词的本地日期决定所在月文件。
  每个文件是小 TSV（每词一行、字段以 `\t` 分隔；任何字段内的 `\t\r\n` 在写入前替换为空格）：
  ```
  word  date  phonetic  translation  state  times  examples
  ```
  - `date`：首次查词日期 `YYYY-MM-DD`（`ctx.clock:now().local_sec` 按本地时区格式化；手写日期换算，不依赖 os.date 是否可用）
  - `phonetic`：**单个音标**（不做英/美双音标）。离线词典的 phonetic 先写入；在线拿到音标（有道优先取 usphone，无则 ukphone）则更新。
  - `state`：
    - `ok`：释义齐全，例句已查（或确认无例句）
    - `need_ex`：有释义、缺例句待补
    - `need_lookup`：离线词典未收录、尚未在线查到
    - `ex_fail`：最近一次联网补全失败，下次重试
    - `notfound`：两源均正常响应但确认无此词（终态，不再重试、不进补全队列）
  - `times`：累计查询次数
  - `examples`：0–3 条，`EN >> ZH` 用 ` || ` 连接（EN 内去标签、截断 120 字符；ZH 截断 60 字符）
- **汇总文件 `meta.txt`**（派生数据，每次写月度文件时一并重写；不存在时由各月度文件重算）：`total=<所有词数>` 和 `pending=<待补全词数>`（state ∈ need_ex / need_lookup / ex_fail）。
  生词本页「共 N」与设置页的 pending 都读它，避免每次点击扫全部月份；「全部补全」真正运行时才按需遍历各月文件。
- **写**：读当前月文件（不存在当作空）→ 改内存表 → `ctx.storage:write(file, 全文)` 整文件写回 → 同步重写 `meta.txt`。
- **去重/查找**：先读当前月；未找到则按文件名倒序遍历其它月份文件直到找到该词。
  找到 → `times+1`，不重复添加；日期保持首次日期。
- **删除**：详情页「删除」→ `ctx.dialog:confirm` → 从所属月文件移除该行并写回。
- **列表**：生词本页从最新月份开始，逐月解析成 `{date → [entries]}`，按日期倒序、日期内按添加/字典序排列；分页显示（每页 ≤ 10 行）。
- 内存纪律：一次只解析当前需要的一两个月份文件；不把全部生词常驻内存。单文件超过 ~50 KB 时（约 100+ 词带例句）
  注意读取/解析开销（可用 `ctx.storage:read` 后及时释放）。

### 5.4 查词流程（核心流程，`main.lua` + `vocab.lua` + `online.lua`）

1. 查词页点「查词」按钮或输入框 → `ctx.input:text({title='查单词', text=''}, fn)` 拿到输入。
   规范化：去首尾空白、连续空白压成一个空格、转小写。**合法输入** = 长度 1..32、仅含 `a-z`、空格、`-`、`'`；
   不合法（空、含数字/中文/其它符号）→ `ctx.dialog:toast('请输入英文单词')`，**不记录生词、不联网**。
   含空格/连字符的短语合法：离线词典通常查不到，走在线查询并正常记入生词本。
2. 查离线词典（`dict.lua`，仅纯字母词）：
   - 命中：**立刻**进入结果页显示单词、音标、中文释义；同时（步骤 4）触发联网补全。
     生词本落库：新词 → `state = need_ex`；已存在 → `times+1` 并保留原日期与内容。
   - 未命中：进入结果页显示「离线词典未收录」，生词本写入 `state = need_lookup`（translation 空）；在线查询成功则补全并更新 → `ok`。
3. 进入结果页后立刻 `ctx:invalidate()` 出图（不等网）。
4. 联网补全（若需要）：
   - 先 `ctx.net:keep_wifi(5*60*1000)`。
   - 有道：`GET https://dict.youdao.com/jsonapi?q=<urlencode(word)>`，`timeout_ms = 12000`（首次唤醒留余量），
     用 `ctx.after` 兜底超时（例如 15 秒）并在回调里忽略过期响应（用请求序号）。
   - 解析成功且有释义/例句 → 写回生词本：音标（优先 usphone，无则 ukphone）、释义有则更新（在线释义为空时保留离线）；例句存 0–3 条；
     `state = ok`（即便 0 条例句，也算已查询）。
   - 有道失败（HTTP 非 200 / 超时 / 解析失败）→ 欧路网页：`GET https://dict.eudic.net/dicts/en/<urlencode(word)>`，
     解析音标 + 中文释义（用已存样本夹具核对）；成功则补释义/音标、例句保持待补 → `state = need_ex`（原本 need_lookup 也可）。
   - 两源都**正常响应但都没有该词**（有道 200 无可用释义且欧路 200 明确无词条/404）→ `state = notfound`（终态，不重试、不进队列）。
   - 两源都失败（超时/网络错/5xx/解析异常）→ `state = ex_fail`（已有释义）或保持 `need_lookup`（无释义）。
   - 完成后刷新结果页状态条；`on_leave` 时 `ctx.net:keep_wifi(1)`。
5. 结果页按钮：
   - 「补全例句 / 重试联网」（仅当 state 为 `need_ex`、`ex_fail`、`need_lookup` 时显示）→ 手动再跑步骤 4。
   - 「删除」→ 确认后删除并回上一页。
   - 返回（侧键 / 返回按钮）：回到进入前页面（查词页或生词本页）。

**待补全队列与用户操作的仲裁（`online.lua` 的请求调度）**
- 「待补全」= state ∈ {`need_ex`, `need_lookup`, `ex_fail`} 的词（`notfound` 不在队列中）。
- **同一时刻只有一个在途请求**，由请求序号 `seq` 标识；回调先比对 `seq`，过期一律忽略。
- **启动自动队列**：`on_load` 读 `meta.txt`；若 `pending > 0`，启动后台队列：从最新月份起按日期倒序、每批最多 **5 个**，
  串行逐条补全（每条超时 12–15 秒）。
  - **遇到第一个失败（两源都失败）立即停止本次会话的自动队列**（大概率是没网），不继续空耗电。
  - 成功/确认无词就继续下一个，直到 5 个或队列空。`on_leave` 时停止队列并清理定时器。
  - 进度显示在设置页（如「补全中 2/5 …」）。
- **手动操作抢占**：用户主动发起查词、在详情页点「补全例句」、点「全部补全」时，若有后台队列在途：
  取消当前后台请求（`seq` 自增使回调失效）并**暂停自动队列**，立即处理用户这一条请求；
  该请求完成后回到它原本所在的页面；自动队列**不再自动恢复**（下次启动再说）。
- 打开一个待补全词的详情页**不会**自动发请求（除非它是从查词流程新查的）；详情页只显示当前状态，由用户点「补全例句」或后台队列处理。
  若后台队列当前正在处理该词，详情页状态条显示「补全中…」。
- **手动「全部补全」**（设置页按钮）：不受每次 5 个的上限限制，按顺序处理当前所有待补全词；
  遇到第一个两源都失败即停止并 toast「联网失败，已停止」；成功/确认无词则继续直到全部完成或用户离开页面；同样可被下次用户操作抢占。
- 任何补全失败不会破坏离线数据；失败词保持原 state。

### 5.5 页面与布局（480×800，黑白）

**A. 查词页（首页）**
```
┌──────────────────────────────┐
│ 生词本                   ⚙  │  ← 顶栏：标题 + 设置按钮（右上）
│ ┌──────────────────────────┐ │
│ │  🔍 输入单词查词          │ │  ← 大按钮/输入框（整行可点，高度 ≥ 80）→ ctx.input:text
│ └──────────────────────────┘ │
│ 今日生词（12月24日）· 3 个    │  ← 小标题；无则显示「今天还没有查过词」
│  abandon    放弃；抛弃        │  ← 每行：单词(medium) + 释义首段(small，截断)
│  ephemeral  短暂的           │
│  ...（最多显示 8 行）         │
│                              │
│ [ 全部生词本 ]               │  ← 底栏大按钮（待补全的标记显示在生词本列表里）
└──────────────────────────────┘
```
- 点今日生词某行 → 结果/详情页（不联网，除非该词待补全）。
- 加 `pcall` 包裹绘制与输入，错误文本画在屏幕底部（模板做法）。

**B. 结果/详情页**
```
┌──────────────────────────────┐
│ ←  abandon                   │  ← 返回 + 单词（大）
│ /əˈbændən/                   │  ← 单个音标（缺失则跳过）
│ ──────────────────────────── │
│ v. 放弃；抛弃；离弃；遗弃      │  ← 中文释义（按 \n 分行，最多显示 6 行）
│ n. 放任；放纵                 │
│ ── 例句 ────────────────────  │
│ 1. The storm got worse and    │
│    worse. Finally, I was ...  │
│    风暴越来越猛……             │
│ 2. ...                        │
│ ────────────────────────────  │
│ 例句：有道 / 待补全 / 无例句    │  ← 状态条（按 state 与 examples 推导，不存 source 字段）
│ 已加入 12月24日 生词本 · 第2次  │
│ [ 补全例句 ]        [ 删除 ]  │  ← 按钮按状态显示；底部固定
└──────────────────────────────┘
```
- 例句区无内容时：`待补全（未联网）` 或 `已查询，无匹配例句`（state=ok 且 0 条）。
- **不做滚动/分页**：释义最多显示 6 行、例句最多 3 条并各自截断到版面内（完整数据仍在本地记录里）。理由：省代码、省刷新、降低真机风险。

**C. 生词本页**
```
┌──────────────────────────────┐
│ ← 全部生词本          共 37  │
│ ── 2026-12-24 · 3 个 ──      │  ← 日期分组标题
│  abandon        放弃          │
│  ephemeral      短暂  待补    │  ← 待补全的词行尾显示小标记「待补」/「待查」/「失败」
│  ubiquitous     无处不在的    │
│ ── 2026-12-23 · 2 个 ──      │
│  ...                          │
│ [ 上一页 ]   1/4   [ 下一页 ] │
└──────────────────────────────┘
```
- 点词条 → 结果/详情页（不自动联网）。
- 分页：每页 10 个词（含日期标题行），按日期倒序；「共 N」读 `meta.txt`。

**D. 设置页**
- 显示：版本、存储用量（`ctx.storage:usage()` 或统计月度文件大小）、`meta.txt` 里的 total / pending、同步进度「补全中 2/5 …」（有队列时）。
- 按钮：「全部补全」（处理当前所有待补全词，遇首个两源失败即停）、「清空全部生词本（需确认，二次确认）」、返回。
- 显示「在线词源：有道 → 欧路（备用）」「不接欧路账号」即可（无需可配置项）。

### 5.6 联网解析细节

**有道 JSON（`json.lua` + `online.lua`）**
- 自带小型 JSON 解码器（递归下降，支持对象/数组/字符串转义 `\uXXXX`/数字/布尔/null）；`ctx.json` 不用于此。
- 提取：
  - `ec.word[0].usphone`、`ukphone`（可能缺失；只取一个：usphone 优先，无则 ukphone）
  - `ec.word[0].tr[i].tr[0].l.i`（数组，按 `\n` 拼释义；一般每项如 `v. 放弃；…`）
  - `blng_sents_part["sentence-pair"]` 数组：`sentence-eng` 去 `<b>`/`</b>`，和 `sentence-translation`；取前 3 条。
  - 只保留原文需要的字段，解析完丢弃整棵 JSON 表。
- 响应校验：`resp.status == 200`（或 `resp.code`）；非 200/空 body 视为失败。
- 兜底解析：若上面对 `ec` 取不到，则尝试其它已知字段结构（如 `simple`/`expand_ec`）可在实现时按夹具确认；取不到即失败。
- 测试夹具：把几个词（abandon/hello/普通 CET4 词/生僻短语）的完整 JSON 存进 `tests/fixtures/youdao_*.json`，供离线单元测试；运行时不得依赖夹具。

**欧路 HTML（`online.lua`）**
- 从页面提取音标（英/美 `/'bændən/` 形式）与中文释义行（页面 `class="exp"`/`expDiv`/`explain_wrap` 内的中文行；用夹具 HTML 校准模式，注意 HTML 去标签与实体 `&amp;` 等）。
- 取不到释义则视为失败。
- 夹具：`tests/fixtures/eudic_*.html`。

**请求与重试规则汇总**
| 情况 | 行为 |
|---|---|
| 有道成功且有释义 | 更新释义/音标/例句，`state=ok` |
| 有道成功、0 例句 | `state=ok`，例句区显示「已查询，无匹配例句」 |
| 有道失败 → 欧路成功 | 更新释义/音标（例句不动），`state=need_ex`（若已有释义）|
| 有道+欧路都失败 | `state=ex_fail`（已有释义）或 `need_lookup`（无释义）；状态条「联网失败」|
| 首次 Wi-Fi 唤醒慢 | timeout 12s + 自身 timer 15s；单次失败不算永久失败 |

- 同一时刻只允许一个在途请求（请求序号防过期回调）。
- 不做并发、不批量并发；队列串行。

### 5.7 日期与时间
- `ctx.clock:now()` 的 `local_sec`（或 `epoch_sec`）在设备本地时区下的 `YYYY-MM-DD`。
- 实现一个小函数 `ts_to_local(sec)`（Lua 手写，考虑闰年）格式化为日期与 `YYYYMM`，供月文件命名与分组；在没有 os.date 的环境也可用。测试中注入固定时间。

### 5.8 性能与资源预算（对照设备能力，已按“宁小勿大”裁剪）

| 设备能力 | 本设计用量 | 余量 |
|---|---|---|
| 代码段 ≤ 512 KB | 预计 25–60 KB（含 gamekit ~10 KB；1 个 JSON 解码器 + 4 个页面 + 2 个在线解析器） | 很大 |
| 数据段单文件 < 45 KB、≤ 128 文件 | 124 块 × 38.6 KB + banks.tsv | 接近满但合规；若实测大包安装有问题，可减到 ~2 万词（84 块） |
| 安装包 ≤ ~34 MB | 约 4 MB | 很大 |
| 每帧绘制 ≤ ~1000 指令 | 列表/详情 30–120 条指令，不做滚动动画 | 很大 |
| 单次点击 ≤ ~150k Lua steps | 查词 = 读 1 块 38 KB + 扫 240 行；翻页 = 解析 1 个月文件（通常 < 50 KB） | 中；用 `h.cost` 量并压到 < 150k |
| Lua 堆约 1 MB | 块文本 38 KB + 请求响应 ≤ 80 KB（解析后即弃）+ 当前月文件；不常驻多月份、不存整本词库 | 中；JSON/HTML 用后置 nil 让 `ctx.gc` 回收 |
| 存储 ≥ 512 文件 | 每月 1 个文件（12 年才 144 个） | 很大 |
| 平台 API | 只用：ctx.data:open_text/read_text、ctx.storage、ctx.net、ctx.clock、ctx.input:text、ctx.dialog、ctx.after、ctx.url（不用 ctx.json、不用图片/图层） | — |

**为控制范围做的裁剪（相对初稿）**
- 音标只存**一个**（不做英/美双音标）；生词记录不存 source/tries 字段（状态条由 state + examples 推导）。
- 详情页**不分页不滚动**，释义/例句截断在版面内（完整内容仍存在本地记录里）。
- 不设独立「待补全」页面：待补状态以行尾小标记显示在生词本列表；重试入口只有结果页「补全例句」和设置页「全部补全」。
- 不做：发音、滚动动画、搜索筛选、导出、复习算法、分类标签、云同步。
- 联网请求串行、单在途；启动自动补全每次最多 5 词且遇首个失败即停。

**运行时预算（测试断言）**
- 每帧绘制指令 ≤ 1000；`h.cost` 关键点击 ≤ 150k steps；
- 词典数据总 ≈ 3.8 MB，代码 ≤ 512 KB；
- 内存：块文本 ~38 KB、JSON 响应 ≤ 80 KB、当前月生词文件通常 < 50 KB；`ctx.gc` 可选。
- 真机风险集中在 3 处：① 数据段 124 个文件能否安装/打开；② 有道/欧路接口解析；③ 音标字符在设备字体的显示。都有离线兜底与屏幕可见的状态提示。

### 5.9 测试（PC harness）

- 扩展 fake：`tests/harness_ext.py` 在 `harness.CTX` 末尾追加 `ctx.data`（读 `build/data/` 真实文件模拟 open_text/seek/read_text）、
  `ctx.net`（可配置的假响应/延迟/失败）、`ctx.input.text`（直接回填指定文本）、`ctx.dialog`、`ctx.clock.now`（固定时间）、
  `ctx.url`（URL 编码）、`ctx.after` 手动触发。不得改 `XteinkStuff` 原文件。
- 单元/逻辑测试：
  - `dict.lua`：命中（边界词 first/last）、未命中、非法输入、每块行宽 160 字节、块数 ≤ 124。
  - `json.lua`：解析 fixture 并提取音标/释义/例句（含 `<b>` 去除、转义字符）。
  - `online.lua`：有道成功 / 有道失败+欧路成功 / 都失败 / 0 例句；用 fixture 走假网络。
  - `vocab.lua`：新词写入、重复查 +times 不重复、跨月查找、删除、状态迁移、时间戳→日期。
  - UI：渲染 4 个页面 + 有数据/空数据/长文本，断言绘制数 < 1000、无文本越界（用 fake 字宽检查）。
  - 点击 fuzzer：随机点击/返回 2000+ 步，不允许 Lua 错误或屏幕出现 `ERR`。
  - `h.cost`：关键点击（查词、翻页、打开详情）≤ 150k。
- 构建校验：`build_app.py` 的 Lua 5.5 编译 + lualint55 + 数据行宽检查（prebuild 断言）。
- 真机验收清单（上机后）：数据块能否打开（看「数据读取失败」兜底）、图标 96×96、安装包大小、
  真实 Wi-Fi 下有道/欧路解析、时间日期、生词本持久化（重启 app、升级安装后仍在）。

### 5.10 构建与上机步骤
1. `E:\xteink\ToolBcs\.venv\Scripts\python.exe E:\xteink\ToolBcs\XteinkStuff\tools\build_app.py E:\xteink\ToolBcs\yxt-tools\apps\wordbook`
   → 生成 `apps/wordbook/wordbook 0.1.0.xtapp`（含 data 的 124 个块；文件名按 app_id，设备上显示名取 manifest 的「生词本」）。
2. 电脑 harness 测试全绿、截图人工检查。
3. 复制 `.xtapp` 到设备存储根目录（F:\）→ 设备「全部文件」→ 筛选「All」→ 点它 → 安装。
4. 首次若 Ink App 抽屉未解锁：设置→关于→连点「型号」10 次。

## 6. 留给构建者决定的细节
- gamekit 具体用法（按钮/文本/分页样式、颜色只有黑白）；具体像素布局与行高。
- 有道/欧路 HTML 解析的具体正则/模式（以夹具样本为准），以及在线释义如何与离线释义合并（建议：在线有值时用在线完整释义替换展示，离线始终保留在本地记录中；若在线只有简版则保留离线）。
- 分页大小、每页具体放几行、截断省略的具体实现。
- 错误提示文案、加载中状态文案。
- 测试夹具样本的挑选与目录组织。
- 中文排版细节（行宽估算、截断省略号）。

## 7. 风险与未验证点（需真机确认）
1. `ctx.data:open_text` 的准确参数与行为（`max_bytes` 写法、seek 单位）——按 Rim Runner 0.18.1 的回退模式做并显示失败原因。
2. 124 个数据文件（共 ~3.8 MB）的包能否被安装器接受（已知 34 MB 拒绝；3.8 MB 预计可以）。
3. 有道/欧路接口随时可能变动/限流/要求验证码；解析失败时必须优雅降级到离线结果。
4. 设备上 HTTPS 请求的响应大小/内存占用（≤ 80 KB 文本解析）。
5. 设备 Lua 5.5 下字符串/模式匹配性能，以及 `ctx.clock:now()` 的字段与时区。
6. 例句里 `<b>` 标签、HTML 实体、特殊 Unicode（音标字符）在设备字体中的显示（音标字体可能缺字，需截图确认）。

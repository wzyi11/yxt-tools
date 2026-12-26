# yxt-tools — 阅星曈（XTEINK）X4 Pro 小工具

## 应用：生词本（wordbook，app_id `wordbook`）

英语查词 + 按日期记录的生词本 InkApp（X4 Pro / XTOS Licorice / 480×800）：

- **离线词典**：内嵌 ECDICT 常用词（约 2.95 万条，音标 + 中文释义），没网也能即查即得
- **联网增强**：有道 → 欧路网页版回退，补双语例句；离线没收的词在线查
- **生词本**：查过的词自动按当天日期记入本地（`XTApps/<app_id>/files/` 沙箱），按月文件存储，去重、计次数、可删除
- **不接欧路账号**、无云同步；所有数据只在设备本地

设计文档：`docs/superpowers/specs/2026-12-24-wordbook-design.md`
实现计划：`docs/superpowers/plans/2026-12-24-wordbook.md`

## 环境

- Python：`E:\xteink\ToolBcs\.venv\Scripts\python.exe`（3.12 + lupa 2.9 + cryptography + pillow + numpy）
- 工具链（只读）：`E:\xteink\ToolBcs\XteinkStuff`（`tools/build_app.py`、`tools/harness.py`、`vendor/...`）
- 词典源数据：`E:\xteink\ToolBcs\data-src\ecdict.csv`（ECDICT，MIT，66 MB，不入 Git）

## 构建

```powershell
# 只做校验、不打包（测试用）
E:\xteink\ToolBcs\.venv\Scripts\python.exe E:\xteink\ToolBcs\XteinkStuff\tools\build_app.py E:\xteink\ToolBcs\yxt-tools\apps\wordbook --no-pack

# 完整打包 → apps/wordbook/wordbook 0.1.2.xtapp
E:\xteink\ToolBcs\.venv\Scripts\python.exe E:\xteink\ToolBcs\XteinkStuff\tools\build_app.py E:\xteink\ToolBcs\yxt-tools\apps\wordbook
```

## 测试

```powershell
cd E:\xteink\ToolBcs\yxt-tools
E:\xteink\ToolBcs\.venv\Scripts\python.exe tests\run_all.py
```

完整打包产出：`apps/wordbook/wordbook 0.1.2.xtapp`（约 4.6 MB：代码约 53 KB / 512 KB 上限，数据 124 块 + `banks.tsv`，≤ 128 个文件）。

## 安装到设备

1. 把 `wordbook 0.1.2.xtapp` 复制到设备存储根目录（`F:\`）
2. 设备上打开「全部文件」→ 筛选「All」→ 点该 `.xtapp` → 安装
3. 应用出现在侧边栏「Ink App」抽屉（首次：设置 → 关于 → 连点「型号」10 次解锁）
4. 生词本数据存在沙箱 `XTApps/u-wordbook/files/`（升级保留，卸载删除）

## 外置词库（可选，扩大离线词量：33 万词）

包内只能放 2.95 万常用词（数据区上限 ~6 MB）。完整 ECDICT（33 万词、18 MB）以分片形式放在应用沙箱里读取：

1. 生成（已生成在 `E:\xteink\ToolBcs\xdict\`：`xdict.idx` + `xd-001.txt … xd-096.txt`，96 个文件）：
   ```powershell
   E:\xteink\ToolBcs\.venv\Scripts\python.exe tools\make_xdict.py E:\xteink\ToolBcs\xdict
   ```
2. 设备装上生词本后，把 `xdict\` 里**所有文件**复制到 `F:\XTApps\wordbook\files\`（目录不存在就新建）。
3. 重新打开生词本 → 设置页显示「外置词库：已安装（96 块，a – …）」即生效。查词顺序：外置词库 → 内置常用词库 → 在线（有道→欧路）。

## 数据来源与许可

- 离线词典数据来自 [ECDICT](https://github.com/skywind3000/ECDICT)（MIT）
- 打包器 / gamekit 来自 [touch-licorice-apps](https://github.com/omer-faruq-xteink/touch-licorice-apps)（MIT）与 [XteinkStuff](https://github.com/jdfree3/XteinkStuff)
- 在线词源：有道词典公开接口、欧路词典网页版（仅匿名 GET，不登录、不调用欧路开放平台/不推送生词本）

## 真机验收清单

- 数据块能打开（离线查词出结果；若失败页面显示「词典读取失败」原因）
- 图标 96×96、设备显示名「生词本」
- 真实 Wi-Fi 下有道 / 欧路解析成功（结果页状态条）
- 时间/日期正确（生词归到当天）
- 生词本持久化：重启应用、升级安装后仍在
- 长释义/例句、空生词本、音标字符显示不溢出

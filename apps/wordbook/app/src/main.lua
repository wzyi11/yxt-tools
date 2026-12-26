-- 生词本 (wordbook) InkApp for Xteink X4 Pro (480x800, touch + side keys).
-- Spec: docs/superpowers/specs/2026-12-24-wordbook-design.md

local json = require('json')
local ui = require('ui')
local dict = require('dict')
local vocab = require('vocab')
local online = require('online')

local W, H = kit.W, kit.H
local VERSION = '0.1.2'
local PENDING_STATES = { need_ex = true, need_lookup = true, ex_fail = true }

local S = {
  page = 'search',
  prev = 'search',
  current = nil,        -- entry shown on the result page
  today = {},           -- today's entries for the search page list
  today_date = nil,
  vocab_page = 1,
  vocab_rows = nil,
  settings = { msg = nil },
  queue = nil,
  inflight = nil,       -- word with a request in flight
  dict_err = nil,       -- dictionary read error for the current result
  dict_err_word = nil,
  kb = '',             -- text being typed on the in-app keyboard page
}
local ERR = nil
local R = {}            -- tappable rects per page, filled while drawing

-- ---- helpers
local function short_date(date)
  local m = tonumber(tostring(date):sub(6, 7)) or 0
  local d = tonumber(tostring(date):sub(9, 10)) or 0
  return string.format('%d月%d日', m, d)
end

local function clear_rects()
  for k in pairs(R) do R[k] = nil end
end

local function add_rect(page, name, x, y, w, h)
  local list = R[page]
  if not list then list = {}; R[page] = list end
  list[#list + 1] = { name = name, x = x, y = y, w = w, h = h }
end

local function hit_rect(page, x, y)
  local list = R[page]
  if not list then return nil end
  for i = 1, #list do
    local r = list[i]
    if x >= r.x and x < r.x + r.w and y >= r.y and y < r.y + r.h then
      return r.name
    end
  end
  return nil
end

local function refresh_today()
  S.today_date = vocab.now_date()
  S.today = vocab.today_entries(S.today_date)
end

local function first_line(s)
  s = tostring(s or '')
  local line = s:match('^([^\n]*)') or s
  line = line:gsub('^%s+', ''):gsub('%s+$', '')
  return line
end

-- ---- online result -> vocab update
local function apply_result(word, res)
  local cur = vocab.find(word)
  if not cur then return nil end
  local kind = res and res.kind or 'fail'
  local entry = res and res.entry
  local patch = {}
  if kind == 'youdao' and type(entry) == 'table' then
    local ph = entry.phonetic
    if ph == nil or ph == '' then
      ph = (entry.usphone and entry.usphone ~= '') and entry.usphone or (entry.ukphone or '')
    end
    if ph ~= '' then patch.phonetic = ph end
    if entry.translation and entry.translation ~= '' then patch.translation = entry.translation end
    patch.examples = entry.examples or {}
    patch.state = 'ok'
  elseif kind == 'eudic' and type(entry) == 'table' then
    if entry.phonetic and entry.phonetic ~= '' then patch.phonetic = entry.phonetic end
    if entry.translation and entry.translation ~= '' then patch.translation = entry.translation end
    local has_tr = (patch.translation or cur.translation or '') ~= ''
    patch.state = has_tr and 'need_ex' or 'need_lookup'
  elseif kind == 'notfound' then
    patch.state = (cur.translation ~= '') and 'ok' or 'notfound'
  else
    patch.state = (cur.translation ~= '') and 'ex_fail' or 'need_lookup'
  end
  local updated = vocab.update(word, patch)
  if vocab.last_error then
    pcall(function() ctx.dialog:toast('保存失败，请检查存储') end)
  end
  return updated
end

local AUTO_LIMIT = 5
local on_fetch_done, queue_step, queue_start, queue_finish

on_fetch_done = function(word, res, source)
  if source ~= 'queue' then return end
  local q = S.queue
  if not q or not q.active then return end
  if not res or res.kind == 'fail' then
    if q.manual then pcall(function() ctx.dialog:toast('联网失败，已停止') end) end
    queue_finish(q.manual and '联网失败，已停止' or '已停止（联网失败）')
    return
  end
  q.done = q.done + 1
  queue_step()
end

local function start_fetch(word, source)
  if source == 'manual' then
    online.cancel()
    S.queue = nil
  end
  S.inflight = word
  online.fetch(word, function(res)
    if S.inflight == word then S.inflight = nil end
    local updated = apply_result(word, res)
    if updated then
      if S.current and S.current.word == word then S.current = updated end
      if S.page == 'result' and S.current and S.current.word == word then kit.refresh() end
    end
    refresh_today()
    on_fetch_done(word, res, source)
  end)
end

queue_finish = function(msg)
  S.queue = nil
  S.inflight = nil
  if msg then S.settings.msg = msg end
  kit.refresh()
end

queue_step = function()
  local q = S.queue
  if not q or not q.active then return end
  local limit = q.manual and #q.list or AUTO_LIMIT
  if q.done >= limit then
    queue_finish(q.manual and '补全完成' or nil)
    return
  end
  while q.idx < #q.list do
    q.idx = q.idx + 1
    local w = q.list[q.idx]
    local e = vocab.find(w)
    if e and PENDING_STATES[e.state] then
      start_fetch(w, 'queue')
      kit.refresh()
      return
    end
  end
  queue_finish(q.manual and '补全完成' or nil)
end

queue_start = function(manual)
  local pend = vocab.pending()
  if #pend == 0 then
    pcall(function() ctx.dialog:toast('没有待补全的词') end)
    return false
  end
  local list = {}
  for i = 1, #pend do list[i] = pend[i].word end
  if manual then
    online.cancel()
    S.inflight = nil
  end
  S.queue = { list = list, idx = 0, done = 0, total = #list, active = true, manual = manual }
  S.settings.msg = nil
  queue_step()
  kit.refresh()
  return true
end

local function go_back()
  if S.page == 'result' then
    S.page = S.prev or 'search'
  else
    S.page = 'search'
  end
  refresh_today()
  kit.refresh()
end

local function do_query(input)
  local word = dict.normalize(input)
  if not dict.valid(word) then
    pcall(function() ctx.dialog:toast('请输入英文单词') end)
    return false
  end
  local dentry, derr = nil, nil
  if word:match('^[a-z]+$') then
    dentry, derr = dict.lookup(word)
  end
  local today = vocab.now_date()
  local rec = vocab.record_lookup(word, dentry, today)
  if vocab.last_error then
    pcall(function() ctx.dialog:toast('保存失败，请检查存储') end)
  end
  S.dict_err = derr
  S.dict_err_word = derr and word or nil
  S.prev = (S.page == 'kbd') and 'search' or S.page
  S.page = 'result'
  S.current = rec
  refresh_today()
  if PENDING_STATES[rec.state] then
    start_fetch(word, 'manual')
  end
  kit.refresh()
  return true
end

local function confirm_delete(word)
  pcall(function()
    ctx.dialog:confirm({ title = '删除单词', text = '删除 ' .. word .. '？' }, function(_c, ok)
      if ok then
        if not vocab.remove(word) then
          pcall(function() ctx.dialog:toast('删除失败') end)
          return
        end
        S.current = nil
        S.dict_err = nil
        S.vocab_rows = nil
        S.page = (S.prev == 'vocab') and 'vocab' or 'search'
        refresh_today()
        kit.refresh()
      end
    end)
  end)
end

-- ---- drawing: search page
local function draw_search(gg)
  ui.header(gg, '生词本')
  -- settings button (top right)
  add_rect('search', 'settings', 368, 14, 88, 40)
  kit.button(gg, 368, 14, 88, 40, '设置', { font = 'small' })

  -- big search button
  add_rect('search', 'search', 24, 84, 432, 88)
  kit.button(gg, 24, 84, 432, 88, '输入单词查词')

  local y = 196
  local label
  if #S.today == 0 then
    label = '今天还没有查过词'
  else
    label = '今日生词（' .. short_date(S.today_date or vocab.now_date()) .. '）· ' .. #S.today .. ' 个'
  end
  gg:text(24, y, ui.fit(label, 'medium', 432), { font = kit.font('medium') })
  y = y + 38
  local n = math.min(#S.today, 8)
  for i = 1, n do
    local e = S.today[i]
    local wy = y + (i - 1) * 46
    gg:text(24, wy, ui.fit(e.word, 'medium', 180), { font = kit.font('medium') })
    local gloss = first_line(e.translation)
    if gloss == '' then
      gloss = (e.state == 'notfound') and '（未收录）' or '（待查询）'
    end
    gg:text(214, wy + 2, ui.fit(gloss, 'small', 242), { font = kit.font('small') })
    add_rect('search', 'item:' .. e.word, 16, wy - 6, 448, 40)
  end

  add_rect('search', 'vocab', 24, 728, 432, 56)
  kit.button(gg, 24, 728, 432, 56, '全部生词本')
end

-- ---- drawing: result / detail page
local function status_text(cur)
  if S.inflight == cur.word then return '查询中…' end
  if #(cur.examples or {}) > 0 then return '例句：有道' end
  local st = cur.state
  if st == 'ok' then return '例句：无'
  elseif st == 'need_ex' then return '例句：待补全（未联网）'
  elseif st == 'need_lookup' then return '离线词典未收录 · 待联网查询'
  elseif st == 'ex_fail' then return '联网失败，待重试'
  elseif st == 'notfound' then return '未收录（已联网，无结果）' end
  return ''
end

local function draw_result(gg)
  local cur = S.current
  clear_rects()
  if not cur then return end

  add_rect('result', 'back', 16, 12, 60, 44)
  kit.button(gg, 16, 12, 60, 44, '<')
  gg:text(88, 16, ui.fit(cur.word, 'large', 368), { font = kit.font('large') })

  local y = 66
  if cur.phonetic and cur.phonetic ~= '' then
    gg:text(24, y, ui.fit('/' .. cur.phonetic .. '/', 'small', 432), { font = kit.font('small') })
  end
  gg:line(24, 94, W - 24, 94, { line_width = 2 })
  y = 106

  local tlines
  if cur.translation and cur.translation ~= '' then
    tlines = ui.lines(cur.translation, 'medium', 432, 6)
  else
    tlines = { '离线词典未收录' }
  end
  for i = 1, #tlines do
    gg:text(24, y, tlines[i], { font = kit.font('medium') })
    y = y + 30
  end

  y = y + 8
  gg:line(24, y, W - 24, y, { line_width = 1 })
  y = y + 10

  local exs = cur.examples or {}
  if #exs > 0 then
    for i = 1, math.min(#exs, 3) do
      local ex = exs[i]
      local en_lines = ui.lines(ex.en or '', 'small', 400, 2)
      for j = 1, #en_lines do
        local prefix = (j == 1) and (tostring(i) .. '. ') or '   '
        gg:text(24, y, prefix .. en_lines[j], { font = kit.font('small') })
        y = y + 22
      end
      if ex.zh and ex.zh ~= '' then
        gg:text(44, y, ui.fit(ex.zh, 'small', 412), { font = kit.font('small') })
        y = y + 22
      end
      y = y + 6
      if y > 640 then break end
    end
  else
    local msg
    if cur.state == 'need_ex' then msg = '待补全（未联网）'
    elseif cur.state == 'ok' then msg = '已查询，无匹配例句'
    elseif cur.state == 'ex_fail' then msg = '联网失败'
    elseif cur.state == 'need_lookup' then msg = '联网查询后可显示释义与例句'
    elseif cur.state == 'notfound' then msg = '已联网查询，无此词'
    else msg = '' end
    if msg ~= '' then gg:text(24, y, ui.fit(msg, 'small', 432), { font = kit.font('small') }) end
    y = y + 24
  end

  -- dictionary read error (only for the word just searched)
  if S.dict_err and S.dict_err_word == cur.word then
    gg:text(24, 622, ui.fit('词典读取失败：' .. tostring(S.dict_err), 'small', 432), { font = kit.font('small') })
  end

  local st = status_text(cur)
  if st ~= '' then
    gg:text(24, 654, ui.fit(st, 'small', 432), { font = kit.font('small') })
  end
  local added = '已加入 ' .. short_date(cur.date) .. ' 生词本 · 第' .. tostring(cur.times or 1) .. '次'
  gg:text(24, 678, ui.fit(added, 'small', 432), { font = kit.font('small') })

  local show_retry = PENDING_STATES[cur.state] and S.inflight ~= cur.word
  if show_retry then
    add_rect('result', 'retry', 24, 728, 208, 56)
    kit.button(gg, 24, 728, 208, 56, (cur.state == 'need_ex') and '补全例句' or '重试联网')
  end
  add_rect('result', 'delete', 248, 728, 208, 56)
  kit.button(gg, 248, 728, 208, 56, '删除')
end

-- ---- drawing: vocab page
local PAGE_ROWS = 10

local function build_vocab_rows()
  local rows = {}
  for _, m in ipairs(vocab.months()) do
    local list = vocab.load(m)
    local bydate, order = {}, {}
    for i = 1, #list do
      local e = list[i]
      local d = e.date
      if not bydate[d] then bydate[d] = {}; order[#order + 1] = d end
      local b = bydate[d]
      b[#b + 1] = e
    end
    table.sort(order, function(a, b) return a > b end)
    for _, d in ipairs(order) do
      local b = bydate[d]
      rows[#rows + 1] = { kind = 'date', date = d, n = #b }
      for i = 1, #b do rows[#rows + 1] = { kind = 'word', entry = b[i] } end
    end
  end
  return rows
end

local function mark_of(state)
  if state == 'need_ex' then return '待补'
  elseif state == 'need_lookup' then return '待查'
  elseif state == 'ex_fail' then return '失败' end
  return ''
end

local function draw_vocab(gg)
  local total = select(1, vocab.counts())
  ui.header(gg, '全部生词本', '共 ' .. tostring(total))
  add_rect('vocab', 'back', 16, 68, 72, 40)
  kit.button(gg, 16, 68, 72, 40, '<', { font = 'small' })
  if not S.vocab_rows then S.vocab_rows = build_vocab_rows() end
  local rows = S.vocab_rows
  if #rows == 0 then
    gg:text(24, 140, '还没有生词', { font = kit.font('medium') })
    gg:text(24, 180, '查过的词会自动记到这里', { font = kit.font('small') })
    return
  end
  local pages = (#rows + PAGE_ROWS - 1) // PAGE_ROWS
  if S.vocab_page < 1 then S.vocab_page = 1 end
  if S.vocab_page > pages then S.vocab_page = pages end
  local start_i = (S.vocab_page - 1) * PAGE_ROWS + 1
  local y = 120
  for i = start_i, math.min(#rows, start_i + PAGE_ROWS - 1) do
    local row = rows[i]
    if row.kind == 'date' then
      gg:text(24, y, ui.fit(row.date .. ' · ' .. row.n .. ' 个', 'medium', 432), { font = kit.font('medium') })
    else
      local e = row.entry
      gg:text(24, y, ui.fit(e.word, 'medium', 180), { font = kit.font('medium') })
      local gloss = first_line(e.translation)
      if gloss == '' then gloss = '（待查询）' end
      gg:text(214, y + 2, ui.fit(gloss, 'small', 180), { font = kit.font('small') })
      local mark = mark_of(e.state)
      if mark ~= '' then
        local mf = kit.font('small')
        gg:text(W - 24 - kit.width(mf, mark), y + 2, mark, { font = mf })
      end
      add_rect('vocab', 'item:' .. e.word, 16, y - 6, 448, 40)
    end
    y = y + 46
  end
  if S.vocab_page > 1 then
    add_rect('vocab', 'prev', 24, 706, 140, 48)
    kit.button(gg, 24, 706, 140, 48, '上一页')
  end
  if S.vocab_page < pages then
    add_rect('vocab', 'next', 316, 706, 140, 48)
    kit.button(gg, 316, 706, 140, 48, '下一页')
  end
  local ind = S.vocab_page .. '/' .. pages
  local f = kit.font('small')
  gg:text((W - kit.width(f, ind)) // 2, 720, ind, { font = f })
end

-- ---- drawing: settings page
local function draw_settings(gg)
  ui.header(gg, '设置')
  add_rect('settings', 'back', 16, 68, 72, 40)
  kit.button(gg, 16, 68, 72, 40, '<', { font = 'small' })
  local y = 128
  local function line(s, fontname)
    gg:text(24, y, ui.fit(s, fontname or 'medium', 432), { font = kit.font(fontname or 'medium') })
    y = y + 38
  end
  line('版本 ' .. VERSION, 'medium')
  local ok, u = pcall(function() return ctx.storage:usage() end)
  if ok and type(u) == 'table' then
    local kb = math.floor((tonumber(u.used_bytes) or 0) / 1024)
    line('存储：' .. kb .. ' KB / ' .. tostring(u.used_files or '?') .. ' 个文件', 'small')
  else
    line('存储：—', 'small')
  end
  local total, pending = vocab.counts()
  line('生词：共 ' .. total .. ' 个，待补全 ' .. pending .. ' 个', 'small')
  line('在线词源：有道 → 欧路（备用）', 'small')
  line('外置词库：' .. dict.external_status(), 'small')
  line('不接欧路账号，数据只在本机', 'small')
  if S.queue and S.queue.active then
    local mode = S.queue.manual and '手动' or '自动'
    line('补全中 ' .. S.queue.done .. '/' .. S.queue.total .. '（' .. mode .. '）', 'medium')
  end
  if S.settings.msg then
    line(S.settings.msg, 'medium')
  end
  add_rect('settings', 'allfill', 24, 600, 432, 56)
  kit.button(gg, 24, 600, 432, 56, '全部补全')
  add_rect('settings', 'clear', 24, 676, 432, 56)
  kit.button(gg, 24, 676, 432, 56, '清空全部生词本')
end

-- ---- drawing: in-app keyboard page (letters only; no dependency on the system IME)
local KB_ROWS = {
  { 'q', 'w', 'e', 'r', 't', 'y', 'u', 'i', 'o', 'p' },
  { 'a', 's', 'd', 'f', 'g', 'h', 'j', 'k', 'l' },
  { 'z', 'x', 'c', 'v', 'b', 'n', 'm', "'", '-' },
}

local function draw_kbd(gg)
  ui.header(gg, '输入单词')
  add_rect('kbd', 'back', 16, 68, 72, 40)
  kit.button(gg, 16, 68, 72, 40, '<', { font = 'small' })

  -- typed text box
  gg:rect(24, 118, 432, 72, { line_width = 2 })
  if S.kb == '' then
    gg:text(36, 140, '点下面的字母拼出单词', { font = kit.font('small') })
  else
    gg:text(36, 134, ui.fit(S.kb, 'large', 408), { font = kit.font('large') })
  end

  local kw, kh, gap, step = 44, 56, 2, 62
  for r = 1, #KB_ROWS do
    local row = KB_ROWS[r]
    local total = #row * kw + (#row - 1) * gap
    local x0 = (W - total) // 2
    local y0 = 206 + (r - 1) * step
    for c = 1, #row do
      local ch = row[c]
      local x = x0 + (c - 1) * (kw + gap)
      kit.button(gg, x, y0, kw, kh, ch, { font = 'medium' })
      add_rect('kbd', 'key:' .. ch, x, y0, kw, kh)
    end
  end

  add_rect('kbd', 'key:space', 24, 452, 180, 60)
  kit.button(gg, 24, 452, 180, 60, '空格')
  add_rect('kbd', 'key:del', 220, 452, 120, 60)
  kit.button(gg, 220, 452, 120, 60, '退格')
  add_rect('kbd', 'key:ok', 356, 452, 100, 60)
  kit.button(gg, 356, 452, 100, 60, '确定')

  gg:text(24, 536, ui.fit('输入英文单词（最多 32 个字母），按「确定」查词', 'small', 432), { font = kit.font('small') })
end

-- ---- actions
local function open_item(word)
  local e = vocab.find(word)
  if not e then return end
  S.current = e
  S.dict_err = nil
  S.prev = S.page
  S.page = 'result'
  kit.refresh()
end

local function handle_action(name)
  if not name then return end
  if name == 'back' then
    go_back()
  elseif name == 'settings' then
    S.prev = S.page
    S.page = 'settings'
    kit.refresh()
  elseif name == 'search' then
    S.kb = ''
    S.page = 'kbd'
    kit.refresh()
  elseif name:match('^key:') then
    local ch = name:sub(5)
    if ch == 'del' then
      S.kb = S.kb:sub(1, -2)
    elseif ch == 'ok' then
      if S.kb == '' then
        pcall(function() ctx.dialog:toast('请输入英文单词') end)
      else
        local typed = S.kb
        if do_query(typed) then S.kb = '' end
      end
    elseif ch == 'space' then
      if #S.kb < 32 then S.kb = S.kb .. ' ' end
    elseif #S.kb < 32 then
      S.kb = S.kb .. ch
    end
    kit.refresh()
  elseif name == 'vocab' then
    S.vocab_page = 1
    S.vocab_rows = nil
    S.page = 'vocab'
    kit.refresh()
  elseif name == 'retry' then
    if S.current then start_fetch(S.current.word, 'manual') end
    kit.refresh()
  elseif name == 'delete' then
    if S.current then confirm_delete(S.current.word) end
  elseif name:match('^item:') then
    open_item(name:sub(6))
  elseif name == 'prev' then
    if S.vocab_page > 1 then
      S.vocab_page = S.vocab_page - 1
      kit.refresh()
    end
  elseif name == 'next' then
    S.vocab_page = S.vocab_page + 1
    kit.refresh()
  elseif name == 'allfill' then
    if S.queue and S.queue.active then
      pcall(function() ctx.dialog:toast('正在补全中') end)
    else
      queue_start(true)
    end
  elseif name == 'clear' then
    pcall(function()
      ctx.dialog:confirm({ title = '清空生词本', text = '确定清空全部生词？' }, function(_c, ok)
        if ok then
          if vocab.clear_all() then
            S.vocab_rows = nil
            refresh_today()
            S.settings.msg = '已清空'
            pcall(function() ctx.dialog:toast('已清空') end)
          else
            pcall(function() ctx.dialog:toast('清空失败') end)
          end
          kit.refresh()
        end
      end)
    end)
  end
end

-- ---- entry points
function on_load(c)
  local ok, e = pcall(function()
    refresh_today()
    S.vocab_rows = nil
    local _, pending = vocab.counts()
    if pending > 0 and not S.queue then queue_start(false) end
  end)
  if not ok then ERR = tostring(e) end
end

function on_draw(c, gg)
  if not gg then return end
  local ok, e = pcall(function()
    gg:clear(0)
    clear_rects()
    if S.page == 'result' then
      draw_result(gg)
    elseif S.page == 'vocab' then
      draw_vocab(gg)
    elseif S.page == 'settings' then
      draw_settings(gg)
    elseif S.page == 'kbd' then
      draw_kbd(gg)
    else
      S.page = 'search'
      draw_search(gg)
    end
  end)
  if not ok then ERR = tostring(e) end
  if ERR then
    pcall(function()
      gg:text(8, H - 30, kit.short('ERR ' .. ERR, 48), { font = kit.font('small') })
    end)
  end
end

function on_input(c, ev)
  if type(ev) ~= 'table' then return false end
  if ev.type == 'key' and ev.key == 'back' then
    if S.page == 'search' then return false end
    if ev.phase ~= 'up' then go_back() end
    return true
  end
  if ev.type == 'pointer' and ev.phase == 'up' then
    local name = hit_rect(S.page, ev.x or 0, ev.y or 0)
    if name then
      local ok, e = pcall(handle_action, name)
      if not ok then ERR = tostring(e) end
    end
    return true
  end
  return true
end

function on_leave()
  pcall(function()
    online.cancel()
    S.queue = nil
    online.release()
  end)
end

if rawget(_G, '__TEST') then
  __TEST.api = {
    S = S, R = R, dict = dict, json = json, ui = ui, vocab = vocab, online = online,
    query = do_query, start_fetch = start_fetch, apply_result = apply_result,
    go_back = go_back, refresh_today = refresh_today, queue_start = queue_start,
  }
end

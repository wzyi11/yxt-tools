-- Vocabulary notebook storage (spec 5.3): one TSV file per month in ctx.storage plus meta.txt.
-- Record fields: word  date  phonetic  translation  state  times  examples

local M = {}
M.last_error = nil   -- set when a storage write/remove fails (spec: no silent failure)

local PENDING = { need_ex = true, need_lookup = true, ex_fail = true }
local EX_SEP = ' || '
local EN_ZH_SEP = ' >> '

-- ---- date math (UTC-based, pure integer arithmetic)
local function civil_from_days(z)
  z = z + 719468
  local era = (z >= 0 and z or z - 146096) // 146097
  local doe = z - era * 146097
  local yoe = (doe - doe // 1460 + doe // 36524 - doe // 146096) // 365
  local y = yoe + era * 400
  local doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
  local mp = (5 * doy + 2) // 153
  local d = doy - (153 * mp + 2) // 5 + 1
  local m = mp < 10 and mp + 3 or mp - 9
  local yy = y + (m <= 2 and 1 or 0)
  return yy, m, d
end

function M.date_of(sec)
  local days = math.floor(tonumber(sec) or 0) // 86400
  local y, m, d = civil_from_days(days)
  return string.format('%04d-%02d-%02d', y, m, d)
end

function M.month_of(date)
  return (tostring(date):sub(1, 4) .. tostring(date):sub(6, 7))
end

function M.now_date()
  local t = ctx.clock:now()
  local sec = t.local_sec or t.epoch_sec or 0
  return M.date_of(sec)
end

-- ---- field cleaning / examples codec
local function clean(s)
  s = tostring(s or '')
  if s == '' then return '' end
  -- fast path: already clean (saves several gsub passes on every stored entry)
  if not s:find('[\t\r\n]') and not s:find('^%s') and not s:find('%s$') and not s:find('  ') then
    return s
  end
  s = s:gsub('[\t\r\n]', ' ')
  s = s:gsub('%s+', ' ')
  return s:gsub('^%s+', ''):gsub('%s+$', '')
end

local function cut_chars(s, max_n)
  if #s <= max_n then return s end
  local n = utf8.len(s)
  if not n then return s:sub(1, max_n) end
  if n <= max_n then return s end
  local off = utf8.offset(s, max_n + 1)
  return off and s:sub(1, off - 1) or s
end

-- Clamp to at most 3 examples and bound field lengths (EN 120 chars, ZH 60 chars).
function M.normalize_examples(list)
  local out = {}
  for i = 1, math.min(#(list or {}), 3) do
    local ex = list[i]
    if type(ex) == 'table' then
      local en = cut_chars(clean(ex.en), 120)
      local zh = cut_chars(clean(ex.zh), 60)
      if en ~= '' or zh ~= '' then
        out[#out + 1] = { en = en, zh = zh }
      end
    end
  end
  return out
end

function M.examples_to_field(list)
  local out = {}
  for _, ex in ipairs(M.normalize_examples(list)) do
    out[#out + 1] = ex.en .. EN_ZH_SEP .. ex.zh
  end
  return table.concat(out, EX_SEP)
end

function M.field_to_examples(field)
  local out = {}
  if not field or field == '' then return out end
  for chunk in (field .. EX_SEP):gmatch('(.-)' .. '%s*||%s*') do
    if chunk ~= '' then
      local en, zh = chunk:match('^(.*) >> (.*)$')
      if en then
        out[#out + 1] = { en = en, zh = zh }
      else
        out[#out + 1] = { en = chunk, zh = '' }
      end
    end
  end
  return out
end

function M.format_entry(e)
  return table.concat({
    clean(e.word), clean(e.date), clean(e.phonetic), clean(e.translation),
    clean(e.state or 'ok'), tostring(math.floor(tonumber(e.times) or 0)),
    M.examples_to_field(e.examples),
  }, '\t')
end

function M.parse_month(text)
  local out = {}
  if type(text) ~= 'string' then return out end
  for line in (text .. '\n'):gmatch('([^\n]*)\n') do
    if line ~= '' then
      local f = {}
      for part in (line .. '\t'):gmatch('([^\t]*)\t') do f[#f + 1] = part end
      if #f >= 6 then
        local ex = M.field_to_examples(f[7])
        out[#out + 1] = {
          word = f[1], date = f[2], phonetic = f[3], translation = f[4],
          state = f[5], times = tonumber(f[6]) or 1, examples = ex,
        }
      end
    end
  end
  return out
end

-- ---- files
function M.filename(month) return 'v' .. tostring(month) .. '.txt' end

function M.months()
  local out = {}
  local ok, names = pcall(function() return ctx.storage:list() end)
  if ok and type(names) == 'table' then
    for _, n in ipairs(names) do
      local m = tostring(n):match('^v(%d%d%d%d%d%d)%.txt$')
      if m then out[#out + 1] = m end
    end
  end
  table.sort(out, function(a, b) return a > b end)
  return out
end

-- one-month cache: the last parsed month file is reused while its raw text is unchanged
local cache = { month = nil, raw = nil, entries = nil }

function M.load(month)
  local ok, text = pcall(function() return ctx.storage:read(M.filename(month)) end)
  if not ok or type(text) ~= 'string' then
    if cache.month == month then cache = { month = nil, raw = nil, entries = nil } end
    return {}
  end
  if cache.month == month and cache.raw == text then return cache.entries end
  local entries = M.parse_month(text)
  cache = { month = month, raw = text, entries = entries }
  return entries
end

local function write_file(name, body)
  local ok, res = pcall(function() return ctx.storage:write(name, body) end)
  if not ok or res == false then
    M.last_error = 'storage write failed: ' .. tostring(not ok and res or 'write returned false')
    return false
  end
  return true
end

local function write_month(month, entries)
  local lines = {}
  for i = 1, #entries do lines[i] = M.format_entry(entries[i]) end
  local body = #lines > 0 and (table.concat(lines, '\n') .. '\n') or ''
  local ok = write_file(M.filename(month), body)
  if ok then
    cache = { month = month, raw = body, entries = entries }
  else
    cache = { month = nil, raw = nil, entries = nil }
  end
  return ok
end

local function month_stats(entries)
  local total, pending = 0, 0
  for i = 1, #entries do
    total = total + 1
    if PENDING[entries[i].state] then pending = pending + 1 end
  end
  return total, pending
end

function M.recount()
  local total, pending = 0, 0
  for _, m in ipairs(M.months()) do
    for _, e in ipairs(M.load(m)) do
      total = total + 1
      if PENDING[e.state] then pending = pending + 1 end
    end
  end
  write_file('meta.txt', 'total=' .. total .. '\npending=' .. pending .. '\n')
  return total, pending
end

local function pcount(e)
  return PENDING[e.state] and 1 or 0
end

-- Write the month file and update meta.txt incrementally: d_total / d_pending are the change
-- caused by this edit (callers that know it pass it; otherwise it is computed from the old file).
-- A save therefore costs O(one month format), not a rescan of every month file.
function M.save(month, entries, d_total, d_pending)
  local total, pending = M.counts()
  if d_total == nil or d_pending == nil then
    local ot, op = month_stats(M.load(month))
    local nt, np = month_stats(entries)
    d_total = nt - ot
    d_pending = np - op
  end
  local ok = write_month(month, entries)
  total = total + d_total
  pending = pending + d_pending
  if total < 0 then total = 0 end
  if pending < 0 then pending = 0 end
  write_file('meta.txt', 'total=' .. total .. '\npending=' .. pending .. '\n')
  return ok
end

-- find the current month first, then the other months newest first
function M.find(word)
  local cur = M.month_of(M.now_date())
  local order = { cur }
  for _, m in ipairs(M.months()) do
    if m ~= cur then order[#order + 1] = m end
  end
  for _, m in ipairs(order) do
    local list = M.load(m)
    for i = 1, #list do
      if list[i].word == word then return list[i], m, list, i end
    end
  end
  return nil, nil
end

function M.record_lookup(word, dict_entry, today)
  M.last_error = nil
  local e, month, list, idx = M.find(word)
  if not e then
    month = M.month_of(today)
    e = { word = word, date = today, phonetic = '', translation = '', state = 'need_lookup',
          times = 1, examples = {} }
    if type(dict_entry) == 'table' then
      e.phonetic = clean(dict_entry.phonetic)
      e.translation = clean(dict_entry.translation)
      if e.translation ~= '' or e.phonetic ~= '' then e.state = 'need_ex' end
    end
    local mlist = M.load(month)
    mlist[#mlist + 1] = e
    M.save(month, mlist, 1, pcount(e))
    return e
  end
  local old_p = pcount(e)
  e.times = (tonumber(e.times) or 1) + 1
  if e.state == 'notfound' then
    e.state = (e.translation ~= '' or (type(dict_entry) == 'table' and clean(dict_entry.translation) ~= ''))
      and 'need_ex' or 'need_lookup'
  end
  list[idx] = e
  M.save(month, list, 0, pcount(e) - old_p)
  return e
end

function M.update(word, patch)
  M.last_error = nil
  local e, month, list, idx = M.find(word)
  if not e then return nil end
  local old_p = pcount(e)
  if type(patch) == 'table' then
    if patch.phonetic ~= nil then e.phonetic = clean(patch.phonetic) end
    if patch.translation ~= nil then e.translation = clean(patch.translation) end
    if patch.examples ~= nil then e.examples = M.normalize_examples(patch.examples) end
    if patch.state ~= nil then e.state = clean(patch.state) end
  end
  list[idx] = e
  M.save(month, list, 0, pcount(e) - old_p)
  return e
end

function M.remove(word)
  M.last_error = nil
  local e, month, list = M.find(word)
  if not e then return false end
  local out = {}
  for i = 1, #list do
    if list[i].word ~= word then out[#out + 1] = list[i] end
  end
  return M.save(month, out, -1, -pcount(e))
end

function M.pending()
  local out = {}
  local ord = 0
  for _, m in ipairs(M.months()) do
    for _, e in ipairs(M.load(m)) do
      if PENDING[e.state] then
        ord = ord + 1
        e._ord = ord
        out[#out + 1] = e
      end
    end
  end
  table.sort(out, function(a, b)
    if a.date ~= b.date then return a.date > b.date end
    return a._ord > b._ord
  end)
  for i = 1, #out do out[i]._ord = nil end
  return out
end

function M.counts()
  local ok, text = pcall(function() return ctx.storage:read('meta.txt') end)
  if ok and type(text) == 'string' then
    local total = tonumber(text:match('total=(%d+)'))
    local pending = tonumber(text:match('pending=(%d+)'))
    if total and pending then return total, pending end
  end
  return M.recount()
end

function M.clear_all()
  M.last_error = nil
  local ok = true
  for _, m in ipairs(M.months()) do
    local r = pcall(function() return ctx.storage:remove(M.filename(m)) end)
    if not r then ok = false end
  end
  local r = pcall(function() return ctx.storage:remove('meta.txt') end)
  if not r then ok = false end
  if not ok then M.last_error = 'storage remove failed' end
  cache = { month = nil, raw = nil, entries = nil }
  return ok
end

function M.today_entries(today)
  local out = {}
  for _, e in ipairs(M.load(M.month_of(today))) do
    if e.date == today then out[#out + 1] = e end
  end
  return out
end

return M

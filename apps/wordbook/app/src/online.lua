-- Online lookup (spec 5.6): Youdao jsonapi first, Eudic web page as fallback.
-- Parsers are pure; fetch() is a single-in-flight scheduler guarded by a sequence number.

local json = require('json')

local M = {}

local TIMEOUT_MS = 12000
local GUARD_MS = 15000
local YOUDAO_URL = 'https://dict.youdao.com/jsonapi?q='
local EUDIC_URL = 'https://dict.eudic.net/dicts/en/'

local function urlencode(s)
  return (tostring(s):gsub('[^A-Za-z0-9%-_%.~]', function(c)
    return string.format('%%%02X', string.byte(c))
  end))
end
M.urlencode = urlencode

local function clean(s)
  s = tostring(s or '')
  s = s:gsub('[\t\r\n]+', ' ')
  s = s:gsub('%s+', ' ')
  return (s:gsub('^%s+', ''):gsub('%s+$', ''))
end

-- ---- Youdao JSON parser
local function collect_translations(w)
  local lines = {}
  local function push_i(i)
    if type(i) == 'string' then
      local c = clean(i)
      if c ~= '' then lines[#lines + 1] = c end
    elseif type(i) == 'table' then
      for _, s in ipairs(i) do
        if type(s) == 'string' then
          local c = clean(s)
          if c ~= '' then lines[#lines + 1] = c end
        end
      end
    end
  end
  local function each_tr(list)
    if type(list) ~= 'table' then return end
    for _, item in ipairs(list) do
      local tr = type(item) == 'table' and item.tr or nil
      if type(tr) == 'table' then
        for _, tn in ipairs(tr) do
          local l = type(tn) == 'table' and (tn.l or tn) or nil
          if type(l) == 'table' then push_i(l.i) end
        end
      end
    end
  end
  each_tr(w.trs)           -- current shape: ec.word[0].trs[i].tr[1].l.i (list)
  if #lines == 0 then each_tr(w.tr) end  -- legacy shape: ec.word[0].tr[i].tr[1].l.i (string)
  return table.concat(lines, '\n')
end

function M.parse_youdao(body)
  if type(body) ~= 'string' or body == '' then return nil end
  local ok, root = pcall(json.decode, body)
  if not ok or type(root) ~= 'table' then return nil end
  local ec = root.ec
  local w = type(ec) == 'table' and type(ec.word) == 'table' and ec.word[1] or nil
  local entry = { usphone = '', ukphone = '', phonetic = '', translation = '', examples = {} }
  if type(w) == 'table' then
    entry.usphone = clean(w.usphone)
    entry.ukphone = clean(w.ukphone)
    entry.phonetic = entry.usphone ~= '' and entry.usphone or entry.ukphone
    entry.translation = collect_translations(w)
  end
  local bs = root.blng_sents_part
  local pairs_ = type(bs) == 'table' and bs['sentence-pair'] or nil
  if type(pairs_) == 'table' then
    for i = 1, #pairs_ do
      if #entry.examples >= 3 then break end
      local sp = pairs_[i]
      if type(sp) == 'table' then
        local en = clean(sp['sentence-eng'] or sp.sentence or '')
        en = en:gsub('</?b>', '')
        local zh = clean(sp['sentence-translation'] or '')
        if en ~= '' or zh ~= '' then
          entry.examples[#entry.examples + 1] = { en = en, zh = zh }
        end
      end
    end
  end
  if entry.translation == '' and entry.phonetic == '' and #entry.examples == 0 then
    return 'notfound'
  end
  return entry
end

-- ---- Eudic HTML parser
local function decode_entities(s)
  s = s:gsub('&amp;', '&'):gsub('&lt;', '<'):gsub('&gt;', '>'):gsub('&quot;', '"')
       :gsub('&#39;', "'"):gsub('&apos;', "'"):gsub('&nbsp;', ' ')
  s = s:gsub('&#(%d+);', function(n)
    local cp = tonumber(n)
    if cp and cp >= 0 and cp < 128 then return string.char(cp) end
    return ' '
  end)
  return s
end

local function strip_tags(s)
  return (s:gsub('<[^>]->', ''))
end

function M.parse_eudic(html)
  if type(html) ~= 'string' or html == '' then return nil end
  local entry = { phonetic = '', translation = '', examples = {} }

  local ph = html:match('class="Phonitic">%s*/([^<]-)/%s*<')
  if ph then entry.phonetic = clean(decode_entities(ph)) end

  -- translation block: <div id="ExpFCchild" class="expDiv"> ... <div class="exp"><ol><li>...</li></ol></div>
  local block = html:match('id="ExpFCchild"[^>]*>(.-)<div id="trans"')
    or html:match('id="ExpFCchild"[^>]*>(.-)</div>%s*</div>')
  if block then
    local exp = block:match('<div class="exp">(.-)</div>')
    local lines = {}
    if exp then
      for li in exp:gmatch('<li>(.-)</li>') do
        local t = clean(decode_entities(strip_tags(li)))
        if t ~= '' then lines[#lines + 1] = t end
      end
      if #lines == 0 then
        local t = clean(decode_entities(strip_tags(exp)))
        if t ~= '' then lines[#lines + 1] = t end
      end
    end
    entry.translation = table.concat(lines, '\n')
  end

  if entry.translation ~= '' or entry.phonetic ~= '' then
    return entry
  end
  -- a normal Eudic dict page with no entry means the word is not found
  if html:find('欧路词典', 1, true) or html:find('英汉-汉英词典', 1, true) then
    return 'notfound'
  end
  return nil
end

-- ---- fetch scheduler: one request in flight at a time, guarded by seq
local state = { seq = 0, pending = nil }

local function ok_status(resp)
  local st = tonumber(resp.status or resp.code or 0)
  return st == 200
end

local function body_of(resp)
  local b = resp.body or resp.text or ''
  return type(b) == 'string' and b or ''
end

function M.keep(ms)
  pcall(function() ctx.net:keep_wifi(ms or 1) end)
end

function M.release()
  M.keep(1)
end

function M.cancel()
  state.seq = state.seq + 1
  state.pending = nil
end

function M.in_flight()
  return state.pending and state.pending.word or nil
end

function M.fetch(word, cb)
  state.seq = state.seq + 1
  local seq = state.seq
  local p = { word = word, seq = seq, step = 0, done = false }
  state.pending = p
  M.keep(5 * 60 * 1000)

  local function finish(result)
    if p.done or state.seq ~= seq then return end
    p.done = true
    if state.pending == p then state.pending = nil end
    result = result or {}
    result.word = word
    if cb then cb(result) end
  end

  local function request(url, handler)
    local function guarded(resp)
      if p.done or state.seq ~= seq then return end
      handler(resp)
    end
    local ok = pcall(function()
      ctx.net:request({ url = url, method = 'GET', timeout_ms = TIMEOUT_MS }, function(_c, resp)
        guarded(resp)
      end)
    end)
    if not ok then guarded(nil) end
  end

  local do_eudic, do_youdao

  do_eudic = function(youdao_notfound)
    p.step = p.step + 1
    local step = p.step
    ctx:after(GUARD_MS, function()
      if not p.done and state.seq == seq and p.step == step then
        finish({ kind = 'fail', err = 'timeout' })
      end
    end)
    request(EUDIC_URL .. urlencode(word), function(resp)
      if p.step ~= step then return end
      if resp and ok_status(resp) then
        local r = M.parse_eudic(body_of(resp))
        if type(r) == 'table' then
          finish({ kind = 'eudic', entry = r })
          return
        elseif r == 'notfound' and youdao_notfound then
          finish({ kind = 'notfound' })
          return
        end
      end
      finish({ kind = 'fail', err = 'eudic_failed' })
    end)
  end

  do_youdao = function()
    p.step = p.step + 1
    local step = p.step
    ctx:after(GUARD_MS, function()
      if not p.done and state.seq == seq and p.step == step then
        finish({ kind = 'fail', err = 'timeout' })
      end
    end)
    request(YOUDAO_URL .. urlencode(word), function(resp)
      if p.step ~= step then return end
      if resp and ok_status(resp) then
        local r = M.parse_youdao(body_of(resp))
        if type(r) == 'table' then
          finish({ kind = 'youdao', entry = r })
          return
        elseif r == 'notfound' then
          do_eudic(true)
          return
        end
      end
      do_eudic(false)
    end)
  end

  pcall(do_youdao)
  return seq
end

return M

-- Small drawing helpers for the wordbook pages (spec 5.5): fit, wrap, header.

local M = {}

local function fwidth(fontname, s)
  return kit.width(kit.font(fontname), s)
end

-- byte offset of the end of the first n UTF-8 characters
local function u8_prefix(s, n)
  if n <= 0 then return '' end
  local off = utf8.offset(s, n + 1)
  if not off then return s end
  return s:sub(1, off - 1)
end

-- Truncate s to fit maxw pixels, ending with a UTF-8 ellipsis when cut.
function M.fit(s, fontname, maxw)
  s = tostring(s or '')
  if fwidth(fontname, s) <= maxw then return s end
  local total = utf8.len(s)
  if not total then return kit.short(s, math.max(1, math.floor(maxw / 12))) end
  local lo, hi = 0, total
  while lo < hi do
    local mid = (lo + hi + 1) // 2
    if fwidth(fontname, u8_prefix(s, mid) .. '…') <= maxw then lo = mid else hi = mid - 1 end
  end
  if lo <= 0 then
    if fwidth(fontname, '…') <= maxw then return '…' end
    return ''
  end
  return u8_prefix(s, lo) .. '…'
end

-- Split on '\n', wrap each paragraph to maxw, keep at most max_n lines.
-- When lines are dropped, the last kept line ends with '…'.
function M.lines(s, fontname, maxw, max_n)
  s = tostring(s or '')
  local all = {}
  for para in (s .. '\n'):gmatch('([^\n]*)\n') do
    local wrapped = kit.wrap(para, fontname, maxw)
    for i = 1, #wrapped do
      all[#all + 1] = M.fit(wrapped[i], fontname, maxw)
    end
  end
  if max_n and #all > max_n then
    local out = {}
    for i = 1, max_n do out[i] = all[i] end
    out[max_n] = M.fit(all[max_n] .. '…', fontname, maxw)
    return out
  end
  return all
end

-- Top bar: title (large) at the left, optional right label (small), rule below.
function M.header(gg, title, right)
  local tf = kit.font('large')
  gg:text(24, 16, M.fit(title or '', 'large', right and 320 or 432), { font = tf })
  if right and right ~= '' then
    local rf = kit.font('small')
    right = M.fit(right, 'small', 140)
    gg:text(kit.W - 24 - kit.width(rf, right), 24, right, { font = rf })
  end
  gg:line(24, 60, kit.W - 24, 60, { line_width = 2 })
end

return M

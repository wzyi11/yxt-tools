-- Minimal JSON decoder (spec 5.6). Returns Lua tables; arrays are 1..n sequences.
-- Raises an error on malformed input. Handles \uXXXX and surrogate pairs.

local M = {}

local function utf8_char(cp)
  if cp < 0x80 then return string.char(cp)
  elseif cp < 0x800 then
    return string.char(0xC0 | (cp >> 6), 0x80 | (cp & 0x3F))
  elseif cp < 0x10000 then
    return string.char(0xE0 | (cp >> 12), 0x80 | ((cp >> 6) & 0x3F), 0x80 | (cp & 0x3F))
  else
    return string.char(0xF0 | (cp >> 18), 0x80 | ((cp >> 12) & 0x3F),
                       0x80 | ((cp >> 6) & 0x3F), 0x80 | (cp & 0x3F))
  end
end

function M.decode(s)
  if type(s) ~= 'string' then error('json: expected string', 0) end
  local pos = 1
  local n = #s
  local function err(msg) error('json: ' .. msg .. ' at ' .. pos, 0) end
  local function skip()
    while pos <= n do
      local c = s:sub(pos, pos)
      if c == ' ' or c == '\t' or c == '\n' or c == '\r' then pos = pos + 1 else break end
    end
  end
  local parse_value

  local function parse_string()
    pos = pos + 1 -- opening quote
    local out = {}
    while true do
      if pos > n then err('unterminated string') end
      local c = s:sub(pos, pos)
      if c == '"' then pos = pos + 1; break end
      if c == '\\' then
        local e = s:sub(pos + 1, pos + 1)
        if e == '"' or e == '\\' or e == '/' then out[#out + 1] = e; pos = pos + 2
        elseif e == 'n' then out[#out + 1] = '\n'; pos = pos + 2
        elseif e == 't' then out[#out + 1] = '\t'; pos = pos + 2
        elseif e == 'r' then out[#out + 1] = '\r'; pos = pos + 2
        elseif e == 'b' then out[#out + 1] = '\b'; pos = pos + 2
        elseif e == 'f' then out[#out + 1] = '\f'; pos = pos + 2
        elseif e == 'u' then
          local hex = s:sub(pos + 2, pos + 5)
          if #hex < 4 or not hex:match('^%x%x%x%x$') then err('bad \\u escape') end
          local cp = tonumber(hex, 16)
          pos = pos + 6
          if cp >= 0xD800 and cp <= 0xDBFF and s:sub(pos, pos + 1) == '\\u' then
            local hex2 = s:sub(pos + 2, pos + 5)
            if #hex2 == 4 and hex2:match('^%x%x%x%x$') then
              local low = tonumber(hex2, 16)
              if low >= 0xDC00 and low <= 0xDFFF then
                cp = 0x10000 + (cp - 0xD800) * 0x400 + (low - 0xDC00)
                pos = pos + 6
              end
            end
          end
          out[#out + 1] = utf8_char(cp)
        else err('bad escape') end
      else
        local start = pos
        while pos <= n do
          local d = s:sub(pos, pos)
          if d == '"' or d == '\\' then break end
          pos = pos + 1
        end
        out[#out + 1] = s:sub(start, pos - 1)
      end
    end
    return table.concat(out)
  end

  local function parse_number()
    local num = s:sub(pos):match('^-?%d+%.?%d*[eE]?[+-]?%d*')
    if not num or num == '' or num == '-' then err('bad number') end
    pos = pos + #num
    local v = tonumber(num)
    if not v then err('bad number') end
    return v
  end

  local function parse_array()
    pos = pos + 1
    local arr = {}
    skip()
    if s:sub(pos, pos) == ']' then pos = pos + 1; return arr end
    while true do
      arr[#arr + 1] = parse_value()
      skip()
      local c = s:sub(pos, pos)
      if c == ',' then pos = pos + 1
      elseif c == ']' then pos = pos + 1; return arr
      else err('expected , or ]') end
    end
  end

  local function parse_object()
    pos = pos + 1
    local obj = {}
    skip()
    if s:sub(pos, pos) == '}' then pos = pos + 1; return obj end
    while true do
      skip()
      if s:sub(pos, pos) ~= '"' then err('expected key string') end
      local key = parse_string()
      skip()
      if s:sub(pos, pos) ~= ':' then err('expected :') end
      pos = pos + 1
      obj[key] = parse_value()
      skip()
      local c = s:sub(pos, pos)
      if c == ',' then pos = pos + 1
      elseif c == '}' then pos = pos + 1; return obj
      else err('expected , or }') end
    end
  end

  function parse_value()
    skip()
    local c = s:sub(pos, pos)
    if c == '{' then return parse_object()
    elseif c == '[' then return parse_array()
    elseif c == '"' then return parse_string()
    elseif c == 't' then
      if s:sub(pos, pos + 3) == 'true' then pos = pos + 4; return true end
      err('bad literal')
    elseif c == 'f' then
      if s:sub(pos, pos + 4) == 'false' then pos = pos + 5; return false end
      err('bad literal')
    elseif c == 'n' then
      if s:sub(pos, pos + 3) == 'null' then pos = pos + 4; return nil end
      err('bad literal')
    elseif c == '-' or (c >= '0' and c <= '9') then return parse_number()
    elseif c == '' then err('unexpected end')
    else err('unexpected character') end
  end

  local v = parse_value()
  skip()
  if pos <= n then err('trailing data') end
  return v
end

return M

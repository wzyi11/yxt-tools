"""XHarness: the XteinkStuff PC harness plus the extra fake host surfaces the wordbook tests need.

The XteinkStuff tree is only read, never modified: this subclass re-implements Harness.__init__
so the extra fakes (ctx.data, ctx.net, ctx.input.text, ctx.dialog, ctx.clock.now, timers pump)
exist before the app's on_load runs.

Lua strings are byte strings; the runtime uses latin-1 so UTF-8 bytes pass through unchanged.
Use h.lua(py_text) to send text to Lua and h.text(lua_str) to read it back.
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.abspath(os.path.join(ROOT, '..', 'XteinkStuff', 'tools'))
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)

import harness  # noqa: E402
from lupa import lua55  # noqa: E402


EXTRA_LUA = r'''
local function M(t)
  local out = {}
  for k, f in pairs(t) do out[k] = function(self, ...) return f(...) end end
  return out
end
INPUT_QUEUE = {}
DIALOGS = {}
TOASTS = {}
NET_PENDING = {}
KEEP_WIFI = {}
NOW = 1766500000
AUTO_CONFIRM = true
LAST_RESULT = nil
RESULT_N = 0
DATA_FAIL = {}
FAIL_WRITE = false
local _orig_write = ctx.storage.write
local _orig_remove = ctx.storage.remove
ctx.storage.write = function(self, name, data)
  if FAIL_WRITE then error('injected storage write failure') end
  return _orig_write(self, name, data)
end
ctx.storage.remove = function(self, name)
  if FAIL_WRITE then error('injected storage remove failure') end
  return _orig_remove(self, name)
end
function __set_fail_write(v) FAIL_WRITE = (v ~= false and v ~= nil) end
ctx.clock = M({ millis = function() fake = fake + 137 return fake end,
                now = function() return { epoch_sec = NOW, local_sec = NOW } end })
ctx.storage.exists = function(self, name) return store[name] ~= nil end
ctx.storage.size = function(name) local s = store[name] return s and #s or nil end
ctx.storage.usage = function(self)
  local n, b = 0, 0
  for k, v in pairs(store) do n = n + 1; b = b + #v end
  return { used_bytes = b, max_bytes = 134217728, used_files = n, max_files = 512 }
end
local function data_max(opts)
  if type(opts) == 'table' then return opts.max_bytes or opts.maxb end
  if type(opts) == 'number' then return opts end
  return nil
end
-- ctx.package mirrors the real device data section API (firmware-notes / Rim Runner 0.18.1):
--   pkg:exists(name) / size(name) / read_text(name) -> text, err / open_text(name, opts) -> reader
-- reader: read_line() / seek(bytes) / close()
local pkg_methods = {
  exists = function(name)
    if DATA_FAIL[name] then return false end
    return data_read(name, nil) ~= nil
  end,
  size = function(name)
    if DATA_FAIL[name] then return nil end
    local s = data_read(name, nil)
    return s and #s or nil
  end,
  read_text = function(name, opts)
    if opts ~= nil then error('bad argument (read_text takes only the name)') end
    if DATA_FAIL[name] then return nil, 'injected data failure: ' .. tostring(name) end
    local s = data_read(name, nil)
    if s == nil then return nil, 'not_found' end
    return s
  end,
  open_text = function(name, opts)
    if DATA_FAIL[name] then return nil, 'injected data failure: ' .. tostring(name) end
    local maxb = data_max(opts)
    local s = data_read(name, maxb)
    if s == nil then return nil, 'not_found' end
    local pos = 1
    return {
      read_line = function(self2)
        if pos > #s then return nil end
        local nl = s:find('\n', pos, true)
        local line
        if nl then line = s:sub(pos, nl - 1); pos = nl + 1
        else line = s:sub(pos); pos = #s + 1 end
        return line
      end,
      seek = function(self2, n) pos = math.floor(n) + 1 return true end,
      close = function(self2) end,
    }
  end,
}
ctx.package = M(pkg_methods)
-- note: the real firmware exposes the data section as ctx.package (Rim Runner / device notes); ctx.data is not assumed

ctx.net = M({
  request = function(opts, cb)
    NET_PENDING[#NET_PENDING + 1] = { o = opts, cb = cb }
    return true
  end,
  keep_wifi = function(ms) KEEP_WIFI[#KEEP_WIFI + 1] = ms return true end,
})
ctx.input = {
  text = function(self, opts, fn)
    if #INPUT_QUEUE == 0 then error('no input queued') end
    local s = table.remove(INPUT_QUEUE, 1)
    fn(ctx, s)          -- device signature: fn(ctx, text)
  end,
}
ctx.dialog = M({
  confirm = function(opts, fn) DIALOGS[#DIALOGS + 1] = opts fn(ctx, AUTO_CONFIRM) return true end,  -- fn(ctx, true/false)
  toast = function(s) TOASTS[#TOASTS + 1] = s return true end,
})
function __pump()
  local t = timers
  timers = {}
  for i = 1, #t do t[i]() end
  return #t
end
function __set_clock_now(sec) NOW = sec end
function __data_fail(name) DATA_FAIL[name] = true end
function __store_set(name, text) store[name] = text end
function __store_get(name) return store[name] end
function __store_del(name) store[name] = nil end
function __store_keys()
  local out = {}
  for k in pairs(store) do out[#out + 1] = k end
  table.sort(out)
  return out
end
function __input_push(s) table.insert(INPUT_QUEUE, s) end
function __toasts()
  local out = {}
  for i = 1, #TOASTS do out[i] = TOASTS[i] end
  return out
end
function __dialogs()
  local out = {}
  for i = 1, #DIALOGS do out[i] = DIALOGS[i] end
  return out
end
function __keep_wifi()
  local out = {}
  for i = 1, #KEEP_WIFI do out[i] = KEEP_WIFI[i] end
  return out
end
function __net_count() return #NET_PENDING end
function __net_url(i) return NET_PENDING[i].o.url end
function __net_pop_and_call(i, status, body)
  local e = table.remove(NET_PENDING, i)
  if not e then return false end
  e.cb(ctx, { status = status, body = body })
  return true
end
function __do_fetch(word)
  LAST_RESULT = nil
  __TEST.api.online.fetch(word, function(res) LAST_RESULT = res; RESULT_N = RESULT_N + 1 end)
end
function __get_result_n() return RESULT_N end
function __reset_result_n() RESULT_N = 0 end
function __rect_center(page, name)
  local R = __TEST.api.R
  local list = R and R[page]
  if not list then return nil end
  for i = 1, #list do
    local r = list[i]
    if r.name == name then return r.x + (r.w // 2), r.y + (r.h // 2) end
  end
  return nil
end
function __has_rect(page, name)
  local R = __TEST.api.R
  local list = R and R[page]
  if not list then return false end
  for i = 1, #list do
    if list[i].name == name then return true end
  end
  return false
end
function __run_fetch(word)
  __TEST.api.online.fetch(word, function(res) LAST_RESULT = res; RESULT_N = RESULT_N + 1 end)
end
'''


def _lua_to_py(v, textfn):
    """Convert lupa values (tables/strings) to Python; strings are decoded as UTF-8."""
    if v is None:
        return None
    if isinstance(v, str):
        return textfn(v)
    if isinstance(v, bytes):
        return v.decode('utf-8', 'replace')
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return v
    # lupa table
    try:
        keys = list(v.keys())
    except Exception:
        return v
    if not keys:
        return {}
    if all(isinstance(k, int) for k in keys) and sorted(keys) == list(range(1, len(keys) + 1)):
        return [_lua_to_py(v[i], textfn) for i in range(1, len(keys) + 1)]
    return {_lua_to_py(k, textfn): _lua_to_py(v[k], textfn) for k in keys}


class XHarness(harness.Harness):
    def __init__(self, build_dir, data_dir=None, fail_data=(), auto_confirm=True, now=1766500000, store=None):
        self.L = lua55.LuaRuntime(unpack_returned_tuples=True, encoding='latin-1')
        self.ops, self.imgs = [], {}
        self.fail_images = None
        self.build_dir = os.path.abspath(build_dir)
        self.data_dir = data_dir or os.path.join(self.build_dir, 'data')
        self.data_map = {}
        if os.path.isdir(self.data_dir):
            for fn in os.listdir(self.data_dir):
                p = os.path.join(self.data_dir, fn)
                if os.path.isfile(p):
                    with open(p, 'rb') as f:
                        self.data_map[fn] = f.read().decode('latin-1')
        self.fail_data = set(fail_data)
        self.net_patterns = {}
        g = self.L.globals()
        g.rec = lambda *a: self.ops.append(a)
        g.pydecode = self._decode
        g.data_read = self._data_read
        self.L.execute(harness.CTX)
        self.L.execute(EXTRA_LUA)
        for name in self.fail_data:
            self._lfn('data_fail')(name)
        self._lfn('set_clock_now')(1766500000 if now is None else int(now))
        self.L.execute("AUTO_CONFIRM = " + ("true" if auto_confirm else "false"))
        if store:
            for k, v in store.items():
                self._lfn('store_set')(k, self.lua(v))
        self.L.execute("dofile('%s/index.lua')" % self.build_dir.replace('\\', '/'))
        self.G = g
        if g.on_load:
            g.on_load(g.ctx)
        self.api = self.L.eval('__TEST.api')

    def _lfn(self, name):
        """The Lua helper __<name> defined in EXTRA_LUA (call it directly with Python args)."""
        return self.L.eval('__' + name)

    def tab(self, obj):
        """Convert Python dict/list/str into Lua tables/strings (UTF-8 safe)."""
        if isinstance(obj, dict):
            return self.L.table(**{str(k): self.tab(v) for k, v in obj.items()})
        if isinstance(obj, (list, tuple)):
            return self.L.table(*[self.tab(v) for v in obj])
        if isinstance(obj, str):
            return self.lua(obj)
        return obj

    def py(self, v):
        """Convert a Lua value/table into Python, decoding strings as UTF-8."""
        return _lua_to_py(v, self.text)

    # ---- byte-safe text helpers
    @staticmethod
    def lua(s):
        if isinstance(s, bytes):
            return s.decode('latin-1')
        return s.encode('utf-8').decode('latin-1')

    @staticmethod
    def text(s):
        if s is None:
            return None
        if isinstance(s, bytes):
            return s.decode('utf-8', 'replace')
        return s.encode('latin-1').decode('utf-8', 'replace')

    # ---- data fake
    def _data_read(self, name, maxb=None):
        name = name.encode('latin-1').decode('ascii') if isinstance(name, str) else str(name)
        if name in self.fail_data:
            raise RuntimeError('injected data failure: ' + name)
        s = self.data_map.get(name)
        if s is None:
            return None
        if maxb is not None and len(s) > int(maxb):
            raise RuntimeError('data file too large: ' + name)
        return s

    def set_data_fail(self, *names):
        for name in names:
            self.fail_data.add(name)

    # ---- storage helpers
    def store_set(self, name, text):
        self._lfn('store_set')(name, self.lua(text))

    def store_get(self, name):
        v = self._lfn('store_get')(name)
        return self.text(v) if v is not None else None

    def store_del(self, name):
        self._lfn('store_del')(name)

    def store_keys(self):
        return [self.text(s) for s in self._lfn('store_keys')().values()]

    # ---- input / dialog / clock helpers
    def set_input(self, s):
        self._lfn('input_push')(self.lua(s))

    def toasts(self):
        return [self.text(s) for s in self._lfn('toasts')().values()]

    def dialogs(self):
        return [_lua_to_py(d, self.text) for d in self._lfn('dialogs')().values()]

    def set_fail_write(self, flag=True):
        self._lfn('set_fail_write')(bool(flag))

    def set_now(self, sec):
        self._lfn('set_clock_now')(int(sec))

    def pump(self):
        return int(self._lfn('pump')())

    # ---- net fake
    def net_set(self, patterns):
        """patterns: { substring_of_url: (status, body_text) | callable(url, opts)->(status,body)|None }"""
        self.net_patterns = dict(patterns)

    def _net_match(self, url):
        for key, val in self.net_patterns.items():
            if key in url:
                if callable(val):
                    val = val(url, None)
                return val
        return None

    def net_pending(self):
        return int(self.L.eval('#NET_PENDING'))

    def net_urls(self):
        n = int(self.L.eval('#NET_PENDING'))
        return [self.text(self._lfn('net_url')(i)) for i in range(1, n + 1)]

    def net_flush(self, limit=None):
        """Answer pending requests whose url matches a pattern; unmatched requests stay pending."""
        handled = 0
        while limit is None or handled < limit:
            n = int(self.L.eval('#NET_PENDING'))
            if n == 0:
                break
            idx, resp = None, None
            for i in range(1, n + 1):
                url = self.text(self._lfn('net_url')(i))
                r = self._net_match(url)
                if r is not None:
                    idx, resp = i, r
                    break
            if idx is None:
                break
            status, body = resp
            self._lfn('net_pop_and_call')(idx, int(status) if status is not None else 0,
                                          self.lua(body if body is not None else ''))
            handled += 1
        return handled

    def keep_wifi_calls(self):
        return [int(x) for x in self._lfn('keep_wifi')().values()]

    # ---- rect / tap helpers
    def has_rect(self, page, name):
        return bool(self._lfn('has_rect')(page, name))

    def rect(self, page, name):
        self.draw()  # R is filled while drawing
        r = self._lfn('rect_center')(page, name)
        if r is None:
            raise KeyError('rect %s/%s not found' % (page, name))
        return r

    def tap_rect(self, page, name):
        ok = self._lfn('has_rect')(page, name)
        if not ok:
            self.draw()
            ok = self._lfn('has_rect')(page, name)
            if not ok:
                raise KeyError('rect %s/%s not found' % (page, name))
        cx, cy = self._lfn('rect_center')(page, name)
        self.tap(int(cx), int(cy))
        return self

    # ---- online helpers
    def fetch(self, word):
        self._lfn('run_fetch')(self.lua(word))

    def last_result(self):
        return _lua_to_py(self.L.globals().LAST_RESULT, self.text)

    def result_count(self):
        return int(self._lfn('get_result_n')())

    def reset_result_count(self):
        self._lfn('reset_result_n')()

    # ---- ops inspection helpers
    def texts(self):
        out = []
        for op in self.draw():
            if op[0] == 'text':
                out.append(self.text(op[3]))
        return out

    def render_png(self, path):
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        return self.render(path)


# ---------------- build helper shared by all tests ----------------

def build_app(project='apps/wordbook', extra=()):
    """Run XteinkStuff tools/build_app.py PROJECT --no-pack from the repo root."""
    proj = os.path.abspath(os.path.join(ROOT, project))
    cmd = [sys.executable, os.path.join(TOOLS, 'build_app.py'), proj, '--no-pack'] + list(extra)
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding='utf-8', errors='replace')
    return r


def make_harness(project='apps/wordbook', **kw):
    """Build (no-pack) then return an XHarness on the build directory."""
    return XHarness(os.path.join(ROOT, project, 'build'), **kw)

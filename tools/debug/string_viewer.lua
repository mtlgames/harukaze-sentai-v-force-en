-- In-game string viewer for Harukaze Sentai V-Force (PS1).
-- Boots cold via tools/debug/warp.lua (SCENE='stage01_dialogue' or 'options_glossary_entry'),
-- waits for the game's real TAK text box to open, then injects each requested string into
-- free space (offset 0x3000) of the live 0x4000-byte decompressed TAK buffer in RAM.
-- Every string renders through the game's own 0x8001C23C renderer, logs "TEXT <id>" for
-- textcover.py, and writes one PNG shot per page.
--
-- Driven by tools/debug/viewer.py, or directly via emu.py:
--   emu.py ROM --out DIR --script tools/debug/string_viewer.lua \
--       --var "VIEW_FILE='work/qa/viewer/batch.lua'" --var "VIEW_BOX='dialogue'" --frames 8000 --sheet

local function peek(a) return PCSX.getMemPtr()[a % 0x200000] end
local function poke(a, v) PCSX.getMemPtr()[a % 0x200000] = v % 256 end
local function peek16(a)
  local m = PCSX.getMemPtr()
  local o = a % 0x200000
  return m[o] + m[o + 1] * 256
end
local function poke16(a, v)
  local m = PCSX.getMemPtr()
  local o = a % 0x200000
  m[o] = v % 256
  m[o + 1] = math.floor(v / 256) % 256
end
local function peek32(a)
  local m = PCSX.getMemPtr()
  local o = a % 0x200000
  return m[o] + m[o + 1] * 256 + m[o + 2] * 65536 + m[o + 3] * 16777216
end

local WIN_X      = 0x8006F488
local WIN_Y      = 0x8006F48A
local DISC_NUM   = 0x8007F727
local STAGE_NUM  = 0x8007F8E6
local ALLY_CNT   = 0x8007F8E4
local TAK_SC0    = 0x80067F9C
local TAK_SC1    = 0x80067F9E
local TAK_RUN    = 0x8007F71C
local TAK_CTX    = 0x80067DC4  -- active TAK VM context ptr (0x140($gp))
local PILOT0_LV  = 0x8007F850
local FLAG_BASE  = 0x8007F788
local GVAR_BASE  = 0x8006F684
local PAD_HOLD   = 0x80067DC0  -- 0x13c($gp), set to 0x60 while 0x8001D998 waits for Circle

local INJECT_OFF = 0x3000      -- free area inside the 0x4000-byte TAK decomp buffer (max retail script = 0x2958)

if not VIEW_FILE then error("string_viewer.lua: set --var \"VIEW_FILE='path/to/batch.lua'\"") end
local ITEMS = dofile(VIEW_FILE)
if type(ITEMS) ~= "table" or #ITEMS == 0 then error("string_viewer.lua: empty ITEMS in " .. VIEW_FILE) end
local BOX = VIEW_BOX or "dialogue"  -- "dialogue" (portrait box 208x64) or "glossary" (wide box 288x160)

local function set_flag(id)
  local a = FLAG_BASE + math.floor(id / 8)
  local b = math.floor(128 / (2 ^ (id % 8)))
  local v = peek(a)
  if math.floor(v / b) % 2 == 0 then poke(a, v + b) end
end

local function is_valid_disc()
  local d = peek(DISC_NUM)
  return d >= 1 and d <= 3
end

local function push_moves(key, count, gap)
  for _ = 1, count do L.press(key, 6); L.press("-", gap or 16) end
end

-- Build TAK bytecode at buf + INJECT_OFF for one string item:
--   op 0x1C ("$C" + chunk1), optional extra 0x1C chunks for strings > 230 bytes,
--   op 0x1D (wait for Circle), op 0x02 (goto INJECT_OFF).
-- Strips trailing '_' so we control the final button wait cleanly with op 0x1D,
-- and returns the number of mid-string '_' page waits (each needs a shot + circle press)
-- and the number of ',' 30-frame pauses (to compute wait time).
local function inject_string(buf_addr, raw_bytes)
  -- Strip trailing '_' (0x5F) so op 0x1D handles the final wait cleanly
  local s = raw_bytes
  while #s > 0 and s:byte(#s) == 0x5F and (#s < 2 or s:byte(#s - 1) ~= 0x26) do
    s = s:sub(1, #s - 1)
  end
  -- Count unescaped '_' page breaks and ','/'|' pauses (skipping Shift-JIS 2-byte chars & '&' escapes)
  -- Original JP uses ',' (0x2C) for 30-frame pause; EN engine remapped pause to '|' (0x7C).
  local pause_byte = (PAUSE_BYTE or 0x7C)
  local mid_waits = 0
  local pauses = 0
  local i = 1
  while i <= #s do
    local b = s:byte(i)
    if (b >= 0x81 and b <= 0x9F) or (b >= 0xE0 and b <= 0xFC) then
      i = i + 2
    elseif b == 0x26 then
      i = i + 2 -- '&' literal escape
    elseif b == 0x5F then
      mid_waits = mid_waits + 1
      i = i + 1
    elseif b == pause_byte then
      pauses = pauses + 1
      i = i + 1
    else
      i = i + 1
    end
  end

  -- Prepend "$C" unless string already starts with "$C"
  if s:sub(1, 2) ~= "$C" then s = "$C" .. s end

  local pos = buf_addr + INJECT_OFF
  local idx = 1
  while idx <= #s do
    -- Split safely on character boundaries (max 230 bytes per 0x1C op)
    local lim = math.min(#s, idx + 229)
    local k = idx
    while k < lim do
      local b = s:byte(k)
      if (b >= 0x81 and b <= 0x9F) or (b >= 0xE0 and b <= 0xFC) or b == 0x26 or b == 0x23 then
        if k + 1 > lim then break end
        k = k + 2
      elseif b == 0x24 then
        if k + 2 > lim then break end
        k = k + 2
      else
        k = k + 1
      end
    end
    if k == idx then k = lim end
    local chunk = s:sub(idx, k)
    idx = k + 1

    local op_len = 5 + #chunk + 1
    poke(pos, 0x1C); poke(pos + 1, op_len); poke(pos + 2, 0x01)
    poke(pos + 3, 0x00); poke(pos + 4, 0x00)
    for c = 1, #chunk do poke(pos + 4 + c, chunk:byte(c)) end
    poke(pos + 5 + #chunk, 0x00)
    pos = pos + op_len
  end
  -- op 0x1D: wait for Circle
  poke(pos, 0x1D); poke(pos + 1, 0x03); poke(pos + 2, 0x00)
  pos = pos + 3
  -- op 0x02: goto INJECT_OFF
  poke(pos, 0x02); poke(pos + 1, 0x07); poke(pos + 2, 0x01)
  poke(pos + 3, 0x00); poke(pos + 4, 0x00)
  poke16(pos + 5, INJECT_OFF)

  return mid_waits, pauses
end

local phase = 0
local pf = 0
local cur_idx = 0
local pages_left = 0
local page_no = 0
local wait_until = 0
local ctx_addr = 0
local buf_addr = 0

L.on_frame(function(n)
  -- Phase 0..4: boot cleanly into the requested box (dialogue or glossary)
  if phase == 0 then
    local wx = peek16(WIN_X)
    if is_valid_disc() and (wx == 0x60 or wx == 0x80) and peek16(WIN_Y) == 0xC0 then
      if BOX == "glossary" then poke16(GVAR_BASE + 2, 16) end
      L.press("-", 15); L.press("start", 6)
      phase = 1; pf = n
    elseif is_valid_disc() and (n % 45 == 0) and L.route_done() then
      L.press("circle", 6)
    end
    return
  end

  if phase == 1 then
    if is_valid_disc() and peek16(WIN_X) == 0x70 and peek16(WIN_Y) == 0x88 then
      L.press("-", 15)
      if BOX == "glossary" then
        poke16(GVAR_BASE + 2, 16)
        push_moves("down", 4, 18)
        L.press("circle", 6)
        phase = 10; pf = n
      else
        L.press("circle", 6)
        phase = 20; pf = n
      end
    end
    return
  end

  -- Glossary box bootstrap
  if phase == 10 then
    poke16(GVAR_BASE + 2, 16)
    if L.route_done() and peek16(WIN_X) == 0x60 and peek16(WIN_Y) == 0x98 and (n - pf >= 380) then
      push_moves("down", 3, 18); L.press("circle", 6)
      phase = 11; pf = n
    end
    return
  end
  if phase == 11 then
    poke16(GVAR_BASE + 2, 16)
    if L.route_done() and peek16(WIN_X) == 0x10 and peek16(WIN_Y) == 0x38 then
      L.press("-", 20); L.press("circle", 6)
      phase = 12; pf = n
    end
    return
  end
  if phase == 12 then
    if L.route_done() and (peek16(TAK_SC0) == 25 or peek16(TAK_SC1) == 25) and peek(TAK_RUN) == 1 and (n - pf >= 80) then
      phase = 50; pf = n
    end
    return
  end

  -- Stage 1 dialogue box bootstrap
  if phase == 20 then
    if peek(STAGE_NUM) == 1 and peek16(PILOT0_LV) > 0 then
      set_flag(0x64)
      phase = 21; pf = n
    end
    return
  end
  if phase == 21 then
    if (peek16(TAK_SC0) == 18 or peek16(TAK_SC1) == 18) and peek(TAK_RUN) == 1 then
      phase = 22; pf = n
    end
    return
  end
  if phase == 22 then
    if n - pf == 170 then
      L.press("down", 6); L.press("-", 18); L.press("circle", 6)
      phase = 23; pf = n
    end
    return
  end
  if phase == 23 then
    if peek(ALLY_CNT) > 0 and peek(TAK_RUN) == 1 and peek16(WIN_X) == 0x60 and peek16(WIN_Y) == 0x98 then
      if n - pf > 60 then
        phase = 50; pf = n
      end
    end
    return
  end

  -- Phase 50: Dialogue box is open and waiting on button press! Grab TAK ctx & buffer, inject item 1.
  if phase == 50 then
    if n - pf < 20 then return end
    ctx_addr = peek32(TAK_CTX)
    buf_addr = peek32(ctx_addr)
    L.log(string.format("VIEWER_READY box=%s ctx=%08x buf=%08x items=%d frame=%d", BOX, ctx_addr, buf_addr, #ITEMS, n))
    cur_idx = 1
    local item = ITEMS[cur_idx]
    local mw, pauses = inject_string(buf_addr, item.bytes)
    poke16(ctx_addr + 6, INJECT_OFF)
    pages_left = mw
    page_no = 1
    wait_until = n + 35 + pauses * 32
    L.press("circle", 6)
    phase = 51
    return
  end

  -- Phase 51: Wait for current page to finish rendering, shoot & log TEXT <id>, advance to next page/item
  if phase == 51 then
    if n < wait_until or not L.route_done() then return end
    local item = ITEMS[cur_idx]
    local shot_name = string.format("s%04d_%s_p%d.png", cur_idx, item.tag, page_no)
    L.shot(shot_name)
    if page_no == 1 then
      L.log(string.format("TEXT %s", item.id))
    end
    L.log(string.format("VIEW %d/%d id=%s tag=%s page=%d shot=%s frame=%d",
                        cur_idx, #ITEMS, item.id, item.tag, page_no, shot_name, n))
    if pages_left > 0 then
      pages_left = pages_left - 1
      page_no = page_no + 1
      wait_until = n + 30
      L.press("circle", 6)
      return
    end
    -- Move to next string item!
    cur_idx = cur_idx + 1
    if cur_idx > #ITEMS then
      L.log("VIEWER_DONE count=" .. #ITEMS .. " frame=" .. n)
      L.stop()
      return
    end
    local next_item = ITEMS[cur_idx]
    local mw, pauses = inject_string(buf_addr, next_item.bytes)
    poke16(ctx_addr + 6, INJECT_OFF)
    pages_left = mw
    page_no = 1
    wait_until = n + 35 + pauses * 32
    L.press("circle", 6)
  end
end)

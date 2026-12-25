-- Runtime text-coverage logger for Harukaze Sentai V-Force (PS1).
-- Run alongside warp.lua with --debugger (PCSX-Redux QA fork: ~0.9s overhead per scene).
-- Logs "TEXT <HEXID>" once per unique translated string rendered or formatted by the game:
--   0x80xxxxxx : EXE string RAM address (in-place or relocated 0x801E3000+)
--   0x01xxxxxx : TAK script string  (0x01000000 | (script_idx << 12) | str_idx)
--   0x02xxxxxx : ETC/MACH.BIN name  (0x02000000 | record_idx)
--   0x03xxxxxx : ETC/PILOT.BIN name (0x03000000 | record_idx)
--   0x04xxxxxx : ETC/WEAPON.BIN name(0x04000000 | record_idx)

local META_PATH = META_FILE or ((ROOT or "") .. "build/tak_meta.lua")
local META = dofile(META_PATH)
local EXE_SET = META.exe or {}
local TAK_MAP = META.tak or {}

local MACH_PTR0   = 0x800680F8
local MACH_PTR1   = 0x800680FC
local PILOT_PTR   = 0x80068158
local WEAPON_PTR  = 0x8006807C
local TAK_BUF0    = 0x8006813C
local TAK_BUF1    = 0x80068140
local TAK_SC0     = 0x80067F9C
local TAK_SC1     = 0x80067F9E

local seen = {}

local function peek16(a)
  local m = PCSX.getMemPtr()
  local o = a % 0x200000
  return m[o] + m[o + 1] * 256
end

local function peek32(a)
  local m = PCSX.getMemPtr()
  local o = a % 0x200000
  return m[o] + m[o + 1] * 256 + m[o + 2] * 65536 + m[o + 3] * 16777216
end

local function emit(id)
  if not seen[id] then
    seen[id] = true
    L.log(string.format("TEXT %08X", id))
  elseif L.text then  -- humanqa only: repeat reads keep a report's recency right
    L.text(id)
  end
end

local function check_ptr(p)
  if not p then return end
  -- PCSX-Redux registers may be signed 32-bit in Lua; normalize to unsigned 0..0xFFFFFFFF
  if p < 0 then p = p + 4294967296 end
  if p < 0x80010000 or p >= 0x80200000 then return end

  if EXE_SET[p] then
    emit(p)
    return
  end

  -- Check fixed name tables loaded into Region 0
  local mb0 = peek32(MACH_PTR0)
  if mb0 >= 0x80080000 and p >= mb0 and p < mb0 + 4092 then
    local rel = p - mb0
    if rel % 44 == 0 then
      emit(0x02000000 + math.floor(rel / 44))
      return
    end
  end
  local mb1 = peek32(MACH_PTR1)
  if mb1 >= 0x80080000 and p >= mb1 and p < mb1 + 4092 then
    local rel = p - mb1
    if rel % 44 == 0 then
      emit(0x02000000 + math.floor(rel / 44))
      return
    end
  end

  local pb = peek32(PILOT_PTR)
  if pb >= 0x80080000 and p >= pb and p < pb + 1536 then
    local rel = p - pb
    if rel % 32 == 0 then
      emit(0x03000000 + math.floor(rel / 32))
      return
    end
  end

  local wb = peek32(WEAPON_PTR)
  if wb >= 0x80080000 and p >= wb and p < wb + 3196 then
    local rel = p - wb
    if rel % 34 == 0 then
      emit(0x04000000 + math.floor(rel / 34))
      return
    end
  end

  -- Check live TAK decomp buffers (slot 0 and slot 1)
  local tb0 = peek32(TAK_BUF0)
  if tb0 >= 0x80080000 and p >= tb0 and p < tb0 + 0x4000 then
    local sc = peek16(TAK_SC0) - 1
    local tbl = TAK_MAP[sc]
    if tbl then
      local hid = tbl[p - tb0]
      if hid then emit(hid); return end
    end
  end
  local tb1 = peek32(TAK_BUF1)
  if tb1 >= 0x80080000 and p >= tb1 and p < tb1 + 0x4000 then
    local sc = peek16(TAK_SC1) - 1
    local tbl = TAK_MAP[sc]
    if tbl then
      local hid = tbl[p - tb1]
      if hid then emit(hid); return end
    end
  end
end

local function stack_arg(sp, off)
  if sp < 0 then sp = sp + 4294967296 end
  local a = sp + off
  if a < 0x80010000 or a >= 0x801FFFFC then return nil end
  return peek32(a)
end

-- Register exec hooks at script load (required by PCSX-Redux)
-- 1. win_puts(win=$a0, str=$a1)
L.on_exec(0x8001C23C, function()
  local r = PCSX.getRegisters().GPR.n
  check_ptr(r.a1)
end)

-- 2. win_choice(count=$a0, str=$a1, ...)
L.on_exec(0x8001D188, function()
  local r = PCSX.getRegisters().GPR.n
  check_ptr(r.a1)
end)

-- 3. win_printf(fmt=$a0, arg1=$a1, arg2=$a2, arg3=$a3, [0x10($sp)...])
L.on_exec(0x8001CAC0, function()
  local r = PCSX.getRegisters().GPR.n
  check_ptr(r.a0)
  check_ptr(r.a1)
  check_ptr(r.a2)
  check_ptr(r.a3)
  check_ptr(stack_arg(r.sp, 0x10))
  check_ptr(stack_arg(r.sp, 0x14))
end)

-- 4. sprintf(dst=$a0, fmt=$a1, arg1=$a2, arg2=$a3, [0x10($sp)...])
L.on_exec(0x8001916C, function()
  local r = PCSX.getRegisters().GPR.n
  check_ptr(r.a1)
  check_ptr(r.a2)
  check_ptr(r.a3)
  check_ptr(stack_arg(r.sp, 0x10))
  check_ptr(stack_arg(r.sp, 0x14))
end)

-- 5. strcpy(dst=$a0, src=$a1)
L.on_exec(0x800520A4, function()
  local r = PCSX.getRegisters().GPR.n
  check_ptr(r.a1)
end)

-- 6. Memory Card save icon title copy (exe_800117F8)
L.on_exec(0x8002C2E4, function()
  emit(0x800117F8)
end)

-- Helper script used by tools/debug/save.py when work/saves/base.mcd does not yet exist:
-- paired with tools/debug/warp.lua (SCENE='data_save'), confirms FILE 1 to write a fresh
-- authentic game-written BISLPS-00578V-FORCE memory card (memcard1.mcd).
local saved = false
local save_f = 0
L.on_frame(function(n)
  local m = PCSX.getMemPtr()
  local wx = m[0x6F488] + m[0x6F489] * 256
  local wy = m[0x6F48A] + m[0x6F48B] * 256
  if not saved and wx == 0x80 and wy == 0x78 and n > 2500 then
    saved = true
    save_f = n
    L.press("-", 20)
    L.press("circle", 6)
    L.log("SAVE_FILE1 at " .. n)
  elseif saved and n - save_f >= 280 then
    L.log("SAVE_DONE at " .. n)
    L.stop()
  end
end)

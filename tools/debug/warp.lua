-- Debug warp for Harukaze Sentai V-Force (PS1, 3 discs).
-- Boots cold, waits for a safe screen by RAM flags, warps to any scene/menu/stage/flow screen,
-- and logs SCENE_OK / SCENE_FAIL for scene_states.py regen.
--
-- Usage:
--   python -X utf8 tools/run_skill.py emu.py build/vforce_en_disc1.cue --out work/qa/warp \
--       --script tools/debug/warp.lua --var "SCENE='stage01_map'" --frames 4500 --sheet
-- Options (--var NAME=1):
--   GOD=1    Keep all ally units at max HP during battle
--   FAST=1   Skip text wait pauses where possible, unlock all Options entries
--   NOENC=1  Keep Battle Anim flag OFF for fast map-only combat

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

-- Key verified RAM addresses (SLPS_005.78 / .79 / .80):
local WIN_X      = 0x8006F488  -- u16 current active window X
local WIN_Y      = 0x8006F48A  -- u16 current active window Y
local WIN_W      = 0x8006F48C  -- u16 current active window W
local WIN_H      = 0x8006F48E  -- u16 current active window H
local DISC_NUM   = 0x8007F727  -- u8  current disc (1..3, set once DISK.ID is verified)
local STAGE_NUM  = 0x8007F8E6  -- u8  current stage (1..15)
local MAP_ID     = 0x8007F8E8  -- u8  loaded QMP map ID (1..9, 11..15)
local ALLY_CNT   = 0x8007F8E4  -- u8  ally unit count on map
local ENEM_CNT   = 0x8007F8E5  -- u8  enemy unit count on map
local ALLY_PTRS  = 0x8008293C  -- u32[32] ally unit pointers
local ENEM_PTRS  = 0x800829BC  -- u32[32] enemy unit pointers
local CUR_UNIT   = 0x80067CA0  -- u32 active unit pointer
local TAK_SC0    = 0x80067F9C  -- u16 loaded TAK script in slot 0 (1-indexed)
local TAK_SC1    = 0x80067F9E  -- u16 loaded TAK script in slot 1 (1-indexed)
local TAK_RUN    = 0x8007F71C  -- u8  TAK VM active flag
local FLAG_BASE  = 0x8007F788  -- flags 0x000..0x1FF (64 bytes, MSB-first)
local VAR_BASE   = 0x8007F7C8  -- vars  0x00..0x7F (u16[128])
local GFLAG_BASE = 0x8006F664  -- global flags 0x200..0x2FF
local GVAR_BASE  = 0x8006F684  -- global vars  0x80.. (var 0x81 = max stage unlocked)
local PILOT0_LV  = 0x8007F850  -- var 0x44 (set right after New Game passes disc check)
local VAR_PREP   = 0x8007F812  -- var 0x25 (set to 1 inside 017.bin ev 3 Pre-Stage Prep Menu)
local ENEM_GRID  = 0x800680EC  -- u32 ptr to 80x80 enemy occupancy grid (y*80 + x = enemy idx or 0xFF)
local FORCE_END  = 0x80067E6D  -- u8  force end current stage turn
local CHEAT_FLAG = 0x8007F721  -- u8  bit 0x10 enables Select+L2 retail cheat (018.bin ev 100)

local function set_flag(id)
  if id < 0x200 then
    local a = FLAG_BASE + math.floor(id / 8)
    local b = math.floor(128 / (2 ^ (id % 8)))
    local v = peek(a)
    if math.floor(v / b) % 2 == 0 then poke(a, v + b) end
  else
    local r = id - 0x200
    local a = GFLAG_BASE + math.floor(r / 8)
    local b = math.floor(128 / (2 ^ (r % 8)))
    local v = peek(a)
    if math.floor(v / b) % 2 == 0 then poke(a, v + b) end
  end
end

local function clear_flag(id)
  if id < 0x200 then
    local a = FLAG_BASE + math.floor(id / 8)
    local b = math.floor(128 / (2 ^ (id % 8)))
    local v = peek(a)
    if math.floor(v / b) % 2 == 1 then poke(a, v - b) end
  else
    local r = id - 0x200
    local a = GFLAG_BASE + math.floor(r / 8)
    local b = math.floor(128 / (2 ^ (r % 8)))
    local v = peek(a)
    if math.floor(v / b) % 2 == 1 then poke(a, v - b) end
  end
end

-- PROJECT 4: opt-in cheats, applied every frame
local function cheats()
  if GOD then
    local n = peek(ALLY_CNT)
    if n > 0 and n <= 32 then
      for i = 0, n - 1 do
        local u = peek32(ALLY_PTRS + i * 4)
        if u >= 0x80010000 and u < 0x801FF000 then
          local mach = peek32(u)
          if mach >= 0x80010000 and mach < 0x801FF000 then
            local maxhp = peek16(mach + 0x12)
            if maxhp > 0 and maxhp < 2000 then
              poke16(u + 0x38, maxhp)
            end
          end
        end
      end
    end
  end
  if FAST then
    -- Unlock all Options entries (var 0x81 = 16)
    if peek(DISC_NUM) >= 1 and peek(DISC_NUM) <= 3 then
      poke16(GVAR_BASE + 2, 16)
    end
  end
  if NOENC then
    -- Disable Battle Animation (global flag 0x206) for fast map-only combat
    if peek(DISC_NUM) >= 1 and peek(DISC_NUM) <= 3 then
      clear_flag(0x206)
    end
  end
end

local function push_moves(key, count, gap)
  gap = gap or 16
  for _ = 1, count do
    L.press(key, 6)
    L.press("-", gap)
  end
end

-- PROJECT 1 & 2: Scene definitions.
-- Every scene specifies a mode and parameters; the state machine advances on real RAM flags.
local SCENES = {
  -- Boot, title, and title submenus
  splash_ving          = { kind = "splash" },
  title_screen         = { kind = "title_screen" },
  title_menu           = { kind = "title_menu" },
  title_load           = { kind = "title_sub", downs = 2 },
  title_resume_empty   = { kind = "title_sub", downs = 3 },

  -- Options & submenus (all entries unlocked via var 0x81 = 16)
  options_menu         = { kind = "options", sub = nil },
  options_movie        = { kind = "options", sub = 0 },
  options_bgm          = { kind = "options", sub = 1 },
  options_bios_list    = { kind = "options", sub = 2 },
  options_bio_entry    = { kind = "options", sub = 2, open_entry = true },
  options_glossary_list  = { kind = "options", sub = 3 },
  options_glossary_entry = { kind = "options", sub = 3, open_entry = true },

  -- Pre-stage story, prep menu, equip screen
  stage01_opening      = { kind = "stage", stage = 1, stop_at = "opening_prompt" },
  stage01_dialogue     = { kind = "stage", stage = 1, stop_at = "dialogue" },
  stage02_prep         = { kind = "stage", stage = 2, stop_at = "prep" },
  stage02_equip        = { kind = "stage", stage = 2, stop_at = "equip" },
  stage02_equip_detail = { kind = "stage", stage = 2, stop_at = "equip_detail" },

  -- All 15 stages' tactical maps (with unit action menu open)
  stage01_map          = { kind = "stage", stage = 1,  stop_at = "map" },
  stage02_map          = { kind = "stage", stage = 2,  stop_at = "map" },
  stage03_map          = { kind = "stage", stage = 3,  stop_at = "map" },
  stage04_map          = { kind = "stage", stage = 4,  stop_at = "map" },
  stage05_map          = { kind = "stage", stage = 5,  stop_at = "map" },
  stage06_map          = { kind = "stage", stage = 6,  stop_at = "map" },
  stage07_map          = { kind = "stage", stage = 7,  stop_at = "map" },
  stage08_map          = { kind = "stage", stage = 8,  stop_at = "map" },
  stage09_map          = { kind = "stage", stage = 9,  stop_at = "map" },
  stage10_map          = { kind = "stage", stage = 10, stop_at = "map" },
  stage11_map          = { kind = "stage", stage = 11, stop_at = "map" },
  stage12_map          = { kind = "stage", stage = 12, stop_at = "map" },
  stage13_map          = { kind = "stage", stage = 13, stop_at = "map" },
  stage14_map          = { kind = "stage", stage = 14, stop_at = "map" },
  stage15_map          = { kind = "stage", stage = 15, stop_at = "map" },

  -- Tactical map actions, combat, options, and all 6 STS_BG status screens
  map_move             = { kind = "stage", stage = 1, stop_at = "map_move" },
  map_attack_weapon    = { kind = "stage", stage = 1, stop_at = "map_attack_weapon" },
  map_combat_preview   = { kind = "stage", stage = 1, stop_at = "map_combat_preview" },
  map_combat_battle    = { kind = "stage", stage = 1, stop_at = "map_combat_battle" },
  map_option           = { kind = "stage", stage = 2, stop_at = "map_option" },
  status_overview      = { kind = "stage", stage = 1, stop_at = "status", dir = nil },
  status_unit          = { kind = "stage", stage = 1, stop_at = "status", dir = "left" },
  status_pilot         = { kind = "stage", stage = 1, stop_at = "status", dir = "right" },
  status_weapon        = { kind = "stage", stage = 1, stop_at = "status", dir = "up" },
  status_option        = { kind = "stage", stage = 1, stop_at = "status", dir = "down" },

  -- Tactical map system menu, Force List (STS_BG[5]), Objective, Suspend, Config, Secret Cheat
  map_sysmenu          = { kind = "stage", stage = 1, stop_at = "sysmenu", sub = nil },
  map_forcelist        = { kind = "stage", stage = 1, stop_at = "sysmenu", sub = 0 },
  map_objective        = { kind = "stage", stage = 1, stop_at = "sysmenu", sub = 1 },
  map_suspend          = { kind = "stage", stage = 1, stop_at = "sysmenu", sub = 2 },
  map_config           = { kind = "stage", stage = 1, stop_at = "sysmenu", sub = 3 },
  secret_cheat         = { kind = "stage", stage = 1, stop_at = "secret_cheat" },

  -- Flow & Ending screens (Stage Clear, Save, Game Over, Stage 15 Ending)
  stage_clear_banner   = { kind = "stage", stage = 1,  stop_at = "stage_clear_banner" },
  stage_clear          = { kind = "stage", stage = 1,  stop_at = "stage_clear" },
  data_save            = { kind = "stage", stage = 1,  stop_at = "data_save" },
  game_over            = { kind = "stage", stage = 1,  stop_at = "game_over" },
  stage15_clear        = { kind = "stage", stage = 15, stop_at = "stage15_clear" },

  -- Phase 8 QA extended tours (multi-page lists, buffs, critical battle, FMVs, stress saves)
  options_movie_pages    = { kind = "options", sub = 0, tour_pages = 6 },
  options_bgm_pages      = { kind = "options", sub = 1, tour_pages = 2 },
  options_bios_pages     = { kind = "options", sub = 2, tour_pages = 3 },
  options_glossary_pages = { kind = "options", sub = 3, tour_pages = 4 },
  map_buff_badges        = { kind = "stage", stage = 1,  stop_at = "map_buff_badges" },
  map_combat_critical    = { kind = "stage", stage = 1,  stop_at = "map_combat_critical" },
  map_option_all         = { kind = "stage", stage = 2,  stop_at = "map_option_all", opt_set = 1 },
  map_option_all2        = { kind = "stage", stage = 2,  stop_at = "map_option_all", opt_set = 2 },
  map_option_all3        = { kind = "stage", stage = 2,  stop_at = "map_option_all", opt_set = 3 },
  map_config_cycle       = { kind = "stage", stage = 1,  stop_at = "map_config_cycle" },
  map_forcelist_pages    = { kind = "stage", stage = 14, stop_at = "map_forcelist_pages" },
  map_suspend_confirm    = { kind = "stage", stage = 1,  stop_at = "map_suspend_confirm" },
  stage14_equip_detail   = { kind = "stage", stage = 14, stop_at = "equip_detail" },
  stress_load_pages      = { kind = "title_sub", downs = 0, tour_sav_pages = 3 },
  stress_load_other      = { kind = "title_sub", downs = 0, tour_sav_pages = 2 },
  stress_save_pages      = { kind = "stage", stage = 1,  stop_at = "data_save", tour_sav_pages = 3, from_sav = true },
  stress_unformatted     = { kind = "title_sub", downs = 2, unformatted = true },
  disc_swap_prompt       = { kind = "load_stage", stop_at = "disc_swap" },
  table_sweep            = { kind = "stage", stage = 1,  stop_at = "table_sweep" },
  terrain_sweep          = { kind = "stage", stage = 1,  stop_at = "terrain_sweep" },
  stress_max_overview    = { kind = "load_stage", stop_at = "status", dir = nil },
  stress_max_pilot       = { kind = "load_stage", stop_at = "status", dir = "right" },
  stress_max_weapon      = { kind = "load_stage", stop_at = "status", dir = "up" },
  stress_min_pilot       = { kind = "load_stage", stop_at = "status", dir = "right" },
  fmv_vf070_op           = { kind = "fmv_op" },
  fmv_vf064_s1           = { kind = "stage", stage = 1,  stop_at = "fmv_opening" },
  fmv_disc2_p2           = { kind = "fmv_prologue" },
  fmv_vf052_ed           = { kind = "fmv_ed" },
}

local is_sav_mode = (SCENE == nil or SCENE == "")
local cfg = nil
if not is_sav_mode then
  cfg = SCENES[SCENE]
  if not cfg then error("warp.lua: no scene " .. tostring(SCENE)) end
end

local warped = is_sav_mode
local phase = 0
local phase_frame = 0
local ok_streak = 0
local last_ok = nil

-- Optional terrain_sweep override: stepped by phase 56 on 0x8002FB44 (lw $s0, ($v0))
local TERRAIN_PTRS = {
  0x80053910, 0x80053914, 0x80053918, 0x8005391C, 0x80053920, 0x80053924,
  0x80053930, 0x80053934, 0x80053938, 0x8005393C, 0x80053950, 0x80053954,
  0x80053958, 0x80053960, 0x80053964, 0x80053968, 0x8005396C, 0x80053970,
  0x80053978,
}
local terrain_idx = 0
if cfg and cfg.stop_at == "terrain_sweep" and L.on_exec then
  L.on_exec(0x8002FB60, function()
    if terrain_idx >= 1 and terrain_idx <= #TERRAIN_PTRS then
      PCSX.getRegisters().GPR.n.s0 = peek32(TERRAIN_PTRS[terrain_idx])
    end
  end)
end

local function is_valid_disc()
  local d = peek(DISC_NUM)
  return d >= 1 and d <= 3
end

local function is_title_screen()
  local wx = peek16(WIN_X)
  return is_valid_disc() and (wx == 0x60 or wx == 0x80) and peek16(WIN_Y) == 0xC0
end

local function is_title_menu()
  return is_valid_disc() and peek16(WIN_X) == 0x70 and peek16(WIN_Y) == 0x88
end

local function on_map_action_menu()
  local w = peek16(WIN_W)
  return peek(ALLY_CNT) > 0 and (w == 0x28 or w == 0x40) and peek16(WIN_H) == 0x50
end

local function teleport_enemy_next_to_cur_unit()
  local u = peek32(CUR_UNIT)
  local ec = peek(ENEM_CNT)
  if u < 0x80010000 or u >= 0x801FF000 or ec == 0 then return end
  local ux, uy = peek(u + 0x0D), peek(u + 0x0E)
  local e = peek32(ENEM_PTRS)
  if e < 0x80010000 or e >= 0x801FF000 then return end
  local ox, oy = peek(e + 0x0D), peek(e + 0x0E)
  local nx, ny = ux + 1, uy
  local grid = peek32(ENEM_GRID)
  if grid >= 0x80010000 and grid < 0x801FF000 then
    poke(grid + oy * 80 + ox, 0xFF)
    poke(grid + ny * 80 + nx, 0)
  end
  poke(e + 0x0D, nx)
  poke(e + 0x0E, ny)
end

local function mark_warped(n)
  if not warped then
    warped = true
    L.log("WARP " .. SCENE .. " frame " .. n)
  end
end

local function step_scene(n)
  local k = cfg.kind

  -- 1. VING publisher splash: wait for disc=1 (splash is onscreen at ~1077..1150)
  if k == "splash" then
    if phase == 0 and is_valid_disc() then
      phase = 99; phase_frame = n
      mark_warped(n)
    end
    return
  end

  -- 1b. Opening Theme VF070 (Disc 1): boot to Movie Theater -> item 0 ("Opening Theme: Wind") -> shoot credits + lyrics!
  if k == "fmv_op" then
    if phase == 0 then
      if is_title_screen() then
        poke16(GVAR_BASE + 2, 16)
        L.press("-", 15); L.press("start", 6)
        phase = 1; phase_frame = n
      elseif is_valid_disc() and (n % 45 == 0) and L.route_done() then
        L.press("circle", 6)
      end
      return
    elseif phase == 1 then
      if is_title_menu() then
        poke16(GVAR_BASE + 2, 16)
        L.press("-", 15); push_moves("down", 4, 18); L.press("circle", 6)
        phase = 74; phase_frame = n
      end
      return
    end
  end

  -- Common boot skip: pulse circle every 45f once disc is verified until Title Screen appears
  if phase == 0 then
    if is_title_screen() then
      if k == "title_screen" then
        phase = 99; phase_frame = n
        mark_warped(n)
        return
      end
      -- Unlock all Options entries before opening title menu if needed
      if k == "options" or k == "fmv_ed" then
        poke16(GVAR_BASE + 2, 16)
      end
      L.press("-", 15); L.press("start", 6)
      phase = 1; phase_frame = n
    elseif is_valid_disc() and (n % 45 == 0) and L.route_done() then
      L.press("circle", 6)
    end
    return
  end

  -- Phase 1: Wait for Title Menu (w=70,88,60,50)
  if phase == 1 then
    if is_title_menu() then
      if k == "title_menu" then
        phase = 99; phase_frame = n
        mark_warped(n)
        return
      elseif k == "fmv_prologue" then
        -- Option 1 on Title Menu: Prologue 1/2/3 (plays Disc 2 VF062/VF063 on Disc 2!)
        L.press("-", 15); push_moves("down", 1, 18); L.press("circle", 6)
        phase = 72; phase_frame = n
        return
      elseif k == "fmv_ed" then
        -- Disc 3 Options -> Movie Theater -> last movie (VF052 Ending Credits & Epilogue)
        poke16(GVAR_BASE + 2, 16)
        L.press("-", 15); push_moves("down", 4, 18); L.press("circle", 6)
        phase = 74; phase_frame = n
        return
      elseif k == "title_sub" then
        L.press("-", 15)
        push_moves("down", cfg.downs, 18)
        L.press("circle", 6)
        phase = 90; phase_frame = n
        return
      elseif k == "options" then
        poke16(GVAR_BASE + 2, 16)
        L.press("-", 15)
        push_moves("down", 4, 18)
        L.press("circle", 6)
        phase = 10; phase_frame = n
        return
      elseif k == "load_stage" then
        -- Populated .mcd opens Title Menu directly on Load Game (index 2): press Circle to open slot list
        L.press("-", 15)
        L.press("circle", 6)
        phase = 95; phase_frame = n
        return
      elseif k == "stage" then
        -- Pick New Game (index 0; when a populated .mcd is inserted cursor starts on Load Game index 2 -> up x2)
        L.press("-", 15)
        if cfg.from_sav then push_moves("up", 2, 18) end
        L.press("circle", 6)
        phase = 20; phase_frame = n
        return
      end
    end
    return
  end

  -- Title submenus (Load / Resume / Unformatted card): wait for memory card check to finish
  if phase == 90 then
    if cfg.unformatted then
      -- Blank unformatted card -> wait for "not formatted / Format it?" prompt, shoot, confirm Yes to test formatting
      local dt = n - phase_frame
      if dt == 480 then L.shot("unfmt_1.png"); L.press("circle", 6)
      elseif dt == 620 then L.shot("unfmt_2.png"); mark_warped(n); phase = 99; phase_frame = n
      end
      return
    end
    if cfg.downs == 2 or cfg.tour_sav_pages then
      -- Data Load finishes memcard check and opens slot list (WIN_X=0x80, WIN_Y=0x78)
      if L.route_done() and peek16(WIN_X) == 0x80 and peek16(WIN_Y) == 0x78 then
        if cfg.tour_sav_pages then
          phase = 92; phase_frame = n
          return
        end
        mark_warped(n)
        phase = 99; phase_frame = n
      end
    else
      -- Resume Suspend checks memcard (~420 frames) then displays "中断データはありません"
      if L.route_done() and (not is_title_menu()) and (n - phase_frame >= 480) then
        mark_warped(n)
        phase = 99; phase_frame = n
      end
    end
    return
  end

  -- Load Slot 1 from a populated stress .mcd, then proceed through 017.bin (or capture disc_swap prompt)
  if phase == 95 then
    if L.route_done() and peek16(WIN_X) == 0x80 and peek16(WIN_Y) == 0x78 then
      L.press("-", 20); L.press("circle", 6)
      if cfg.stop_at == "disc_swap" then
        phase = 96; phase_frame = n
      else
        phase = 21; phase_frame = n
      end
    end
    return
  end
  if phase == 96 then
    if n - phase_frame == 260 then
      L.shot("disc_swap.png")
      mark_warped(n); phase = 99; phase_frame = n
    end
    return
  end

  -- Multi-page Save/Load slot flip (pages 1..tour_sav_pages via Right)
  if phase == 92 then
    local dt = n - phase_frame
    local maxp = cfg.tour_sav_pages or 3
    if dt == 30 then
      L.shot("sav_p1.png")
      if maxp == 1 then mark_warped(n); phase = 99; phase_frame = n else L.press("right", 6) end
    elseif dt == 95 and maxp >= 2 then
      L.shot("sav_p2.png")
      if maxp == 2 then mark_warped(n); phase = 99; phase_frame = n else L.press("right", 6) end
    elseif dt == 160 and maxp >= 3 then
      L.shot("sav_p3.png")
      mark_warped(n)
      phase = 99; phase_frame = n
    end
    return
  end

  -- Options menu flow (phase 10..13)
  if phase == 10 then
    -- Keep var 0x81 = 16 even if Options reloaded the blank memory card
    poke16(GVAR_BASE + 2, 16)
    -- Options checks memory card for ~340 frames before accepting input on window 3 (60,98,d0,40)
    if L.route_done() and peek16(WIN_X) == 0x60 and peek16(WIN_Y) == 0x98 and (n - phase_frame >= 380) then
      if cfg.sub == nil then
        mark_warped(n)
        phase = 99; phase_frame = n
        return
      end
      poke16(GVAR_BASE + 2, 16)
      push_moves("down", cfg.sub, 18)
      L.press("circle", 6)
      phase = 11; phase_frame = n
    end
    return
  end

  if phase == 11 then
    poke16(GVAR_BASE + 2, 16)
    -- Wait for list window (10,38,120,a0); Movie Player fades BGM first (~60 extra frames)
    if L.route_done() and peek16(WIN_X) == 0x10 and peek16(WIN_Y) == 0x38 then
      if cfg.tour_pages then
        phase = 14; phase_frame = n
        return
      end
      if not cfg.open_entry then
        mark_warped(n)
        phase = 99; phase_frame = n
        return
      end
      L.press("-", 20); L.press("circle", 6)
      phase = 12; phase_frame = n
    end
    return
  end

  -- Multi-page Options list flip (Right advances page)
  if phase == 14 then
    poke16(GVAR_BASE + 2, 16)
    local dt = n - phase_frame
    local step = 55
    local pg = math.floor(dt / step)
    if dt > 0 and (dt % step == 35) then
      if pg < cfg.tour_pages then
        L.shot(string.format("opt_p%02d.png", pg + 1))
        if pg + 1 < cfg.tour_pages then
          L.press("right", 6)
        else
          mark_warped(n)
          phase = 99; phase_frame = n
        end
      end
    end
    return
  end

  if phase == 12 then
    -- Character Bio (sub=2) shows CG and waits for Circle (op 0x23), then opens window 1 (WIN_Y=0xA8);
    -- Glossary (sub=3) draws immediately in window (10,38,120,a0) with TAK_SC1 == 25.
    if cfg.sub == 2 then
      if L.route_done() and (peek16(TAK_SC0) == 24 or peek16(TAK_SC1) == 24) then
        if peek16(WIN_Y) == 0xA8 then
          mark_warped(n)
          phase = 99; phase_frame = n
        elseif (n - phase_frame >= 90) and (n % 40 == 0) then
          L.press("circle", 6)
        end
      end
    else
      if L.route_done() and (peek16(TAK_SC0) == 25 or peek16(TAK_SC1) == 25) and (n - phase_frame >= 90) then
        mark_warped(n)
        phase = 99; phase_frame = n
      end
    end
    return
  end

  -- Stage warp flow (phase 20+):
  -- Phase 20: wait for New Game to pass disc check (STAGE_NUM == 1 and PILOT0_LV > 0), then poke target stage + flag 0x64
  if phase == 20 then
    if peek(STAGE_NUM) == 1 and peek16(PILOT0_LV) > 0 then
      poke(STAGE_NUM, cfg.stage)
      set_flag(0x64) -- always trigger 017.bin opening prompt (avoids auto-playing Disc 2/3 movies)
      if cfg.stop_at == "stage15_clear" or cfg.stop_at == "stage_clear" or cfg.stop_at == "data_save" or cfg.stop_at == "game_over" then
        -- keep going to map first, then trigger clean flow exit
      end
      L.log("STAGE_POKE stage=" .. cfg.stage .. " frame " .. n)
      phase = 21; phase_frame = n
    end
    return
  end

  -- Phase 21: Wait for 017.bin opening prompt ("このステージのオープニングを見ますか？")
  -- 017.bin is script 18 (0x12) loaded in slot 0 or slot 1, and draws choice window after ~90 frames.
  if phase == 21 then
    if (peek16(TAK_SC0) == 18 or peek16(TAK_SC1) == 18) and peek(TAK_RUN) == 1 then
      phase = 22; phase_frame = n
    end
    return
  end

  if phase == 22 then
    -- Wait for 017.bin fade-in + text box (takes ~150 frames from script load)
    if n - phase_frame == 170 then
      if cfg.stop_at == "opening_prompt" then
        mark_warped(n)
        phase = 99; phase_frame = n
        return
      elseif cfg.stop_at == "fmv_opening" then
        -- Option 0 ("Watch the opening") -> plays Stage 1 opening FMV VF064!
        L.press("circle", 6)
        phase = 71; phase_frame = n
        return
      else
        -- Pick option 1 ("出撃直前から始める") -> skips intro movie, goes straight to prep/map!
        L.press("down", 6); L.press("-", 18); L.press("circle", 6)
        phase = 23; phase_frame = n
        return
      end
    end
    return
  end

  -- FMV Stage 1 opening (VF064) shots
  if phase == 71 then
    local dt = n - phase_frame
    if dt == 360 or dt == 750 or dt == 1150 or dt == 1650 or dt == 2100 or dt == 2550 then
      L.shot(string.format("fmv_s1_%04d.png", dt))
    elseif dt >= 2700 then
      mark_warped(n); phase = 99; phase_frame = n
    end
    return
  end

  -- FMV Disc 2 Prologue 2 shots
  if phase == 72 then
    local dt = n - phase_frame
    if dt == 450 or dt == 850 or dt == 1300 or dt == 1750 or dt == 2200 or dt == 2650 then
      L.shot(string.format("fmv_p2_%04d.png", dt))
    elseif dt >= 2800 then
      mark_warped(n); phase = 99; phase_frame = n
    end
    return
  end

  -- FMV Disc 3 Ending Credits & Epilogue (VF052 via Movie Theater: page 6, last item!)
  if phase == 74 then
    poke16(GVAR_BASE + 2, 16)
    if L.route_done() and peek16(WIN_X) == 0x60 and peek16(WIN_Y) == 0x98 and (n - phase_frame >= 380) then
      L.press("circle", 6)
      phase = 75; phase_frame = n
    end
    return
  end
  if phase == 75 then
    poke16(GVAR_BASE + 2, 16)
    if L.route_done() and peek16(WIN_X) == 0x10 and peek16(WIN_Y) == 0x38 then
      if k == "fmv_op" then
        -- Item 0 on Page 1/6 is VF070 Opening Theme ("Wind")
        L.press("-", 20); L.press("circle", 6)
        phase = 77; phase_frame = n
        return
      end
      -- 55 movies (10/page -> 6 pages; Right x5 reaches Page 6/6, Down x4 picks VF052 Ending!)
      L.press("-", 20)
      push_moves("right", 5, 28)
      push_moves("down", 4, 18)
      L.press("circle", 6)
      phase = 76; phase_frame = n
    end
    return
  end
  if phase == 76 then
    local dt = n - phase_frame
    if dt == 500 or dt == 1000 or dt == 1600 or dt == 2200 or dt == 2800 or dt == 3400 then
      L.shot(string.format("fmv_ed_%04d.png", dt))
    elseif dt >= 3600 then
      mark_warped(n); phase = 99; phase_frame = n
    end
    return
  end
  if phase == 77 then
    local dt = n - phase_frame
    -- VF070 OP credits + simultaneous 2-line lyrics (~400..4200 frames)
    if dt == 600 or dt == 1100 or dt == 1600 or dt == 2100 or dt == 2600 or dt == 3100 or dt == 3600 or dt == 4100 then
      L.shot(string.format("fmv_op_%04d.png", dt))
    elseif dt >= 4300 then
      mark_warped(n); phase = 99; phase_frame = n
    end
    return
  end

  -- Phase 23: Wait for Pre-Stage Prep menu (Stages 2..15 call 017.bin ev 3: w=60,98,d0,40, ally>0, tak=1),
  -- OR Tactical Map dialogue (Stage 1), OR Tactical Map Action Menu (wh=0x50)
  if phase == 23 then
    if on_map_action_menu() then
      phase = 30; phase_frame = n
      return
    end
    local cur_stg = cfg.stage or peek(STAGE_NUM)
    local has_prep = (cur_stg >= 2)
    if has_prep and peek(ALLY_CNT) > 0 and peek(TAK_RUN) == 1 and peek16(WIN_X) == 0x60 and peek16(WIN_Y) == 0x98 then
      phase = 26; phase_frame = n
      return
    end
    if (not has_prep) and peek(ALLY_CNT) > 0 and peek(TAK_RUN) == 1 then
      if cfg.stop_at == "dialogue" and peek16(WIN_X) == 0x60 and peek16(WIN_Y) == 0x98 then
        mark_warped(n)
        phase = 99; phase_frame = n
        return
      elseif (n % 25 == 0) and L.route_done() then
        -- Advance pre-turn dialogue lines on map until action menu opens
        L.press("circle", 6)
      end
      return
    end
    return
  end

  -- Phase 26: Inside 017.bin ev 3 Pre-Stage Prep menu (wait 30 frames to settle)
  if phase == 26 then
    if n - phase_frame == 30 then
      if cfg.stop_at == "prep" then
        mark_warped(n)
        phase = 99; phase_frame = n
        return
      elseif cfg.stop_at == "equip" or cfg.stop_at == "equip_detail" then
        -- Option 2 = "機体の装備を変更する"
        push_moves("down", 2, 18)
        L.press("circle", 6)
        phase = 24; phase_frame = n
        return
      else
        -- Option 3 = "出撃する"
        push_moves("down", 3, 18)
        L.press("circle", 6)
        phase = 25; phase_frame = n
        return
      end
    end
    return
  end

  -- Phase 24: Equip screen (advance any Stage 2 tutorial dialogue until Equip pilot-select UI opens)
  if phase == 24 then
    if L.route_done() and peek16(WIN_X) == 0x60 and peek16(WIN_Y) == 0x98 and (n - phase_frame >= 40) and (n % 25 == 0) then
      L.press("circle", 6)
    elseif L.route_done() and (n - phase_frame >= 80) and not (peek16(WIN_X) == 0x60 and peek16(WIN_Y) == 0x98) then
      if cfg.stop_at == "equip_detail" then
        L.press("-", 15); L.press("circle", 6)
        phase = 35; phase_frame = n
        return
      end
      mark_warped(n)
      phase = 99; phase_frame = n
    end
    return
  end

  -- Phase 25: Waiting for tactical map to finish loading after Sortie (advance any turn-start dialogue)
  if phase == 25 then
    if on_map_action_menu() then
      phase = 30; phase_frame = n
      return
    end
    if peek(ALLY_CNT) > 0 and peek(TAK_RUN) == 1 and (n % 25 == 0) and L.route_done() then
      L.press("circle", 6)
    end
    return
  end

  -- Phase 30: On Tactical Map with Unit Action Menu open!
  -- Action menu items: 0=Move, 1=Attack, 2=Status, 3=Option, 4=Wait; Cross=Free cursor!
  if phase == 30 then
    if n - phase_frame < 25 then return end
    local s = cfg.stop_at
    if s == "map" then
      mark_warped(n)
      phase = 99; phase_frame = n
    elseif s == "map_move" then
      L.press("circle", 6)
      phase = 35; phase_frame = n
    elseif s == "map_attack_weapon" then
      push_moves("down", 1, 16)
      L.press("circle", 6)
      phase = 35; phase_frame = n
    elseif s == "map_combat_preview" then
      teleport_enemy_next_to_cur_unit()
      push_moves("down", 1, 16)
      L.press("circle", 6); L.press("-", 45)
      L.press("circle", 6); L.press("-", 45)
      L.press("circle", 6)
      phase = 35; phase_frame = n
    elseif s == "map_combat_battle" then
      clear_flag(0x206) -- battle animation OFF -> fast map battle with DAMAGE/CRITICAL/MISS!
      teleport_enemy_next_to_cur_unit()
      push_moves("down", 1, 16)
      L.press("circle", 6); L.press("-", 45)
      L.press("circle", 6); L.press("-", 45)
      L.press("circle", 6); L.press("-", 50)
      L.press("circle", 6)
      phase = 36; phase_frame = n
    elseif s == "map_combat_critical" then
      clear_flag(0x206)
      teleport_enemy_next_to_cur_unit()
      push_moves("down", 1, 16)
      L.press("circle", 6); L.press("-", 45)
      L.press("circle", 6); L.press("-", 45)
      L.press("circle", 6); L.press("-", 50)
      L.press("circle", 6)
      phase = 37; phase_frame = n
    elseif s == "map_buff_badges" then
      -- Step unit+0x3A through ECM (0x80), Decoy (0x40), Barrier (0x20), Chaser (0x10) on map HUD
      L.press("cross", 6) -- cancel action menu to see full map HUD + unit bar
      phase = 38; phase_frame = n
    elseif s == "map_option_all" then
      -- Option slots at u+0x24..u+0x27 are 4 one-byte option IDs (1..10)
      local u = peek32(CUR_UNIT)
      if u >= 0x80010000 and u < 0x801FF000 then
        local sets = { {1, 2, 3, 4}, {5, 6, 7, 8}, {10, 4, 8, 10} }
        local ids = sets[cfg.opt_set or 1]
        for i, oid in ipairs(ids) do
          poke(u + 0x24 + (i - 1), oid)
        end
        poke(0x8007F8EC, 1)
      end
      push_moves("down", 3, 16)
      L.press("circle", 6)
      phase = 39; phase_frame = n
    elseif s == "map_config_cycle" then
      L.press("cross", 6); L.press("-", 30)
      L.press("triangle", 6)
      phase = 47; phase_frame = n
    elseif s == "map_forcelist_pages" then
      L.press("cross", 6); L.press("-", 30)
      L.press("triangle", 6)
      phase = 48; phase_frame = n
    elseif s == "map_suspend_confirm" then
      L.press("cross", 6); L.press("-", 30)
      L.press("triangle", 6)
      phase = 49; phase_frame = n
    elseif s == "table_sweep" then
      push_moves("down", 2, 16)
      L.press("circle", 6)
      phase = 55; phase_frame = n
    elseif s == "terrain_sweep" then
      L.press("cross", 6)
      phase = 56; phase_frame = n
    elseif s == "map_option" then
      -- Give active unit Option 1 (Repair Arm) and enable option flag (0x8007F8EC = 1)
      local u = peek32(CUR_UNIT)
      if u >= 0x80010000 and u < 0x801FF000 then
        poke(u + 0x24, 1)
        poke(0x8007F8EC, 1)
      end
      push_moves("down", 3, 16)
      L.press("circle", 6)
      phase = 35; phase_frame = n
    elseif s == "status" then
      push_moves("down", 2, 16)
      L.press("circle", 6)
      phase = 31; phase_frame = n
    elseif s == "sysmenu" then
      -- Cross to free cursor, then Triangle (0x10) opens Map System Menu (0x8002FD14)!
      L.press("cross", 6); L.press("-", 30)
      L.press("triangle", 6)
      phase = 32; phase_frame = n
    elseif s == "secret_cheat" then
      -- Unlock retail cheat bit (0x8007F721 |= 0x10), cancel to free cursor, press Select+L2!
      local v = peek(CHEAT_FLAG)
      if math.floor(v / 16) % 2 == 0 then poke(CHEAT_FLAG, v + 16) end
      L.press("cross", 6); L.press("-", 30)
      L.press("select+l2", 8)
      phase = 35; phase_frame = n
    elseif s == "stage_clear_banner" then
      -- Force Stage Won (flag 0x1A1 + FORCE_END=1), press Cross to exit action menu
      set_flag(0x1A1)
      poke(FORCE_END, 1)
      L.press("cross", 6)
      phase = 40; phase_frame = n
    elseif s == "stage_clear" or s == "data_save" then
      -- Force Stage Won + CHEAT_FLAG|0x10 + flag 0x1A4 skips ev 0xE6 -> straight into 0x8002E4D8 Save Intermission!
      set_flag(0x1A1)
      set_flag(0x1A4)
      poke(CHEAT_FLAG, 0x10)
      poke(FORCE_END, 1)
      L.press("cross", 6)
      phase = 40; phase_frame = n
    elseif s == "stage15_clear" then
      -- Force Stage 15 Victory with full clear event 0xE6 dialogue
      set_flag(0x1A1)
      poke(FORCE_END, 1)
      L.press("cross", 6)
      phase = 45; phase_frame = n
    elseif s == "game_over" then
      -- Force Stage Lost (flag 0x1A2 + FORCE_END=1), press Cross to exit menu loop!
      set_flag(0x1A2)
      poke(FORCE_END, 1)
      L.press("cross", 6)
      phase = 42; phase_frame = n
    end
    return
  end

  -- Phase 31: Status screens (STS_BG[0..4])
  if phase == 31 then
    if L.route_done() and (n - phase_frame >= 75) then
      if cfg.dir then
        L.press(cfg.dir, 6)
        phase = 35; phase_frame = n
      else
        mark_warped(n)
        phase = 99; phase_frame = n
      end
    end
    return
  end

  -- Phase 32: Map System Menu (orig x=28 w=18; EN widened x=18 w=48; y=48, h=40)
  if phase == 32 then
    local wx = peek16(WIN_X)
    if L.route_done() and (wx == 0x28 or wx == 0x18) and peek16(WIN_Y) == 0x48 then
      if cfg.sub == nil then
        mark_warped(n)
        phase = 99; phase_frame = n
        return
      end
      L.press("-", 15)
      push_moves("down", cfg.sub, 18)
      L.press("circle", 6)
      phase = 35; phase_frame = n
    end
    return
  end

  -- Phase 35: Generic settle after final menu/action press
  if phase == 35 then
    if L.route_done() and (n - phase_frame >= 65) then
      mark_warped(n)
      phase = 99; phase_frame = n
    end
    return
  end

  -- Phase 36: Map battle settle (catch damage/critical banner mid-combat!)
  if phase == 36 then
    if L.route_done() and (n - phase_frame >= 220) then
      mark_warped(n)
      phase = 99; phase_frame = n
    end
    return
  end

  -- Phase 37: Force CRITICAL flag (0x80068138=1) and shoot combat popups every 30 frames across full hit
  if phase == 37 then
    poke(0x80068138, 1)
    local dt = n - phase_frame
    if L.route_done() and dt >= 220 and dt <= 580 and (dt % 30 == 0) then
      L.shot(string.format("crit_%03d.png", dt))
    end
    if L.route_done() and dt >= 600 then
      mark_warped(n); phase = 99; phase_frame = n
    end
    return
  end

  -- Phase 38: Buff HUD labels (ECM/Decoy/Barrier/Chaser): poke u+0x3A then wiggle cursor right/left to redraw HUD
  if phase == 38 then
    local u = peek32(CUR_UNIT)
    local dt = n - phase_frame
    if u >= 0x80010000 and u < 0x801FF000 then
      if dt == 20 then poke16(u + 0x3A, 0x80); L.press("right", 6); L.press("-", 16); L.press("left", 6)
      elseif dt == 70 then L.shot("buff_ecm.png"); poke16(u + 0x3A, 0x40); L.press("right", 6); L.press("-", 16); L.press("left", 6)
      elseif dt == 120 then L.shot("buff_decoy.png"); poke16(u + 0x3A, 0x20); L.press("right", 6); L.press("-", 16); L.press("left", 6)
      elseif dt == 170 then L.shot("buff_barrier.png"); poke16(u + 0x3A, 0x10); L.press("right", 6); L.press("-", 16); L.press("left", 6)
      elseif dt == 220 then L.shot("buff_chaser.png"); mark_warped(n); phase = 99; phase_frame = n
      end
    end
    return
  end

  -- Phase 39: Step through option rows in map_option
  if phase == 39 then
    local dt = n - phase_frame
    local max_n = 4
    if dt >= 60 then
      local k = dt - 60
      local step = 30
      local idx = math.floor(k / step)
      if k % step == 15 then
        if idx < max_n then
          L.shot(string.format("opt_s%d_%02d.png", cfg.opt_set or 1, idx + 1))
          if idx < max_n - 1 then L.press("down", 6) else mark_warped(n); phase = 99; phase_frame = n end
        end
      end
    end
    return
  end

  -- Phase 47 -> 52: Config menu cycle (open Config -> Sound, Battle Anim, Grid)
  if phase == 47 then
    local wx = peek16(WIN_X)
    if L.route_done() and (wx == 0x28 or wx == 0x18) and peek16(WIN_Y) == 0x48 then
      L.press("-", 15); push_moves("down", 3, 18); L.press("circle", 6)
      phase = 52; phase_frame = n
    end
    return
  end
  if phase == 52 then
    local dt = n - phase_frame
    if dt == 140 then L.shot("cfg_1_sound.png"); L.press("circle", 6)
    elseif dt == 190 then L.shot("cfg_1_sound_sub.png"); L.press("circle", 6); L.press("-", 25); L.press("down", 6)
    elseif dt == 260 then L.shot("cfg_2_anim.png"); L.press("circle", 6)
    elseif dt == 310 then L.shot("cfg_2_anim_sub.png"); L.press("circle", 6); L.press("-", 25); L.press("down", 6)
    elseif dt == 380 then L.shot("cfg_3_grid.png"); L.press("circle", 6)
    elseif dt == 430 then L.shot("cfg_3_grid_sub.png"); mark_warped(n); phase = 99; phase_frame = n
    end
    return
  end

  -- Phase 48 -> 53: Force List multi-page flip (all V-Force + Bask Army pages)
  if phase == 48 then
    local wx = peek16(WIN_X)
    if L.route_done() and (wx == 0x28 or wx == 0x18) and peek16(WIN_Y) == 0x48 then
      L.press("-", 15); L.press("circle", 6)
      phase = 53; phase_frame = n
    end
    return
  end
  if phase == 53 then
    local dt = n - phase_frame
    if dt >= 100 then
      local k = dt - 100
      local step = 55
      local pg = math.floor(k / step)
      if k % step == 25 then
        if pg < 6 then
          L.shot(string.format("fl_p%02d.png", pg + 1))
          if pg < 5 then L.press("right", 6) else mark_warped(n); phase = 99; phase_frame = n end
        end
      end
    end
    return
  end

  -- Phase 49 -> 54: Suspend confirmation (open Suspend -> Circle Yes -> shoot Memory Card & return-to-title prompt)
  if phase == 49 then
    local wx = peek16(WIN_X)
    if L.route_done() and (wx == 0x28 or wx == 0x18) and peek16(WIN_Y) == 0x48 then
      L.press("-", 15); push_moves("down", 2, 18); L.press("circle", 6)
      phase = 54; phase_frame = n
    end
    return
  end
  if phase == 54 then
    local dt = n - phase_frame
    if dt == 120 then L.shot("susp_1.png"); L.press("circle", 6)
    elseif dt == 620 then L.shot("susp_2.png"); mark_warped(n); phase = 99; phase_frame = n
    end
    return
  end

  -- Phase 55: Full MACH.BIN (84), PILOT.BIN (46), WEAPON.BIN (93) + Altitude sweep in live Status screens!
  if phase == 55 then
    local dt = n - phase_frame
    if dt < 80 then return end
    local step_f = 28
    local k = dt - 80
    local idx = math.floor(k / step_f)
    local sub = k % step_f
    local u = peek32(CUR_UNIT)
    local mb = peek32(0x800680F8)
    local pb = peek32(0x80068158)
    if sub == 0 then
      if idx < 93 then
        local moff = mb + idx * 44
        if peek(moff) ~= 0x5F and peek(moff) ~= 0 then
          local function poke32(a, v)
            poke(a, v % 256); poke(a + 1, math.floor(v / 256) % 256)
            poke(a + 2, math.floor(v / 65536) % 256); poke(a + 3, math.floor(v / 16777216) % 256)
          end
          poke32(u, moff)
          poke32(u + 4, pb + ((idx % 46) + 1) * 32)
          -- Press left (status_unit: mach + altitude) then down (status_overview: pilot + mach)
          L.press("left", 4); L.press("-", 6); L.press("down", 4)
        end
      elseif idx < 117 then
        local w0 = (idx - 93) * 4 + 1
        for slot = 0, 3 do
          local wid = w0 + slot
          poke(u + 0x1C + slot, wid <= 93 and wid or 0)
        end
        -- From status_overview: up opens status_weapon (draws all 4 weapons!), then down returns to status_overview
        L.press("up", 4)
      else
        mark_warped(n); phase = 99; phase_frame = n
      end
    elseif sub == 14 and idx >= 93 and idx < 117 then
      L.shot(string.format("tbl_wp_%03d.png", idx - 93))
      L.press("down", 4)
    elseif sub == 24 and idx < 93 then
      local moff = mb + idx * 44
      if peek(moff) ~= 0x5F and peek(moff) ~= 0 then
        if idx % 3 == 0 then L.shot(string.format("tbl_mp_%03d.png", idx)) end
      end
    end
    return
  end

  -- Phase 56: Sweep all 19 terrain strings via TERRAIN_PTRS on map free cursor (step over empty tiles!)
  if phase == 56 then
    local dt = n - phase_frame
    if dt < 40 then return end
    if dt == 40 then
      -- Move 2 tiles right away from ally unit so cursor is on empty map tiles (shows Terrain box, not Unit bar!)
      L.press("right", 8); L.press("-", 16); L.press("right", 8)
      return
    end
    if dt < 90 then return end
    local k = dt - 90
    local step_f = 28
    local idx = math.floor(k / step_f) + 1
    local sub = k % step_f
    if sub == 0 then
      if idx <= #TERRAIN_PTRS then
        terrain_idx = idx
        L.press((idx % 2 == 1) and "right" or "left", 8)
      else
        terrain_idx = 0
        mark_warped(n); phase = 99; phase_frame = n
      end
    elseif sub == 22 and idx <= #TERRAIN_PTRS then
      L.shot(string.format("terr_%02d.png", idx))
    end
    return
  end

  -- Phase 40: Stage Clear banner (ev 0xE6: w=60,98,d0,40, tak=1) -> Save Intermission (w=10,18,c0,30)
  if phase == 40 then
    if cfg.stop_at == "stage_clear_banner" then
      if (n - phase_frame > 100) and peek(TAK_RUN) == 1 and peek16(WIN_X) == 0x60 and peek16(WIN_Y) == 0x98 then
        mark_warped(n)
        phase = 99; phase_frame = n
      end
      return
    end
    if peek16(WIN_X) == 0x10 and peek16(WIN_Y) == 0x18 and peek16(WIN_W) == 0xC0 then
      if cfg.stop_at == "stage_clear" then
        mark_warped(n)
        phase = 99; phase_frame = n
        return
      elseif cfg.stop_at == "data_save" then
        -- Pick option 0 ("記録する") -> opens Data Save screen (0x8002DAB8)
        L.press("-", 20); L.press("circle", 6)
        phase = 41; phase_frame = n
        return
      end
    elseif (n - phase_frame > 120) and (n % 25 == 0) and L.route_done() then
      L.press("circle", 6)
    end
    return
  end

  if phase == 41 then
    -- Data Save screen checks memory card (~220 frames), then opens slot list
    if L.route_done() and (n - phase_frame >= 260) then
      if cfg.tour_sav_pages then
        phase = 92; phase_frame = n
        return
      end
      mark_warped(n)
      phase = 99; phase_frame = n
    end
    return
  end

  -- Phase 42: Game Over (0x8002E238 opens window 10,18,d0,30; first pulse circle through defeat event 0xF0)
  if phase == 42 then
    if peek16(WIN_X) == 0x10 and peek16(WIN_Y) == 0x18 and peek16(WIN_W) == 0xD0 then
      mark_warped(n)
      phase = 99; phase_frame = n
      return
    elseif (n % 35 == 0) and L.route_done() then
      L.press("circle", 6)
    end
    return
  end

  -- Phase 45: Stage 15 Clear dialogue (ev 0xE6: top dialogue box w=10,18,d0,40 or bottom 60,98)
  if phase == 45 then
    if (n - phase_frame > 120) and peek(TAK_RUN) == 1 and (peek16(WIN_Y) == 0x18 or peek16(WIN_Y) == 0x98 or peek16(WIN_Y) == 0xA8) then
      mark_warped(n)
      phase = 99; phase_frame = n
    end
    return
  end
end

L.on_frame(function(n)
  cheats()
  if not is_sav_mode and phase < 99 then
    step_scene(n)
  end
  if SCENE_FLAG then
    local ok = warped and (peek(SCENE_FLAG) == SCENE_VAL)
    if ok ~= last_ok then
      L.log((ok and "SCENE_OK " or "SCENE_FAIL ") .. (SCENE or "-") .. " frame " .. n)
      last_ok = ok
    end
    if not is_sav_mode and phase == 99 then
      if ok then
        ok_streak = ok_streak + 1
        if ok_streak >= 25 then L.stop() end
      else
        ok_streak = 0
      end
    end
  elseif not is_sav_mode and phase == 99 then
    if n - phase_frame >= 30 then L.stop() end
  end
end)

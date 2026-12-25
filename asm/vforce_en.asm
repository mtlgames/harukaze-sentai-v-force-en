; Harukaze Sentai V-Force (PS1) English Engine Patches
; Assembled with: tools/armips/armips.exe asm/vforce_en.asm -erroronwarning \
;                   -strequ EXE_FILE <path> -strequ FONT8_FILE <path>
;
; Memory layout of extended ETC/FONT8.DAT loaded at boot to 0x801E0000 (verified free RAM):
;   0x801E0000 .. 0x801E07FF (0x0800): Patched native 8x8 FONT8.DAT (256 * 8 B)
;   0x801E0800 .. 0x801E08FF (0x0100): vwf12_widths[256] (u8 advance px; 0 = native fallback)
;   0x801E0900 .. 0x801E10FF (0x0800): vwf12_glyphs[128 * 16 B] (1bpp 12 rows, MSB-first)
;   0x801E1100 .. 0x801E11FF (0x0100): vwf8_widths[256]  (u8 advance px; 0 = native 8x8 fallback)
;   0x801E1200 .. 0x801E15FF (0x0400): vwf8_glyphs[128 * 8 B]  (1bpp 8 rows, MSB-first)
;   0x801E1600 .. 0x801E2FFF (0x1A00): Assembled engine code (this file)
;   0x801E3000 .. 0x801EFFFF (0xD000): Relocated EXE string pool (written by tools/insert.py)

.psx

FONT8_BASE     equ (0x801E0000)
VWF12_WIDTHS   equ (0x801E0800)
VWF12_GLYPHS   equ (0x801E0900)
VWF8_WIDTHS    equ (0x801E1100)
VWF8_GLYPHS    equ (0x801E1200)
CODE_BASE      equ (0x801E1600)
CODE_LIMIT     equ (0x801E2FE0)  ; 0x801E2FE0..0x801E2FFF reserved for FMV state & table ptr
FMV_MOVIE_ID   equ (0x801E2FE0)  ; u32: 1..70 when playing \ZMOV\VFnnn.STR, else 0
EQUIP_VWF8_MODE equ (0x801E2FE4) ; u32: 1 while printing equip weapon-grid names (3px space + VWF8 digits/hyphen)
FMV_SUBS_PTR   equ (0x801E2FFC)  ; u32: RAM address of packed SUBS table (0 = disabled)

; Native game functions & globals (verified against SLPS_005.78 / .79 / .80)
FN_FONT_PTR    equ (0x8001AB20)  ; get_glyph_bitmap(code, size) -> 1bpp ptr
FN_RING_ALLOC  equ (0x8001AEA4)  ; ring_alloc(ring, bytes) -> ptr
FN_FILL_UNALN  equ (0x8001B078)  ; fill_rect_unaligned(surf, x, y, w, h, color)
FN_FILL_ALN    equ (0x8001B428)  ; fill_rect_aligned(surf, x, y, w, h, color)
FN_DRAW_SPACE  equ (0x8001C0D0)  ; draw_space(win, w, h)
FN_VSYNC_WAIT  equ (0x800212B0)  ; wait_vsync(n)
FN_STR_INIT    equ (0x8002288C)  ; MDEC display/slice setup(param)
FN_STRCPY      equ (0x800520A4)  ; strcpy(dst, src)
FN_CD_LOAD     equ (0x800191B0)  ; cd_load(path, dst, max_size)
FN_DRAWSYNC    equ (0x8003AD1C)  ; DrawSync(mode)
FN_LOADIMAGE   equ (0x8003AF44)  ; LoadImage(&rect, buf)
FN_STOREIMAGE  equ (0x8003AFA8)  ; StoreImage(&rect, buf)
MDEC_RECT0     equ (0x800687CC)  ; RECT[0] (8B), RECT[1] at +8 (VRAM halfword coords)
MDEC_RECTID    equ (0x800687DC)  ; u32 rectid (0 or 1; finished buffer is rectid ^ 1)
MDEC_IS24BIT   equ (0x800687EC)  ; u32 is24bit (1 for VF*.STR)
GPU_RING       equ (0x8007F760)  ; 0x80080000 - 0x8A0

; ============================================================================
; PART 1: Code payload assembled into extended ETC/FONT8.DAT at 0x801E1600
; ============================================================================
.open FONT8_FILE, FONT8_BASE
.org CODE_BASE

; ----------------------------------------------------------------------------
; 1. fill_rect_hook: redirect 0x8001B428 -> 0x8001B078 whenever (x | w) & 3 != 0
;    Args: $a0=surf, $a1=x, $a2=y, $a3=w, 0x10($sp)=h, 0x14($sp)=color
; ----------------------------------------------------------------------------
fill_rect_hook:
    or      $v0, $a1, $a3
    andi    $v0, $v0, 3
    bnez    $v0, _fill_unaligned
    nop
    addiu   $sp, $sp, -0x40
    j       0x8001B430
    sw      $s3, 0x24($sp)
_fill_unaligned:
    j       FN_FILL_UNALN
    nop

; ----------------------------------------------------------------------------
; 2. space_hook: proportional space handling at 0x8001C2D4 (inside 0x8001C23C)
;    On entry: $s0 = win, $s1 = ptr to next byte in string (after ' ').
;    Must jump to 0x8001C638 when done.
; ----------------------------------------------------------------------------
space_hook:
    lhu     $v1, 0x1C($s0)        ; win->flags
    lbu     $t0, 0x16($s0)        ; win->font_size
    andi    $v0, $v1, 0x8000      ; {sp8} '[' mode -> 8px
    bnez    $v0, _sp_8
    nop
    andi    $v0, $v1, 0x4000      ; {fw} '{' mode -> font_size (12px)
    bnez    $v0, _sp_full
    nop
    ori     $v0, $zero, 8
    bne     $t0, $v0, _sp_4       ; font_size == 12 -> 4px proportional word space
    nop
    ; font_size == 8 in equip weapon grid -> compact 3px word space (no 8px digit gap)
    lui     $v0, hi(EQUIP_VWF8_MODE)
    lw      $v0, lo(EQUIP_VWF8_MODE)($v0)
    nop
    bnez    $v0, _sp_3
    nop
    ; font_size == 8: preserve 8px right-aligned sprintf padding when next char is ' ' or '0'..'9'
    lbu     $v1, 0($s1)
    nop
    ori     $v0, $zero, 0x20
    beq     $v1, $v0, _sp_8
    nop
    addiu   $v0, $v1, -0x30
    sltiu   $v0, $v0, 10
    bnez    $v0, _sp_8
    nop
_sp_4:
    ori     $a1, $zero, 4
    j       _sp_draw
    move    $a2, $t0
_sp_3:
    ori     $a1, $zero, 3
    j       _sp_draw
    move    $a2, $t0
_sp_8:
    ori     $a1, $zero, 8
    j       _sp_draw
    move    $a2, $t0
_sp_full:
    move    $a1, $t0
    move    $a2, $t0
_sp_draw:
    jal     FN_DRAW_SPACE
    move    $a0, $s0
    j       0x8001C638
    nop

; ----------------------------------------------------------------------------
; 3. vwf_draw_char_hook: unified pixel-accurate VWF + unaligned glyph blitter
;    Hooked at 0x8001BDFC(win=$a0, code=$a1)
; ----------------------------------------------------------------------------
vwf_draw_char_hook:
    andi    $t0, $a1, 0xFFFF      ; code (u16)
    lbu     $t1, 0x16($a0)        ; win->font_size (8 or 12)
    sltiu   $v0, $t0, 0x80
    beqz    $v0, _chk_native_unaligned
    nop

    ; Single-byte ASCII 0x00..0x7F: check VWF12 (if font_size==12) or VWF8 (if font_size==8)
    ori     $v0, $zero, 12
    bne     $t1, $v0, _chk_vwf8
    nop
    lui     $t2, hi(VWF12_WIDTHS)
    addiu   $t2, $t2, lo(VWF12_WIDTHS)
    addu    $t2, $t2, $t0
    lbu     $t3, 0($t2)           ; w = vwf12_widths[code]
    nop
    beqz    $t3, _chk_native_unaligned
    nop
    sll     $t4, $t0, 4           ; code * 16
    lui     $t2, hi(VWF12_GLYPHS)
    addiu   $t2, $t2, lo(VWF12_GLYPHS)
    addu    $t5, $t2, $t4         ; src bitmap ptr
    ori     $t4, $zero, 12        ; h = 12
    j       _vwf_blit
    move    $t6, $zero            ; is_jis12 = 0

_chk_vwf8:
    ori     $v0, $zero, 8
    bne     $t1, $v0, _chk_native_unaligned
    nop
    lui     $t2, hi(VWF8_WIDTHS)
    addiu   $t2, $t2, lo(VWF8_WIDTHS)
    addu    $t2, $t2, $t0
    lbu     $t3, 0($t2)           ; w = vwf8_widths[code]
    nop
    bnez    $t3, _vwf8_go
    nop
    ; In equip weapon grid, also use VWF8 bitmaps for '-' (4px) and '0'..'9' (5px)
    lui     $v0, hi(EQUIP_VWF8_MODE)
    lw      $v0, lo(EQUIP_VWF8_MODE)($v0)
    nop
    beqz    $v0, _chk_native_unaligned
    nop
    ori     $v0, $zero, 0x2D      ; '-'
    beq     $t0, $v0, _vwf8_eq_dash
    nop
    addiu   $v0, $t0, -0x30       ; '0'..'9'
    sltiu   $v0, $v0, 10
    beqz    $v0, _chk_native_unaligned
    nop
    j       _vwf8_go
    ori     $t3, $zero, 5
_vwf8_eq_dash:
    ori     $t3, $zero, 4
_vwf8_go:
    sll     $t4, $t0, 3           ; code * 8
    lui     $t2, hi(VWF8_GLYPHS)
    addiu   $t2, $t2, lo(VWF8_GLYPHS)
    addu    $t5, $t2, $t4         ; src bitmap ptr
    ori     $t4, $zero, 8         ; h = 8
    j       _vwf_blit
    move    $t6, $zero            ; is_jis12 = 0

_chk_native_unaligned:
    ; Keep dakuten/handakuten (0xDE, 0xDF) on native path
    addiu   $v0, $t0, -0xDE
    sltiu   $v0, $v0, 2
    bnez    $v0, _fallback_native
    nop
    ; Check if current abs_x = win->x + win->cursor_x is 4-pixel aligned
    lh      $v0, 4($a0)
    lh      $v1, 0x0C($a0)
    nop
    addu    $v0, $v0, $v1
    andi    $v0, $v0, 3
    beqz    $v0, _fallback_native ; 4-aligned native glyph -> fast original routine
    nop
    ; Unaligned native single-byte 8x8?
    sltiu   $v0, $t0, 0x100
    beqz    $v0, _chk_jis12_unaligned
    nop
    ori     $t3, $zero, 8         ; w = 8
    ori     $t4, $zero, 8         ; h = 8
    sll     $t2, $t0, 3
    lui     $t5, hi(FONT8_BASE)
    addu    $t5, $t5, $t2         ; src = 0x801E0000 + code*8
    j       _vwf_blit
    move    $t6, $zero            ; is_jis12 = 0

_chk_jis12_unaligned:
    ori     $v0, $zero, 12
    bne     $t1, $v0, _fallback_native
    nop
    ori     $t3, $zero, 12        ; w = 12
    ori     $t4, $zero, 12        ; h = 12
    move    $t5, $t0              ; pass code in $t5; _vwf_blit calls FN_FONT_PTR when is_jis12=1
    j       _vwf_blit
    ori     $t6, $zero, 1         ; is_jis12 = 1

_fallback_native:
    addiu   $sp, $sp, -0x40
    j       0x8001BE04
    sw      $s1, 0x24($sp)

; ----------------------------------------------------------------------------
; _vwf_blit:
;   Inputs: $a0=win, $t3=w (advance px), $t4=h (8 or 12),
;           $t5=src ptr (or JIS code if $t6==1), $t6=is_jis12 (0 or 1)
; Stack frame (-0x58):
;   0x00..0x17: outgoing args (6 words)
;   0x18..0x1F: RECT (x, y, w, h - 4 halfwords)
;   0x20: abs_x (word)
;   0x24: abs_y (word)
;   0x28: x_off (word)
;   0x2C: stride (word)
;   0x30..0x54: saved $s0..$s7, $fp, $ra (10 words -> 0x30..0x57)
; ----------------------------------------------------------------------------
_vwf_blit:
    addiu   $sp, $sp, -0x58
    sw      $s0, 0x30($sp)
    sw      $s1, 0x34($sp)
    sw      $s2, 0x38($sp)
    sw      $s3, 0x3C($sp)
    sw      $s4, 0x40($sp)
    sw      $s5, 0x44($sp)
    sw      $s6, 0x48($sp)
    sw      $s7, 0x4C($sp)
    sw      $fp, 0x50($sp)
    sw      $ra, 0x54($sp)

    move    $s0, $a0              ; $s0 = win
    move    $s1, $t3              ; $s1 = w (advance px)
    move    $s2, $t4              ; $s2 = h (glyph height: 8 or 12)
    move    $s3, $t5              ; $s3 = src bitmap ptr (or JIS code)
    move    $s4, $t6              ; $s4 = is_jis12

    ; Resolve 12x12 JIS bitmap pointer if is_jis12 == 1
    beqz    $s4, _vwf_wrap_check
    nop
    move    $a0, $s3
    jal     FN_FONT_PTR
    ori     $a1, $zero, 12
    move    $s3, $v0

_vwf_wrap_check:
    ; Exact match to 0x8001BE78..0x8001BEF8: wrap if cursor_x + w > win->width
    lh      $v0, 0x0C($s0)        ; cursor_x
    lh      $v1, 8($s0)           ; win->width
    nop
    addu    $v0, $v0, $s1
    slt     $v1, $v1, $v0
    beqz    $v1, _vwf_y_check
    nop
    lbu     $v0, 0x17($s0)        ; line_height
    lhu     $v1, 0x0E($s0)        ; cursor_y
    sh      $zero, 0x0C($s0)
    addu    $v0, $v0, $v1
    sh      $v0, 0x0E($s0)

_vwf_y_check:
    lh      $v0, 0x0E($s0)        ; cursor_y
    lh      $v1, 0x0A($s0)        ; win->height
    nop
    slt     $v0, $v0, $v1
    bnez    $v0, _vwf_coords
    nop
    ; Overflow bottom -> clear window and reset cursor to (0, 0)
    lh      $a1, 4($s0)
    lh      $a2, 6($s0)
    lh      $a3, 8($s0)
    sw      $v1, 0x10($sp)
    lh      $v0, 0x14($s0)
    lw      $a0, 0($s0)
    sw      $v0, 0x14($sp)
    jal     FN_FILL_ALN
    nop
    sh      $zero, 0x0C($s0)
    sh      $zero, 0x0E($s0)

_vwf_coords:
    ; abs_x = win->x + cursor_x
    ; abs_y = win->y + cursor_y + win->baseline - h
    lh      $v0, 4($s0)
    lh      $v1, 0x0C($s0)
    lh      $t0, 6($s0)
    lh      $t1, 0x0E($s0)
    lbu     $t2, 0x18($s0)        ; win->baseline
    addu    $s5, $v0, $v1         ; $s5 = abs_x
    addu    $t0, $t0, $t1
    addu    $t0, $t0, $t2
    subu    $s6, $t0, $s2         ; $s6 = abs_y
    sw      $s5, 0x20($sp)
    sw      $s6, 0x24($sp)

    andi    $t0, $s5, 3           ; x_off = abs_x & 3
    sw      $t0, 0x28($sp)
    addu    $t1, $t0, $s1         ; x_off + w
    addiu   $t1, $t1, 3
    srl     $t1, $t1, 2           ; hw_w = (x_off + w + 3) >> 2  (1..4)
    sll     $t2, $t1, 1           ; stride = hw_w * 2 (bytes per row)
    sw      $t2, 0x2C($sp)

    ; Build RECT at 0x18($sp)
    lw      $t7, 0($s0)           ; surf = win->surf
    nop
    lhu     $v0, 4($t7)           ; surf->vram_x
    sra     $v1, $s5, 2           ; abs_x >> 2 (floor)
    addu    $v0, $v0, $v1
    sh      $v0, 0x18($sp)        ; rect.x
    lhu     $v0, 6($t7)           ; surf->vram_y
    nop
    addu    $v0, $v0, $s6
    sh      $v0, 0x1A($sp)        ; rect.y
    sh      $t1, 0x1C($sp)        ; rect.w (halfwords)
    sh      $s2, 0x1E($sp)        ; rect.h (rows)

    ; Allocate stride * h bytes from game's 64KB GPU DMA ring buffer
    multu   $t2, $s2
    lui     $a0, (GPU_RING >> 16)
    ori     $a0, $a0, (GPU_RING & 0xFFFF)
    mflo    $a1
    jal     FN_RING_ALLOC
    nop
    move    $s7, $v0              ; $s7 = buf (4bpp VRAM scratch)

    ; Read existing VRAM patch and wait for DMA completion
    addiu   $a0, $sp, 0x18
    jal     FN_STOREIMAGE
    move    $a1, $s7
    jal     FN_DRAWSYNC
    move    $a0, $zero

    ; Resolve bg color (if win->bg == -1, use surf->default_bg at surf+0x0C)
    lh      $t8, 0x14($s0)        ; win->bg (signed)
    lw      $t7, 0($s0)
    addiu   $v0, $zero, -1
    bne     $t8, $v0, _bg_ready
    nop
    lhu     $t8, 0x0C($t7)
    nop
_bg_ready:
    andi    $t8, $t8, 0x0F        ; $t8 = bg nibble (0..15)
    lh      $fp, 0x10($s0)        ; $fp = fg nibble
    lw      $t9, 0x2C($sp)        ; $t9 = stride
    andi    $fp, $fp, 0x0F

    ; ---- Pass 0: Clear [x_off .. x_off + w) across all h rows to bg ($t8) ----
    move    $t0, $zero            ; r = 0
    move    $a0, $s7              ; row_ptr = buf
_clr_row:
    lw      $a1, 0x28($sp)        ; px = x_off
    move    $t1, $zero            ; c = 0
_clr_col:
    srl     $v0, $a1, 1           ; byte_off = px >> 1
    addu    $a2, $a0, $v0
    lbu     $v1, 0($a2)
    andi    $v0, $a1, 1
    bnez    $v0, _clr_hi
    nop
    andi    $v1, $v1, 0xF0
    or      $v1, $v1, $t8
    j       _clr_st
    nop
_clr_hi:
    sll     $a3, $t8, 4
    andi    $v1, $v1, 0x0F
    or      $v1, $v1, $a3
_clr_st:
    sb      $v1, 0($a2)
    addiu   $t1, $t1, 1
    slt     $v0, $t1, $s1
    bnez    $v0, _clr_col
    addiu   $a1, $a1, 1

    addiu   $t0, $t0, 1
    slt     $v0, $t0, $s2
    bnez    $v0, _clr_row
    addu    $a0, $a0, $t9

    ; ---- Pass 1 (Shadow) & Pass 2 (Foreground) ----
    ; Determine shadow color in $t8 (-1 = disabled, else 0..15)
    lh      $t8, 0x12($s0)        ; win->shadow (signed)
    nop
    bltz    $t8, _pass_fg_entry
    nop
    andi    $t8, $t8, 0x0F

    ; ---- Pass 1: Stamp 1px drop shadow at (x_off + c + 1, r + 1) ----
    bnez    $s4, _sh_jis12
    nop

    ; 8-bit/row shadow (r = 0..h-2, c = 0..min(7, w-2))
    addiu   $a3, $s2, -1          ; max_r = h - 1
    addiu   $t3, $s1, -1          ; max_c = min(8, w - 1)
    sltiu   $v0, $t3, 8
    bnez    $v0, _sh8_init
    nop
    ori     $t3, $zero, 8
_sh8_init:
    blez    $t3, _pass_fg_entry
    move    $t0, $zero            ; r = 0
    addu    $a0, $s7, $t9         ; dst_row = buf + stride (row r+1)
_sh8_row:
    addu    $v0, $s3, $t0
    lbu     $t2, 0($v0)           ; row_byte = src[r]
    lw      $a1, 0x28($sp)        ; x_off
    beqz    $t2, _sh8_next_row
    addiu   $a1, $a1, 1           ; px = x_off + 1
    move    $t1, $zero            ; c = 0
_sh8_col:
    andi    $v0, $t2, 0x80
    beqz    $v0, _sh8_next_col
    nop
    srl     $v0, $a1, 1
    addu    $a2, $a0, $v0
    lbu     $v1, 0($a2)
    andi    $v0, $a1, 1
    bnez    $v0, _sh8_hi
    nop
    andi    $v1, $v1, 0xF0
    or      $v1, $v1, $t8
    j       _sh8_st
    nop
_sh8_hi:
    sll     $t4, $t8, 4
    andi    $v1, $v1, 0x0F
    or      $v1, $v1, $t4
_sh8_st:
    sb      $v1, 0($a2)
_sh8_next_col:
    sll     $t2, $t2, 1
    addiu   $t1, $t1, 1
    slt     $v0, $t1, $t3
    bnez    $v0, _sh8_col
    addiu   $a1, $a1, 1
_sh8_next_row:
    addiu   $t0, $t0, 1
    slt     $v0, $t0, $a3
    bnez    $v0, _sh8_row
    addu    $a0, $a0, $t9
    j       _pass_fg_entry
    nop

_sh_jis12:
    ; Packed 12-bit/row shadow (r = 0..10, c = 0..10)
    move    $t0, $zero            ; r = 0
    move    $t5, $zero            ; bit_idx = 0
    addu    $a0, $s7, $t9         ; dst_row = buf + stride (row r+1)
_sh12_row:
    lw      $a1, 0x28($sp)
    move    $t1, $zero            ; c = 0
    addiu   $a1, $a1, 1           ; px = x_off + 1
_sh12_col:
    srl     $v0, $t5, 3
    addu    $v0, $s3, $v0
    lbu     $t2, 0($v0)
    andi    $t4, $t5, 7
    ori     $v0, $zero, 0x80
    srlv    $v0, $v0, $t4
    and     $v0, $t2, $v0
    beqz    $v0, _sh12_next_col
    nop
    srl     $v0, $a1, 1
    addu    $a2, $a0, $v0
    lbu     $v1, 0($a2)
    andi    $v0, $a1, 1
    bnez    $v0, _sh12_hi
    nop
    andi    $v1, $v1, 0xF0
    or      $v1, $v1, $t8
    j       _sh12_st
    nop
_sh12_hi:
    sll     $t4, $t8, 4
    andi    $v1, $v1, 0x0F
    or      $v1, $v1, $t4
_sh12_st:
    sb      $v1, 0($a2)
_sh12_next_col:
    addiu   $t5, $t5, 1
    addiu   $t1, $t1, 1
    sltiu   $v0, $t1, 11
    bnez    $v0, _sh12_col
    addiu   $a1, $a1, 1
    addiu   $t5, $t5, 1           ; skip col 11 in packed bitstream
    addiu   $t0, $t0, 1
    sltiu   $v0, $t0, 11
    bnez    $v0, _sh12_row
    addu    $a0, $a0, $t9

    ; ---- Pass 2: Stamp foreground ($fp) at (x_off + c, r) ----
_pass_fg_entry:
    bnez    $s4, _fg_jis12
    nop

    ; 8-bit/row fg (r = 0..h-1, c = 0..min(8, w)-1)
    move    $t3, $s1
    sltiu   $v0, $t3, 8
    bnez    $v0, _fg8_init
    nop
    ori     $t3, $zero, 8
_fg8_init:
    move    $t0, $zero            ; r = 0
    move    $a0, $s7              ; dst_row = buf
_fg8_row:
    addu    $v0, $s3, $t0
    lbu     $t2, 0($v0)
    lw      $a1, 0x28($sp)        ; px = x_off
    beqz    $t2, _fg8_next_row
    move    $t1, $zero            ; c = 0
_fg8_col:
    andi    $v0, $t2, 0x80
    beqz    $v0, _fg8_next_col
    nop
    srl     $v0, $a1, 1
    addu    $a2, $a0, $v0
    lbu     $v1, 0($a2)
    andi    $v0, $a1, 1
    bnez    $v0, _fg8_hi
    nop
    andi    $v1, $v1, 0xF0
    or      $v1, $v1, $fp
    j       _fg8_st
    nop
_fg8_hi:
    sll     $t4, $fp, 4
    andi    $v1, $v1, 0x0F
    or      $v1, $v1, $t4
_fg8_st:
    sb      $v1, 0($a2)
_fg8_next_col:
    sll     $t2, $t2, 1
    addiu   $t1, $t1, 1
    slt     $v0, $t1, $t3
    bnez    $v0, _fg8_col
    addiu   $a1, $a1, 1
_fg8_next_row:
    addiu   $t0, $t0, 1
    slt     $v0, $t0, $s2
    bnez    $v0, _fg8_row
    addu    $a0, $a0, $t9
    j       _vwf_upload
    nop

_fg_jis12:
    ; Packed 12-bit/row fg (r = 0..11, c = 0..11)
    move    $t0, $zero
    move    $t5, $zero            ; bit_idx = 0
    move    $a0, $s7              ; dst_row = buf
_fg12_row:
    lw      $a1, 0x28($sp)        ; px = x_off
    move    $t1, $zero
_fg12_col:
    srl     $v0, $t5, 3
    addu    $v0, $s3, $v0
    lbu     $t2, 0($v0)
    andi    $t4, $t5, 7
    ori     $v0, $zero, 0x80
    srlv    $v0, $v0, $t4
    and     $v0, $t2, $v0
    beqz    $v0, _fg12_next_col
    nop
    srl     $v0, $a1, 1
    addu    $a2, $a0, $v0
    lbu     $v1, 0($a2)
    andi    $v0, $a1, 1
    bnez    $v0, _fg12_hi
    nop
    andi    $v1, $v1, 0xF0
    or      $v1, $v1, $fp
    j       _fg12_st
    nop
_fg12_hi:
    sll     $t4, $fp, 4
    andi    $v1, $v1, 0x0F
    or      $v1, $v1, $t4
_fg12_st:
    sb      $v1, 0($a2)
_fg12_next_col:
    addiu   $t5, $t5, 1
    addiu   $t1, $t1, 1
    sltiu   $v0, $t1, 12
    bnez    $v0, _fg12_col
    addiu   $a1, $a1, 1
    addiu   $t0, $t0, 1
    sltiu   $v0, $t0, 12
    bnez    $v0, _fg12_row
    addu    $a0, $a0, $t9

_vwf_upload:
    ; Upload updated 4bpp glyph patch back to VRAM
    addiu   $a0, $sp, 0x18
    jal     FN_LOADIMAGE
    move    $a1, $s7

    ; If h < win->font_size (e.g. 8x8 fallback inside a 12px window), clear top strip
    lbu     $v0, 0x16($s0)
    nop
    sltu    $v1, $s2, $v0
    beqz    $v1, _vwf_advance
    nop
    subu    $t0, $v0, $s2         ; top_h = font_size - h
    lw      $a1, 0x20($sp)        ; abs_x
    lw      $a2, 0x24($sp)        ; abs_y
    lw      $a0, 0($s0)           ; surf
    lh      $v1, 0x14($s0)        ; win->bg
    subu    $a2, $a2, $t0         ; abs_y - top_h
    sw      $t0, 0x10($sp)
    sw      $v1, 0x14($sp)
    jal     FN_FILL_UNALN
    move    $a3, $s1

_vwf_advance:
    lhu     $v0, 0x0C($s0)
    nop
    addu    $v0, $v0, $s1
    sh      $v0, 0x0C($s0)

    lw      $ra, 0x54($sp)
    lw      $fp, 0x50($sp)
    lw      $s7, 0x4C($sp)
    lw      $s6, 0x48($sp)
    lw      $s5, 0x44($sp)
    lw      $s4, 0x40($sp)
    lw      $s3, 0x3C($sp)
    lw      $s2, 0x38($sp)
    lw      $s1, 0x34($sp)
    lw      $s0, 0x30($sp)
    jr      $ra
    addiu   $sp, $sp, 0x58

; ----------------------------------------------------------------------------
; 4. fmv_sub_init_hook: parse movie ID from "\ZMOV\VFnnn.STR;1" at 0x80022FD0
;    Input: $a0 = MDEC param struct (filename at 0x00($a0)). Tail-jumps to FN_STR_INIT.
; ----------------------------------------------------------------------------
fmv_sub_init_hook:
    move    $t0, $zero            ; default movie_id = 0 (BTL.STR / non-VF)
    lbu     $t1, 0($a0)
    lbu     $t2, 6($a0)
    lbu     $t3, 7($a0)
    ori     $v0, $zero, 0x5C      ; '\'
    bne     $t1, $v0, _fmv_init_store
    ori     $v0, $zero, 0x56      ; 'V'
    bne     $t2, $v0, _fmv_init_store
    ori     $v0, $zero, 0x46      ; 'F'
    bne     $t3, $v0, _fmv_init_store
    nop
    lbu     $t1, 8($a0)
    lbu     $t2, 9($a0)
    lbu     $t3, 10($a0)
    addiu   $t1, $t1, -0x30       ; d0
    sltiu   $v0, $t1, 10
    beqz    $v0, _fmv_init_store
    addiu   $t2, $t2, -0x30       ; d1
    sltiu   $v0, $t2, 10
    beqz    $v0, _fmv_init_store
    addiu   $t3, $t3, -0x30       ; d2
    sltiu   $v0, $t3, 10
    beqz    $v0, _fmv_init_store
    nop
    ; movie_id = ((d0 * 10) + d1) * 10 + d2
    sll     $v0, $t1, 3
    sll     $v1, $t1, 1
    addu    $v0, $v0, $v1
    addu    $v0, $v0, $t2
    sll     $v1, $v0, 3
    sll     $v0, $v0, 1
    addu    $v0, $v0, $v1
    addu    $t0, $v0, $t3
_fmv_init_store:
    lui     $t4, hi(FMV_MOVIE_ID)
    sw      $t0, lo(FMV_MOVIE_ID)($t4)
    j       FN_STR_INIT
    nop

; ----------------------------------------------------------------------------
; 5. fmv_sub_frame_hook: composite active English subtitles onto finished 24-bit
;    MDEC VRAM backbuffer before VSync(4) + PutDispEnv. Hooked at 0x800232D4.
; ----------------------------------------------------------------------------
fmv_sub_frame_hook:
    lui     $t0, hi(FMV_MOVIE_ID)
    lw      $t1, lo(FMV_MOVIE_ID)($t0)
    lw      $t2, lo(FMV_SUBS_PTR)($t0)
    lui     $t3, hi(MDEC_IS24BIT)
    beqz    $t1, _fmv_skip
    lw      $t4, lo(MDEC_IS24BIT)($t3)
    beqz    $t2, _fmv_skip
    sltiu   $v0, $t1, 71
    beqz    $t4, _fmv_skip
    nop
    beqz    $v0, _fmv_skip
    sll     $v1, $t1, 2
    addu    $v1, $t2, $v1
    lw      $t3, 8($v1)           ; movie_off[movie_id]
    nop
    beqz    $t3, _fmv_skip
    nop

    ; Compute displayed 1-based STR frame number
    lw      $t4, 0x344($gp)       ; frameCount fetched by strNext
    lw      $t5, 0x340($gp)       ; end-of-stream flag
    nop
    bnez    $t5, _fmv_f_ready
    sltiu   $v0, $t4, 2
    bnez    $v0, _fmv_f_ready
    nop
    addiu   $t4, $t4, -1          ; strNext is 1 frame ahead of finished VRAM buffer
_fmv_f_ready:

    addiu   $sp, $sp, -0x38
    sw      $s0, 0x10($sp)
    sw      $s1, 0x14($sp)
    sw      $s2, 0x18($sp)
    sw      $s3, 0x1C($sp)
    sw      $s4, 0x20($sp)
    sw      $s5, 0x24($sp)
    sw      $ra, 0x28($sp)

    move    $s0, $t2              ; $s0 = SUBS table base
    addu    $s1, $t2, $t3         ; $s1 = current card ptr
    move    $s2, $t4              ; $s2 = disp_frame

    ; Get finished backbuffer VRAM origin from MDEC_RECT[rectid ^ 1]
    lui     $v0, hi(MDEC_RECTID)
    lw      $v0, lo(MDEC_RECTID)($v0)
    lui     $v1, hi(MDEC_RECT0)
    addiu   $v1, $v1, lo(MDEC_RECT0)
    xori    $v0, $v0, 1
    sll     $v0, $v0, 3
    addu    $v1, $v1, $v0
    lhu     $s3, 0($v1)           ; $s3 = vram_x0 (halfwords)
    lhu     $s4, 2($v1)           ; $s4 = vram_y0 (lines)
    move    $s5, $zero            ; $s5 = drew_any flag

_fmv_card_loop:
    lhu     $t0, 0($s1)           ; start_frame
    lhu     $t1, 2($s1)           ; end_frame
    ori     $v0, $zero, 0xFFFF
    beq     $t0, $v0, _fmv_cards_done
    nop
    ; Cards are sorted by start_frame: stop once disp_frame < start_frame
    sltu    $v0, $s2, $t0
    bnez    $v0, _fmv_cards_done
    nop
    ; Active if disp_frame < end_frame
    sltu    $v0, $s2, $t1
    beqz    $v0, _fmv_card_next
    nop
    lw      $a0, 4($s1)           ; lines_off
    ori     $s5, $zero, 1
    addu    $a0, $s0, $a0
    move    $a1, $s3
    jal     _fmv_draw_card
    move    $a2, $s4
_fmv_card_next:
    j       _fmv_card_loop
    addiu   $s1, $s1, 8

_fmv_cards_done:
    beqz    $s5, _fmv_epilogue
    nop
    jal     FN_DRAWSYNC
    move    $a0, $zero
_fmv_epilogue:
    lw      $ra, 0x28($sp)
    lw      $s5, 0x24($sp)
    lw      $s4, 0x20($sp)
    lw      $s3, 0x1C($sp)
    lw      $s2, 0x18($sp)
    lw      $s1, 0x14($sp)
    lw      $s0, 0x10($sp)
    addiu   $sp, $sp, 0x38
_fmv_skip:
    j       FN_VSYNC_WAIT
    ori     $a0, $zero, 4

; ----------------------------------------------------------------------------
; _fmv_draw_card($a0=line_block_ptr, $a1=vram_x0, $a2=vram_y0)
; ----------------------------------------------------------------------------
_fmv_draw_card:
    addiu   $sp, $sp, -0x28
    sw      $s0, 0x10($sp)
    sw      $s1, 0x14($sp)
    sw      $s2, 0x18($sp)
    sw      $s3, 0x1C($sp)
    sw      $ra, 0x20($sp)

    lbu     $s0, 0($a0)           ; nlines
    addiu   $s1, $a0, 1           ; line_rec ptr
    move    $s2, $a1              ; vram_x0
    move    $s3, $a2              ; vram_y0
_fmv_dc_loop:
    beqz    $s0, _fmv_dc_done
    nop
    move    $a0, $s1
    move    $a1, $s2
    jal     _fmv_draw_line
    move    $a2, $s3
    move    $s1, $v0
    j       _fmv_dc_loop
    addiu   $s0, $s0, -1
_fmv_dc_done:
    lw      $ra, 0x20($sp)
    lw      $s3, 0x1C($sp)
    lw      $s2, 0x18($sp)
    lw      $s1, 0x14($sp)
    lw      $s0, 0x10($sp)
    jr      $ra
    addiu   $sp, $sp, 0x28

; ----------------------------------------------------------------------------
; _fmv_draw_line($a0=line_rec, $a1=vram_x0, $a2=vram_y0) -> $v0=next_line_rec
; Renders one centered subtitle/credit line into the 24-bit RGB888 VRAM strip
; with a rounded 2px dark outline + (+2,+2) shadow and crisp white foreground.
; Stack (-0x60):
;   0x10..0x17: RECT (x, y, w, h)
;   0x18: text_dx
;   0x1C: text_len
;   0x20: strip_w_px
;   0x24: stride (bytes per row = strip_w_half * 6)
;   0x28: next_line_rec
;   0x2C: text_ptr
;   0x30..0x54: saved $s0..$s7, $fp, $ra
; ----------------------------------------------------------------------------
_fmv_draw_line:
    addiu   $sp, $sp, -0x60
    sw      $s0, 0x30($sp)
    sw      $s1, 0x34($sp)
    sw      $s2, 0x38($sp)
    sw      $s3, 0x3C($sp)
    sw      $s4, 0x40($sp)
    sw      $s5, 0x44($sp)
    sw      $s6, 0x48($sp)
    sw      $s7, 0x4C($sp)
    sw      $fp, 0x50($sp)
    sw      $ra, 0x54($sp)

    lbu     $t0, 0($a0)           ; strip_x_half
    lbu     $t1, 1($a0)           ; strip_y
    lbu     $t2, 2($a0)           ; strip_w_half
    lbu     $t3, 3($a0)           ; text_dx
    lbu     $t4, 4($a0)           ; text_len
    addiu   $t5, $a0, 5           ; text_ptr
    sw      $t3, 0x18($sp)
    sw      $t4, 0x1C($sp)
    sw      $t5, 0x2C($sp)
    addu    $t6, $t5, $t4         ; next_line_rec
    sw      $t6, 0x28($sp)
    beqz    $t4, _fmv_dl_ret
    nop

    ; Build 24-bit VRAM RECT: 2px = 3 halfwords
    sll     $v0, $t0, 1
    addu    $v0, $v0, $t0         ; strip_x_half * 3
    addu    $v0, $v0, $a1         ; rect.x
    addu    $v1, $t1, $a2         ; rect.y
    sh      $v0, 0x10($sp)
    sh      $v1, 0x12($sp)

    sll     $v0, $t2, 1           ; strip_w_px = strip_w_half * 2
    sw      $v0, 0x20($sp)
    addu    $v1, $v0, $t2         ; strip_w_hw = strip_w_half * 3
    sh      $v1, 0x14($sp)
    ori     $t6, $zero, 14        ; rect.h = 14 rows
    sh      $t6, 0x16($sp)

    sll     $s4, $v1, 1           ; $s4 = stride = strip_w_hw * 2 (bytes/row)
    sw      $s4, 0x24($sp)

    ; Allocate stride * 14 bytes from 64KB GPU_RING
    multu   $s4, $t6
    lui     $a0, (GPU_RING >> 16)
    ori     $a0, $a0, (GPU_RING & 0xFFFF)
    mflo    $a1
    jal     FN_RING_ALLOC
    nop
    beqz    $v0, _fmv_dl_ret
    move    $s3, $v0              ; $s3 = buf (RGB888 strip)

    ; Read existing 14-row strip from VRAM backbuffer
    addiu   $a0, $sp, 0x10
    jal     FN_STOREIMAGE
    move    $a1, $s3
    jal     FN_DRAWSYNC
    move    $a0, $zero

    ; On VF052 (Ending Credits), scrolling burned-in Japanese credits pass through the top zone:
    ; dim only the top credit strip (strip_y < 140) to 25% brightness so white English credits stay crisp.
    lui     $v0, hi(FMV_MOVIE_ID)
    lw      $v0, lo(FMV_MOVIE_ID)($v0)
    nop
    ori     $v1, $zero, 52
    bne     $v0, $v1, _fmv_dim_skip
    nop
    lhu     $v0, 0x12($sp)        ; rect.y (strip_y + 0 or 240)
    nop
    sltiu   $v1, $v0, 240
    bnez    $v1, _fmv_dim_yok
    nop
    addiu   $v0, $v0, -240
_fmv_dim_yok:
    sltiu   $v1, $v0, 140
    beqz    $v1, _fmv_dim_skip
    nop
    ori     $t6, $zero, 14
    multu   $s4, $t6
    move    $a0, $s3
    mflo    $a1                   ; total bytes = stride * 14
_fmv_dim_loop:
    lbu     $v0, 0($a0)
    addiu   $a1, $a1, -1
    srl     $v0, $v0, 2           ; 25% brightness translucent dark backdrop
    sb      $v0, 0($a0)
    bnez    $a1, _fmv_dim_loop
    addiu   $a0, $a0, 1
_fmv_dim_skip:

    ; ---- Pass 1: Rounded 2px dark outline + (+2,+2) drop shadow across entire line ----
    lw      $s0, 0x2C($sp)        ; $s0 = text_ptr
    lw      $s1, 0x1C($sp)        ; $s1 = remaining chars
    lw      $s2, 0x18($sp)        ; $s2 = cur_x
    lw      $s5, 0x20($sp)        ; $s5 = strip_w_px
    lui     $s6, hi(VWF12_WIDTHS)
    addiu   $s6, $s6, lo(VWF12_WIDTHS)
    lui     $s7, hi(VWF12_GLYPHS)
    addiu   $s7, $s7, lo(VWF12_GLYPHS)

_fmv_p1_char:
    beqz    $s1, _fmv_p2_start
    nop
    lbu     $t0, 0($s0)           ; ch
    addiu   $s0, $s0, 1
    addu    $v0, $s6, $t0
    lbu     $fp, 0($v0)           ; $fp = adv
    ori     $v1, $zero, 0x20
    beq     $t0, $v1, _fmv_p1_next_char
    addiu   $s1, $s1, -1

    sll     $v0, $t0, 4
    addu    $a3, $s7, $v0         ; $a3 = gptr (12 rows)
    move    $a0, $zero            ; $a0 = oy (0..13)
    move    $a1, $s3              ; $a1 = row_ptr = buf + oy * stride

_fmv_p1_row:
    ; Load b_m2..b_p2 shifted left 2 (col 0 at bit 9, col 7 at bit 2)
    addiu   $v0, $a0, -3
    sltiu   $v1, $v0, 12
    beqz    $v1, _fmv_bm2_z
    move    $t0, $zero
    addu    $v0, $a3, $v0
    lbu     $t0, 0($v0)
    nop
    sll     $t0, $t0, 2
_fmv_bm2_z:
    addiu   $v0, $a0, -2
    sltiu   $v1, $v0, 12
    beqz    $v1, _fmv_bm1_z
    move    $t1, $zero
    addu    $v0, $a3, $v0
    lbu     $t1, 0($v0)
    nop
    sll     $t1, $t1, 2
_fmv_bm1_z:
    addiu   $v0, $a0, -1
    sltiu   $v1, $v0, 12
    beqz    $v1, _fmv_b0_z
    move    $t2, $zero
    addu    $v0, $a3, $v0
    lbu     $t2, 0($v0)
    nop
    sll     $t2, $t2, 2
_fmv_b0_z:
    sltiu   $v1, $a0, 12
    beqz    $v1, _fmv_bp1_z
    move    $t3, $zero
    addu    $v0, $a3, $a0
    lbu     $t3, 0($v0)
    nop
    sll     $t3, $t3, 2
_fmv_bp1_z:
    addiu   $v0, $a0, 1
    sltiu   $v1, $v0, 12
    beqz    $v1, _fmv_bp2_z
    move    $t4, $zero
    addu    $v0, $a3, $v0
    lbu     $t4, 0($v0)
    nop
    sll     $t4, $t4, 2
_fmv_bp2_z:
    ; Rounded 2px outline mask + (+2,+2) drop shadow in $t7 (12 bits: 0x800..0x001)
    or      $t5, $t1, $t2
    or      $t5, $t5, $t3         ; m1 = b_m1 | b_0 | b_p1
    or      $t6, $t0, $t4         ; m2 = b_m2 | b_p2
    sll     $v0, $t5, 2
    sll     $v1, $t5, 1
    or      $t7, $v0, $v1
    or      $t7, $t7, $t5
    srl     $v0, $t5, 1
    srl     $v1, $t5, 2
    or      $t7, $t7, $v0
    or      $t7, $t7, $v1
    sll     $v0, $t6, 1
    srl     $v1, $t6, 1
    or      $t7, $t7, $v0
    or      $t7, $t7, $t6
    or      $t7, $t7, $v1
    srl     $v0, $t0, 2           ; (+2,+2) drop shadow
    or      $t7, $t7, $v0
    andi    $t7, $t7, 0x0FFF
    beqz    $t7, _fmv_p1_next_row
    nop

    addiu   $t8, $s2, -2          ; px = cur_x - 2
    sll     $v0, $t8, 1
    addu    $v0, $v0, $t8         ; px * 3
    addu    $a2, $a1, $v0         ; dst = row_ptr + px * 3
    ori     $t9, $zero, 12        ; outline R=G=12, B=16
    ori     $t6, $zero, 16
_fmv_p1_bit:
    andi    $v0, $t7, 0x0800
    beqz    $v0, _fmv_p1_next_bit
    sltu    $v1, $t8, $s5         ; bounds guard: 0 <= px < strip_w_px
    beqz    $v1, _fmv_p1_next_bit
    nop
    sb      $t9, 0($a2)
    sb      $t9, 1($a2)
    sb      $t6, 2($a2)
_fmv_p1_next_bit:
    sll     $t7, $t7, 1
    andi    $t7, $t7, 0x0FFF
    addiu   $t8, $t8, 1
    bnez    $t7, _fmv_p1_bit
    addiu   $a2, $a2, 3

_fmv_p1_next_row:
    addiu   $a0, $a0, 1
    sltiu   $v0, $a0, 14
    bnez    $v0, _fmv_p1_row
    addu    $a1, $a1, $s4

_fmv_p1_next_char:
    j       _fmv_p1_char
    addu    $s2, $s2, $fp

    ; ---- Pass 2: Crisp white foreground RGB(248, 248, 248) across entire line ----
_fmv_p2_start:
    lw      $s0, 0x2C($sp)        ; $s0 = text_ptr
    lw      $s1, 0x1C($sp)        ; $s1 = remaining chars
    lw      $s2, 0x18($sp)        ; $s2 = cur_x
    ori     $t9, $zero, 248       ; white R=G=B=248

_fmv_p2_char:
    beqz    $s1, _fmv_dl_upload
    nop
    lbu     $t0, 0($s0)           ; ch
    addiu   $s0, $s0, 1
    addu    $v0, $s6, $t0
    lbu     $fp, 0($v0)           ; $fp = adv
    ori     $v1, $zero, 0x20
    beq     $t0, $v1, _fmv_p2_next_char
    addiu   $s1, $s1, -1

    sll     $v0, $t0, 4
    addu    $a3, $s7, $v0         ; $a3 = gptr
    ori     $a0, $zero, 1         ; glyph row r = 1..10 (strip row oy = r + 1 = 2..11)
    addu    $a1, $s3, $s4
    addu    $a1, $a1, $s4         ; $a1 = buf + 2 * stride (row oy = 2)

_fmv_p2_row:
    addu    $v0, $a3, $a0
    lbu     $t7, 0($v0)
    nop
    beqz    $t7, _fmv_p2_next_row
    nop
    move    $t8, $s2              ; px = cur_x
    sll     $v0, $t8, 1
    addu    $v0, $v0, $t8         ; px * 3
    addu    $a2, $a1, $v0         ; dst = row_ptr + px * 3
_fmv_p2_bit:
    andi    $v0, $t7, 0x80
    beqz    $v0, _fmv_p2_next_bit
    sltu    $v1, $t8, $s5
    beqz    $v1, _fmv_p2_next_bit
    nop
    sb      $t9, 0($a2)
    sb      $t9, 1($a2)
    sb      $t9, 2($a2)
_fmv_p2_next_bit:
    sll     $t7, $t7, 1
    andi    $t7, $t7, 0xFF
    addiu   $t8, $t8, 1
    bnez    $t7, _fmv_p2_bit
    addiu   $a2, $a2, 3

_fmv_p2_next_row:
    addiu   $a0, $a0, 1
    sltiu   $v0, $a0, 11          ; rows 1..10
    bnez    $v0, _fmv_p2_row
    addu    $a1, $a1, $s4

_fmv_p2_next_char:
    j       _fmv_p2_char
    addu    $s2, $s2, $fp

_fmv_dl_upload:
    addiu   $a0, $sp, 0x10
    jal     FN_LOADIMAGE
    move    $a1, $s3
    jal     FN_DRAWSYNC
    move    $a0, $zero

_fmv_dl_ret:
    lw      $v0, 0x28($sp)        ; return next_line_rec
    lw      $ra, 0x54($sp)
    lw      $fp, 0x50($sp)
    lw      $s7, 0x4C($sp)
    lw      $s6, 0x48($sp)
    lw      $s5, 0x44($sp)
    lw      $s4, 0x40($sp)
    lw      $s3, 0x3C($sp)
    lw      $s2, 0x38($sp)
    lw      $s1, 0x34($sp)
    lw      $s0, 0x30($sp)
    jr      $ra
    addiu   $sp, $sp, 0x60

; ----------------------------------------------------------------------------
; equip_grid_print_hook: wraps win_printf at 0x80029E58 so equip weapon-grid
; labels render with 3px spaces and proportional VWF8 digits/hyphen.
; ----------------------------------------------------------------------------
equip_grid_print_hook:
    addiu   $sp, $sp, -0x18
    sw      $ra, 0x10($sp)
    lui     $v0, hi(EQUIP_VWF8_MODE)
    ori     $v1, $zero, 1
    sw      $v1, lo(EQUIP_VWF8_MODE)($v0)
    jal     0x8001CAC0
    nop
    lui     $v0, hi(EQUIP_VWF8_MODE)
    sw      $zero, lo(EQUIP_VWF8_MODE)($v0)
    lw      $ra, 0x10($sp)
    nop
    jr      $ra
    addiu   $sp, $sp, 0x18

.if . > CODE_LIMIT
    .error "Engine code exceeded CODE_LIMIT (0x801E2FE0)"
.endif
.close

; ============================================================================
; PART 2: Hooks inside SLPS_005.78 / .79 / .80 (loaded at 0x80010000 after 0x800 hdr)
; ============================================================================
.open EXE_FILE, 0x8000F800

; --- Hook 1: Remap ',' (0x2C) pause -> '|' (0x7C) in 0x80010618 jump table ---
.org 0x80010648
    .dw     0x8001C600            ; ',' now draws as normal character
.org 0x80010788
    .dw     0x8001C3D8            ; '|' now triggers 30-frame {pause}

; --- Hook 2: Load extended ETC/FONT8.DAT directly to 0x801E0000 (exact ISO size) ---
.org 0x80013780
    lui     $a1, hi(FONT8_BASE)
    addiu   $a2, $zero, -1
    jal     FN_CD_LOAD
    nop

; --- Hook 3: Expand Region 2 loads (WALL.BPE -> 0x30000, TALK.BPE -> 0x20000) ---
.org 0x800138E8
    nop                           ; was lui $a2, 2
.org 0x800138F8
    addiu   $a2, $zero, -1        ; exact ISO size for WALL.BPE
.org 0x80013904
    nop                           ; was lui $a2, 1
.org 0x80013914
    addiu   $a2, $zero, -1        ; exact ISO size for TALK.BPE

.org 0x80019B88
    lui     $a0, 3                ; WALL.BPE cap = 0x30000 (192 KB)
    ori     $a0, $a0, 0x0000
.org 0x80019B9C
    lui     $v1, 2                ; TALK.BPE cap = 0x20000 (128 KB)
.org 0x80019BB4
    ori     $v1, $v1, 0x0000

.org 0x80053628
    .dh     336                   ; Region 2 size = 336 KB (0x54000 = 0x30000 + 0x20000 + 0x4000)

; --- Hook 4: Point native 8x8 font lookup in 0x8001AB20 to 0x801E0000 ---
.org 0x8001AB64
    lui     $v1, hi(FONT8_BASE)
    nop

; --- Hook 5: Make 0x8001B428 pixel-accurate when (x | w) & 3 != 0 ---
.org 0x8001B428
    j       fill_rect_hook
    nop

; --- Hook 6: Main VWF + unaligned glyph blitter hook at 0x8001BDFC ---
.org 0x8001BDFC
    j       vwf_draw_char_hook
    nop

; --- Hook 7: Proportional space handler at 0x8001C2D4 ---
.org 0x8001C2D4
    j       space_hook
    nop

; --- Hook 8: Replace inline 9-byte copy of exe_80011C88 (#A攻撃#F) with strcpy ---
.org 0x8002F8EC
    jal     FN_STRCPY
    addiu   $a0, $sp, 0x68
    nop
    nop
    nop
    nop

; --- Hook 9: Widen narrow Japanese menus & fix English layout coordinates (Decision D4) ---
; Unit info panel Move / Attack×N (0x800268E4 / 0x80026928): shift left (168->164, 232->220) so full "Attack×N" keeps 14px right margin
.org 0x800268E4
    addiu   $a0, $s4, 0xA4
.org 0x80026928
    addiu   $a0, $s4, 0xDC

; Title screen "Push START" (0x80027F54 / 0x80028170): x 96 -> 128 px (centred on 320px screen)
.org 0x80027F54
    ori     $a0, $zero, 0x80
.org 0x80028170
    ori     $a0, $zero, 0x80
; Map Option list (0x8002967C): w 80 -> 104 px
.org 0x8002967C
    ori     $a2, $zero, 0x68
; Option description "Uses (%2d/%2d)" X offset (0x800291B0 / 935C / 99AC): +80 -> +108 px (clear of "Weapon Container")
.org 0x800291B0
    addiu   $s3, $s3, 0x6C
.org 0x8002935C
    addiu   $a0, $a0, 0x6C
.org 0x800299AC
    addiu   $a0, $a0, 0x6C
; Equip weapon-icon grid labels (0x80029DB0 / 0x80029E58): font_size 12 -> 8 + compact VWF8 mode
.org 0x80029DB0
    ori     $a2, $zero, 8
.org 0x80029E58
    jal     equip_grid_print_hook
; Unit Action menu (0x8002F87C / 0x8002F89C): right-side x 256 -> 232 px (fits on 320px screen), w 40 -> 64 px
.org 0x8002F87C
    ori     $a0, $zero, 0xE8
.org 0x8002F89C
    ori     $a2, $zero, 0x40
; Config submenu (0x8002FBE4): x 72 -> 96 px (clear of widened Map System menu's right edge)
.org 0x8002FBE4
    ori     $a0, $zero, 0x60
; Map System menu (0x8002FD74/7C): x 40 -> 24, w 24 -> 72 px
.org 0x8002FD74
    ori     $a0, $zero, 0x18
.org 0x8002FD7C
    ori     $a2, $zero, 0x48
; TAK win[6] unit select (0x80053B14): x 200 -> 176, w 96 -> 120 px ("Kagetsu Reliable View" is 114 px)
.org 0x80053B14
    .dh     176, 72, 120

; Option list disabled-entry color (0x800294A4 / CLUT[0x0B] 0x80053712): use unused slot 0x0B with coral-red (31,11,11)
; so 1px VWF red stays legible over the translucent blue option box while keeping CLUT[0x0A] pure red for Force List HP bars.
.org 0x800294A4
    ori     $a1, $zero, 0x0B
.org 0x80053712
    .dh     0x2D7F

; --- Hook 10: Battle preview "vs Vulcan/Missile/Beam" spacing (x 0x68 -> 0x6C, 4px gap) ---
.org 0x8002AE5C
    ori     $a1, $zero, 0x6C

; --- Hook 11: Runtime FMV subtitle overlay (init at 0x80022FD0, frame composite at 0x800232D4) ---
.org 0x80022FD0
    jal     fmv_sub_init_hook
.org 0x800232D4
    jal     fmv_sub_frame_hook

.close

//==============================================================================
// MOTHER 1's title as EarthBound Beginnings draws it (the MOTHER edition keeps the MOTHER logo)
//==============================================================================
// MOTHER 1's title routine (0x8F0D59C) draws the Famicom game's screens from NES tiles, color numbers and map bytes; EBB's
// come from tools/make-ebb-title.py. Tomato's patch rewrites the routine at 0xF0D5D0-0xF0D678 and its tiles at 0xF633EC-0xF63517,
// so the patches below avoid those bytes and the new tiles sit in free ROM.

.ifndef m12_edition_mother
.thumb

.definelabel m1_memcpy              ,0x8F152D0
.definelabel m1_ebb_title_free_end  ,0x8EFE000      // where the stereo code starts
.include "data/m1-ebb-title-map.asm"                // where the new map goes and how long it is

// BG palette 0, which the logo and the copyright lines use: black, orange, cream, red (the cartridge's own numbers)
.org 0x8F2A0D0 :: db 0x0F, 0x27, 0x37, 0x16

// The two blobs the routine unpacks to BG tile ids 0 and 0x80; the first one grows from 0x30 to 0x80 tiles
.org 0x8F0D970 :: dw m1_ebb_title_gfx_a
.org 0x8F0D978 :: dw m1_ebb_title_gfx_b
.org 0x8F0D792 :: mov r2,0x80

// The spinning Earth sprites (the game puts them at x 0x50, y 0x30): the NES draws them at x 139, y 88 and the GBA's map
// sits 8 pixels left and 5 rows (40 pixels) above the NES's
.org 0x8F0D9CA :: mov r2,0x83

// The routine builds the second credit card on the stack and then copies the old title map there; put EBB's card over
// it instead, since the new title is drawn from ROM
.org 0x8F0D768 :: bl m1_ebb_title_card_2

// ...and the old map loop, which writes 12 rows from map row 6, becomes a call that writes the new map (15 rows from map row 4)
.org 0x8F0D8D8 :: bl m1_ebb_title_draw_map :: b 0x8F0D90A

.org 0x8EFC000
.align 4
m1_ebb_title_gfx_a:
.incbin "data/m1-ebb-title-gfx-a.bin"
m1_ebb_title_gfx_b:
.incbin "data/m1-ebb-title-gfx-b.bin"
m1_ebb_title_card_2_map:
.incbin "data/m1-ebb-title-card-2.bin"
m1_ebb_title_map:
.incbin "data/m1-ebb-title-map.bin"

.align 4
m1_ebb_title_card_2:                    // r5 holds the second card's 6 rows of map
push    {lr}
add     r0,r5,#0
ldr     r1,=m1_ebb_title_card_2_map
mov     r2,#0xC0
bl      m1_memcpy
pop     {pc}
.pool

m1_ebb_title_draw_map:                  // DMA3 copies the new title map to BG0's map
ldr     r0,=m1_ebb_title_map
ldr     r1,=m1_ebb_title_map_address
ldr     r2,=m1_ebb_title_map_dma
ldr     r3,=#0x40000D4
str     r0,[r3,#0]
str     r1,[r3,#4]
str     r2,[r3,#8]
ldr     r0,[r3,#8]                      // the game reads the register back after starting a DMA
bx      lr
.pool

.if org() > m1_ebb_title_free_end
.error "The EBB title overlaps the stereo code"
.endif

.endif

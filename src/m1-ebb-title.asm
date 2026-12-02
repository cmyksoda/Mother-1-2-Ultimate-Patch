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

// BG palette 0, which the logo and the copyright lines use: black, light blue, white, red (the cartridge's own numbers)
.org 0x8F2A0D0 :: db 0x0F, 0x21, 0x30, 0x16

// The title map (12 rows of 32 from map row 6), and the two blobs the routine unpacks to BG tile ids 0 and 0x80
.org 0x8F2A0F0 :: .incbin "data/m1-ebb-title-map.bin"
.org 0x8F0D970 :: dw m1_ebb_title_gfx_a
.org 0x8F0D978 :: dw m1_ebb_title_gfx_b

// Sprite Y of the spinning Earth (0x30 in MOTHER's title): 0x48 puts it in the O of BOUND
.org 0x8F0D9CC :: mov r3,0x48

// The routine copies the title map right after it builds the credit cards; draw EBB's second card over its own at that point
.org 0x8F0D768 :: bl m1_ebb_title_card_2

.org 0x8EFC000
.align 4
m1_ebb_title_gfx_a:
.incbin "data/m1-ebb-title-gfx-a.bin"
.align 4
m1_ebb_title_gfx_b:
.incbin "data/m1-ebb-title-gfx-b.bin"
.align 4
m1_ebb_title_card_2_map:
.incbin "data/m1-ebb-title-card-2.bin"

.align 4
m1_ebb_title_card_2:                    // r5 holds the second card's 6 rows of map
push    {lr}
bl      m1_memcpy                       // the title map copy this call replaced
add     r0,r5,#0
ldr     r1,=m1_ebb_title_card_2_map
mov     r2,#0xC0
bl      m1_memcpy
pop     {pc}
.pool

.if org() > m1_ebb_title_free_end
.error "The EBB title overlaps the stereo code"
.endif

.endif

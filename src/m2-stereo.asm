//==============================================================================
// Stereo sound: MOTHER 2's one-channel mixer is replaced by MOTHER 1's two-channel one
//==============================================================================
// FIFO A (DMA1) plays the right channel and FIFO B (DMA2) the left, as in MOTHER 1. The story iris needs DMA2 too (an
// HBlank DMA into WIN0H), so while it moves sound A plays main's mono mix (A and B averaged) on both sides.
// An iris that is fully open or closed has one value on every line, needs no DMA and keeps the stereo.

.definelabel m2_sound_area_new      ,0x3006000  // header 0x350 bytes, buffer A at +0x350, buffer B at +0x980
// The area ends at 0x3006FB0 and the user stack grows down from 0x3007E00, leaving 3,664 bytes between them; recheck
// this when a scene with big stack frames is added.
.definelabel m2_sound_ram_code      ,0x3005400  // IWRAM copy of the mixer, in the old sound area
.definelabel m2_average_ram         ,0x30057C0  // IWRAM copy of m2_stereo_average, after the mixer
.definelabel m1_sound_main_ram      ,0x8F12D08  // MOTHER 1's mixer, 0x3A4 bytes, read in place
.definelabel m2_cpuset              ,0x80F47C1  // thumb, called through a veneer (out of bl range)
.definelabel m2_mplay_jmptbl_copy   ,0x80F2B01
.definelabel m2_samp_freq_set       ,0x80F37DD
.definelabel m2_ply_note            ,0x80F2FDD
.definelabel m2_sound_main          ,0x80F26E5  // SoundMain: mixes one frame into both buffers
.definelabel m2_dummy_func          ,0x80F47B9
.definelabel m2_ext_mply_jmptbl     ,0x3005D80
.definelabel m2_dma_fifo_refill     ,0x84400004 // immediate transfer of 4 words, tops up a FIFO
.definelabel m2_dma_fifo_run        ,0xB600     // CNT_H: 32-bit, repeat, FIFO timing, enabled
.definelabel m2_dma_stop            ,0x0400     // CNT_H: 32-bit, disabled
.definelabel m2_soundcnt_stereo     ,0xA90E     // SOUNDCNT_H: A right, B left, full volume, both FIFOs reset
.definelabel m2_soundcnt_b_back     ,0xA10E     // the same, but only FIFO B is reset: A's stream plays on
.definelabel m2_soundcnt_mono       ,0x030E     // A on both sides, B off
.definelabel m2_sound_area_ptr      ,0x3007FF0
.definelabel m2_iris_state          ,0x30050E8  // unused game byte: 3 while the iris holds DMA2, counts down to 0
.definelabel m2_iris_frame_return   ,0x80D2CCD  // end of the HDMA update

.org 0x8EFE000                          // free ROM

.thumb
.align 4
m2_stereo_call_r3:                      // bl cannot reach MOTHER 2's library from here, so r3 holds the target
bx      r3

//------------------------------------------------------------------------------
// SoundInit: the stock library function (FIFO B on DMA2 added)
//------------------------------------------------------------------------------
.align 4
m2_stereo_sound_init:
push    {r4,r5,lr}
sub     sp,#4
add     r5,r0,#0
mov     r3,#0
str     r3,[r5,#0]
ldr     r0,=m2_iris_state
strb    r3,[r0,#0]
ldr     r1,=#0x40000C4
ldr     r0,[r1,#0]
mov     r2,#0x80
lsl     r2,r2,#18
and     r0,r2
cmp     r0,#0
beq     @@dma2
ldr     r0,=m2_dma_fifo_refill
str     r0,[r1,#0]
@@dma2:
ldr     r1,=#0x40000D0
ldr     r0,[r1,#0]
and     r0,r2
cmp     r0,#0
beq     @@dma_off
ldr     r0,=m2_dma_fifo_refill
str     r0,[r1,#0]
@@dma_off:
ldr     r0,=#0x40000C6
ldr     r1,=m2_dma_stop
strh    r1,[r0,#0]
add     r0,#0xC
strh    r1,[r0,#0]
ldr     r1,=#0x4000084
mov     r0,#0x8F
strh    r0,[r1,#0]
sub     r1,#2
ldr     r2,=m2_soundcnt_stereo
add     r0,r2,#0
strh    r0,[r1,#0]
ldr     r2,=#0x4000089
ldrb    r1,[r2,#0]
mov     r0,#0x3F
and     r0,r1
mov     r1,#0x40
orr     r0,r1
strb    r0,[r2,#0]
ldr     r1,=#0x40000BC
mov     r2,#0xD4
lsl     r2,r2,#2
add     r0,r5,r2
str     r0,[r1,#0]
add     r1,#4
ldr     r0,=#0x40000A0
str     r0,[r1,#0]
add     r1,#8
mov     r2,#0x98
lsl     r2,r2,#4
add     r0,r5,r2
str     r0,[r1,#0]
add     r1,#4
ldr     r0,=#0x40000A4
str     r0,[r1,#0]
ldr     r0,=m2_sound_area_ptr
str     r5,[r0,#0]
str     r3,[sp,#0]
ldr     r2,=#0x50003EC              // clear the area's header and both buffers
mov     r0,sp
add     r1,r5,#0
ldr     r3,=m2_cpuset
bl      m2_stereo_call_r3
mov     r0,#8
strb    r0,[r5,#6]
mov     r0,#0xF
strb    r0,[r5,#7]
ldr     r0,=m2_ply_note
str     r0,[r5,#0x38]
ldr     r0,=m2_dummy_func
str     r0,[r5,#0x28]
str     r0,[r5,#0x2C]
str     r0,[r5,#0x30]
str     r0,[r5,#0x3C]
ldr     r4,=m2_ext_mply_jmptbl
add     r0,r4,#0
ldr     r3,=m2_mplay_jmptbl_copy
bl      m2_stereo_call_r3
str     r4,[r5,#0x34]
mov     r0,#0x80
lsl     r0,r0,#11
ldr     r3,=m2_samp_freq_set
bl      m2_stereo_call_r3
ldr     r0,=m2_stereo_average
ldr     r1,=m2_average_ram
ldr     r2,=#0x04000000+((m2_stereo_average_end-m2_stereo_average)/4)
ldr     r3,=m2_cpuset
bl      m2_stereo_call_r3
ldr     r0,=#0x68736D53
str     r0,[r5,#0]
add     sp,#4
pop     {r4,r5}
pop     {r0}
bx      r0
.pool

//------------------------------------------------------------------------------
// m4aSoundVSync: restarts both DMA channels together every pcmDmaPeriod frames
//------------------------------------------------------------------------------
// While the iris holds DMA2 only DMA1 is restarted; when the iris has stopped, DMA2 goes back to FIFO B first.
.align 4
m2_stereo_sound_vsync:
ldr     r0,=m2_sound_area_ptr
ldr     r0,[r0,#0]
ldr     r2,=#0x68736D53
ldr     r3,[r0,#0]
sub     r3,r3,r2
cmp     r3,#1
bhi     @@done
ldr     r2,=m2_iris_state
ldrb    r3,[r2,#0]
cmp     r3,#0
beq     @@tick
sub     r3,#1
strb    r3,[r2,#0]
@@tick:
ldrb    r1,[r0,#4]
sub     r1,#1
strb    r1,[r0,#4]
bgt     @@done
ldrb    r1,[r0,#0xB]
strb    r1,[r0,#4]
cmp     r3,#0
bne     @@restart
ldr     r2,=#0x4000082
ldrh    r1,[r2,#0]
lsl     r1,r1,#18
bmi     @@restart                   // bit 13 set: B is still routed to the left
ldr     r1,=m2_soundcnt_b_back
strh    r1,[r2,#0]                  // iris over: B back on the left, its FIFO emptied
ldr     r2,=#0x40000C8
mov     r1,#0
strh    r1,[r2,#0xA]                // DMA2 off, in case the iris still has it
mov     r1,#0x98
lsl     r1,r1,#4
add     r1,r0,r1
str     r1,[r2,#0]                  // DMA2 source: buffer B
ldr     r1,=#0x40000A4
str     r1,[r2,#4]                  // DMA2 destination: FIFO B
@@restart:
ldr     r2,=#0x40000BC
ldr     r1,[r2,#8]
lsl     r1,r1,#7
bcc     @@refill_b
ldr     r1,=m2_dma_fifo_refill
str     r1,[r2,#8]
@@refill_b:
cmp     r3,#0
bne     @@pause
ldr     r1,[r2,#0x14]
lsl     r1,r1,#7
bcc     @@pause
ldr     r1,=m2_dma_fifo_refill
str     r1,[r2,#0x14]
@@pause:
ldr     r1,=m2_dma_stop
strh    r1,[r2,#0xA]
cmp     r3,#0
bne     @@go
strh    r1,[r2,#0x16]
@@go:
ldr     r1,=m2_dma_fifo_run
strh    r1,[r2,#0xA]
cmp     r3,#0
bne     @@done
strh    r1,[r2,#0x16]
@@done:
bx      lr
.pool

//------------------------------------------------------------------------------
// SoundVSyncOff / SoundVSyncOn: stop and restart both DMA channels (DMA2 only while the iris does not hold it)
//------------------------------------------------------------------------------
.align 4
m2_stereo_sound_vsync_off:
push    {lr}
sub     sp,#4
ldr     r0,=m2_sound_area_ptr
ldr     r2,[r0,#0]
ldr     r1,[r2,#0]
ldr     r3,=#0x978C92AD
add     r0,r1,r3
cmp     r0,#1
bhi     @@done
add     r0,r1,#0
add     r0,#0xA
str     r0,[r2,#0]
ldr     r1,=#0x40000C4
ldr     r0,[r1,#0]
mov     r3,#0x80
lsl     r3,r3,#18
and     r0,r3
cmp     r0,#0
beq     @@dma2
ldr     r0,=m2_dma_fifo_refill
str     r0,[r1,#0]
@@dma2:
ldr     r0,=m2_iris_state
ldrb    r0,[r0,#0]
cmp     r0,#0
bne     @@clear
ldr     r1,=#0x40000D0
ldr     r0,[r1,#0]
and     r0,r3
cmp     r0,#0
beq     @@clear
ldr     r0,=m2_dma_fifo_refill
str     r0,[r1,#0]
@@clear:
ldr     r0,=#0x40000C6
ldr     r1,=m2_dma_stop
strh    r1,[r0,#0]
ldr     r3,=m2_iris_state
ldrb    r3,[r3,#0]
cmp     r3,#0
bne     @@buffers
add     r0,#0xC
strh    r1,[r0,#0]
@@buffers:
mov     r0,#0
str     r0,[sp,#0]
mov     r0,#0xD4
lsl     r0,r0,#2
add     r1,r2,r0
ldr     r2,=#0x5000318              // both PCM buffers
mov     r0,sp
ldr     r3,=m2_cpuset
bl      m2_stereo_call_r3
@@done:
add     sp,#4
pop     {r0}
bx      r0
.pool

.align 4
m2_stereo_sound_vsync_on:
push    {r4,lr}
ldr     r0,=m2_sound_area_ptr
ldr     r2,[r0,#0]
ldr     r3,[r2,#0]
ldr     r0,=#0x68736D53
cmp     r3,r0
beq     @@done
ldr     r0,=#0x40000C6
ldr     r1,=m2_dma_fifo_run
strh    r1,[r0,#0]
ldr     r4,=m2_iris_state
ldrb    r4,[r4,#0]
cmp     r4,#0
bne     @@counter
add     r0,#0xC
strh    r1,[r0,#0]
@@counter:
mov     r0,#0
strb    r0,[r2,#4]
add     r0,r3,#0
sub     r0,#0xA
str     r0,[r2,#0]
@@done:
pop     {r4}
pop     {r0}
bx      r0
.pool

//------------------------------------------------------------------------------
// m4aSoundMain: the mixer, then (while B is not routed) this frame's samples averaged into both buffers
//------------------------------------------------------------------------------
// SoundMain's own offset into the ring: samples * (period - (counter - 1)), or 0 when the counter is 1 or less.
.align 4
m2_stereo_sound_main:
push    {lr}
ldr     r3,=m2_sound_main
bl      m2_stereo_call_r3
ldr     r0,=m2_sound_area_ptr
ldr     r0,[r0,#0]
ldr     r1,=#0x68736D53
ldr     r2,[r0,#0]
cmp     r2,r1
bne     @@done
ldr     r1,=#0x4000082
ldrh    r1,[r1,#0]
lsl     r1,r1,#18
bmi     @@done                      // bit 13: B plays on the left, nothing to do
ldrb    r1,[r0,#4]
mov     r3,#0
cmp     r1,#2
bcc     @@have_offset
ldrb    r3,[r0,#0xB]
sub     r1,#1
sub     r3,r3,r1
ldr     r2,[r0,#0x10]
mul     r3,r2
@@have_offset:
mov     r1,#0xD4
lsl     r1,r1,#2
add     r1,r0,r1
add     r1,r1,r3
ldr     r2,[r0,#0x10]
lsr     r2,r2,#2
mov     r0,r1
mov     r1,#0xC6
lsl     r1,r1,#3                    // buffer B is 0x630 bytes after buffer A
add     r1,r0,r1
ldr     r3,=m2_average_ram
bl      m2_stereo_call_r3
@@done:
pop     {r0}
bx      r0
.pool

// r0 = this frame's samples in buffer A, r1 = the same in buffer B, r2 = words. Per byte, (a | b) - ((a ^ b) >> 1)
// is the rounded-up average of unsigned values, hence the 0x80 bias on the signed samples.
// Runs from IWRAM: ROM waits double its cost.
.align 4
.arm
m2_stereo_average:
stmfd   sp!,{r4-r6}
ldr     r6,=#0x80808080
ldr     r12,=#0x7F7F7F7F
@@loop:
ldr     r3,[r0]
ldr     r4,[r1]
eor     r5,r3,r4
eor     r3,r3,r6
eor     r4,r4,r6
orr     r3,r3,r4
and     r5,r12,r5,lsr #1
sub     r3,r3,r5
eor     r3,r3,r6
str     r3,[r0],#4
str     r3,[r1],#4
subs    r2,r2,#1
bne     @@loop
ldmfd   sp!,{r4-r6}
bx      lr
.pool
m2_stereo_average_end:
.thumb

//------------------------------------------------------------------------------
// Story iris: the HDMA update (0x80D2AFC, in the VBlank handler) feeds WIN0H from a ROM table through DMA2
//------------------------------------------------------------------------------
// Top of the update: DMA2 stops only if the iris holds it (the sound's DMA2 must run on).
.align 4
m2_iris_hdma_top:
mov     r1,#0
strh    r1,[r0,#0]                  // DMA0 off, as the replaced instructions did
ldr     r2,=m2_iris_state
ldrb    r2,[r2,#0]
cmp     r2,#0
beq     @@done
ldr     r2,=#0x40000D2              // DMA2 CNT_H
strh    r1,[r2,#0]
@@done:
ldr     r2,=#0x80D2B0D
bx      r2
.pool

// Instead of arming DMA2 (r0 = this frame's table of 160 WIN0H values). A table with one value on every line
// needs no HBlank DMA, so the sound keeps its stereo while the iris is fully open or closed.
.align 4
m2_iris_hdma_arm:
ldrh    r1,[r0,#0]
mov     r2,r0
mov     r3,#159
@@scan:
add     r2,#2
ldrh    r4,[r2,#0]
cmp     r4,r1
bne     @@moving
sub     r3,#1
bne     @@scan
ldr     r2,=#0x4000040              // WIN0H
strh    r1,[r2,#0]
b       @@leave
@@moving:
mov     r3,#3
ldr     r2,=m2_iris_state
strb    r3,[r2,#0]
ldr     r2,=#0x4000082
ldr     r3,=m2_soundcnt_mono
strh    r3,[r2,#0]
ldr     r2,=#0x40000C8
mov     r3,#0
strh    r3,[r2,#0xA]                // FIFO B's DMA2 off
str     r0,[r2,#0]
ldr     r1,=#0x4000040
str     r1,[r2,#4]
ldr     r1,=#0xA2600001             // 1 halfword per HBlank
str     r1,[r2,#8]
@@leave:
ldr     r0,=m2_iris_frame_return
bx      r0
.pool

//------------------------------------------------------------------------------
// Hooks
//------------------------------------------------------------------------------
.macro m2_stereo_jump,target
ldr     r1,[pc,#0]
bx      r1
dw      target+1
.endmacro

.org 0x80F3710 :: m2_stereo_jump m2_stereo_sound_init
.org 0x80F2CC4 :: m2_stereo_jump m2_stereo_sound_vsync
.org 0x80F396C :: m2_stereo_jump m2_stereo_sound_vsync_off
.org 0x80F39D0 :: m2_stereo_jump m2_stereo_sound_vsync_on
.org 0x80F3388 :: m2_stereo_jump m2_stereo_sound_main

// The HDMA update used to switch DMA2 off every frame and arm it for the iris; it now calls the two routines above
.org 0x80D2B04 :: m2_stereo_jump m2_iris_hdma_top
.org 0x80D2B4C :: ldr r1,[pc,#0x38] :: bx r1 :: nop :: nop :: nop // the rest of the old DMA2 setup is gone
.org 0x80D2B88 :: dw m2_iris_hdma_arm+1                     // the pool word that held WIN0H's address

// build.ps1 checks that these mixer bytes stay as the game has them; recheck the address if an M1 patch moves the routine
.org 0x80F3364 :: dw m1_sound_main_ram+1 // m4aSoundInit: mixer routine source (thumb bit is masked off)
.org 0x80F3368 :: dw m2_sound_ram_code  //               its IWRAM destination
.org 0x80F336C :: dw 0x040000EA         //               and size, 0xEA words
.org 0x80F3370 :: dw m2_sound_area_new  //               sound area
.org 0x80F2758 :: dw m2_sound_ram_code+1 // SoundMain jumps into the IWRAM routine

// The port kept the SNES's pan numbers, which run from right to left; the GBA engine reads them from left to right.
// ChnVolSetAsm stores a channel's right volume at byte 2 and its left at byte 3; swapping the two stores moves PCM and
// PSG voices, music and effects to their SNES sides.
.org 0x80F2FC4 :: strb r0,[r4,#3]
.org 0x80F2FD8 :: strb r0,[r4,#2]

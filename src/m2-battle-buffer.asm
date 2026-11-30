//==============================================================================
// The battle menus print into the buffer and leave the store to battle_step_store at the start of the next battle
// step, once the engine has put the new tilemap on the screen. Storing sooner shows the new text under the old window
//==============================================================================

//==============================================================================
// Prints the command window into the buffer instead of the vram
// r0 = window pointer, r1 = 0 and r2 = 0, as for m2_initwindow
dbeb2_battle_menu_init:
push    {r4,lr}
mov     r4,r0
bl      load_pixels_overworld
mov     r0,r4
mov     r1,#0
mov     r2,#0
bl      initWindow_buffer
bl      set_battle_store_pending
pop     {r4,pc}

//==============================================================================
// Prints the first PSI class when the PSI window opens, but leaves storing it to battle_step_store
// The arguments are those of 0x80BAE98 with r0 = 1
e077c_battle_psi_first_print:
push    {lr}
ldr     r1,=#m2_active_window_pc
ldrh    r0,[r1,#0]
lsl     r0,r0,#0x10
asr     r0,r0,#0x10
mov     r1,#2
mov     r2,#1
bl      psiWindow_buffer
bl      set_battle_store_pending
pop     {pc}
.pool

//==============================================================================
// Replaces the call of the battle step function (address in r0). The previous step's tilemap is already on the
// screen, so the store needs no VBlank wait of its own
battle_step_store:
push    {r0-r4}
mov     r4,lr
bl      store_battle_buffer_if_pending
mov     lr,r4
pop     {r0-r4}
bx      r0

//==============================================================================
//Fixes the issue where Gyigas and other enemies would not use their death attack
//(or phase change) because of the poison
dee6c_fix_poison_gyigas:
push    {lr}

bl      0x80E9CFC //Normal code

ldr     r2,=#0x2024860 //Where the action's data is stored
ldr     r0,[r6,#0] //Load the entity's slot
add     r0,#0x44
ldrh    r1,[r0,#0]
cmp     r1,#0
beq     @@normal //Characters have this set as 0
cmp     r1,#0xDA //This particular Gyigas phase does not need this... (It will reflect the poison randomly if we let it continue)
beq     @@normal
ldrh    r1,[r0,#4] // Get the enemy's current HP
cmp     r1,#0 //Check if they're 0
bne     @@normal
ldrh    r1,[r0,#6] // Get the enemy's scrolling HP
cmp     r1,#0 //Check if they're 0 (probably not needed)
bne     @@normal
mov     r0,#0x9 //Fabricate a death check for the enemy
add     r2,#0x16
strh    r0,[r2,#0]
mov     r0,#0
strh    r0,[r2,#4]
mov     r0,#4 //This counts as a PSI, since setting it as a normal attack would make it so the Diamond Dog would reflect it
strh    r0,[r2,#6]
add     r2,#0xC
strh    r0,[r2,#0x6]
mov     r0,#1
strh    r0,[r2,#4]
mov     r0,#0
strh    r0,[r2,#0]
add     r2,#0x24
strh    r0,[r2,#0]
strh    r0,[r2,#0x12]
ldr     r2,=#0x2025034
mov     r0,#1
strh    r0,[r2,#0] //This is a PSI. Not a physical attack
ldr     r0,=#0x3005378
mov     r1,#0xC //This is PSI Cool Thing
strh    r1,[r0,#0]
mov     r1,#0
strh    r1,[r0,#0x10]
b       @@end

@@normal:
mov     r0,#0x64 //Normal game's behaviour
strh    r0,[r2,#0x16]

@@end:
pop     {pc}


//==============================================================================

//==============================================================================
//Data fixes: values the GBA port changed from the SNES game. The .org patches
//below leave the code position where it was, so the files included after this one are unaffected.
m2_bugfixes_code_end:

//The GBA port lowered Paula's Speed growth; the SNES games and EarthBound use 8
.org 0x8B1F26A :: db 8

//The GBA port gave the Coin of slumber a stray fourth argument; the SNES games use 0
.org 0x8B1DBEC :: dh 0

//The GBA port gave the Slime generator the Teddy bear's arguments; the SNES games use 0
.org 0x8B1E4A6 :: dh 0,0,0

//The GBA port sells the Moon beam gun for 25 less (4425); the SNES games use 4450
.org 0x8B1D8E8 :: dh 4450

//The GBA port committed Shoot as Bash (a hard-coded 4), so guns could SMAAAASH and were halved by
//guard or shield; EarthBound's guns do neither. This returns the chosen action like the other confirm paths.
.org 0x80DC636 :: ldrh r7,[r0,#2]

//The GBA port gave enemies the party's SMAAAASH guts floor of 25; EarthBound floors only the party and
//NPC allies (battler +0x5C is 0 for them), so a 0-guts enemy can never SMAAAASH.
.org 0x80E8508
ldr     r0,[r6,#0]
mov     r2,#0x5C
ldrb    r2,[r0,r2]
mov     r1,#0x6E
ldrsh   r0,[r0,r1]
cmp     r2,#0
bne     @@roll
cmp     r0,#25
bge     @@roll
mov     r0,#25
@@roll:

.org m2_bugfixes_code_end

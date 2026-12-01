//Uncompressed Graphics
.org 0x876c1fc :: .incbin "data/m2-door-bubble.bin" //Door - Don->!
.org 0x8787fbc :: .incbin "data/m2-nusutto-sign.bin" //Nusutto->Burglin Park
.org 0x8764E3C :: .incbin "data/m2-iron-statues.bin" //Iron Pencil & Iron Eraser Statues

//Palettes
.org 0x873d99c :: .incbin "data/m2-iron-statues-palette.bin" //Iron Pencil Statue Palette
.org 0x87d427c :: .incbin "data/m2-iron-statues-palette.bin" //Iron Eraser Statue Palette

//The MOTHER edition keeps the original sprites and the names painted in the maps, which are the uncensored MOTHER 2 ones
.ifndef m12_edition_mother

//Uncompressed Graphics
.org 0x869ff28 :: .incbin "data/m2-ness-pajamas.bin" //Ness' Pajamas
.org 0x874d4bc :: .incbin "data/m2-runaway-five.bin" //Runaway Five Sprites
.org 0x877EE3C :: .incbin "data/m2-cola-truck.bin" //Stickman truck
.org 0x878007c :: .incbin "data/m2-runaway-bus.bin" //EarthBound relettered the bus from TONZURA to RUNAWAY

//Compressed graphics, written in place: each stream must fit its original slot, and nothing checks that
.org 0x83BD6DC :: .incbin "data/m2-twoson-tileset_[c].bin" //Twoson tileset: Tonzura Brothers->Runaway Five sign
.org moved_graphics_table + 0x2E9B0 :: .incbin "data/m2-twoson-sign-a590_[c].bin" //Sign blocks, bottom layer
.org moved_graphics_table + 0x2EA18 :: .incbin "data/m2-twoson-sign-a591_[c].bin"
.org moved_graphics_table + 0x43D00 :: .incbin "data/m2-twoson-sign-b590_[c].bin" //Sign blocks, top layer
.org moved_graphics_table + 0x43D4C :: .incbin "data/m2-twoson-sign-b591_[c].bin"

//The ending's Chaos Theater photo reuses the map sign's art, so it gets the same Runaway Five sign
.org 0x88906A0 :: .incbin "data/m2-chaos-photo-tiles.bin"
.org 0x88A82A0 + (2 * 32 + 4) * 2 :: dh 0x100E, 0x100D, 0x100B, 0x100F, 0x1057, 0x100F, 0x1058
.org 0x88A82A0 + (3 * 32 + 4) * 2 :: dh 0x1059, 0x105A, 0x105B, 0x101A, 0x0017, 0x0017, 0x0017, 0x0017
.org 0x88A3220 + 1 * 0x20 + 8 * 2 :: dh 0x2150 //the new portrait's tie needs a color, and this slot was unused

//Pointers
.org 0x8b1f684 :: .word m2InsaneCultist //Insane Cultist

.endif

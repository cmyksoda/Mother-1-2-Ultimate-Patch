//Uncompressed Graphics
.org 0x876c1fc :: .incbin "data/m2-door-bubble.bin" //Door - Don->!
.org 0x8787fbc :: .incbin "data/m2-nusutto-sign.bin" //Nusutto->Burglin Park
.org 0x869ff28 :: .incbin "data/m2-ness-pajamas.bin" //Ness' Pajamas
.org 0x874d4bc :: .incbin "data/m2-runaway-five.bin" //Runaway Five Sprites
.org 0x8764E3C :: .incbin "data/m2-iron-statues.bin" //Iron Pencil & Iron Eraser Statues
.org 0x877EE3C :: .incbin "data/m2-cola-truck.bin" //Stickman truck

//Compressed graphics, written in place: each stream must fit its original slot, and nothing checks that
.org 0x83BD6DC :: .incbin "data/m2-twoson-tileset_[c].bin" //Twoson tileset: Tonzura Brothers->Runaway Five sign
.org moved_graphics_table + 0x2E9B0 :: .incbin "data/m2-twoson-sign-a590_[c].bin" //Sign blocks, bottom layer
.org moved_graphics_table + 0x2EA18 :: .incbin "data/m2-twoson-sign-a591_[c].bin"
.org moved_graphics_table + 0x43D00 :: .incbin "data/m2-twoson-sign-b590_[c].bin" //Sign blocks, top layer
.org moved_graphics_table + 0x43D4C :: .incbin "data/m2-twoson-sign-b591_[c].bin"

//Palettes
.org 0x873d99c :: .incbin "data/m2-iron-statues-palette.bin" //Iron Pencil Statue Palette
.org 0x87d427c :: .incbin "data/m2-iron-statues-palette.bin" //Iron Eraser Statue Palette

//Pointers
.org 0x8b1f684 :: .word m2InsaneCultist //Insane Cultist
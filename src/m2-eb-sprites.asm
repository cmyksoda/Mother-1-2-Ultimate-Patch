//EarthBound's sprite touch-ups; tools/make-eb-sprites.py and tools/make-eb-townmap.py make the data

//The MOTHER edition's original art already has MOTHER 2's names, so it skips what keeps sprites matching the English script
.ifndef m12_edition_mother
.org 0x874D59C :: .incbin "data/m2-eb-runaway-54.bin" //Runaway Five: pixels the first port missed
.org 0x874DAFC :: .incbin "data/m2-eb-runaway-55.bin"
.org 0x874E51C :: .incbin "data/m2-eb-runaway-57.bin"
.org 0x874E5DC :: .incbin "data/m2-eb-runaway-58.bin"
.org 0x876461C :: .incbin "data/m2-eb-runaway-186.bin" //The Runaway Five's bus-window head gets its hat band and beard

//The ending's Chaos Theater photo has two Runaway Five sprites baked in; palette banks 5 and up are free
.org 0x8890E80 :: .incbin "data/m2-eb-photo-tiles.bin"
.org 0x88A32C0 :: .incbin "data/m2-eb-photo-palettes.bin"
.org 0x88A82A0 + (13 * 32 + 20) * 2 :: dh 0x5043, 0x5044
.org 0x88A82A0 + (14 * 32 + 20) * 2 :: dh 0x504B, 0x504C
.org 0x88A82A0 + (15 * 32 + 20) * 2 :: dh 0x604F

//Town map: the pictures' banners and the 'to THREEK' sign, which is an OBJ sprite
.org 0x87E20DC :: .incbin "data/m2-eb-townmap-banners.bin", 0, 32 //Banner lettering: THREEK->THREED, SCARABI->SCARABA
.org 0x87E249C :: .incbin "data/m2-eb-townmap-banners.bin", 32, 32
.org 0x87F05DC :: .incbin "data/m2-eb-townmap-banners.bin", 64, 32
.org 0x87F099C :: .incbin "data/m2-eb-townmap-banners.bin", 96, 32
.org 0x87AD53C :: .incbin "data/m2-eb-townmap-threed-sign.bin" //'to THREEK' sign becomes 'to THREED'
.endif

//Town map: the label signs, which are OBJ sprites
.org 0x87AC8BC :: .incbin "data/m2-eb-townmap-food-bun-sign.bin" //FOOD signs get capital O's
.org 0x87ACA3C :: .incbin "data/m2-eb-townmap-food-burger-sign.bin"
.org 0x87ACB9C :: .incbin "data/m2-eb-townmap-food-menu-sign.bin"
.org 0x8CE0000 :: .incbin "data/m2-eb-townmap-dept-store-sign.bin" //DEPT. sign becomes DEPT STORE, a wider sign
.org 0x87CEF2C :: .incbin "data/m2-eb-townmap-dept-store-frames.bin"
.org 0x871CBB0 :: dw 0x8CE0000
.org 0x871CBB9 :: db 40, 16

//EarthBound's own content edits
.ifndef m12_edition_mother
.org 0x874F43C :: .incbin "data/m2-eb-nurse.bin" //Nurse: the red cross on the cap is gone
.org 0x876EF1C :: .incbin "data/m2-eb-atm.bin" //ATM: the "CD" lettering on its face becomes eyes
.org 0x87AC6FC :: .incbin "data/m2-eb-townmap-shop-sign.bin" //Town map: DRUG sign becomes SHOP
.org 0x87AC15C :: .incbin "data/m2-eb-townmap-hospital-sign.bin" //Town map: red cross sign becomes HOSPITAL, a wider sign
.org 0x87CEE14 :: .incbin "data/m2-eb-townmap-hospital-frames.bin"
.org 0x871CB55 :: db 1
.org 0x871CB59 :: db 40, 16
.endif

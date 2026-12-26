//Per-track key and tuning fixes for MOTHER 2's songs, made by tools/make-music-keys.py
.org 0x8d60000 :: .incbin "data/m2-music-keys.bin"
//song 2 track 4: voice 3 -12 st -18/64 (+6 bytes)
.org 0x8265058 :: dw 0x8d60000
//song 2 track 6: voice 3 -12 st -17/64 (+4 bytes)
.org 0x8265060 :: dw 0x8d60094
//song 3 track 0: voice 8 +1 st +0/64 (+4 bytes)
.org 0x8266578 :: dw 0x8d600fc
//song 3 track 2: voice 8 +1 st +0/64 (+5 bytes)
.org 0x8266580 :: dw 0x8d603e0
//song 3 track 3: voice 8 -11 st +0/64 (+6 bytes)
.org 0x8266584 :: dw 0x8d605a8
//song 3 track 6: voice 8 -11 st -14/64 (+10 bytes)
.org 0x8266590 :: dw 0x8d60854
//song 3 track 7: voice 8 +1 st +0/64 (+5 bytes)
.org 0x8266594 :: dw 0x8d60ab0
//song 7 track 0: voice 0 +1 st -10/64 (+6 bytes)
.org 0x8267074 :: dw 0x8d60d10
//song 7 track 1: voice 9 -11 st -13/64 (+6 bytes)
.org 0x8267078 :: dw 0x8d60e04
//song 7 track 2: voice 9 -11 st -12/64 (+7 bytes)
.org 0x826707c :: dw 0x8d60ed8
//song 7 track 3: voice 9 -11 st -11/64 (+4 bytes)
.org 0x8267080 :: dw 0x8d60fb0
//song 7 track 4: voice 9 -11 st +0/64 (+4 bytes)
.org 0x8267084 :: dw 0x8d61070
//song 7 track 5: voice 9 -11 st +0/64 (+4 bytes)
.org 0x8267088 :: dw 0x8d61168
//song 7 track 6: voice 9 -11 st +0/64 (+3 bytes)
.org 0x826708c :: dw 0x8d6125c
//song 7 track 7: voice 0 +13 st +0/64 (+2 bytes)
.org 0x8267090 :: dw 0x8d61350
//song 10 track 5: voice 27 +2 st -18/64 (+6 bytes)
.org 0x8267eec :: dw 0x8d613fc
//song 11 track 0: voice 4 +5 st +0/64 (+5 bytes)
.org 0x82681ec :: dw 0x8d615d0
//song 11 track 1: voice 4 +5 st -11/64 (+5 bytes)
.org 0x82681f0 :: dw 0x8d6163c
//song 11 track 3: voice 4 +5 st -11/64 (+6 bytes)
.org 0x82681f8 :: dw 0x8d61690
//song 11 track 4: voice 4 +5 st -11/64 (+5 bytes)
.org 0x82681fc :: dw 0x8d616b8
//song 16 track 3: voice 10 -12 st -13/64 (+6 bytes)
.org 0x8268ea8 :: dw 0x8d616e0
//song 16 track 4: voice 10 -12 st -13/64 (+6 bytes)
.org 0x8268eac :: dw 0x8d6173c
//song 16 track 7: voice 10 -12 st -13/64 (+6 bytes)
.org 0x8268eb8 :: dw 0x8d61798
//song 17 track 1: voice 8 +1 st +0/64 (+4 bytes)
.org 0x8268ff4 :: dw 0x8d617f4
//song 17 track 2: voice 5 -12 st +0/64 (+4 bytes)
.org 0x8268ff8 :: dw 0x8d6182c
//song 17 track 4: voice 8 +1 st +0/64 (+4 bytes)
.org 0x8269000 :: dw 0x8d61870
//song 18 track 0: voice 31 -9 st +14/64 (+5 bytes)
.org 0x826945c :: dw 0x8d618a8
//song 18 track 1: voice 14 +12 st +0/64 (+6 bytes)
.org 0x8269460 :: dw 0x8d61994
//song 20 track 0: voice 12 +7 st +28/64 (+4 bytes)
.org 0x826a214 :: dw 0x8d61a5c
//song 20 track 1: voice 8 +1 st -14/64 (+6 bytes)
.org 0x826a218 :: dw 0x8d61aa0
//song 20 track 4: voice 13 +0 st +47/64 (+2 bytes)
.org 0x826a224 :: dw 0x8d61ad8
//song 20 track 5: voice 13 +1 st -13/64 (+10 bytes)
.org 0x826a228 :: dw 0x8d61b20
//song 22 track 0: voice 2 +12 st +0/64 (+6 bytes)
.org 0x826b26c :: dw 0x8d61c68
//song 22 track 6: voice 5 +12 st +0/64 (+6 bytes)
.org 0x826b284 :: dw 0x8d61e28
//song 23 track 1: voice 9 -12 st +0/64 (+7 bytes)
.org 0x826b9b4 :: dw 0x8d61ff8
//song 23 track 3: voice 9 -12 st +0/64 (+6 bytes)
.org 0x826b9bc :: dw 0x8d62108
//song 23 track 4: voice 9 -12 st +0/64 (+5 bytes)
.org 0x826b9c0 :: dw 0x8d62214
//song 24 track 3: voice 30 -12 st -9/64 (+11 bytes)
.org 0x826be9c :: dw 0x8d6230c
//song 25 track 0: voice 19 +2 st +0/64 (+4 bytes)
.org 0x826c614 :: dw 0x8d6244c
//song 25 track 1: voice 31 -8 st +0/64 (+2 bytes)
.org 0x826c618 :: dw 0x8d624e0
//song 28 track 0: voice 31 -3 st +13/64 (+4 bytes)
.org 0x826d2e8 :: dw 0x8d6259c
//song 43 track 1: voice 14 -12 st -32/64 (+6 bytes)
.org 0x8271168 :: dw 0x8d62684
//song 43 track 2: voice 8 -12 st -19/64 (+6 bytes)
.org 0x827116c :: dw 0x8d62740
//song 48 track 0: voice 41 -1 st +12/64 (+7 bytes)
.org 0x8274e64 :: dw 0x8d627fc
//song 48 track 1: voice 31 -2 st +9/64 (+4 bytes)
.org 0x8274e68 :: dw 0x8d628cc
//song 49 track 6: voice 30 -1 st +13/64 (+32 bytes)
.org 0x8275518 :: dw 0x8d629f8
//song 51 track 5: voice 27 +2 st -23/64 (+6 bytes)
.org 0x8276444 :: dw 0x8d62c80
//song 54 track 0: voice 15 -12 st +0/64 (+6 bytes)
.org 0x82785cc :: dw 0x8d62d88
//song 54 track 1: voice 44 +12 st +0/64 (+5 bytes)
.org 0x82785d0 :: dw 0x8d62fa0
//song 56 track 1: voice 31 +11 st +2/64 (+7 bytes)
.org 0x8278fec :: dw 0x8d63198
//song 56 track 2: voice 30 +0 st -30/64 (+2 bytes)
.org 0x8278ff0 :: dw 0x8d63260
//song 56 track 3: voice 15 -12 st +0/64 (+5 bytes)
.org 0x8278ff4 :: dw 0x8d632e8
//song 59 track 0: voice 27 +10 st -11/64 (+6 bytes)
.org 0x827a264 :: dw 0x8d633f0
//song 59 track 2: voice 28 +7 st +0/64 (+5 bytes)
.org 0x827a26c :: dw 0x8d63490
//song 59 track 5: voice 30 +12 st +0/64 (+4 bytes)
.org 0x827a278 :: dw 0x8d63654
//song 59 track 6: voice 29 +13 st +0/64 (+2 bytes)
.org 0x827a27c :: dw 0x8d63734
//song 61 track 0: voice 28 +4 st +18/64 (+7 bytes)
.org 0x827ae64 :: dw 0x8d637f4
//song 62 track 1: voice 29 -2 st +16/64 (+13 bytes)
.org 0x827bdc4 :: dw 0x8d63934
//song 62 track 5: voice 29 -2 st +15/64 (+4 bytes)
.org 0x827bdd4 :: dw 0x8d63b34
//song 62 track 6: voice 27 -10 st +23/64 (+14 bytes)
.org 0x827bdd8 :: dw 0x8d63c60
//song 63 track 3: voice 8 -12 st -13/64 (+6 bytes)
.org 0x827c8c4 :: dw 0x8d63da8
//song 63 track 5: voice 21 -12 st +0/64 (+2 bytes)
.org 0x827c8cc :: dw 0x8d6401c
//song 64 track 0: voice 31 -1 st +0/64 (+9 bytes)
.org 0x827d544 :: dw 0x8d640b4
//song 64 track 6: voice 27 -5 st +25/64 (+16 bytes)
.org 0x827d55c :: dw 0x8d64224
//song 67 track 0: voice 35 +2 st -8/64 (+5 bytes)
.org 0x827e8bc :: dw 0x8d643f8
//song 67 track 1: voice 35 +2 st -8/64 (+7 bytes)
.org 0x827e8c0 :: dw 0x8d64484
//song 67 track 2: voice 35 +2 st -8/64 (+5 bytes)
.org 0x827e8c4 :: dw 0x8d64514
//song 67 track 3: voice 35 +2 st -8/64 (+7 bytes)
.org 0x827e8c8 :: dw 0x8d64598
//song 67 track 4: voice 35 +2 st -8/64 (+5 bytes)
.org 0x827e8cc :: dw 0x8d64628
//song 67 track 5: voice 35 +2 st -8/64 (+5 bytes)
.org 0x827e8d0 :: dw 0x8d646c0
//song 67 track 6: voice 35 +2 st -8/64 (+7 bytes)
.org 0x827e8d4 :: dw 0x8d64744
//song 68 track 0: voice 27 +13 st -30/64 (+5 bytes)
.org 0x827f678 :: dw 0x8d647d4
//song 68 track 3: voice 15 -12 st +0/64 (+7 bytes)
.org 0x827f684 :: dw 0x8d64950
//song 68 track 5: voice 15 -12 st +13/64, voice 30 +12 st +0/64 (+13 bytes)
.org 0x827f68c :: dw 0x8d64b50
//song 68 track 6: voice 15 -12 st +0/64 (+4 bytes)
.org 0x827f690 :: dw 0x8d64ccc
//song 71 track 0: voice 31 -4 st +0/64 (+5 bytes)
.org 0x827fab4 :: dw 0x8d64ed4
//song 71 track 1: voice 31 -4 st -17/64 (+5 bytes)
.org 0x827fab8 :: dw 0x8d64f08
//song 71 track 2: voice 31 -4 st +0/64 (+4 bytes)
.org 0x827fabc :: dw 0x8d64f3c
//song 71 track 3: voice 31 -4 st +0/64 (+3 bytes)
.org 0x827fac0 :: dw 0x8d64f7c
//song 71 track 4: voice 31 -4 st +0/64 (+5 bytes)
.org 0x827fac4 :: dw 0x8d64fa8
//song 71 track 5: voice 31 -4 st +0/64 (+5 bytes)
.org 0x827fac8 :: dw 0x8d64fd8
//song 71 track 6: voice 31 -4 st +0/64 (+3 bytes)
.org 0x827facc :: dw 0x8d6500c
//song 71 track 7: voice 31 -4 st +0/64 (+3 bytes)
.org 0x827fad0 :: dw 0x8d65044
//song 77 track 1: voice 30 -5 st +9/64 (+5 bytes)
.org 0x828166c :: dw 0x8d65074
//song 77 track 2: voice 29 -1 st +0/64 (+3 bytes)
.org 0x8281670 :: dw 0x8d65118
//song 80 track 0: voice 29 +3 st -22/64 (+5 bytes)
.org 0x8283328 :: dw 0x8d651c4
//song 80 track 3: voice 27 -1 st +8/64, voice 30 +0 st -45/64, voice 32 +0 st -44/64 (+13 bytes)
.org 0x8283334 :: dw 0x8d653f8
//song 80 track 4: voice 0 +0 st -26/64 (+2 bytes)
.org 0x8283338 :: dw 0x8d655cc
//song 80 track 5: voice 30 -1 st +15/64 (+5 bytes)
.org 0x828333c :: dw 0x8d65978
//song 80 track 6: voice 30 -1 st +15/64 (+5 bytes)
.org 0x8283340 :: dw 0x8d65b50
//song 80 track 7: voice 27 -1 st +0/64 (+4 bytes)
.org 0x8283344 :: dw 0x8d65ce0
//song 82 track 1: voice 30 +6 st +9/64 (+7 bytes)
.org 0x8283eac :: dw 0x8d65e4c
//song 83 track 1: voice 27 +4 st +8/64 (+8 bytes)
.org 0x8284f8c :: dw 0x8d65f54
//song 86 track 1: voice 8 -12 st -12/64 (+9 bytes)
.org 0x8286f14 :: dw 0x8d660b0
//song 86 track 2: voice 8 -12 st -12/64 (+8 bytes)
.org 0x8286f18 :: dw 0x8d66454
//song 86 track 4: voice 8 -12 st -8/64 (+6 bytes)
.org 0x8286f20 :: dw 0x8d667f8
//song 87 track 3: voice 30 +0 st -9/64 (+2 bytes)
.org 0x8287744 :: dw 0x8d66adc
//song 87 track 7: voice 27 -7 st +0/64 (+2 bytes)
.org 0x8287754 :: dw 0x8d66c74
//song 89 track 6: voice 13 -1 st +0/64 (+4 bytes)
.org 0x8288368 :: dw 0x8d66db8
//song 90 track 1: voice 9 +1 st -13/64 (+4 bytes)
.org 0x828884c :: dw 0x8d66edc
//song 90 track 2: voice 9 +1 st -12/64 (+5 bytes)
.org 0x8288850 :: dw 0x8d66f7c
//song 90 track 4: voice 8 +1 st -11/64, voice 9 +1 st -12/64 (+9 bytes)
.org 0x8288858 :: dw 0x8d6701c
//song 90 track 5: voice 9 -11 st -22/64 (+7 bytes)
.org 0x828885c :: dw 0x8d6710c
//song 90 track 6: voice 8 +1 st -11/64, voice 9 +1 st -11/64 (+7 bytes)
.org 0x8288860 :: dw 0x8d671a4
//song 94 track 0: voice 2 +12 st +0/64, voice 31 -1 st +0/64 (+6 bytes)
.org 0x828dc6c :: dw 0x8d67298
//song 94 track 1: voice 30 -6 st +13/64 (+10 bytes)
.org 0x828dc70 :: dw 0x8d67770
//song 94 track 2: voice 29 -1 st +0/64 (+4 bytes)
.org 0x828dc74 :: dw 0x8d67bcc
//song 94 track 7: voice 4 -12 st +0/64, voice 29 -1 st +0/64 (+10 bytes)
.org 0x828dc88 :: dw 0x8d680a4
//song 96 track 3: voice 28 +1 st +0/64 (+4 bytes)
.org 0x8290884 :: dw 0x8d68608
//song 97 track 3: voice 28 +13 st +14/64 (+5 bytes)
.org 0x8291888 :: dw 0x8d68810
//song 97 track 4: voice 28 +13 st +14/64 (+5 bytes)
.org 0x829188c :: dw 0x8d68918
//song 97 track 5: voice 28 +13 st +13/64 (+8 bytes)
.org 0x8291890 :: dw 0x8d68a20
//song 97 track 6: voice 28 +13 st +14/64 (+4 bytes)
.org 0x8291894 :: dw 0x8d68c5c
//song 98 track 2: voice 15 -12 st +0/64 (+5 bytes)
.org 0x8292314 :: dw 0x8d68f68
//song 100 track 3: voice 28 +12 st +0/64 (+6 bytes)
.org 0x8293474 :: dw 0x8d690a0
//song 100 track 4: voice 28 +12 st +0/64 (+4 bytes)
.org 0x8293478 :: dw 0x8d69358
//song 100 track 6: voice 28 +12 st +0/64 (+4 bytes)
.org 0x8293480 :: dw 0x8d694b4
//song 102 track 4: voice 11 -13 st +0/64 (+4 bytes)
.org 0x82945ac :: dw 0x8d6975c
//song 102 track 6: voice 11 -1 st +0/64 (+2 bytes)
.org 0x82945b4 :: dw 0x8d697d0
//song 105 track 0: voice 29 +13 st -8/64 (+4 bytes)
.org 0x82987b4 :: dw 0x8d69814
//song 105 track 1: voice 30 -6 st -22/64 (+7 bytes)
.org 0x82987b8 :: dw 0x8d69ab4
//song 105 track 5: voice 28 +4 st -20/64 (+6 bytes)
.org 0x82987c8 :: dw 0x8d69cc4
//song 106 track 1: voice 27 +6 st +9/64 (+11 bytes)
.org 0x82990f0 :: dw 0x8d69f08
//song 106 track 3: voice 28 +12 st +12/64 (+10 bytes)
.org 0x82990f8 :: dw 0x8d69f54
//song 106 track 4: voice 28 +12 st +0/64 (+7 bytes)
.org 0x82990fc :: dw 0x8d6a03c
//song 106 track 5: voice 28 +12 st +0/64 (+5 bytes)
.org 0x8299100 :: dw 0x8d6a0cc
//song 106 track 6: voice 27 +6 st +11/64 (+4 bytes)
.org 0x8299104 :: dw 0x8d6a13c
//song 106 track 7: voice 27 +6 st +9/64 (+4 bytes)
.org 0x8299108 :: dw 0x8d6a1a4
//song 107 track 0: voice 27 +0 st -47/64 (+2 bytes)
.org 0x8299410 :: dw 0x8d6a1f8
//song 107 track 1: voice 27 -1 st +11/64 (+7 bytes)
.org 0x8299414 :: dw 0x8d6a278
//song 107 track 2: voice 27 -1 st +11/64 (+6 bytes)
.org 0x8299418 :: dw 0x8d6a2c4
//song 107 track 3: voice 27 -1 st +13/64 (+7 bytes)
.org 0x829941c :: dw 0x8d6a34c
//song 107 track 4: voice 27 -1 st +13/64 (+4 bytes)
.org 0x8299420 :: dw 0x8d6a398
//song 107 track 5: voice 27 -1 st +11/64 (+6 bytes)
.org 0x8299424 :: dw 0x8d6a40c
//song 107 track 6: voice 27 -1 st +11/64 (+8 bytes)
.org 0x8299428 :: dw 0x8d6a460
//song 114 track 0: voice 11 -1 st +0/64 (+5 bytes)
.org 0x829a9a4 :: dw 0x8d6a4dc
//song 114 track 2: voice 11 -1 st +10/64 (+4 bytes)
.org 0x829a9ac :: dw 0x8d6a530
//song 114 track 6: voice 11 -1 st +10/64 (+5 bytes)
.org 0x829a9bc :: dw 0x8d6a5a0
//song 117 track 0: voice 27 -1 st -30/64 (+9 bytes)
.org 0x829b5a8 :: dw 0x8d6a610
//song 117 track 4: voice 11 -1 st +9/64 (+8 bytes)
.org 0x829b5b8 :: dw 0x8d6a76c
//song 117 track 5: voice 11 -1 st +0/64 (+7 bytes)
.org 0x829b5bc :: dw 0x8d6a874
//song 128 track 2: voice 4 -12 st +0/64 (+7 bytes)
.org 0x82a0c6c :: dw 0x8d6a9a8
//song 130 track 1: voice 30 -5 st +9/64 (+4 bytes)
.org 0x82a1e08 :: dw 0x8d6ab60
//song 130 track 2: voice 29 -1 st +0/64 (+2 bytes)
.org 0x82a1e0c :: dw 0x8d6abf4
//song 140 track 0: voice 29 -13 st -22/64 (+4 bytes)
.org 0x82a4b08 :: dw 0x8d6ac9c
//song 145 track 2: voice 8 -12 st -10/64 (+4 bytes)
.org 0x82a66d4 :: dw 0x8d6adc4
//song 149 track 1: voice 30 -5 st +9/64 (+7 bytes)
.org 0x82a88c8 :: dw 0x8d6ae78
//song 149 track 2: voice 29 -1 st +0/64 (+5 bytes)
.org 0x82a88cc :: dw 0x8d6af00
//song 157 track 4: voice 13 +12 st +10/64 (+25 bytes)
.org 0x82ad024 :: dw 0x8d6af7c
//song 160 track 5: voice 27 +2 st -18/64 (+6 bytes)
.org 0x82ad424 :: dw 0x8d6b3cc
//song 161 track 1: voice 10 -12 st +0/64 (+5 bytes)
.org 0x82ad550 :: dw 0x8d6b414
//song 161 track 2: voice 10 -12 st +0/64 (+3 bytes)
.org 0x82ad554 :: dw 0x8d6b444
//song 161 track 3: voice 10 -12 st +0/64 (+4 bytes)
.org 0x82ad558 :: dw 0x8d6b468
//song 161 track 5: voice 27 +2 st -20/64 (+7 bytes)
.org 0x82ad560 :: dw 0x8d6b498
//song 162 track 5: voice 27 +2 st -18/64 (+6 bytes)
.org 0x82ad6ac :: dw 0x8d6b4e0
//song 163 track 3: voice 10 -12 st +0/64 (+3 bytes)
.org 0x82ad7e8 :: dw 0x8d6b524
//song 163 track 5: voice 27 +2 st -16/64 (+7 bytes)
.org 0x82ad7f0 :: dw 0x8d6b554
//song 164 track 5: voice 27 +2 st -16/64 (+7 bytes)
.org 0x82ad94c :: dw 0x8d6b59c
//song 165 track 3: voice 10 -12 st +0/64 (+5 bytes)
.org 0x82ada68 :: dw 0x8d6b5e4
//song 165 track 5: voice 27 +2 st -20/64 (+6 bytes)
.org 0x82ada70 :: dw 0x8d6b604
//song 166 track 3: voice 10 -12 st +0/64 (+4 bytes)
.org 0x82adbc8 :: dw 0x8d6b648
//song 166 track 5: voice 27 +2 st -18/64 (+7 bytes)
.org 0x82adbd0 :: dw 0x8d6b688
//song 167 track 5: voice 27 +2 st -16/64 (+7 bytes)
.org 0x82adcec :: dw 0x8d6b6d0
//song 175 track 3: voice 0 -7 st +0/64 (+2 bytes)
.org 0x82b065c :: dw 0x8d6b718
//song 175 track 5: voice 14 -12 st +0/64 (+3 bytes)
.org 0x82b0664 :: dw 0x8d6b770
//song 178 track 0: voice 28 -1 st +10/64 (+6 bytes)
.org 0x82b0f34 :: dw 0x8d6b834
//song 181 track 5: voice 9 -12 st +0/64 (+2 bytes)
.org 0x82b159c :: dw 0x8d6b944
//song 192 track 4: voice 4 -12 st +10/64 (+11 bytes)
.org 0x82b32c8 :: dw 0x8d6b9cc
//song 196 track 1: voice 10 -12 st +0/64 (+3 bytes)
.org 0x82b3ddc :: dw 0x8d6bb08
//song 196 track 2: voice 10 -12 st +0/64 (+4 bytes)
.org 0x82b3de0 :: dw 0x8d6bb24
//song 196 track 3: voice 10 -12 st +0/64 (+2 bytes)
.org 0x82b3de4 :: dw 0x8d6bb48
//song 196 track 5: voice 27 +2 st -20/64 (+6 bytes)
.org 0x82b3dec :: dw 0x8d6bb80

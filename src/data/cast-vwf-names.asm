.loadtable "data/cast-table.tbl"

.ifdef m12_edition_mother
.strn   078h, 000h, 050h, "Ms. Jones[END]"
.strn   078h, 000h, 0A0h, "Paul Jones[END]"
.else
.strn   078h, 000h, 050h, "\cpaula's mom[END]"
.strn   078h, 000h, 0A0h, "\cpaula's dad[END]"
.endif
.strn   080h, 000h, 078h, "\cpaula[END]"
.strn   01Ah, 001h, 078h, "\cjeff[END]"
.strn   0A2h, 001h, 078h, "\cpoo[END]"
.ifdef m12_edition_mother
.strn   0ADh, 001h, 0B0h, "Yi-Su-Chi[END]"
.else
.strn   0ADh, 001h, 0B0h, "\cpoo's Master[END]"
.endif
.strn   03Ah, 002h, 090h, "\cking[END]"
.str   043h, 002h, 078h, "\cness[END]"

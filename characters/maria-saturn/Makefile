# Saturn Maria (docs/design/character-mods.md): SOTN Ultimate's src/ric built with MOD_MARIA_SAT,
# as its tools/build_mar.sh does, but with our toolchain (Co-op Richter's recipe: modern gcc, data
# in Richter's slot, code in the 8MB) and against our headers. Her sources: upstream's src/ric at
# the pinned commit, plus Ultimate's changes (ultimate-ric.patch, from SOTN Ultimate df11991) and
# its maria_saturn headers. Her art is generated from the Saturn disc into $(GEN): on the dev
# machine by Ultimate's own converters (gen_mar_assets.py, gen_mar_sounds.py in an Ultimate
# checkout, $(ULT)).
VERSION ?= us
ROOT    ?= $(shell if [ -f ../../.env/src/sotn-decomp/sotn.sh ]; then echo ../../.env/src/sotn-decomp; else echo ../../../..; fi)
ULT     ?= $(shell cd ../.. && python3 -c 'import sys; sys.path.insert(0, "harness"); from coop_env import ENV, path; print(path(ENV["paths"].get("sotn_ultimate", ".env/src/sotn-ultimate")))' 2>/dev/null)
# ULTIMATE=1: built in SOTN Ultimate's own tree (ROOT; scripts/build_ultimate.py), from its src/ric,
# its maria_saturn headers and its art, which already hold its Saturn Maria
ULTIMATE ?=
ifeq ($(ULTIMATE),1)
GEN     ?= $(ROOT)/build/us/mod/mar
else
GEN     ?= $(ULT)/build/us/mod/mar
endif
BUILD   := $(ROOT)/build/coop/maria-saturn
TREE    := $(BUILD)/tree
SRC     := $(TREE)/src/ric
CROSS   := mipsel-linux-gnu-
CFLAGS  := -mno-abicalls -G0 -fno-pic -g -O2 -I$(GEN) -I$(SRC) -I$(ROOT)/src/ric -I$(ROOT)/include -I$(ROOT)/include/psxsdk
CFLAGS  += -msoft-float -march=r3000 -funsigned-char -fno-builtin -fcommon -fno-toplevel-reorder -fdata-sections
CFLAGS  += -fno-stack-protector -D_internal_version_$(VERSION) -DMOD_MARIA_SAT -Dabs=__builtin_abs -Dlabs=__builtin_labs
CFLAGS  += -Wno-implicit-function-declaration -Wno-int-conversion -Wno-incompatible-pointer-types -w
# g_ricSubwpnIcons in this tree's DRA, which the HUD reads (SOTN Ultimate moved DRA's data)
RIC_ICONS := $(shell awk '$$2 == "g_ricSubwpnIcons" { print $$1; exit }' $(ROOT)/build/$(VERSION)/dra.map 2>/dev/null)
ifneq ($(RIC_ICONS),)
CFLAGS  += -DRIC_SUBWPN_ICONS_AT=$(RIC_ICONS)
endif
SRCS    := pl_header.c $(filter-out pl_header.c ovl_load.c,$(notdir $(wildcard $(ROOT)/src/ric/*.c)))
OBJS    := $(patsubst %.c,$(BUILD)/%.o,$(SRCS)) $(BUILD)/coop_sat_hud.o
# The partner's: the same sources with COOP_PARTNER (coop_sat_maria.h), all in the 8MB.
PBUILD  := $(BUILD)/partner
POBJS   := $(patsubst %.c,$(PBUILD)/%.o,$(SRCS)) $(PBUILD)/coop_partner.o $(PBUILD)/coop_sat_partner.o
PFLAGS  := -DCOOP_PARTNER -include $(CURDIR)/coop_sat_maria.h

all: $(BUILD)/SATMAR.BIN $(BUILD)/SATMARP.BIN

# upstream's src/ric, then Ultimate's changes; its includes of "../../mods/sotn-ultimate/src/
# maria_saturn/..." find ours
ifeq ($(ULTIMATE),1)
$(TREE)/.patched: $(wildcard $(ROOT)/src/ric/*) $(wildcard $(ROOT)/mods/sotn-ultimate/src/maria_saturn/*.h)
	@rm -rf $(TREE) && mkdir -p $(TREE)/src $(TREE)/mods/sotn-ultimate/src
	cp -r $(ROOT)/src/ric $(TREE)/src/
	ln -sfn $(abspath $(ROOT))/mods/sotn-ultimate/src/maria_saturn $(TREE)/mods/sotn-ultimate/src/maria_saturn
	touch $@
else
$(TREE)/.patched: ultimate-ric.patch $(wildcard maria_saturn/*.h)
	@mkdir -p $(TREE)/mods/sotn-ultimate/src
	git -C $(ROOT) archive HEAD src/ric | tar -x -C $(TREE)
	patch -s -p1 -d $(TREE) < ultimate-ric.patch  # not git apply: the tree is inside the decomp's repo
	ln -sfn $(CURDIR)/maria_saturn $(TREE)/mods/sotn-ultimate/src/maria_saturn
	touch $@
endif

$(BUILD)/%.o: $(TREE)/.patched
	@mkdir -p $(BUILD)
	$(CROSS)gcc $(CFLAGS) -c $(SRC)/$*.c -o $@

# her Saturn HUD (player 1 only), with its art made from the dev Saturn disc
$(BUILD)/gen/mar_hud.h: gen_headers.py ../../launcher/saturn_maria.py
	python3 gen_headers.py $(BUILD)/gen

$(BUILD)/coop_sat_hud.o: coop_sat_hud.c $(BUILD)/gen/mar_hud.h
	@mkdir -p $(BUILD)
	$(CROSS)gcc $(CFLAGS) -I$(BUILD)/gen -c $< -o $@

$(PBUILD)/%.o: $(TREE)/.patched coop_sat_maria.h
	@mkdir -p $(PBUILD)
	$(CROSS)gcc $(CFLAGS) $(PFLAGS) -c $(SRC)/$*.c -o $@

$(PBUILD)/coop_partner.o: ../richter-ps1/coop_partner.c
	@mkdir -p $(PBUILD)
	$(CROSS)gcc $(CFLAGS) $(PFLAGS) -c $< -o $@

$(PBUILD)/coop_sat_partner.o: coop_sat_partner.c
	@mkdir -p $(PBUILD)
	$(CROSS)gcc $(CFLAGS) $(PFLAGS) -c $< -o $@

$(BUILD)/symbols.txt: $(ROOT)/config/symbols.$(VERSION).txt Makefile
	@mkdir -p $(BUILD)
	sed 's;//.*;;' $< > $@
	echo 'g_ClutIds = 0x8003C104;' >> $@
	echo 'g_CdVolume = 0x8013B668;' >> $@
	echo 'g_XaMusicVolume = 0x80139820;' >> $@
	echo 'D_8006BB00 = 0x8006BB00;' >> $@
ifeq ($(ULTIMATE),1)
	cat $(GEN)/mar_alias.txt >> $@  # her byte-identical animations, written once (its gen_mar_assets.py)
endif

$(BUILD)/satmar.elf: $(OBJS) $(BUILD)/symbols.txt sat_maria.ld
	$(CROSS)ld -nostdlib -Map=$(BUILD)/satmar.map --build-id=none -T sat_maria.ld \
	    -T $(ROOT)/config/undefined_syms.$(VERSION).txt -T $(BUILD)/symbols.txt -o $@ $(OBJS)
	@$(CROSS)nm $@ | grep -q '^8013c588 D CoopSatMarHooks' || { echo "CoopSatMarHooks isn't at 0x8013C588"; exit 1; }

$(BUILD)/SATMAR.BIN: $(BUILD)/satmar.elf
	$(CROSS)objcopy -O binary $< $@
	@echo "SATMAR.BIN: $$(stat -c %s $@) bytes; data $$($(CROSS)size -A $< | awk '$$1==".data"{print $$2}') of $$((0x80170000 - 0x8013C000))"

$(BUILD)/satmarp.elf: $(POBJS) $(BUILD)/symbols.txt sat_maria_partner.ld ../richter-ps1/coop_player.ld
	$(CROSS)ld -nostdlib -Map=$(BUILD)/satmarp.map --build-id=none -T sat_maria_partner.ld \
	    -T $(ROOT)/config/undefined_syms.$(VERSION).txt -T $(BUILD)/symbols.txt -T ../richter-ps1/coop_player.ld -o $@ $(POBJS)

$(BUILD)/SATMARP.BIN: $(BUILD)/satmarp.elf
	$(CROSS)objcopy -O binary $< $@
	@echo "SATMARP.BIN: $$(stat -c %s $@) bytes, $$($(CROSS)size -A $< | awk '$$1==".bss"{print $$2}') of BSS (room: 524288)"

.PHONY: all

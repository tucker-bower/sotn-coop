# Builds the co-op module (see coop_api.h and boot.c). scripts/build_disc.sh puts it on the disc.
# Output: build/coop/boot.bin (appended to DRA.BIN), build/coop/COOP.BIN (a disc file),
# and build/coop/coop.map for harness symbol lookup.
VERSION   ?= us
ROOT      ?= $(shell if [ -f ../.env/src/sotn-decomp/sotn.sh ]; then echo ../.env/src/sotn-decomp; else echo ../../..; fi)
BUILD     := $(ROOT)/build/coop
CONFIG    := $(ROOT)/config
CROSS     := mipsel-linux-gnu-
CC_FLAGS  := -std=c11 -c -G0 -O2 -g -funsigned-char -fno-builtin -fno-tree-loop-distribute-patterns -Werror -Wall
CC_FLAGS  += -march=mips1 -mabi=32 -EL -mfp32 -fno-pic -mno-shared -mno-abicalls -fno-stack-protector -nostdlib
CPP_FLAGS := -isystem $(ROOT)/include -isystem $(ROOT)/include/psxsdk -undef
CPP_FLAGS += -D_internal_version_$(VERSION) -Dmips -D__OPTIMIZE__ -D__mips__ -D__mips -Dpsx -D__psx__ -D__psx
CPP_FLAGS += -D_PSYQ -D__EXTENSIONS__ -D_MIPSEL -DNO_LOGS -D_LANGUAGE_C -DLANGUAGE_C
# Built in SOTN Ultimate's tree (scripts/build_ultimate.py): its g_Status layout (link.h)
ifneq ($(wildcard $(ROOT)/mods/sotn-ultimate/include/game_mod.h),)
CPP_FLAGS += -DCOOP_ULTIMATE
endif
OBJS      := $(BUILD)/boot.o $(BUILD)/coop.o $(BUILD)/portrait.o $(BUILD)/arrive.o $(BUILD)/progress.o $(BUILD)/flag_gated.o $(BUILD)/collectibles.o $(BUILD)/shared.o $(BUILD)/overlay_table.o $(BUILD)/message.o $(BUILD)/boss.o $(BUILD)/vram.o $(BUILD)/solid.o $(BUILD)/character.o $(BUILD)/mist.o $(BUILD)/carry.o $(BUILD)/spells.o $(BUILD)/offhand.o $(BUILD)/sprites.o $(BUILD)/weapons.o $(BUILD)/partner.o $(BUILD)/familiar.o $(BUILD)/pvp.o $(BUILD)/widescreen.o $(BUILD)/widescreen_tilemap.o $(BUILD)/widescreen_stage.o
# boot.bin must fit in DRA.BIN's last CD sector (DRA.BIN is 0x119870 bytes; 564 sectors = 0x11A000)
BOOT_MAX  := 1936

all: $(BUILD)/boot.bin $(BUILD)/COOP.BIN

$(BUILD)/boot.bin: $(BUILD)/coop.elf
	$(CROSS)objcopy -O binary -j .boot $< $@
	@test $$(stat -c %s $@) -le $(BOOT_MAX) || { echo "boot.bin exceeds $(BOOT_MAX) bytes"; exit 1; }

$(BUILD)/COOP.BIN: $(BUILD)/coop.elf
	$(CROSS)objcopy -O binary -R .boot $< $@

$(BUILD)/coop.elf: $(OBJS) coop.ld $(BUILD)/symbols.ld.txt
	$(CROSS)ld -o $@ -Map $(BUILD)/coop.map -T coop.ld -T $(BUILD)/symbols.ld.txt $(OBJS)

# Shared globals from config/, every DRA symbol from the build's map (e.g. DebugUpdate), and the
# main.exe globals DRA itself links against (e.g. D_8003C730).
DRA_MAP := $(ROOT)/build/$(VERSION)/dra.map
DRA_STATICS := func_80103EAC|func_80103ED4|D_800ACF74
$(BUILD)/symbols.ld.txt: $(CONFIG)/symbols.$(VERSION).txt $(DRA_MAP) $(ROOT)/build/$(VERSION)/dra.elf Makefile
	mkdir -p $(BUILD)
	grep -o '^[^/]*' $(CONFIG)/symbols.$(VERSION).txt > $@
	awk '$$1 ~ /^0x80/ && NF == 2 && $$2 ~ /^[A-Za-z_][A-Za-z0-9_]*$$/ { print $$2 " = " $$1 ";" }' $(DRA_MAP) >> $@
	cat $(ROOT)/build/$(VERSION)/config/undefined_syms_auto.$(VERSION).dra.txt >> $@  # main.exe globals DRA uses
	# DRA's statics the module uses (not in the map), from the ELF: SOTN Ultimate moved DRA's code, and some data
	$(CROSS)nm $(ROOT)/build/$(VERSION)/dra.elf | awk '$$3 ~ /^($(DRA_STATICS))$$/ { print $$3 " = 0x" $$1 ";" }' >> $@
	for f in $(subst |, ,$(DRA_STATICS)); do grep -q "^$$f = " $@ || { echo "$$f: not in dra.elf" >&2; exit 1; }; done

$(BUILD)/%.o: %.c coop_api.h link.h arrive.h progress.h flag_gated.h shared.h overlay_table.h message.h boss.h vram.h solid.h character.h mist.h carry.h spells.h offhand.h sprites.h weapons.h partner.h familiar.h pvp.h
	mkdir -p $(BUILD)
	$(CROSS)cpp $(CPP_FLAGS) -o $(BUILD)/$*.i $<
	$(CROSS)gcc $(CC_FLAGS) -x cpp-output -o $@ $(BUILD)/$*.i

clean:
	rm -rf $(BUILD)
.PHONY: all clean

"""Check a built UF2 and ensure the old account-save bounds bug cannot compile."""
import json
import os
from pathlib import Path
import shlex
import struct
import subprocess
import sys

build = Path(sys.argv[1] if len(sys.argv) > 1 else "firmware/CamWallet/build").resolve()
image = (build / "CamWallet.uf2").read_bytes()
assert image and len(image) % 512 == 0
end = 0
for offset in range(0, len(image), 512):
    block = image[offset:offset + 512]
    magic0, magic1, flags, target, size = struct.unpack_from("<5I", block)
    assert (magic0, magic1) == (0x0A324655, 0x9E5D5157)
    assert struct.unpack_from("<I", block, 508)[0] == 0x0AB16F30
    assert 0 < size <= 476
    if flags & 1:  # Non-flash metadata block.
        continue
    # picotool's RP2350 compatibility block is explicitly ignored by bootrom.
    # SDK boot/uf2.h: UF2_EXTENSION_RP2_IGNORE_BLOCK.
    if flags & 0x8000 and size <= 472 and struct.unpack_from("<I", block, 32 + size)[0] == 0x9957e304:
        continue
    assert 0x10000000 <= target and target + size <= 0x100ff000, hex(target)
    end = max(end, target + size)
entries = json.loads((build / "compile_commands.json").read_text())
entry = next(e for e in entries if e["file"].replace("\\", "/").endswith("/crypto/seed_store.c"))
command = entry["command"] + " -fsyntax-only -DPICO_FLASH_SIZE_BYTES=0xff000"
result = subprocess.run(command if os.name == "nt" else shlex.split(command),
                        cwd=entry["directory"], capture_output=True, text=True)
assert result.returncode != 0 and "SDK flash capacity must include the account sector" in result.stderr, result.stderr
print(f"PASS: UF2 ends at {end:#x}, account sector untouched; old SDK capacity fails compilation.")

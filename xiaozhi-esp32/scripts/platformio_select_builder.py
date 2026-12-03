Import("env")
from pathlib import Path

# Use the installed SDK through our builder instead of PlatformIO's bundled SDK.
firmware = Path(env.subst("$PROJECT_DIR")) / env.GetProjectOption("custom_firmware_dir", ".")
env.Replace(IDF_FIRMWARE_ROOT=str(firmware.resolve()),
            BUILD_SCRIPT=str(firmware / "scripts/platformio_idf_builder.py"))

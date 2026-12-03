import subprocess
from pathlib import Path
from SCons.Script import AlwaysBuild, Default, DefaultEnvironment

env = DefaultEnvironment()
root = Path(env.subst("$IDF_FIRMWARE_ROOT"))


def invoke(action):
    def run(source, target, env):
        command = [
            "powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
            str(root / "scripts/platformio_idf.ps1"), "-Action", action,
            "-IdfPath", env.GetProjectOption("custom_idf_path"),
            "-ToolsPath", env.GetProjectOption("custom_idf_tools_path"),
            "-PythonEnv", env.GetProjectOption("custom_idf_python_env"),
            "-Port", env.subst("$UPLOAD_PORT") or "COM4",
            "-BuildConfig", env.GetProjectOption("custom_build_config", "config.json"),
            "-BuildName", env.GetProjectOption("custom_build_name", "esp32-s3-n16r8-tft-inmp441-max98357a"),
        ]
        return subprocess.call(command, cwd=root)
    return run


build = env.Alias("buildprog", [], invoke("Build"))
AlwaysBuild(build)
upload = env.Alias("upload", build, invoke("Flash"))
AlwaysBuild(upload)
Default(build)

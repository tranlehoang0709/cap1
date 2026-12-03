import runpy
import sys
import types
import unittest
from pathlib import Path
from unittest import mock


class PlatformioBridgeTests(unittest.TestCase):
    def test_workspace_and_firmware_folder_resolve_same_builder(self):
        firmware = Path(__file__).resolve().parents[2]
        for project, relative in ((firmware, "."), (firmware.parent, "xiaozhi-esp32")):
            env = mock.Mock()
            env.subst.return_value = str(project)
            env.GetProjectOption.return_value = relative
            runpy.run_path(str(firmware / "scripts/platformio_select_builder.py"),
                           init_globals={"env": env, "Import": lambda _: None})
            options = env.Replace.call_args.kwargs
            self.assertEqual(Path(options["IDF_FIRMWARE_ROOT"]), firmware)
            self.assertEqual(Path(options["BUILD_SCRIPT"]).resolve(),
                             firmware / "scripts/platformio_idf_builder.py")

    def test_upload_depends_on_new_board_build_and_propagates_failures(self):
        root = Path(__file__).resolve().parents[2]
        env = mock.Mock()
        env.subst.side_effect = lambda value: str(root) if value in ("$PROJECT_DIR", "$IDF_FIRMWARE_ROOT") else "COM9"
        env.GetProjectOption.side_effect = lambda key, default=None: default if default is not None else "SDK path with spaces/" + key
        env.Alias.side_effect = lambda name, dependencies, action: name
        script = types.ModuleType("SCons.Script")
        script.DefaultEnvironment = lambda: env
        script.AlwaysBuild = mock.Mock()
        script.Default = mock.Mock()
        with mock.patch.dict(sys.modules, {"SCons": types.ModuleType("SCons"), "SCons.Script": script}):
            runpy.run_path(str(root / "scripts/platformio_idf_builder.py"))
        build, upload = env.Alias.call_args_list
        self.assertEqual(build.args[:2], ("buildprog", []))
        self.assertEqual(upload.args[:2], ("upload", "buildprog"))
        script.Default.assert_called_once_with("buildprog")
        for call, action in ((build, "Build"), (upload, "Flash")):
            with mock.patch("subprocess.call", return_value=7) as process:
                self.assertEqual(call.args[2]([], [], env), 7)
            argv = process.call_args.args[0]
            self.assertEqual(argv[argv.index("-Action") + 1], action)
            self.assertEqual(argv[argv.index("-Port") + 1], "COM9")
            self.assertEqual(argv[argv.index("-IdfPath") + 1], "SDK path with spaces/custom_idf_path")
            self.assertEqual(process.call_args.kwargs["cwd"], root)

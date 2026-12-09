import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

CHECK = textwrap.dedent("""
    local d = require("diablo")
    d.setup({ core = vim.env.FAKE_CORE, status = false })
    vim.o.number = true
    vim.o.signcolumn = "yes"
    vim.o.foldcolumn = "2"
    local out = {}
    local function note(k, v) table.insert(out, k .. "=" .. tostring(v)) end
    d.run("hello", vim.env.PROJECT)
    d.run("again", vim.env.PROJECT)
    note("windows_hidden", #vim.api.nvim_list_wins())
    note("busy", d.busy())
    note("status_running", d.status():match("Diablo") ~= nil)
    d.toggle()
    note("windows_shown", #vim.api.nvim_list_wins())
    d.toggle()
    note("windows_toggled_off", #vim.api.nvim_list_wins())
    local function runs() return vim.fn.filereadable(vim.env.ARGS) == 1 and #vim.fn.readfile(vim.env.ARGS) or 0 end
    vim.wait(8000, function() return runs() == 2 and not d.busy() end, 20)
    note("runs", runs())
    note("status_done", d.status())
    note("session_file", d.session_file(vim.env.PROJECT))
    note("panel_width", math.floor(vim.o.columns * 0.4))
    vim.fn.writefile(out, vim.env.RESULT)
    vim.cmd("qa!")
""")


@unittest.skipUnless(shutil.which("nvim"), "nvim is not installed")
class TestPanel(unittest.TestCase):
    def test_hidden_by_default_toggled_by_leader_dh_and_kept_per_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            args = tmp / "args"
            core = tmp / "core"
            core.write_text(f"#!/bin/sh\necho \"$@\" >> {args}\nstty size </dev/tty >> {args}.size\ncat >/dev/null\necho working\nsleep 0.4\n")
            core.chmod(0o755)
            check = tmp / "check.lua"
            check.write_text(CHECK)
            result = tmp / "result"
            env = dict(os.environ, FAKE_CORE=str(core), ARGS=str(args), PROJECT=str(tmp), RESULT=str(result),
                       XDG_STATE_HOME=str(tmp / "state"), XDG_CONFIG_HOME=str(tmp / "config"), XDG_DATA_HOME=str(tmp / "data"))
            subprocess.run(["nvim", "--headless", "-u", "NONE", "-i", "NONE", "--cmd", f"set rtp+={ROOT / 'nvim'}",
                            "-c", f"luafile {check}"], env=env, timeout=30, check=False, capture_output=True)
            got = dict(line.split("=", 1) for line in result.read_text().splitlines())
            self.assertEqual(got["windows_hidden"], "1")
            self.assertEqual(got["busy"], "true")
            self.assertEqual(got["status_running"], "true")
            self.assertEqual(got["windows_shown"], "2")
            self.assertEqual(got["windows_toggled_off"], "1")
            self.assertEqual(got["status_done"], "✓ Diablo")
            self.assertEqual(got["runs"], "2")
            self.assertTrue(got["session_file"].startswith(str(tmp / "state")))
            self.assertIn(f"--session-file {got['session_file']}", args.read_text())
            widths = {line.split()[1] for line in (tmp / "args.size").read_text().splitlines()}
            self.assertEqual(widths, {got["panel_width"]})


if __name__ == "__main__":
    unittest.main()

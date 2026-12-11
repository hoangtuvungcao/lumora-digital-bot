import contextlib
import io
import os
import subprocess
import sys
import unittest
from unittest.mock import patch

import run_terminal


class TerminalLifecycleTest(unittest.TestCase):
    def test_can_read_own_process_without_arguments(self):
        info=run_terminal.process_info(os.getpid())
        self.assertEqual(os.getppid(),info['ppid'])
        self.assertTrue(run_terminal.still_running(info))
        self.assertEqual({'pid','ppid','name','started'},set(info))

    def test_missing_or_reused_process_is_treated_as_closed(self):
        self.assertIsNone(run_terminal.process_info(999999999))
        current=run_terminal.process_info(os.getpid())
        current['started']='wrong-start-time'
        self.assertFalse(run_terminal.still_running(current))

    def test_nearest_ide_ancestor_is_selected(self):
        infos={20:{'pid':20,'ppid':10,'name':'codex','started':'1'},
               10:{'pid':10,'ppid':5,'name':'antigravity-ide','started':'2'}}
        with patch('run_terminal.os.getppid',return_value=20),patch('run_terminal.process_info',side_effect=lambda p:infos.get(p)):
            self.assertEqual(10,run_terminal.find_ide()['pid'])

    def test_invalid_ide_env_cannot_attach_to_arbitrary_process(self):
        with patch('run_terminal.process_info',return_value=None),patch.dict(os.environ,{'VSCODE_PID':'not-a-pid'}):
            self.assertIsNone(run_terminal.find_ide())

    def test_closing_ide_terminates_real_child_process(self):
        # Real child process; no bot token, network connection or IDE is terminated.
        child=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)'])
        try:
            identity={'pid':123,'ppid':1,'name':'code','started':'test'}
            with patch('run_terminal.find_ide',return_value=identity), \
                 patch('run_terminal.still_running',return_value=False), \
                 patch('run_terminal.subprocess.Popen',return_value=child), \
                 patch('run_terminal.signal.signal'), \
                 patch.object(sys,'argv',['run_terminal.py','--bootstrap']), \
                 contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(0,run_terminal.main())
            self.assertIsNotNone(child.poll())
        finally:
            run_terminal.stop_child(child)

    def test_without_ide_no_bot_is_started(self):
        with patch('run_terminal.find_ide',return_value=None), \
             patch('run_terminal.subprocess.Popen') as spawn, \
             patch.object(sys,'argv',['run_terminal.py']), \
             contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):run_terminal.main()
            spawn.assert_not_called()


if __name__=='__main__':
    unittest.main()

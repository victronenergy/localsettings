from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
import dbus
from dbus.mainloop.glib import DBusGMainLoop
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ast
import types
source = Path(__file__).resolve().parents[1] / 'localsettings.py'
tree = ast.parse(source.read_text())
assert isinstance(tree.body[-1], ast.Expr)
assert isinstance(tree.body[-1].value, ast.Call)
assert isinstance(tree.body[-1].value.func, ast.Name)
assert tree.body[-1].value.func.id == 'main'
# Load definitions without launching the command-line service.
tree.body.pop()
ls = types.ModuleType('localsettings_under_test')
ls.__file__ = str(source)
sys.modules[ls.__name__] = ls
exec(compile(tree, str(source), 'exec'), ls.__dict__)

DBusGMainLoop(set_as_default=True)

class Base(unittest.TestCase):
    def setUp(self):
        self.bus = dbus.SessionBus(private=True)
        self.previous = ls.localSettings
        ls.localSettings = SimpleNamespace(startTimeoutSaveSettings=lambda: None)
        self.root = ls.GroupObject(self.bus, '/Settings', None, removable=False)

    def tearDown(self):
        self.bus.close()
        ls.localSettings = self.previous

    def load_text(self, text):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'defaults.conf'
            path.write_text(text)
            ls.loadSettingsFile(str(path), self.root)

class OneSidedBoundsTest(Base):
    def test_lower_bound_without_upper_bound(self):
        self.load_text('/Demo/Value 6 i 5\n/Demo/Next 7 i\n')
        item = self.root.getSettingObject('Demo/Value')
        self.assertEqual(item.GetValue(), 6)
        self.assertEqual(item.GetMin(), 5)
        self.assertEqual(item.GetMax(), 0)
        self.assertEqual(self.root.getSettingObject('Demo/Next').GetValue(), 7)

    def test_default_below_lower_bound_is_rejected(self):
        with self.assertRaisesRegex(Exception, 'default value out of range'):
            self.load_text('/Demo/Value 4 i 5\n')

    def test_invalid_bounds_skip_only_the_affected_setting(self):
        for index, bounds in enumerate(('typo 6', '3 typo', 'typo', '0 typo', 'typo 0')):
            with self.subTest(bounds=bounds):
                group = 'Demo/Case' + str(index)
                with self.assertLogs(level='WARNING') as logs:
                    self.load_text(group + '/Bad 4 i ' + bounds + '\n' +
                                   group + '/Next 7 i 5 9\n')
                self.assertIn(group + '/Bad', logs.output[0])
                self.assertIsNone(self.root.getSettingObject(group + '/Bad'))
                item = self.root.getSettingObject(group + '/Next')
                self.assertEqual(item.GetValue(), 7)
                self.assertEqual(item.GetMin(), 5)
                self.assertEqual(item.GetMax(), 9)

    def test_bad_float_bounds_leave_existing_setting_unchanged(self):
        self.load_text('/Demo/Keep 1.5 f 1 2\n')
        with self.assertLogs(level='WARNING') as logs:
            self.load_text('/Demo/Keep 1.0 f typo 5\n/Demo/Bad 1 f 0 typo\n/Demo/End 3 i\n')
        self.assertEqual(len(logs.output), 2)
        self.assertIn('/Demo/Keep', logs.output[0])
        self.assertIn('/Demo/Bad', logs.output[1])
        item = self.root.getSettingObject('Demo/Keep')
        self.assertEqual(item.GetValue(), 1.5)
        self.assertEqual(item.GetDefault(), 1.5)
        self.assertEqual(item.GetMin(), 1.0)
        self.assertEqual(item.GetMax(), 2.0)
        self.assertIsNone(self.root.getSettingObject('Demo/Bad'))
        self.assertEqual(self.root.getSettingObject('Demo/End').GetValue(), 3)

    def test_float_minimum_and_unbounded_zero_pair(self):
        self.load_text('/Demo/Float -1.5 f -1.5\n/Demo/Free -2 i 0 0\n')
        item = self.root.getSettingObject('Demo/Float')
        self.assertEqual(item.GetValue(), -1.5)
        self.assertNotEqual(item.SetValue(-2.0, ':1.0'), 0)
        self.assertEqual(item.SetValue(3.0, ':1.0'), 0)
        self.assertEqual(self.root.getSettingObject('Demo/Free').GetValue(), -2)

if __name__ == "__main__": unittest.main()

#!/usr/bin/env python3
"""Offline regression tests for the VM 1003 PCIe pre-start hook."""
import contextlib
import importlib.util
import io
import pathlib
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('cmp_link', ROOT / 'cmp-link.py')
cmp_link = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(cmp_link)

REAL_PATH = pathlib.Path


class FakePCI:
    def __init__(self, initial):
        self.state = dict(initial)
        self.writes = []

    def __call__(self, dev, *args):
        out = []
        for arg in args:
            if '=' in arg:
                reg, value = arg.split('=', 1)
                current = self.state[dev.name][reg]
                mask = 0xffff
                new = int(value.split(':', 1)[0], 16)
                if ':' in value:
                    mask = int(value.split(':', 1)[1], 16)
                updated = (current & ~mask) | (new & mask)
                self.state[dev.name][reg] = updated
                self.writes.append((dev.name, reg, updated))
            else:
                out.append(self.state[dev.name][arg])
        return out


class HookTree:
    def __init__(self, tmp, gpu_driver='vfio-pci'):
        tmp = REAL_PATH(tmp)
        self.base = tmp / 'sys' / 'bus' / 'pci' / 'devices'
        self.root_real = tmp / 'devices' / '0000:00:03.0'
        self.gpu_real = self.root_real / '0000:05:00.0'
        self.gpu_real.mkdir(parents=True)
        self.base.mkdir(parents=True)
        (tmp / 'devices' / '0000:00:03.0').mkdir(exist_ok=True)
        (self.base / '0000:00:03.0').symlink_to(self.root_real)
        (self.base / '0000:05:00.0').symlink_to(self.gpu_real)

        drv = tmp / gpu_driver
        drv.mkdir(exist_ok=True)
        (self.gpu_real / 'driver').symlink_to(drv)

        group = tmp / 'iommu' / '88'
        (group / 'devices').mkdir(parents=True)
        (group / 'devices' / '0000:05:00.0').write_text('')
        (self.gpu_real / 'iommu_group').symlink_to(group)

        (self.gpu_real / 'enable').write_text('0')
        (self.gpu_real / 'resource0').write_text('')
        (tmp / 'dev-vfio' / '88').mkdir(parents=True)
        self.tmp = tmp

    @staticmethod
    def sides(gpu_vec=0x0e, root_vec=0x06, gpu_cap=3, root_cap=2,
              gpu_status=0x1101, root_status=0x1101,
              gpu_target=1, root_target=1):
        return {
            '0000:05:00.0': {
                '0.l': 0x1e0910de, '2c.l': 0x155410de, 'COMMAND': 0,
                'CAP_EXP+0c.l': gpu_cap,
                'CAP_EXP+2c.l': gpu_vec,
                'CAP_EXP+12.w': gpu_status,
                'CAP_EXP+30.w': 0x0000 | gpu_target,
            },
            '0000:00:03.0': {
                'CAP_EXP+0c.l': root_cap,
                'CAP_EXP+2c.l': root_vec,
                'CAP_EXP+12.w': root_status,
                'CAP_EXP+30.w': 0x0000 | root_target,
                'CAP_EXP+10.w': 0x0000,
            },
        }


class HookTests(unittest.TestCase):
    def test_decision_gen2(self):
        sides = [(2, 6, 0x1102, 2), (2, 6, 0x1102, 2)]
        self.assertEqual(cmp_link.decision(16, sides), 'Gen2')

    def test_decision_candidate(self):
        sides = [(2, 6, 0x1101, 1), (2, 6, 0x1101, 1)]
        self.assertEqual(cmp_link.decision(16, sides), 'candidate')

    def test_decision_gen1_only(self):
        sides = [(1, 2, 0x1101, 1), (1, 2, 0x1101, 1)]
        self.assertEqual(cmp_link.decision(16, sides), 'Gen1-only')

    def test_decision_rejects_width_mismatch(self):
        sides = [(2, 6, 0x1081, 1), (2, 6, 0x1081, 1)]
        with self.assertRaisesRegex(RuntimeError, 'link unstable'):
            cmp_link.decision(16, sides)

    def _run_prepare(self, tree, initial, fuser_rc=1):
        fake = FakePCI(initial)
        out = io.StringIO()

        def fake_path(arg):
            if str(arg) == '/run/qemu-server/1003.pid':
                return tree.tmp / 'no.pid'
            if str(arg) == '/dev/vfio':
                return tree.tmp / 'dev-vfio'
            return REAL_PATH(arg)

        run_result = mock.Mock(returncode=fuser_rc)
        with mock.patch.object(cmp_link, 'BASE', tree.base), \
             mock.patch.object(cmp_link, 'Path', fake_path), \
             mock.patch.object(cmp_link, 'pci', fake), \
             mock.patch.object(cmp_link.sp, 'run', return_value=run_result), \
             contextlib.redirect_stdout(out):
            cmp_link.prepare_bound(('05', '03', 16, 88))
        return fake, out.getvalue()

    def test_gen3_gpu_on_gen2_root_sets_root_target_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree = HookTree(tmp)
            fake, log = self._run_prepare(tree, HookTree.sides())
            self.assertEqual(fake.writes, [('0000:00:03.0', 'CAP_EXP+30.w', 0x0002)])
            self.assertIn('root target set to Gen2 for guest retrain', log)

    def test_gen3_gpu_root_already_gen2_no_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree = HookTree(tmp)
            fake, log = self._run_prepare(tree, HookTree.sides(root_target=2))
            self.assertEqual(fake.writes, [])
            self.assertIn('guest-managed CMP link, root already Gen2', log)

    def test_gen3_gpu_rejects_unstable_link(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree = HookTree(tmp)
            with self.assertRaisesRegex(RuntimeError, 'link unstable'):
                self._run_prepare(tree, HookTree.sides(root_status=0x1081))

    def test_non_vfio_bound_gpu_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree = HookTree(tmp, gpu_driver='nvidia')
            fake, log = self._run_prepare(tree, HookTree.sides())
            self.assertEqual(fake.writes, [])
            self.assertIn('skip non-VFIO driver', log)

    def test_root_without_gen2_capability_not_changed(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree = HookTree(tmp)
            data = HookTree.sides(root_cap=1, root_vec=2, gpu_cap=2, gpu_vec=6)
            fake, log = self._run_prepare(tree, data)
            self.assertEqual(fake.writes, [])
            self.assertIn('root lacks Gen2, no change', log)

    def test_candidate_retrain_sets_root_target_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree = HookTree(tmp)
            data = HookTree.sides(gpu_cap=2, root_cap=2, gpu_vec=6, root_vec=6)
            fake, log = self._run_prepare(tree, data)
            self.assertEqual(fake.writes, [('0000:00:03.0', 'CAP_EXP+30.w', 0x0002)])
            self.assertIn('physical root target Gen2 only, no retrain', log)

if __name__ == '__main__':
    unittest.main()

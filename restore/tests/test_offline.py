import struct
import unittest
from offline import validate, resize


def fixture(selected=False, moved=False, changes=None):
    cfg = bytearray(4096)
    regs = {0:0x1e0910de, 4:0x103, 0x2c:0x155410de, 0xbb0:0x10015,
            0xbb8:0x460, 0xbbc:0x7fc00, 0xbc0:0xe01 if selected else 0x801,
            16:0xc5000000, 20:12, 24:0x3804, 28:12, 32:0x3803 if moved else 0x3802}
    for pos, value in (regs | (changes or {})).items():
        struct.pack_into('<I', cfg, pos, value)
    base = regs[32] << 32
    rows = [(0xc5000000,0xc5ffffff),(0x380400000000,0x3807ffffffff),(),(base,base+0x1ffffff)]
    return validate(cfg, rows, selected)


class TestOffline(unittest.TestCase):
    def test_exact_transition(self):
        calls = []
        self.assertEqual(resize(fixture,calls.append), fixture(True))
        self.assertEqual(calls, ['14'])

    def test_already_selected(self):
        result = resize(lambda s: fixture(s, changes={0xbc0:0xe01}),
                        lambda _: self.fail('redundant write'))
        self.assertEqual(result, fixture(True))

    def test_refusal(self):
        for change in [{4:7},{0xbbc:0x400},{0xbc0:0xa01},{24:0x3808},{32:0x3804},
                       {0:0},{0x2c:0},{0xbb0:0},{0xbb8:0},{16:0xc5000004}]:
            with self.subTest(change=change), self.assertRaises(RuntimeError):
                resize(lambda s: fixture(s, changes=change), lambda _: self.fail('unexpected write'))

    def test_stale_control(self):
        with self.assertRaisesRegex(RuntimeError,'CAP/CTRL'):
            resize(lambda s: fixture(s, changes={0xbc0:0x801}), lambda _: None)

    def test_relocation(self):
        with self.assertRaisesRegex(RuntimeError,'moved'):
            resize(lambda s: fixture(s, moved=s), lambda _: None)

    def test_no_retry(self):
        writes = []
        def busy(value):
            writes.append(value)
            raise OSError('busy')
        with self.assertRaises(OSError):
            resize(fixture,busy)
        self.assertEqual(writes,['14'])


if __name__ == '__main__':
    unittest.main()

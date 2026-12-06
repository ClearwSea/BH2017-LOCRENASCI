"""Regression against the SOV36 candidate's actual baked resource bytes."""
import io
import tempfile
import unittest
import zipfile
from pathlib import Path

from packager.core import BuildError
from packager.everlasting_ch3_fix import project_known_monster

APK = Path(__file__).resolve().parents[3] / 'work/v031-release-20261201/BH2017-V0.3.1-SOV36-test.apk'
PREFIX = 'private/data/bh3-server19-baked/_baked/'


class KnownMonsterTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not APK.is_file():
            raise unittest.SkipTest('SOV36 candidate is unavailable')
        with zipfile.ZipFile(APK) as apk:
            with zipfile.ZipFile(io.BytesIO(apk.read('assets/client-resources.zip'))) as resources:
                cls.monster = resources.read(PREFIX + 'bakedmonsterdata')
                cls.strings = resources.read(PREFIX + 'stringmap.txt')

    def test_projection_and_idempotence(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'bakedmonsterdata'
            path.write_bytes(self.monster)
            projected = project_known_monster(path.read_bytes(), self.strings)
            path.write_bytes(projected)
            self.assertNotEqual(self.monster, path.read_bytes())
            self.assertEqual(projected, project_known_monster(path.read_bytes(), self.strings))

    def test_changed_preimage_rejected(self):
        damaged = bytearray(self.monster)
        damaged[0x85a40] ^= 1
        with self.assertRaises(BuildError):
            project_known_monster(bytes(damaged), self.strings)


if __name__ == '__main__':
    unittest.main()

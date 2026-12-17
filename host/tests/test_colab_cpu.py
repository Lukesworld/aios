"""Check that returned Colab state is accepted only with matching receipts."""
import hashlib
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
spec = spec_from_file_location("aios_colab_cpu", ROOT / "host" / "aios-colab-cpu.py")
runner = module_from_spec(spec)
spec.loader.exec_module(runner)


class ReceiptTest(unittest.TestCase):
    def test_state_integrity_and_boot_claim(self):
        boot_spec = spec_from_file_location("aios_boot_cpu", ROOT / "colab" / "boot_cpu.py")
        boot = module_from_spec(boot_spec)
        boot_spec.loader.exec_module(boot)
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)
            state = b"AIOS" + bytes(1020)
            (out / "restored-state.img").write_bytes(state)
            receipt = {
                "ready": True, "disk_roundtrip": True, "desktop_pixels": 400000,
                "disk_bytes": len(state), "disk_sha256": hashlib.sha256(state).hexdigest(),
                "input_sha256": boot.EXPECTED,
            }
            path = out / "receipt.json"
            path.write_text(json.dumps(receipt))
            self.assertEqual(runner.verify(out)["disk_bytes"], len(state))
            (out / "restored-state.img").write_bytes(b"TAMP" + state[4:])
            with self.assertRaisesRegex(RuntimeError, "does not match"):
                runner.verify(out)
            (out / "restored-state.img").write_bytes(state)
            receipt["ready"] = False
            path.write_text(json.dumps(receipt))
            with self.assertRaisesRegex(RuntimeError, "did not prove"):
                runner.verify(out)


if __name__ == "__main__":
    unittest.main()

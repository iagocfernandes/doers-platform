import json
from pathlib import Path
import tempfile
import unittest

from render import main, render
from tenant_profile import TenantProfile, load_profile, validate_profiles


TENANT_DIR = Path(__file__).resolve().parent
EXAMPLE = {
    "slug": "exemplo",
    "uid": 22002,
    "gid": 987,
    "subnet": "172.31.241.0/24",
    "base_image": "doers-exemplo-runtime:test",
}


class TenantProfileTests(unittest.TestCase):
    def test_invalid_profile_fields(self):
        cases = (
            ("slug", "../exemplo"),
            ("slug", "Exemplo"),
            ("slug", "a"),
            ("slug", "a" * 32),
            ("uid", 19999),
            ("uid", "22002"),
            ("gid", 988),
            ("subnet", "172.30.241.0/24"),
            ("subnet", "172.31.241.0/25"),
            ("subnet", "172.31.241.1/24"),
            ("base_image", "https://registry.invalid/exemplo"),
            ("base_image", "exemplo:ok\n"),
        )
        for field, value in cases:
            with self.subTest(field=field, value=value), self.assertRaisesRegex(ValueError, field):
                TenantProfile(**{**EXAMPLE, field: value})

    def test_catalog_rejects_duplicate_slug_uid_or_subnet(self):
        with tempfile.TemporaryDirectory() as directory:
            profiles = Path(directory)
            (profiles / "gustavo.json").write_bytes((TENANT_DIR / "profiles/gustavo.json").read_bytes())
            for field, value in (("slug", "gustavo"), ("uid", 22001), ("subnet", "172.31.240.0/24")):
                with self.subTest(field=field):
                    (profiles / "exemplo.json").write_text(json.dumps({**EXAMPLE, field: value}), encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, f"duplicate {field}"):
                        validate_profiles(profiles)

    def test_unknown_profile_never_falls_back_to_gustavo(self):
        with self.assertRaisesRegex(ValueError, "unknown tenant"):
            load_profile("inexistente")


class RenderTests(unittest.TestCase):
    def test_default_gustavo_output_matches_current_files_byte_for_byte(self):
        with tempfile.TemporaryDirectory() as directory:
            main(["--output-dir", directory])
            output = Path(directory)
            names = {"compose.yml", "firewall.sh", "doers-gustavo.tmpfiles.conf", "doers-gustavo.service"}
            self.assertEqual({path.name for path in output.iterdir()}, names)
            for name in names:
                with self.subTest(name=name):
                    self.assertEqual((output / name).read_bytes(), (TENANT_DIR / name).read_bytes())

    def test_second_tenant_output_uses_its_own_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            profiles = Path(directory) / "profiles"
            profiles.mkdir()
            (profiles / "gustavo.json").write_bytes((TENANT_DIR / "profiles/gustavo.json").read_bytes())
            (profiles / "exemplo.json").write_text(json.dumps(EXAMPLE), encoding="utf-8")
            profile = load_profile("exemplo", profiles)
            output = Path(directory) / "rendered"
            render(profile, output)
            self.assertEqual(profile.base_image, EXAMPLE["base_image"])
            expected = {
                "compose.yml": ("doers-exemplo-runtime", '"22002:987"', "doers-exemplo-private", "172.31.241.0/24"),
                "firewall.sh": ("DOERS-EXEMPLO", "172.31.241.0/24", "/run/doers-exemplo", "-o 22002 -g 987"),
                "doers-exemplo.tmpfiles.conf": ("/run/doers-exemplo", "22002 987"),
                "doers-exemplo.service": ("/srv/doers/tenants/exemplo", str(profile.firewall_script)),
            }
            self.assertEqual({path.name for path in output.iterdir()}, set(expected))
            for name, values in expected.items():
                with self.subTest(name=name):
                    contents = (output / name).read_text(encoding="utf-8")
                    for value in values:
                        self.assertIn(value, contents)
                    for original in ("gustavo", "22001", "172.31.240.0/24", "20261116-v6"):
                        self.assertNotIn(original, contents.lower())

    def test_existing_output_requires_force(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            existing = output / "doers-gustavo.service"
            existing.write_bytes(b"existing")
            profile = load_profile("gustavo")
            with self.assertRaises(FileExistsError):
                render(profile, output)
            self.assertEqual(existing.read_bytes(), b"existing")
            self.assertEqual(list(output.iterdir()), [existing])
            main(["--tenant", "gustavo", "--output-dir", directory, "--force"])
            self.assertEqual(existing.read_bytes(), (TENANT_DIR / existing.name).read_bytes())


class ChiefOverlayRenderTest(unittest.TestCase):
    def test_only_the_doers_tenant_gets_the_chief_overlay(self):
        with tempfile.TemporaryDirectory() as output:
            render(load_profile("doers"), output)
            compose = (Path(output) / "compose.yml").read_text()
        self.assertIn("/run/doers-chief-whatsapp:/run/doers-chief-whatsapp", compose)
        self.assertIn("DOERS_CHIEF_WHATSAPP_SOCKET: /run/doers-chief-whatsapp/relay.sock", compose)
        self.assertIn("current/gateway/run_turn.py:/opt/hermes/gateway/run_turn.py:ro", compose)
        with tempfile.TemporaryDirectory() as output:
            render(load_profile("gustavo"), output)
            self.assertNotIn("chief", (Path(output) / "compose.yml").read_text())


if __name__ == "__main__":
    unittest.main()

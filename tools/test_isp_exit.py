"""Offline tests. No Docker daemon or ISP account required."""
import copy
import ipaddress
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import isp_exit as isp


class ExitTest(unittest.TestCase):
    def setUp(self):
        self.base = (isp.ROOT / "proxy/sing-box.json.example").read_text()
        self.template = json.loads(self.base)
        self.ip = ipaddress.IPv4Address("1.1.1.1")
        self.args = (str(self.ip), 1080, "unit-user", "unit-password")

    def test_original_transport_and_dns(self):
        out = isp.make_profile(self.template, *self.args)
        self.assertEqual(json.loads(self.base), self.template)
        node, relay = out["outbounds"]
        self.assertEqual(relay, dict(self.template["outbounds"][0], tag="local-transport"))
        self.assertEqual(node["detour"], relay["tag"])
        self.assertEqual(node["tag"], out["route"]["final"])
        self.assertEqual(node["server"], str(self.ip))
        self.assertEqual(out["dns"], self.template["dns"])
        primary = next(d for d in out["dns"]["servers"] if d["tag"] == out["dns"]["final"])
        self.assertEqual(primary["detour"], node["tag"])

    def test_reject_ambiguous_inputs(self):
        for i, value in [(0, "127.0.0.1"), (0, "::1"), (1, 65536), (1, 0),
                         (2, ""), (3, "x" * 256)]:
            args = list(self.args)
            args[i] = value
            with self.subTest(i=i), self.assertRaises(ValueError):
                isp.make_profile(self.template, *args)
        for key, value in [("route", "other"), ("dns", "local")]:
            template = copy.deepcopy(self.template)
            template[key]["final"] = value
            with self.assertRaises(ValueError):
                isp.make_profile(template, *self.args)
        generated = isp.make_profile(self.template, *self.args)
        with self.assertRaises(ValueError):
            isp.make_profile(generated, *self.args)

    def test_private_profile_and_verify(self):
        with tempfile.TemporaryDirectory() as tmp:
            private = Path(tmp) / "private"
            profile = private / "isp.json"
            with patch.multiple(isp, PRIVATE=private, PROFILE=profile):
                isp.write_profile(isp.make_profile(self.template, *self.args))
                self.assertEqual(private.stat().st_mode & 0o077, 0)
                self.assertEqual(profile.stat().st_mode & 0o777, 0o600)
                with self.assertRaises(FileExistsError):
                    isp.write_profile({})
                output = StringIO()
                with patch.object(isp, "probe", return_value=self.ip), redirect_stdout(output):
                    self.assertEqual(isp.verify(), 0)
                for secret in (str(self.ip), *self.args[2:]):
                    self.assertNotIn(secret, output.getvalue())

    def test_reject_unsafe_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            private = Path(tmp) / "public"
            private.mkdir()
            private.chmod(0o755)
            with patch.multiple(isp, PRIVATE=private, PROFILE=private / "isp.json"):
                with self.assertRaises(PermissionError):
                    isp.write_profile({})

    def test_read_address(self):
        self.assertEqual(isp.read_address(str(self.ip) + "\n"), self.ip)
        self.assertEqual(isp.read_address("ip=%s\nloc=US\n" % self.ip), self.ip)
        with self.assertRaises(ValueError):
            isp.read_address("<html>not an IP</html>")

    def test_failures_and_conflicts(self):
        with patch.object(isp.subprocess, "run", side_effect=OSError):
            self.assertIsNone(isp.probe(isp.CHECKS[0]))
        self.assertEqual(isp.verdict(self.ip, [self.ip, self.ip, None]), 0)
        self.assertEqual(isp.verdict(self.ip, [None, self.ip, None]), 2)
        self.assertEqual(isp.verdict(self.ip, [None, None, None]), 2)
        for other in ("192.0.2.1", "2001:db8::1"):
            self.assertEqual(isp.verdict(self.ip, [self.ip, self.ip, ipaddress.ip_address(other)]), 1)


if __name__ == "__main__":
    unittest.main()

# Copyright (c) 2026 Andreas Planer
# Repository: https://github.com/next81/findmy2mqtt
# Licensed under the PolyForm Strict License 1.0.0
# https://polyformproject.org/licenses/strict/1.0.0

"""Regressionstests für den interaktiven Apple-2FA-Ablauf."""

from __future__ import annotations

import sys
import types
import unittest
from contextlib import redirect_stdout
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch


# Die Tests prüfen ausschließlich unseren Adapter. So bleiben sie auch ohne
# installierte Laufzeitabhängigkeiten auf einem Entwicklungsrechner ausführbar.
try:
	import pyicloud  # noqa: F401
except ImportError:
	pyicloudModule = types.ModuleType("pyicloud")
	pyicloudModule.PyiCloudService = type("PyiCloudService", (), {})
	sys.modules["pyicloud"] = pyicloudModule

# Andere Testmodule können den pyicloud-Stub bereits ohne Exceptions angelegt haben.
try:
	from pyicloud.exceptions import PyiCloudTrustedDeviceVerificationException
except ImportError:
	pyicloudExceptions = types.ModuleType("pyicloud.exceptions")
	pyicloudExceptions.PyiCloudTrustedDeviceVerificationException = type(
		"PyiCloudTrustedDeviceVerificationException", (Exception,), {}
	)
	sys.modules["pyicloud.exceptions"] = pyicloudExceptions
	from pyicloud.exceptions import PyiCloudTrustedDeviceVerificationException

try:
    import yaml  # noqa: F401
except ImportError:
    yamlModule = types.ModuleType("yaml")
    yamlModule.safe_load = lambda stream: None
    sys.modules["yaml"] = yamlModule

from lib.apple import (
    MAX_2FA_ATTEMPTS,
    _discard_buffered_terminal_input,
    interactive_auth,
)


class FakeApi:
	def __init__(
		self,
		*,
		requestResults: list[bool],
		validationResults: list[bool | Exception] | None = None,
		securityKeys: list[str] | None = None,
		trustOnRefresh: bool = False,
		requires2fa: bool = True,
		requires2sa: bool = False,
		deliveryMethod: str = "trusted_device",
		smsAvailable: bool = False,
	) -> None:
		"""Stellt steuerbare Apple-Antworten ohne Netzwerk- oder Dateizugriff bereit."""
		self.requires_2fa = requires2fa
		self.requires_2sa = requires2sa
		self.security_key_names = securityKeys
		self.two_factor_delivery_method = deliveryMethod
		self.two_factor_delivery_notice = None
		self.requestResults = list(requestResults)
		self.validationResults = list(validationResults or [True])
		self.trustOnRefresh = trustOnRefresh
		self.smsAvailable = smsAvailable
		self.events: list[str] = []

	def request_2fa_code(self) -> bool:
		"""Protokolliert eine reguläre Zustellung für die Reihenfolgeprüfung."""
		self.events.append("request")
		return self.requestResults.pop(0)

	def _can_request_sms_2fa_code(self) -> bool:
		"""Simuliert die verfügbare SMS-Route der festgelegten pyicloud-Version."""
		self.events.append("can_sms")
		return self.smsAvailable

	def _request_sms_2fa_code(self) -> bool:
		"""Wechselt wie pyicloud auf die SMS-Zustellung und deren Code-Prüfung."""
		self.events.append("request_sms")
		self.two_factor_delivery_method = "sms"
		return True

	def authenticate(self, *, force_refresh: bool = False) -> None:
		"""Erneuert die Challenge oder meldet eine inzwischen vertraute Session."""
		self.events.append(f"authenticate:{force_refresh}")

		# Der Test kann das Ende der 2FA bereits während der Neuanmeldung vorgeben.
		if self.trustOnRefresh:
			self.requires_2fa = False
		else:
			self.two_factor_delivery_method = "trusted_device"

	def validate_2fa_code(self, code: str) -> bool:
		"""Unterscheidet bestätigte und abgelehnte Codes von Bridge-Exceptions."""
		self.events.append(f"validate:{code}")
		result = self.validationResults.pop(0)

		# Bridge-Fehler verlassen pyicloud als Exception statt als False-Rückgabe.
		if isinstance(result, Exception):
			raise result

		# Nur eine tatsächlich erfolgreiche Bestätigung vertraut die Session.
		if result:
			self.requires_2fa = False

		return result


class AuthTestCase(unittest.TestCase):
    account = SimpleNamespace(name="jamo")
    config = SimpleNamespace()

    def run_auth(self, api: FakeApi, codes: list[str]) -> str:
        codeIterator = iter(codes)
        output = StringIO()

        def read_code(prompt: str) -> str:
            self.assertIn("latest request", prompt)
            api.events.append("input")
            return next(codeIterator)

        def discard_buffered_input() -> None:
            api.events.append("discard")

        with (
            patch("lib.apple.create_api", return_value=api),
            patch(
                "lib.apple._discard_buffered_terminal_input",
                side_effect=discard_buffered_input,
            ),
            patch("builtins.input", side_effect=read_code),
            redirect_stdout(output),
        ):
            interactive_auth(self.config, self.account)

        return output.getvalue()


class InteractiveAuthTests(AuthTestCase):
    def test_requests_bridge_challenge_before_reading_code(self) -> None:
        api = FakeApi(requestResults=[True])

        output = self.run_auth(api, ["123456"])

        self.assertEqual(
            api.events,
            ["request", "discard", "input", "validate:123456"],
        )
        self.assertIn("This can take up to 30 seconds", output)
        self.assertIn("wait for the code prompt", output)

    def test_ignores_buffered_empty_input_before_code(self) -> None:
        api = FakeApi(requestResults=[True])

        output = self.run_auth(api, ["", "123456"])

        self.assertEqual(
            api.events,
            ["request", "discard", "input", "input", "validate:123456"],
        )
        self.assertIn("No verification code entered", output)

    def test_discards_terminal_input_with_posix_tcflush(self) -> None:
        calls: list[tuple[int, int]] = []
        fakeStdin = SimpleNamespace(
            isatty=lambda: True,
            fileno=lambda: 17,
        )
        fakeTermios = types.ModuleType("termios")
        fakeTermios.TCIFLUSH = 23
        fakeTermios.tcflush = lambda fd, queue: calls.append((fd, queue))

        with (
            patch("lib.apple.sys.stdin", fakeStdin),
            patch.dict(sys.modules, {"termios": fakeTermios}),
        ):
            _discard_buffered_terminal_input()

        self.assertEqual(calls, [(17, 23)])

    def test_refreshes_untrusted_persisted_session_once(self) -> None:
        api = FakeApi(
            requestResults=[True],
            deliveryMethod="unknown",
        )

        self.run_auth(api, ["234567"])

        self.assertEqual(
            api.events,
            [
                "authenticate:True",
                "request",
                "discard",
                "input",
                "validate:234567",
            ],
        )

    def test_requests_fresh_challenge_after_rejected_code(self) -> None:
        api = FakeApi(
            requestResults=[True, True],
            validationResults=[False, True],
        )

        self.run_auth(api, ["111111", "345678"])

        self.assertEqual(
            api.events,
            [
                "request",
                "discard",
                "input",
                "validate:111111",
                "request",
                "discard",
                "input",
                "validate:345678",
            ],
        )

    def test_stops_after_bounded_number_of_rejected_codes(self) -> None:
        api = FakeApi(
            requestResults=[True] * MAX_2FA_ATTEMPTS,
            validationResults=[False] * MAX_2FA_ATTEMPTS,
        )

        with self.assertRaisesRegex(RuntimeError, "3 attempts"):
            self.run_auth(api, ["111111", "222222", "333333"])

        self.assertEqual(api.events.count("request"), MAX_2FA_ATTEMPTS)

    def test_accepts_session_that_becomes_trusted_during_refresh(self) -> None:
        api = FakeApi(
            requestResults=[],
            trustOnRefresh=True,
            deliveryMethod="unknown",
        )

        self.run_auth(api, [])

        self.assertEqual(api.events, ["authenticate:True"])

    def test_reports_missing_delivery_route_after_refresh(self) -> None:
        api = FakeApi(requestResults=[False, False])

        with self.assertRaisesRegex(
            RuntimeError,
            "could not request a new verification code",
        ):
            self.run_auth(api, [])

        self.assertEqual(
            api.events,
            ["request", "authenticate:True", "request"],
        )

    def test_rejects_security_key_challenge_before_numeric_prompt(self) -> None:
        api = FakeApi(
            requestResults=[],
            securityKeys=["YubiKey 5"],
        )

        with self.assertRaisesRegex(RuntimeError, "YubiKey 5"):
            self.run_auth(api, [])

        self.assertEqual(api.events, [])

    def test_rejects_legacy_two_step_authentication(self) -> None:
        api = FakeApi(
            requestResults=[],
            requires2fa=False,
            requires2sa=True,
        )

        with self.assertRaisesRegex(RuntimeError, "2FA/HSA2"):
            self.run_auth(api, [])

        self.assertEqual(api.events, [])


class BridgeRecoveryTests(AuthTestCase):
	def bridge_error(self) -> PyiCloudTrustedDeviceVerificationException:
		"""Bildet den gemeldeten HTTP-403 aus Apples viertem Bridge-Schritt nach."""
		return PyiCloudTrustedDeviceVerificationException(
			"Trusted-device bridge step 4 failed with status 403."
		)

	def test_bridge_403_refreshes_challenge_before_requesting_sms(self) -> None:
		"""Prüft, dass ein Bridge-Abbruch mit neuem Kontext und neuem SMS-Code weiterläuft."""
		api = FakeApi(
			requestResults=[True],
			validationResults=[self.bridge_error(), True],
			smsAvailable=True,
		)

		with self.assertLogs("findmy2mqtt.apple", level="WARNING") as logs:
			output = self.run_auth(api, ["111111", "234567"])

		self.assertEqual(
			api.events,
			[
				"request", "discard", "input", "validate:111111",
				"authenticate:True", "can_sms", "request_sms",
				"discard", "input", "validate:234567",
			],
		)
		self.assertIn("Verification code requested via: sms", output)
		self.assertNotIn("rejected the verification code", "\n".join(logs.output))
		self.assertFalse(api.requires_2fa)

	def test_bridge_error_without_sms_retries_fresh_trusted_device_challenge(self) -> None:
		"""Erlaubt einen begrenzten neuen Geräteversuch, wenn Apple keine SMS anbietet."""
		api = FakeApi(
			requestResults=[True, True],
			validationResults=[self.bridge_error(), True],
		)

		self.run_auth(api, ["111111", "234567"])

		self.assertEqual(
			api.events,
			[
				"request", "discard", "input", "validate:111111",
				"authenticate:True", "can_sms", "request",
				"discard", "input", "validate:234567",
			],
		)

	def test_repeated_bridge_errors_stop_at_shared_attempt_limit(self) -> None:
		"""Verhindert unbegrenzte Anmeldungen und Code-Anforderungen bei dauerhaften Fehlern."""
		api = FakeApi(
			requestResults=[True] * MAX_2FA_ATTEMPTS,
			validationResults=[self.bridge_error()] * MAX_2FA_ATTEMPTS,
		)

		with self.assertRaisesRegex(RuntimeError, "trusted-device verification failed after 3"):
			self.run_auth(api, ["111111", "222222", "333333"])

		self.assertEqual(api.events.count("request"), MAX_2FA_ATTEMPTS)
		self.assertEqual(api.events.count("authenticate:True"), MAX_2FA_ATTEMPTS - 1)
		self.assertTrue(api.requires_2fa)

	def test_rejected_sms_code_requests_another_sms_instead_of_bridge(self) -> None:
		"""Behält nach dem Wechsel auch bei einer abgelehnten SMS den passenden Zustellweg."""
		api = FakeApi(
			requestResults=[True],
			validationResults=[self.bridge_error(), False, True],
			smsAvailable=True,
		)

		self.run_auth(api, ["111111", "222222", "333333"])

		self.assertEqual(api.events.count("request"), 1)
		self.assertEqual(api.events.count("request_sms"), 2)
		self.assertEqual(api.events.count("authenticate:True"), 1)
		self.assertFalse(api.requires_2fa)

	def test_refresh_after_bridge_error_can_already_trust_session(self) -> None:
		"""Überspringt weitere Codes, wenn die Neuanmeldung bereits eine vertraute Session liefert."""
		api = FakeApi(
			requestResults=[True],
			validationResults=[self.bridge_error()],
			smsAvailable=True,
			trustOnRefresh=True,
		)

		self.run_auth(api, ["111111"])

		self.assertEqual(
			api.events,
			["request", "discard", "input", "validate:111111", "authenticate:True"],
		)

	def test_unrelated_validation_error_does_not_start_sms_recovery(self) -> None:
		"""Lässt fachfremde Exceptions unverändert durch, statt sie als Bridge-Fehler zu behandeln."""
		api = FakeApi(
			requestResults=[True],
			validationResults=[RuntimeError("unrelated failure")],
			smsAvailable=True,
		)

		with self.assertRaisesRegex(RuntimeError, "unrelated failure"):
			self.run_auth(api, ["111111"])

		self.assertNotIn("authenticate:True", api.events)
		self.assertNotIn("request_sms", api.events)

	def test_sms_delivery_error_stops_before_another_code_prompt(self) -> None:
		"""Fragt nach einer gescheiterten SMS-Zustellung keinen nicht angeforderten Code ab."""
		api = FakeApi(
			requestResults=[True],
			validationResults=[self.bridge_error()],
			smsAvailable=True,
		)

		with (
			patch.object(api, "_request_sms_2fa_code", side_effect=RuntimeError("SMS failed")),
			self.assertRaisesRegex(RuntimeError, "SMS failed"),
		):
			self.run_auth(api, ["111111"])

		self.assertEqual(api.events.count("input"), 1)

	def test_bridge_and_code_rejections_share_attempt_limit(self) -> None:
		"""Zählt einen Bridge-Abbruch und zwei SMS-Ablehnungen als insgesamt drei Versuche."""
		api = FakeApi(
			requestResults=[True],
			validationResults=[self.bridge_error(), False, False],
			smsAvailable=True,
		)

		with self.assertRaisesRegex(RuntimeError, "did not complete after 3 attempts"):
			self.run_auth(api, ["111111", "222222", "333333"])

		self.assertEqual(api.events.count("input"), MAX_2FA_ATTEMPTS)
		self.assertEqual(api.events.count("request_sms"), 2)

	def test_positive_validation_does_not_hide_incomplete_session_trust(self) -> None:
		"""Meldet keinen Erfolg, solange die Session trotz positiver Prüfung weiter 2FA verlangt."""
		api = FakeApi(requestResults=[True])

		with (
			patch.object(api, "validate_2fa_code", return_value=True),
			self.assertRaisesRegex(RuntimeError, "session still requires 2FA"),
		):
			self.run_auth(api, ["111111"])


if __name__ == "__main__":
    unittest.main()

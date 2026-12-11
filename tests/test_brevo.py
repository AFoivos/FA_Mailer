import base64
import io
import json
import os
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pandas as pd
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from app.services.brevo_client import (
    BrevoClient,
    BrevoError,
    ascii_filename,
    clean_api_key,
    describe_email_credits,
    email_credits,
    html_has_embedded_images,
)
from app.services.mailer_worker import BulkMailerWorker


class _Response:
    def __init__(self, payload: dict):
        self._body = json.dumps(payload).encode("utf-8")

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _http_error(code: int, body: dict | None = None) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(
        "https://api.brevo.com/v3/smtp/email", code, "error", {},
        io.BytesIO(json.dumps(body or {}).encode("utf-8")),
    )


class BrevoClientTests(unittest.TestCase):
    def test_ascii_filename_transliterates_greek(self):
        self.assertEqual(ascii_filename("ΠΑΠΑΔΟΠΟΥΛΟΣ Γιάννης.pdf"), "PAPADOPOULOS Giannis.pdf")
        self.assertEqual(ascii_filename("012345678.PDF"), "012345678.pdf")
        self.assertEqual(ascii_filename("???.pdf"), "attachment.pdf")

    def test_email_credits_add_up_all_email_pools(self):
        account = {"plan": [
            {"type": "payAsYouGo", "creditsType": "sendLimit", "credits": 11020},
            {"type": "subscription", "creditsType": "sendLimit", "credits": 20000.0},
            {"type": "sms", "creditsType": "sendLimit", "credits": 50},
        ]}
        self.assertEqual(email_credits(account)[0], 31020)
        self.assertEqual(
            describe_email_credits(account),
            "Διαθέσιμα emails: 31.020 (11.020 προπληρωμένα + 20.000 μηνιαίου πακέτου)",
        )
        self.assertEqual(
            describe_email_credits({"plan": [{"type": "free", "creditsType": "sendLimit", "credits": 300}]}),
            "Διαθέσιμα emails: 300",
        )
        self.assertEqual(describe_email_credits({}), "")

    def test_embedded_image_detection(self):
        self.assertTrue(html_has_embedded_images('<img src="data:image/png;base64,AAAA">'))
        self.assertTrue(html_has_embedded_images("<IMG alt='x' SRC='cid:logo'>"))
        self.assertFalse(html_has_embedded_images('<img src="https://example.com/logo.png">'))

    def test_send_email_builds_expected_request(self):
        captured = {}

        def fake_urlopen(request, timeout, context):
            captured["url"] = request.full_url
            captured["method"] = request.get_method()
            captured["headers"] = {k.lower(): v for k, v in request.header_items()}
            captured["body"] = json.loads(request.data)
            return _Response({"messageId": "<abc@relay>"})

        with tempfile.TemporaryDirectory() as folder:
            pdf = Path(folder) / "ΠΑΠΑΔΟΠΟΥΛΟΣ.pdf"
            pdf.write_bytes(b"%PDF-personal")
            with patch("urllib.request.urlopen", side_effect=fake_urlopen):
                message_id = BrevoClient("xkeysib-123").send_email(
                    "sender@example.com", "Λογιστήριο", "reader@example.com",
                    "Θέμα", "<p>Γεια</p>", [str(pdf)],
                )

        self.assertEqual(message_id, "<abc@relay>")
        self.assertEqual(captured["url"], "https://api.brevo.com/v3/smtp/email")
        self.assertEqual(captured["method"], "POST")
        self.assertEqual(captured["headers"]["api-key"], "xkeysib-123")
        body = captured["body"]
        self.assertEqual(body["sender"], {"email": "sender@example.com", "name": "Λογιστήριο"})
        self.assertEqual(body["to"], [{"email": "reader@example.com"}])
        self.assertEqual(body["htmlContent"], "<p>Γεια</p>")
        self.assertEqual(body["attachment"][0]["name"], "PAPADOPOULOS.pdf")
        self.assertEqual(base64.b64decode(body["attachment"][0]["content"]), b"%PDF-personal")

    def test_embedded_images_rejected_before_any_request(self):
        with patch("urllib.request.urlopen") as urlopen:
            with self.assertRaises(BrevoError):
                BrevoClient("xkeysib-k").send_email("s@x.gr", "", "r@x.gr", "S", '<img src="data:image/png;base64,AA">', [])
            urlopen.assert_not_called()

    def test_send_is_not_retried_on_server_error(self):
        # A 5xx on POST may already have been delivered: retrying could send twice.
        with patch("urllib.request.urlopen", side_effect=_http_error(502)) as urlopen, \
             patch("time.sleep"):
            with self.assertRaises(BrevoError):
                BrevoClient("xkeysib-k").send_email("s@x.gr", "", "r@x.gr", "S", "<p>x</p>", [])
            self.assertEqual(urlopen.call_count, 1)

    def test_send_is_retried_on_rate_limit(self):
        responses = [_http_error(429), _Response({"messageId": "<ok>"})]

        def fake_urlopen(*args, **kwargs):
            r = responses.pop(0)
            if isinstance(r, Exception):
                raise r
            return r

        with patch("urllib.request.urlopen", side_effect=fake_urlopen), patch("time.sleep") as sleep:
            self.assertEqual(BrevoClient("xkeysib-k").send_email("s@x.gr", "", "r@x.gr", "S", "<p>x</p>", []), "<ok>")
            sleep.assert_called_once()

    def test_invalid_key_message_includes_brevo_reason(self):
        with patch("urllib.request.urlopen", side_effect=_http_error(401, {"code": "unauthorized", "message": "Key not found"})):
            with self.assertRaises(BrevoError) as ctx:
                BrevoClient("xkeysib-bad").get_account()
        self.assertIn("δεν αναγνωρίζει", str(ctx.exception))
        self.assertIn("Key not found", str(ctx.exception))

    def test_unrecognised_ip_is_not_reported_as_bad_key(self):
        body = {
            "code": "unauthorized",
            "message": "We have detected you are using an unrecognised IP address 85.72.10.20. "
                       "If you performed this action make sure to add the new IP address in this link: "
                       "https://app.brevo.com/security/authorised_ips",
        }
        with patch("urllib.request.urlopen", side_effect=_http_error(401, body)):
            with self.assertRaises(BrevoError) as ctx:
                BrevoClient("xkeysib-good").get_account()
        text = str(ctx.exception)
        self.assertIn("Authorised IPs", text)
        self.assertIn("85.72.10.20", text)
        self.assertNotIn("δεν αναγνωρίζει", text)

    def test_smtp_key_rejected_with_explanation_before_any_request(self):
        with patch("urllib.request.urlopen") as urlopen:
            with self.assertRaises(BrevoError) as ctx:
                BrevoClient("xsmtpsib-abc")
            urlopen.assert_not_called()
        self.assertIn("SMTP key", str(ctx.exception))

    def test_pasted_key_is_cleaned_of_invisible_characters(self):
        self.assertEqual(clean_api_key(" xkeysib-ab\u200bc\n12 \ufeff"), "xkeysib-abc12")
        captured = {}

        def fake_urlopen(request, timeout, context):
            captured["key"] = request.get_header("Api-key")
            return _Response({})

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            BrevoClient("\u200bxkeysib-abc \n").get_account()
        self.assertEqual(captured["key"], "xkeysib-abc")


class BrevoWorkerTests(unittest.TestCase):
    def test_each_recipient_gets_only_their_own_personal_pdf(self):
        sent = []

        class FakeClient:
            def __init__(self, api_key):
                self.api_key = api_key

            def send_email(self, sender_email, sender_name, recipient, subject, html, attachment_paths):
                sent.append((recipient, subject, html, [Path(p).name for p in attachment_paths]))
                return "<id>"

        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            excel = folder / "list.xlsx"
            pd.DataFrame({
                "EMAIL": ["a@example.com", "b@example.com", "c@example.com"],
                "ONOMA": ["Άννα", "Βασίλης", "Γιώργος"],
                "KODIKOS": ["001", "002", "003"],
            }).to_excel(excel, index=False)
            pdfs = folder / "pdfs"
            pdfs.mkdir()
            (pdfs / "001.pdf").write_bytes(b"a")
            (pdfs / "002.pdf").write_bytes(b"b")  # 003 missing on purpose
            shared = folder / "common.pdf"
            shared.write_bytes(b"common")

            worker = BulkMailerWorker(
                excel_path=str(excel), email_col="EMAIL",
                subject_tpl="Για {ONOMA}", body_tpl="<p>Γεια {ONOMA}</p>",
                mode="send", common_paths=[str(shared)], personal_folder=str(pdfs),
                patterns=["{KODIKOS}.pdf"], require_personal=True, mail_provider="brevo",
                brevo_api_key="k", brevo_sender_email="sender@example.com",
            )
            results = []
            logs = []
            worker.finished.connect(results.append)
            worker.failed.connect(logs.append)
            worker.log.connect(logs.append)
            with patch("app.services.mailer_worker.BrevoClient", FakeClient):
                worker.run()

        self.assertEqual(sent, [
            ("a@example.com", "Για Άννα", "<p>Γεια Άννα</p>", ["001.pdf", "common.pdf"]),
            ("b@example.com", "Για Βασίλης", "<p>Γεια Βασίλης</p>", ["002.pdf", "common.pdf"]),
        ])
        self.assertEqual(results[0]["ok"], 2)
        self.assertEqual(results[0]["missing_personal"], 1)
        self.assertEqual(results[0]["provider"], "brevo")

    def test_brevo_rejects_draft_mode(self):
        worker = BulkMailerWorker("", "EMAIL", "", "", "draft", [], None, [], False, mail_provider="brevo")
        failures = []
        worker.failed.connect(failures.append)
        with tempfile.TemporaryDirectory() as folder:
            excel = Path(folder) / "list.xlsx"
            pd.DataFrame({"EMAIL": ["a@example.com"]}).to_excel(excel, index=False)
            worker.excel_path = str(excel)
            worker.run()
        self.assertEqual(len(failures), 1)


class BrevoWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls._settings_dir = tempfile.TemporaryDirectory()
        QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, cls._settings_dir.name)
        cls._patches = [
            patch("app.utils.secret_store.load_secret", return_value=""),
            patch("app.utils.secret_store.save_secret", return_value=True),
            patch("app.utils.secret_store.delete_secret", return_value=True),
        ]
        for p in cls._patches:
            p.start()

    @classmethod
    def tearDownClass(cls):
        for p in cls._patches:
            p.stop()
        cls._settings_dir.cleanup()

    def test_selecting_brevo_disables_drafts_and_shows_brevo_fields(self):
        from app.main_window import MainWindow

        window = MainWindow()
        try:
            window.ui.comboMailProvider.setCurrentIndex(window.ui.comboMailProvider.findData("outlook"))
            window.ui.radioDraft.setChecked(True)
            window.ui.comboMailProvider.setCurrentIndex(window.ui.comboMailProvider.findData("brevo"))
            self.assertFalse(window.ui.radioDraft.isEnabled())
            self.assertTrue(window.ui.radioSend.isChecked())
            self.assertEqual(window.ui.providerStack.currentIndex(), 2)
            self.assertEqual(window.ui.lblSummaryProviderValue.text(), "Brevo")
        finally:
            window.close()

    def test_choosing_another_sender_updates_sender_name(self):
        from app.main_window import MainWindow
        from app.services.brevo_client import BrevoSender

        window = MainWindow()
        try:
            window.ui.comboMailProvider.setCurrentIndex(window.ui.comboMailProvider.findData("brevo"))
            window.ui.txtBrevoApiKey.setText("xkeysib-k")
            window.ui.comboBrevoSender.setEditText("")
            window.ui.txtBrevoSenderName.setText("")
            senders = [
                BrevoSender("info@groupmaster.gr", "Master Group", True),
                BrevoSender("talis@talis.gr", "Talis", True),
            ]
            with patch("app.main_window.BrevoClient") as client:
                client.return_value.get_account.return_value = {"companyName": "TALIS SA", "plan": []}
                client.return_value.list_senders.return_value = senders
                window.verify_brevo()
            self.assertEqual(window._get_brevo_sender(), ("info@groupmaster.gr", "Master Group"))

            window.ui.comboBrevoSender.setCurrentIndex(1)
            window.ui.comboBrevoSender.activated.emit(1)
            self.assertEqual(window._get_brevo_sender(), ("talis@talis.gr", "Talis"))

            # Verifying again keeps the chosen sender instead of jumping back to the first.
            with patch("app.main_window.BrevoClient") as client:
                client.return_value.get_account.return_value = {"companyName": "TALIS SA", "plan": []}
                client.return_value.list_senders.return_value = senders
                window.verify_brevo()
            self.assertEqual(window._get_brevo_sender(), ("talis@talis.gr", "Talis"))
        finally:
            window.close()

    def test_brevo_validation_errors(self):
        from app.main_window import MainWindow

        window = MainWindow()
        try:
            window.ui.comboMailProvider.setCurrentIndex(window.ui.comboMailProvider.findData("brevo"))
            window._imported_html = '<img src="data:image/png;base64,AAAA">'
            errors = window._brevo_errors()
            self.assertEqual(len(errors), 3)  # missing key, missing sender, embedded image

            window._imported_html = '<img src="https://example.com/logo.png">'
            window.ui.txtBrevoApiKey.setText("k")
            window.ui.comboBrevoSender.setEditText("Λογιστήριο <sender@example.com>")
            self.assertEqual(window._brevo_errors(), [])
            self.assertEqual(window._get_brevo_sender()[0], "sender@example.com")
        finally:
            window.close()


if __name__ == "__main__":
    unittest.main()

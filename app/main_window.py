from __future__ import annotations

"""
AF Mailer
Copyright (c) 2026 Φοίβος Γεώργιος Αμπατζής

All rights reserved.
Unauthorized copying, modification or distribution is prohibited.
"""

import os
import re
import tempfile
from datetime import datetime
from pathlib import Path
from PySide6.QtCore import QSettings, QThread, QUrl, Qt
from app.ui_main_window import Ui_MainWindow
from app.services.mailer_worker import BulkMailerWorker
from app.services.check_worker import EmailCheckWorker
from app.services.brevo_client import (
    ALLOWED_ATTACHMENT_EXTENSIONS,
    BrevoClient,
    BrevoError,
    api_key_problem,
    clean_api_key,
    describe_email_credits,
    html_has_embedded_images,
)
from app.ui_resources import APP_STYLE, resource_path
from app.utils.template_utils import is_valid_email, normalize_mapping, safe_format
from app.utils.html_email import prepare_html_email
from app.utils.excel_io import read_recipients
from app.utils import secret_store
from PySide6.QtGui import QFont, QTextCharFormat, QTextCursor, QIcon, QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QMainWindow,
    QFileDialog,
    QMessageBox,
    QInputDialog,
    QApplication,
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QPlainTextEdit,
    QTextEdit,
    QPushButton,
    QLabel,
    QTreeView,
    QHeaderView,
)

ATTACHMENT_FILE_FILTER = ";;".join(
    [
        "Υποστηριζόμενα αρχεία ("
        + " ".join(f"*.{ext}" for ext in sorted(ALLOWED_ATTACHMENT_EXTENSIONS))
        + ")",
        "Αρχεία PDF (*.pdf)",
        "Εικόνες (*.png *.jpg *.jpeg *.gif *.bmp *.tif *.tiff)",
        "Όλα τα αρχεία (*)",
    ]
)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()

        self.ui = Ui_MainWindow()
        self.ui.setupUi(self)
        self.setWindowIcon(QIcon(resource_path("assets/talis.ico")))
        self.setWindowTitle("AF Mailer")
        self.setMinimumSize(1000, 620)

        self.setStyleSheet(APP_STYLE)
        self._imported_html: str | None = None
        # INI file under %APPDATA%\AF Mailer (tests redirect it with QSettings.setPath).
        self._settings = QSettings(QSettings.IniFormat, QSettings.UserScope, "AF Mailer", "AF Mailer")
        self._configure_window()
        self._setup_footer_copyright()

        self.excel_path: str | None = None
        self.excel_row_count: int | None = None
        self.personal_pdf_folder: str | None = None
        self.common_attachments_paths: list[str] = []
        self.thread: QThread | None = None
        self.worker: BulkMailerWorker | None = None
        self.check_thread: QThread | None = None
        self.check_worker: EmailCheckWorker | None = None
        self._wire()
        self._restore_settings()
        self._refresh_mail_provider_ui()
        self._refresh_summary()

        self._log("Ready.")

    def _configure_window(self):
        self._html_preview_button = self.ui.btnViewHtml
        self._text_editor_button = self.ui.btnTextEditor
        self._html_status = self.ui.lblHtmlStatus
        self.ui.btnImportHtml.clicked.connect(self.import_html)
        self._html_preview_button.clicked.connect(self.open_original_html)
        self._text_editor_button.clicked.connect(self.use_text_editor)

        # Size the window to the screen it opens on instead of a fixed size,
        # so nothing is cut off on small laptop screens.
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            available = screen.availableGeometry()
            width = min(max(int(available.width() * 0.9), 1000), available.width())
            height = min(max(int(available.height() * 0.9), 620), available.height())
            self.resize(width, height)
            self.move(
                available.x() + (available.width() - width) // 2,
                available.y() + (available.height() - height) // 2,
            )

    # settings
    def _restore_settings(self):
        s = self._settings
        geometry = s.value("window/geometry")
        if geometry is not None:
            self.restoreGeometry(geometry)
        splitter = s.value("window/splitter")
        if splitter is not None:
            self.ui.workspaceSplitter.restoreState(splitter)

        provider = str(s.value("mail/provider", "outlook"))
        index = self.ui.comboMailProvider.findData(provider)
        if index >= 0:
            self.ui.comboMailProvider.setCurrentIndex(index)
        self.ui.txtGmailUser.setText(str(s.value("gmail/user", "")))
        sender_email = str(s.value("brevo/sender_email", ""))
        if sender_email:
            self.ui.comboBrevoSender.setEditText(sender_email)
        self.ui.txtBrevoSenderName.setText(str(s.value("brevo/sender_name", "")))

        stored_key = secret_store.load_secret("brevo_api_key")
        if stored_key:
            self.ui.txtBrevoApiKey.setText(stored_key)
            self.ui.chkBrevoRememberKey.setChecked(True)
        # Connected after restoring, so only a deliberate uncheck forgets the key.
        self.ui.chkBrevoRememberKey.toggled.connect(self._on_remember_key_toggled)

    def _on_remember_key_toggled(self, checked: bool):
        if not checked and secret_store.delete_secret("brevo_api_key"):
            self._log("[BREVO] Stored API key removed from Windows.")

    def _save_settings(self):
        s = self._settings
        s.setValue("window/geometry", self.saveGeometry())
        s.setValue("window/splitter", self.ui.workspaceSplitter.saveState())
        s.setValue("mail/provider", self._get_mail_provider())
        s.setValue("gmail/user", (self.ui.txtGmailUser.text() or "").strip())
        sender_email, sender_name = self._get_brevo_sender()
        s.setValue("brevo/sender_email", sender_email)
        s.setValue("brevo/sender_name", sender_name)

        api_key = self._get_brevo_api_key()
        if self.ui.chkBrevoRememberKey.isChecked() and api_key:
            secret_store.save_secret("brevo_api_key", api_key)

    def closeEvent(self, event):
        for thread in (self.thread, self.check_thread):
            try:
                running = thread is not None and thread.isRunning()
            except RuntimeError:  # underlying C++ object already deleted
                running = False
            if running:
                answer = QMessageBox.question(
                    self, "Αποστολή σε εξέλιξη",
                    "Η αποστολή δεν έχει ολοκληρωθεί. Θέλεις σίγουρα να κλείσεις την εφαρμογή;",
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
                )
                if answer != QMessageBox.Yes:
                    event.ignore()
                    return
                break
        self._save_settings()
        super().closeEvent(event)

    def import_html(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Εισαγωγή email από HTML", "", "HTML (*.html *.htm)"
        )
        if not path:
            return
        try:
            html = Path(path).read_text(encoding="utf-8-sig")
            if not html.strip():
                raise ValueError("Το αρχείο HTML είναι κενό.")
            prepare_html_email(html)
        except Exception as exc:
            QMessageBox.critical(self, "Εισαγωγή HTML", str(exc))
            return
        if self._get_body_text() or self._imported_html is not None:
            answer = QMessageBox.question(
                self, "Εισαγωγή HTML", "Να αντικατασταθεί το τρέχον σώμα email;",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                return
        self._imported_html = html
        self.ui.lblBody.setHtml(html)
        self.ui.lblBody.setReadOnly(True)
        for name in ("btnBold", "btnItalic", "btnUnderline"):
            getattr(self.ui, name).setEnabled(False)
        self._html_preview_button.show()
        self._text_editor_button.show()
        self._html_status.setText(
            f"HTML: {Path(path).name} — Αποστολή με την αρχική μορφοποίηση. "
            "Η παρακάτω προεπισκόπηση είναι ενδεικτική. "
            "Για την πλήρη εμφάνιση πάτησε «Προβολή αρχικού HTML»."
        )
        self._html_status.show()
        self._log(f"HTML imported: {Path(path).name}")

    def open_original_html(self):
        if self._imported_html is None:
            return
        try:
            with tempfile.NamedTemporaryFile(suffix=".html", delete=False) as preview:
                preview.write(self._imported_html.encode("utf-8"))
                preview_path = preview.name
            if not QDesktopServices.openUrl(QUrl.fromLocalFile(preview_path)):
                raise RuntimeError("Δεν ήταν δυνατό να ανοίξει η προεπισκόπηση HTML.")
        except Exception as exc:
            QMessageBox.critical(self, "Προβολή HTML", str(exc))

    def use_text_editor(self):
        if self._imported_html is None:
            return
        answer = QMessageBox.question(
            self, "Επεξεργασία κειμένου",
            "Η επεξεργασία κειμένου μετατρέπει το αρχικό HTML και μπορεί να αλλάξει "
            "τα χρώματα ή τη διάταξη. Να συνεχίσω;",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        self._imported_html = None
        self.ui.lblBody.setReadOnly(False)
        for name in ("btnBold", "btnItalic", "btnUnderline"):
            getattr(self.ui, name).setEnabled(True)
        self._html_preview_button.hide()
        self._text_editor_button.hide()
        self._html_status.hide()

    def _setup_footer_copyright(self):
        if not hasattr(self.ui, "statusbar"):
            return

        footer = QLabel(
            "Copyright (c) 2026 FOIVOS GEORGIOS AMPATZIS. All rights reserved.",
            self,
        )
        footer.setStyleSheet("color: #35506f; font-size: 10px;")
        self.ui.statusbar.addPermanentWidget(footer, 1)
        self.ui.statusbar.setSizeGripEnabled(False)

    def _refresh_summary(self):
        excel_value = self._filename_only(self.excel_path) if self.excel_path else "—"
        if len(excel_value) > 28:
            excel_value = excel_value[:25] + "…"
        email_column = (self.ui.comboEmailCol.currentText() or "").strip() or "—"
        rows = "—" if self.excel_row_count is None else str(self.excel_row_count)
        provider_label = (self.ui.comboMailProvider.currentText() or "").split(" (")[0] or "—"

        self.ui.lblSummaryExcelValue.setText(excel_value)
        self.ui.lblSummaryExcelValue.setToolTip(self.excel_path or "")
        self.ui.lblSummaryRowsValue.setText(rows)
        self.ui.lblSummaryRecipientsValue.setText(email_column)
        self.ui.lblSummaryProviderValue.setText(provider_label)
        self.ui.lblSummaryAttachmentsValue.setText(str(len(self.common_attachments_paths)))

    def _collect_pdf_patterns(self) -> list[str]:
        patterns: list[str] = []
        if not hasattr(self.ui, "listPdfPatterns"):
            return patterns

        for i in range(self.ui.listPdfPatterns.count()):
            pattern = (self.ui.listPdfPatterns.item(i).text() or "").strip()
            if pattern:
                patterns.append(pattern)
        return patterns

    def _set_action_buttons_enabled(self, enabled: bool):
        for name in ("btnRun", "btnPreview", "btnValidate", "btnCheck", "comboMailProvider", "btnBrevoVerify"):
            if hasattr(self.ui, name):
                getattr(self.ui, name).setEnabled(enabled)

    def _wire(self):
        self.ui.btnBrowseExcel.clicked.connect(self.pick_excel)
        self.ui.comboEmailCol.currentTextChanged.connect(self._refresh_summary)
        self.ui.comboMailProvider.currentIndexChanged.connect(self._refresh_mail_provider_ui)
        self.ui.btnBrevoVerify.clicked.connect(self.verify_brevo)
        # "activated" fires only on a user choice, so a name typed by hand is
        # replaced only when the user picks another sender.
        self.ui.comboBrevoSender.activated.connect(self._on_brevo_sender_selected)

        self.ui.btnAddAttachments.clicked.connect(self.add_common_attachments)
        self.ui.btnClearAttachments.clicked.connect(self.clear_common_attachments)

        self.ui.btnBrowsePdfFolder.clicked.connect(self.pick_personal_pdf_folder)
        self.ui.btnAddPdfPattern.clicked.connect(self.add_pdf_pattern)
        self.ui.btnRemovePdfPattern.clicked.connect(self.remove_pdf_pattern)

        if hasattr(self.ui, "listPlaceholders"):
            self.ui.listPlaceholders.itemDoubleClicked.connect(self.copy_placeholder)

        self.ui.btnValidate.clicked.connect(self.validate_inputs)
        self.ui.btnPreview.clicked.connect(self.preview_first_row)
        self.ui.btnRun.clicked.connect(self.start_run_thread)
        
        if hasattr(self.ui, "btnCheck"):
            self.ui.btnCheck.clicked.connect(self.check_emails_and_pdfs)
            
        if hasattr(self.ui, "btnBold"):
            self.ui.btnBold.setCheckable(True)
            self.ui.btnBold.toggled.connect(self.toggle_bold)

        if hasattr(self.ui, "btnItalic"):
            self.ui.btnItalic.setCheckable(True)
            self.ui.btnItalic.toggled.connect(self.toggle_italic)

        if hasattr(self.ui, "btnUnderline"):
            self.ui.btnUnderline.setCheckable(True)
            self.ui.btnUnderline.toggled.connect(self.toggle_underline)

    def _log(self, msg: str):
        w = self.ui.txtLog
        if hasattr(w, "appendPlainText"):  
            w.appendPlainText(msg)
        else:  
            w.append(msg)
    
    def _merge_format_on_selection(self, fmt: QTextCharFormat):
        editor = self.ui.lblBody
        cursor = editor.textCursor()

        if not cursor.hasSelection():
            cursor.select(QTextCursor.WordUnderCursor)

        cursor.mergeCharFormat(fmt)
        editor.mergeCurrentCharFormat(fmt)


    @staticmethod
    def _filename_only(path: str) -> str:
        return Path(path).name

    @staticmethod
    def _foldername_only(path: str) -> str:
        p = Path(path)
        return p.name if p.name else str(p)

    @staticmethod
    def _safe_filename_part(value: str, fallback: str = "report") -> str:
        cleaned = re.sub(r'[<>:"/\\|?*\n\r\t]+', "_", (value or "").strip())
        cleaned = " ".join(cleaned.split())
        return cleaned[:80] if cleaned else fallback

    def _default_report_path(self, subject: str) -> Path:
        date_part = datetime.now().strftime("%Y-%m-%d %H-%M-%S")
        subject_part = self._safe_filename_part(subject, fallback="no_subject")
        filename = f"{date_part} - {subject_part}.xlsx"
        if self.excel_path:
            return Path(self.excel_path).resolve().parent / filename
        return Path.cwd() / filename

    def _save_send_report(self, rows: list[dict], subject: str) -> str | None:
        if not rows:
            return None
        try:
            import pandas as pd

            report_path = self._default_report_path(subject)
            report_df = pd.DataFrame(rows)
            report_df.to_excel(report_path, index=False)
            return str(report_path)
        except Exception as e:
            self._log(f"[REPORT] Failed to save send report: {e}")
            return None


    def pick_excel(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Επιλογή αρχείου Excel",
            "",
            "Αρχεία Excel (*.xlsx *.xls)",
        )
        if not path:
            return

        self.excel_path = path
        self.ui.txtExcel.setText(self._filename_only(path))
        self._log(f"Excel selected: {self._filename_only(path)}")
        self._refresh_summary()

        self._load_excel_columns_and_placeholders(path)

    def _load_excel_columns_and_placeholders(self, excel_path: str):
        try:
            df = read_recipients(excel_path)
            cols = [str(c) for c in df.columns]
            self.excel_row_count = len(df)
            self._log(f"Rows in Excel: {self.excel_row_count}")

            if hasattr(self.ui, "listPlaceholders"):
                self.ui.listPlaceholders.clear()
                for c in cols:
                    self.ui.listPlaceholders.addItem("{" + c + "}")
                self._log(f"Placeholders loaded: {len(cols)}")

            if hasattr(self.ui, "comboEmailCol"):
                self.ui.comboEmailCol.clear()
                self.ui.comboEmailCol.addItems(cols)

                preferred = ["e-mail", "email", "mail", "e_mail", "e mail", "e-mail address", "E MAIL", "E-MAIL", "EMAIL"]
                guess = None
                for c in cols:
                    if c.strip().lower() in preferred:
                        guess = c
                        break
                if guess:
                    self.ui.comboEmailCol.setCurrentText(guess)
                    self._log(f"Email column auto-selected: {guess}")
                self._refresh_summary()

        except Exception as e:
            self.excel_row_count = None
            self._refresh_summary()
            QMessageBox.critical(self, "Σφάλμα Excel", str(e))
            self._log(f"[ERROR] Excel read failed: {e}")

    def _progress_set(self, pct: int):
        self.ui.progressBar.setValue(max(0, min(100, int(pct))))

    def _get_mode(self) -> str:
        if hasattr(self.ui, "radioDraft") and self.ui.radioDraft.isChecked():
            return "draft"
        return "send"

    def _get_mail_provider(self) -> str:
        data = self.ui.comboMailProvider.currentData()
        return str(data).strip().lower() if data else "outlook"

    def _get_brevo_api_key(self) -> str:
        return clean_api_key(self.ui.txtBrevoApiKey.text() or "")

    def _get_brevo_sender(self) -> tuple[str, str]:
        email = (self.ui.comboBrevoSender.currentText() or "").strip()
        # Entries loaded from Brevo look like "Name <email>"; keep the address only.
        match = re.search(r"<([^<>]+)>\s*$", email)
        if match:
            email = match.group(1).strip()
        name = (self.ui.txtBrevoSenderName.text() or "").strip()
        return email, name

    def _on_brevo_sender_selected(self, index: int):
        data = self.ui.comboBrevoSender.itemData(index)
        if isinstance(data, (tuple, list)) and len(data) == 2:
            self.ui.txtBrevoSenderName.setText(data[1] or "")

    def _set_brevo_status(self, text: str, ok: bool):
        label = self.ui.lblBrevoStatus
        label.setText(text)
        label.setStyleSheet(f"color: {'#1d7a3a' if ok else '#b42318'};")
        label.show()

    def verify_brevo(self):
        api_key = self._get_brevo_api_key()
        if not api_key:
            self._set_brevo_status("Συμπλήρωσε πρώτα το API key.", ok=False)
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            client = BrevoClient(api_key, timeout=20)
            account = client.get_account()
            senders = client.list_senders()
        except BrevoError as exc:
            self._set_brevo_status(str(exc), ok=False)
            self._log(f"[BREVO] Verify failed: {exc}")
            return
        finally:
            QApplication.restoreOverrideCursor()

        current_email, _ = self._get_brevo_sender()
        combo = self.ui.comboBrevoSender
        combo.blockSignals(True)
        combo.clear()
        active = [s for s in senders if s.active]
        for sender in active:
            label = f"{sender.name} <{sender.email}>" if sender.name else sender.email
            combo.addItem(label, (sender.email, sender.name))
        combo.blockSignals(False)

        # Keep the sender chosen earlier if Brevo still lists it; otherwise the first one.
        match = next(
            (i for i, s in enumerate(active) if s.email.lower() == current_email.lower()), None
        ) if current_email else None
        if match is not None:
            combo.setCurrentIndex(match)
            if not self.ui.txtBrevoSenderName.text().strip():
                self._on_brevo_sender_selected(match)
        elif current_email:
            combo.setEditText(current_email)
        elif active:
            combo.setCurrentIndex(0)
            self._on_brevo_sender_selected(0)

        credits_text = describe_email_credits(account)
        credits = f" · {credits_text}" if credits_text else ""
        company = account.get("companyName") or account.get("email") or ""
        self._set_brevo_status(
            f"Συνδέθηκε: {company}{credits} · Επιβεβαιωμένοι αποστολείς: {len(active)}", ok=True
        )
        self._log(f"[BREVO] Verified. senders={len(active)}")

    def _brevo_errors(self) -> list[str]:
        errors = []
        key_problem = api_key_problem(self._get_brevo_api_key())
        if key_problem:
            errors.append(key_problem)
        sender_email, _ = self._get_brevo_sender()
        if not sender_email:
            errors.append("Λείπει το email αποστολέα για το Brevo.")
        elif not is_valid_email(sender_email):
            errors.append("Το email αποστολέα για το Brevo δεν είναι έγκυρο.")
        if html_has_embedded_images(self._get_body_html()):
            errors.append(
                "Το Brevo δεν υποστηρίζει ενσωματωμένες εικόνες στο HTML. "
                "Χρησιμοποίησε εικόνες με διαδικτυακό σύνδεσμο (https://…)."
            )
        return errors

    def _get_gmail_credentials(self) -> tuple[str, str]:
        gmail_user = ""
        gmail_app_password = ""
        if hasattr(self.ui, "txtGmailUser"):
            gmail_user = (self.ui.txtGmailUser.text() or "").strip()
        if hasattr(self.ui, "txtGmailPassword"):
            gmail_app_password = (self.ui.txtGmailPassword.text() or "").strip().replace(" ", "")
        return gmail_user, gmail_app_password

    def _refresh_mail_provider_ui(self):
        provider = self._get_mail_provider()
        self.ui.providerStack.setCurrentIndex({"outlook": 0, "gmail": 1, "brevo": 2}.get(provider, 0))

        drafts_supported = provider == "outlook"
        self.ui.radioDraft.setEnabled(drafts_supported)
        if not drafts_supported and self.ui.radioDraft.isChecked():
            self.ui.radioSend.setChecked(True)
        self.ui.radioDraft.setToolTip("" if drafts_supported else "Τα πρόχειρα υποστηρίζονται μόνο με Outlook.")
        self._refresh_summary()

    def _last_dir(self, key: str) -> str:
        folder = self._settings.value(f"dirs/{key}", "", str) or ""
        return folder if folder and Path(folder).is_dir() else ""

    def _remember_dir(self, key: str, folder: str) -> None:
        self._settings.setValue(f"dirs/{key}", folder)

    def add_common_attachments(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Επιλογή κοινών συνημμένων",
            self._last_dir("attachments"),
            ATTACHMENT_FILE_FILTER,
        )
        if not paths:
            return
        self._remember_dir("attachments", str(Path(paths[0]).parent))

        added = 0
        for p in paths:
            p = str(Path(p).resolve())
            if p not in self.common_attachments_paths:
                self.common_attachments_paths.append(p)
                self.ui.listAttachments.addItem(self._filename_only(p))
                added += 1

        self._log(f"Common attachments: +{added} (total {len(self.common_attachments_paths)})")
        self._refresh_summary()

    def clear_common_attachments(self):
        self.common_attachments_paths.clear()
        self.ui.listAttachments.clear()
        self._log("Common attachments cleared.")
        self._refresh_summary()

    def pick_personal_pdf_folder(self):
        # The native Windows folder picker never shows files, which makes a folder full
        # of PDFs look empty. Qt's own dialog shows the PDFs inside each folder.
        dialog = QFileDialog(self, "Επιλογή φακέλου προσωπικών PDF", self.personal_pdf_folder or self._last_dir("pdf_folder"))
        dialog.setFileMode(QFileDialog.FileMode.Directory)
        dialog.setOption(QFileDialog.Option.DontUseNativeDialog, True)
        dialog.setOption(QFileDialog.Option.ShowDirsOnly, False)
        dialog.setNameFilter("Αρχεία PDF (*.pdf)")
        dialog.setLabelText(QFileDialog.DialogLabel.Accept, "Επιλογή φακέλου")
        dialog.setLabelText(QFileDialog.DialogLabel.Reject, "Άκυρο")
        dialog.resize(820, 520)
        for view in dialog.findChildren(QTreeView):
            view.header().setSectionResizeMode(0, QHeaderView.Stretch)
        if dialog.exec() != QDialog.Accepted or not dialog.selectedFiles():
            return
        folder = dialog.selectedFiles()[0]
        if Path(folder).is_file():
            folder = str(Path(folder).parent)

        self.personal_pdf_folder = str(Path(folder).resolve())
        self._remember_dir("pdf_folder", self.personal_pdf_folder)
        self.ui.txtPdfFolderName.setText(self._foldername_only(self.personal_pdf_folder))
        pdf_count = sum(1 for p in Path(self.personal_pdf_folder).iterdir() if p.suffix.lower() == ".pdf")
        self._log(f"Personal PDF folder: {self._foldername_only(self.personal_pdf_folder)} ({pdf_count} PDF)")
        if pdf_count == 0:
            QMessageBox.warning(
                self,
                "Δεν βρέθηκαν PDF",
                "Ο φάκελος που επιλέξατε δεν περιέχει αρχεία PDF.\n"
                "Επιλέξτε τον φάκελο που περιέχει απευθείας τα προσωπικά PDF.",
            )

    def add_pdf_pattern(self):
        text, ok = QInputDialog.getText(
            self,
            "Νέο μοτίβο PDF",
            "Όνομα αρχείου με πεδία του Excel (π.χ. {ΑΦΜ}.pdf):",
        )
        if not ok:
            return

        pattern = (text or "").strip()
        if not pattern:
            return
        
        if not pattern.lower().endswith(".pdf"):
            pattern += ".pdf"

        self.ui.listPdfPatterns.addItem(pattern)
        self._log(f"Added personal PDF pattern: {pattern}")

    def remove_pdf_pattern(self):
        lw = self.ui.listPdfPatterns
        row = lw.currentRow()
        if row < 0:
            QMessageBox.information(self, "Αφαίρεση μοτίβου", "Διάλεξε ένα μοτίβο από τη λίστα.")
            return

        item = lw.item(row)
        pat = item.text() if item else ""
        lw.takeItem(row)
        self._log(f"Removed personal PDF pattern: {pat}")

    def copy_placeholder(self, item):
        text = item.text().strip()
        QApplication.clipboard().setText(text)
        self._log(f"Copied placeholder: {text}")

    def validate_inputs(self):
        errors = []
        warnings = []

        if not self.excel_path:
            errors.append("Δεν έχει επιλεγεί Excel.")
        else:
            p = Path(self.excel_path)
            if not p.exists():
                errors.append(f"Το Excel δεν βρέθηκε στο δίσκο: {p.name}")

        subject = (self.ui.txtSubject.text() or "").strip()
        if not subject:
            errors.append("Το Θέμα (Subject) είναι κενό.")

        body_widget = self.ui.lblBody
        if hasattr(body_widget, "toPlainText"):
            body = (body_widget.toPlainText() or "").strip()
        else:
            body = ""
        if not body:
            warnings.append("Το κείμενο email (Body) είναι κενό. (Αν θα μπεις μετά με template, αγνόησέ το.)")

        email_col = ""
        if hasattr(self.ui, "comboEmailCol"):
            email_col = (self.ui.comboEmailCol.currentText() or "").strip()
            if not email_col:
                errors.append("Δεν έχει επιλεγεί στήλη Email (Email column).")

        if hasattr(self.ui, "listPlaceholders"):
            if self.ui.listPlaceholders.count() == 0:
                warnings.append("Η λίστα placeholders είναι άδεια. (Επίλεξε Excel για να φορτώσουν οι στήλες.)")

        provider = self._get_mail_provider()
        if provider == "gmail":
            gmail_user, gmail_app_password = self._get_gmail_credentials()
            if not gmail_user:
                errors.append("Λείπει η διεύθυνση Gmail.")
            elif not is_valid_email(gmail_user):
                errors.append("Η διεύθυνση Gmail δεν είναι έγκυρη.")
            if not gmail_app_password:
                errors.append("Λείπει ο κωδικός εφαρμογής Gmail.")
            if self._get_mode() == "draft":
                errors.append("Τα πρόχειρα υποστηρίζονται μόνο με Outlook. Επίλεξε «Άμεση αποστολή».")
        elif provider == "brevo":
            errors.extend(self._brevo_errors())

        patterns_count = 0
        if hasattr(self.ui, "listPdfPatterns"):
            patterns_count = self.ui.listPdfPatterns.count()

        require_personal = False
        if hasattr(self.ui, "chkRequirePersonalPdf"):
            require_personal = bool(self.ui.chkRequirePersonalPdf.isChecked())

        if patterns_count > 0 and not self.personal_pdf_folder:
            errors.append("Έχεις ορίσει personal PDF patterns αλλά δεν έχεις επιλέξει φάκελο personal PDFs.")

        if require_personal:
            if not self.personal_pdf_folder:
                errors.append("Το 'Απαραίτητο προσωπικό PDF' είναι ενεργό, αλλά δεν έχει επιλεγεί φάκελος personal PDFs.")
            if patterns_count == 0:
                errors.append("Το 'Απαραίτητο προσωπικό PDF' είναι ενεργό, αλλά δεν έχεις προσθέσει κανένα pattern.")

        if patterns_count > 0 and hasattr(self.ui, "listPdfPatterns"):
            for i in range(patterns_count):
                pat = (self.ui.listPdfPatterns.item(i).text() or "").strip()
                if not pat.lower().endswith(".pdf"):
                    warnings.append(f"Pattern #{i+1} δεν τελειώνει σε .pdf: {pat}")

        if hasattr(self, "common_attachments_paths"):
            if len(self.common_attachments_paths) == 0:
                warnings.append("Δεν έχεις βάλει attachments (προαιρετικό).")

        if errors:
            msg = "Βρέθηκαν σφάλματα:\n\n- " + "\n- ".join(errors)
            if warnings:
                msg += "\n\nΠροειδοποιήσεις:\n\n- " + "\n- ".join(warnings)

            QMessageBox.critical(self, "Έλεγχος: Σφάλματα", msg)
            self._log("[VALIDATE] FAIL")
            for e in errors:
                self._log(f"[ERR] {e}")
            for w in warnings:
                self._log(f"[WARN] {w}")
            return

        msg = "Όλες οι ρυθμίσεις είναι σωστές.\n"
        if warnings:
            msg += "\nΠροειδοποιήσεις:\n\n- " + "\n- ".join(warnings)

        QMessageBox.information(self, "Έλεγχος: OK", msg)
        self._log("[VALIDATE] OK")
        for w in warnings:
            self._log(f"[WARN] {w}")

    def _get_body_text(self) -> str:
        w = self.ui.lblBody
        if hasattr(w, "toPlainText"):
            return (w.toPlainText() or "").strip()
        return ""
    
    def _get_body_html(self) -> str:
        if self._imported_html is not None:
            return self._imported_html
        w = self.ui.lblBody
        if hasattr(w, "toHtml"):
            return (w.toHtml() or "").strip()
        return ""

    def _show_preview_dialog(self, title: str, text: str):
        dlg = QDialog(self)
        dlg.setWindowTitle(title)
        dlg.resize(900, 700)

        layout = QVBoxLayout(dlg)

        box = QPlainTextEdit(dlg)
        box.setReadOnly(True)
        box.setPlainText(text)
        layout.addWidget(box)

        btn = QPushButton("Κλείσιμο", dlg)
        btn.clicked.connect(dlg.accept)
        layout.addWidget(btn)

        dlg.exec()

    def _show_email_preview_dialog(self, title: str, info_text: str, body_html: str):
        dlg = QDialog(self)
        dlg.setWindowTitle(title)
        dlg.resize(960, 760)

        layout = QVBoxLayout(dlg)

        info_box = QPlainTextEdit(dlg)
        info_box.setReadOnly(True)
        info_box.setPlainText(info_text)
        info_box.setMaximumHeight(280)
        layout.addWidget(info_box)

        html_box = QTextEdit(dlg)
        html_box.setReadOnly(True)
        html_box.setHtml(body_html or "")
        layout.addWidget(html_box)

        buttons = QHBoxLayout()
        close_btn = QPushButton("Κλείσιμο", dlg)
        close_btn.clicked.connect(dlg.accept)
        buttons.addStretch()
        buttons.addWidget(close_btn)
        layout.addLayout(buttons)

        dlg.exec()
        
    def preview_first_row(self):
        if not self.excel_path:
            QMessageBox.critical(self, "Προεπισκόπηση", "Δεν έχει επιλεγεί Excel.")
            return

        email_col = (self.ui.comboEmailCol.currentText() or "").strip()
        if not email_col:
            QMessageBox.critical(self, "Προεπισκόπηση", "Δεν έχει επιλεγεί στήλη Email.")
            return

        try:
            df = read_recipients(self.excel_path, nrows=1)
            if df.empty:
                QMessageBox.critical(self, "Προεπισκόπηση", "Το Excel δεν έχει γραμμές.")
                return
            row = df.iloc[0].to_dict()
        except Exception as e:
            QMessageBox.critical(self, "Προεπισκόπηση", str(e))
            return

        mapping = normalize_mapping(row)

        subject_tpl = (self.ui.txtSubject.text() or "").strip()
        subject = safe_format(subject_tpl, mapping)

        body_tpl = self._get_body_html()
        body_html = safe_format(body_tpl, mapping)

        email = (mapping.get(email_col, "") or "").strip()

        common_names = [Path(p).name for p in getattr(self, "common_attachments_paths", [])]

        patterns = []
        if hasattr(self.ui, "listPdfPatterns"):
            for i in range(self.ui.listPdfPatterns.count()):
                pat = (self.ui.listPdfPatterns.item(i).text() or "").strip()
                if pat:
                    patterns.append(pat)

        folder_name = self._foldername_only(self.personal_pdf_folder) if self.personal_pdf_folder else "-"
        found, missing, expected = [], [], []

        if patterns:
            for pat in patterns:
                fname = safe_format(pat, mapping).strip()

                fname = " ".join(fname.split())

                if fname and not fname.lower().endswith(".pdf"):
                    fname += ".pdf"

                if not fname:
                    continue

                expected.append(fname)

                if self.personal_pdf_folder:
                    fullpath = str(Path(self.personal_pdf_folder) / fname)
                    if os.path.exists(fullpath):
                        found.append(fname)
                    else:
                        missing.append(fname)

        preview_text = []
        preview_text.append(f"Email (στήλη '{email_col}'):\n{email or '-'}")
        preview_text.append("\n" + "=" * 60 + "\n")
        preview_text.append("Subject:\n" + (subject or "-"))
        preview_text.append("\n" + "=" * 60 + "\n")
        preview_text.append("Body:\\n[HTML preview shown below]")
        preview_text.append("\n" + "=" * 60 + "\n")
        preview_text.append("Common attachments:\n" + ("\n".join(f"• {n}" for n in common_names) if common_names else "-"))
        preview_text.append("\n" + "=" * 60 + "\n")
        preview_text.append(f"Personal PDF folder: {folder_name}")

        if not patterns:
            preview_text.append("Personal PDFs patterns: -")
        else:
            if not self.personal_pdf_folder:
                preview_text.append("⚠️ Δεν έχει επιλεγεί φάκελος personal PDFs, οπότε δεν μπορεί να γίνει έλεγχος FOUND/MISSING.")
                preview_text.append("Αναμενόμενα filenames:\n" + "\n".join(f"• {n}" for n in expected))
            else:
                preview_text.append("FOUND:\n" + ("\n".join(f"✅ {n}" for n in found) if found else "-"))
                preview_text.append("MISSING:\n" + ("\n".join(f"❌ {n}" for n in missing) if missing else "-"))

        final_text = "\n".join(preview_text)

        self._log("[PREVIEW] OK (1st row)")
        self._show_email_preview_dialog("Προεπισκόπηση (1η γραμμή)", final_text, body_html)
    
    def toggle_bold(self, checked: bool):
        fmt = QTextCharFormat()
        fmt.setFontWeight(QFont.Bold if checked else QFont.Normal)
        self._merge_format_on_selection(fmt)

    def toggle_italic(self, checked: bool):
        fmt = QTextCharFormat()
        fmt.setFontItalic(checked)
        self._merge_format_on_selection(fmt)

    def toggle_underline(self, checked: bool):
        fmt = QTextCharFormat()
        fmt.setFontUnderline(checked)
        self._merge_format_on_selection(fmt)

    def check_emails_and_pdfs(self):
        if not self.excel_path:
            QMessageBox.critical(self, "Δοκιμή", "Δεν έχει επιλεγεί Excel.")
            return

        email_col = (self.ui.comboEmailCol.currentText() or "").strip()
        if not email_col:
            QMessageBox.critical(self, "Δοκιμή", "Δεν έχει επιλεγεί στήλη Email.")
            return

        dns_choice = QMessageBox.question(
            self,
            "Δοκιμή",
            "Να ελεγχθεί και αν υπάρχουν τα domains των emails; (πιο αργό, πιο ακριβές)",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        check_domain = dns_choice == QMessageBox.StandardButton.Yes

        self._set_action_buttons_enabled(False)
        self._progress_set(0)
        self.ui.sideTabs.setCurrentWidget(self.ui.grpRun)
        self._log("[CHECK] Thread starting...")

        self.check_thread = QThread(self)
        self.check_worker = EmailCheckWorker(
            excel_path=self.excel_path,
            email_col=email_col,
            personal_folder=self.personal_pdf_folder,
            patterns=self._collect_pdf_patterns(),
            check_domain=check_domain,
        )
        self.check_worker.moveToThread(self.check_thread)

        self.check_thread.started.connect(self.check_worker.run)
        self.check_worker.progress.connect(self._progress_set)
        self.check_worker.log.connect(self._log)
        self.check_worker.finished.connect(self._on_check_finished)
        self.check_worker.failed.connect(self._on_check_failed)

        self.check_worker.finished.connect(self.check_thread.quit)
        self.check_worker.failed.connect(self.check_thread.quit)
        self.check_thread.finished.connect(self.check_worker.deleteLater)
        self.check_thread.finished.connect(self.check_thread.deleteLater)

        self.check_thread.start()

    def _on_check_finished(self, results: dict):
        self._set_action_buttons_enabled(True)
        self._progress_set(100)

        result_text = results.get("text", "")
        dns_lookups = results.get("dns_lookups", 0)
        self._log(f"[CHECK] Completed. dns_lookups={dns_lookups}")
        self._log(result_text)
        self._show_preview_dialog("Αποτελέσματα δοκιμής", result_text)

    def _on_check_failed(self, err: str):
        self._set_action_buttons_enabled(True)
        self._log(f"[CHECK ERROR] {err}")
        QMessageBox.critical(self, "Η δοκιμή απέτυχε", err)
    def start_run_thread(self):
        if not self.excel_path:
            QMessageBox.critical(self, "Αποστολή", "Δεν έχει επιλεγεί Excel.")
            return

        email_col = (self.ui.comboEmailCol.currentText() or "").strip()
        if not email_col:
            QMessageBox.critical(self, "Αποστολή", "Δεν έχει επιλεγεί στήλη Email.")
            return

        subject_tpl = (self.ui.txtSubject.text() or "").strip()
        if not subject_tpl:
            QMessageBox.critical(self, "Αποστολή", "Το θέμα είναι κενό.")
            return

        body_tpl = self._get_body_html()

        mode = self._get_mode()  
        provider = self._get_mail_provider()
        gmail_user = ""
        gmail_app_password = ""
        if provider == "gmail":
            gmail_user, gmail_app_password = self._get_gmail_credentials()
            if not gmail_user:
                QMessageBox.critical(self, "Αποστολή", "Λείπει η διεύθυνση Gmail.")
                return
            if not is_valid_email(gmail_user):
                QMessageBox.critical(self, "Αποστολή", "Η διεύθυνση Gmail δεν είναι έγκυρη.")
                return
            if not gmail_app_password:
                QMessageBox.critical(self, "Αποστολή", "Λείπει ο κωδικός εφαρμογής Gmail.")
                return
            if mode == "draft":
                QMessageBox.critical(self, "Αποστολή", "Τα πρόχειρα υποστηρίζονται μόνο με Outlook. Επίλεξε «Άμεση αποστολή».")
                return
        brevo_api_key = ""
        brevo_sender_email = ""
        brevo_sender_name = ""
        if provider == "brevo":
            brevo_errors = self._brevo_errors()
            if brevo_errors:
                QMessageBox.critical(self, "Αποστολή", "\n".join(brevo_errors))
                return
            brevo_api_key = self._get_brevo_api_key()
            brevo_sender_email, brevo_sender_name = self._get_brevo_sender()

        require_personal = bool(self.ui.chkRequirePersonalPdf.isChecked()) if hasattr(self.ui, "chkRequirePersonalPdf") else False
        patterns = self._collect_pdf_patterns()

        if patterns and not self.personal_pdf_folder:
            QMessageBox.critical(self, "Αποστολή", "Έχεις μοτίβα προσωπικών PDF αλλά δεν έχεις επιλέξει φάκελο.")
            return
        if require_personal and (not self.personal_pdf_folder or not patterns):
            QMessageBox.critical(self, "Αποστολή", "Το «Υποχρεωτικό προσωπικό PDF» είναι ενεργό, αλλά λείπει φάκελος ή μοτίβα.")
            return

        common_paths = list(getattr(self, "common_attachments_paths", []))

        provider_label = {"gmail": "Gmail", "brevo": "Brevo"}.get(provider, "Outlook")
        mode_label = "Αποθήκευση ως πρόχειρα" if mode == "draft" else "Άμεση αποστολή"
        rows_label = f"{self.excel_row_count}" if self.excel_row_count is not None else "όλες τις"
        sender_line = f"\nΑποστολέας: {brevo_sender_email}" if provider == "brevo" else ""
        confirm = QMessageBox.question(
            self, "Επιβεβαίωση αποστολής",
            f"Αποστολή μέσω: {provider_label}{sender_line}\nΤρόπος: {mode_label}\n"
            f"Γραμμές Excel: {rows_label}\n\nΝα ξεκινήσει;",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if confirm != QMessageBox.Yes:
            return
        self.ui.sideTabs.setCurrentWidget(self.ui.grpRun)

        self._set_action_buttons_enabled(False)
        self._progress_set(0)
        self._log(f"[THREAD] Starting... provider={provider}")

        self.thread = QThread(self)
        self.worker = BulkMailerWorker(
            excel_path=self.excel_path,
            email_col=email_col,
            subject_tpl=subject_tpl,
            body_tpl=body_tpl,
            mode=mode,
            common_paths=common_paths,
            personal_folder=self.personal_pdf_folder,
            patterns=patterns,
            require_personal=require_personal,
            mail_provider=provider,
            gmail_user=gmail_user,
            gmail_app_password=gmail_app_password,
            brevo_api_key=brevo_api_key,
            brevo_sender_email=brevo_sender_email,
            brevo_sender_name=brevo_sender_name,
        )
        self.worker.moveToThread(self.thread)

        self.thread.started.connect(self.worker.run)
        self.worker.progress.connect(self._progress_set)
        self.worker.log.connect(self._log)
        self.worker.finished.connect(self._on_run_finished)
        self.worker.failed.connect(self._on_run_failed)

        self.worker.finished.connect(self.thread.quit)
        self.worker.failed.connect(self.thread.quit)
        self.thread.finished.connect(self.worker.deleteLater)
        self.thread.finished.connect(self.thread.deleteLater)

        self.thread.start()

    def _on_run_finished(self, results: dict):
        self._set_action_buttons_enabled(True)

        ok = results.get("ok", 0)
        skipped = results.get("skipped", 0)
        miss = results.get("missing_personal", 0)
        mode = results.get("mode", "draft")
        provider = results.get("provider", "outlook")
        rows = results.get("rows", [])
        subject_for_report = results.get("subject_tpl", (self.ui.txtSubject.text() or "").strip())
        report_path = self._save_send_report(rows, subject_for_report)

        QMessageBox.information(
            self,
            "Η αποστολή ολοκληρώθηκε",
            (
                f"Μέσω: {provider} · {'Πρόχειρα' if mode == 'draft' else 'Άμεση αποστολή'}\n\n"
                f"Επιτυχίες: {ok}\n"
                f"Παραλείψεις / σφάλματα: {skipped}\n"
                f"Χωρίς υποχρεωτικό PDF: {miss}\n\n"
                f"Αναφορά: {report_path or 'δεν αποθηκεύτηκε'}"
            ),
        )
        if report_path:
            self._log(f"[REPORT] Send report saved: {report_path}")

    def _on_run_failed(self, err: str):
        self._set_action_buttons_enabled(True)

        self._log(f"[THREAD ERROR] {err}")
        QMessageBox.critical(self, "Η αποστολή απέτυχε", err)

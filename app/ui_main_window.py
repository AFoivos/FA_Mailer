from __future__ import annotations

"""
AF Mailer
Copyright (c) 2026 Φοίβος Γεώργιος Αμπατζής

All rights reserved.
Unauthorized copying, modification or distribution is prohibited.

Main window layout.

Layout (designed to fit 1024x640 and scale up):
    ┌ top bar: app title · summary chips ───────────────────────────────┐
    │ setup (scrollable) │ composer (subject + editor) │ tabs: fields/log │
    └ action bar: validate · preview · dry run · progress · mode · send ┘
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStatusBar,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)


def _label(text: str, parent: QWidget, name: str = "FieldLabel", wrap: bool = False) -> QLabel:
    lbl = QLabel(text, parent)
    lbl.setObjectName(name)
    lbl.setWordWrap(wrap)
    return lbl


def _button(text: str, parent: QWidget, name: str, variant: str | None = None) -> QPushButton:
    btn = QPushButton(text, parent)
    btn.setObjectName(name)
    btn.setCursor(Qt.PointingHandCursor)
    if variant:
        btn.setProperty("variant", variant)
    return btn


class PageSwitcher(QWidget):
    """Shows one child page at a time; unlike QStackedWidget it takes the
    height of the visible page only, so short pages leave no empty gap."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._pages: list[QWidget] = []
        self._current = -1

    def addWidget(self, page: QWidget):
        self._pages.append(page)
        self._layout.addWidget(page)
        if self._current < 0:
            self.setCurrentIndex(0)
        else:
            page.hide()

    def count(self) -> int:
        return len(self._pages)

    def currentIndex(self) -> int:
        return self._current

    def setCurrentIndex(self, index: int):
        if not 0 <= index < len(self._pages):
            return
        self._current = index
        for i, page in enumerate(self._pages):
            page.setVisible(i == index)


def _card(parent: QWidget, title: str) -> tuple[QFrame, QVBoxLayout]:
    card = QFrame(parent)
    card.setObjectName("Card")
    layout = QVBoxLayout(card)
    layout.setContentsMargins(14, 12, 14, 14)
    layout.setSpacing(6)
    layout.addWidget(_label(title, card, "CardTitle"))
    return card, layout


class Ui_MainWindow(object):
    def setupUi(self, MainWindow: QMainWindow):
        if not MainWindow.objectName():
            MainWindow.setObjectName("MainWindow")
        MainWindow.setWindowTitle("AF Mailer")

        self.centralwidget = QWidget(MainWindow)
        self.centralwidget.setObjectName("centralwidget")
        root = QVBoxLayout(self.centralwidget)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._build_top_bar())

        self.workspaceSplitter = QSplitter(Qt.Horizontal, self.centralwidget)
        self.workspaceSplitter.setObjectName("workspaceSplitter")
        self.workspaceSplitter.setChildrenCollapsible(False)
        self.workspaceSplitter.setHandleWidth(8)
        self.workspaceSplitter.addWidget(self._build_setup_panel())
        self.workspaceSplitter.addWidget(self._build_composer())
        self.workspaceSplitter.addWidget(self._build_side_tabs())
        self.workspaceSplitter.setStretchFactor(0, 0)
        self.workspaceSplitter.setStretchFactor(1, 1)
        self.workspaceSplitter.setStretchFactor(2, 0)
        self.workspaceSplitter.setSizes([360, 700, 300])

        body = QWidget(self.centralwidget)
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(12, 12, 12, 12)
        body_layout.addWidget(self.workspaceSplitter)
        root.addWidget(body, 1)

        root.addWidget(self._build_action_bar())

        MainWindow.setCentralWidget(self.centralwidget)

        self.statusbar = QStatusBar(MainWindow)
        self.statusbar.setObjectName("statusbar")
        MainWindow.setStatusBar(self.statusbar)

    # ------------------------------------------------------------------ top bar
    def _build_top_bar(self) -> QFrame:
        bar = QFrame(self.centralwidget)
        bar.setObjectName("TopBar")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(18, 10, 18, 10)
        layout.setSpacing(18)

        title_box = QVBoxLayout()
        title_box.setSpacing(0)
        title_box.addWidget(_label("AF Mailer", bar, "AppTitle"))
        title_box.addWidget(_label("Μαζική αποστολή με προσωπικά συνημμένα", bar, "AppSubtitle"))
        layout.addLayout(title_box)
        layout.addStretch(1)

        def chip(caption: str, initial: str) -> QLabel:
            frame = QFrame(bar)
            frame.setObjectName("Chip")
            chip_layout = QVBoxLayout(frame)
            chip_layout.setContentsMargins(12, 4, 12, 4)
            chip_layout.setSpacing(0)
            chip_layout.addWidget(_label(caption, frame, "ChipLabel"))
            value = _label(initial, frame, "ChipValue")
            chip_layout.addWidget(value)
            layout.addWidget(frame)
            return value

        self.lblSummaryExcelValue = chip("Excel", "—")
        self.lblSummaryRowsValue = chip("Γραμμές", "—")
        self.lblSummaryRecipientsValue = chip("Στήλη email", "—")
        self.lblSummaryProviderValue = chip("Αποστολή μέσω", "Outlook")
        self.lblSummaryAttachmentsValue = chip("Κοινά συνημμένα", "0")
        return bar

    # ------------------------------------------------------------- setup panel
    def _build_setup_panel(self) -> QScrollArea:
        scroll = QScrollArea(self.centralwidget)
        scroll.setObjectName("SetupScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setMinimumWidth(310)

        content = QWidget()
        content.setObjectName("SetupContent")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 6, 0)
        layout.setSpacing(10)

        layout.addWidget(self._build_recipients_card(content))
        layout.addWidget(self._build_sender_card(content))
        layout.addWidget(self._build_personal_pdf_card(content))
        layout.addWidget(self._build_shared_attachments_card(content))
        layout.addStretch(1)

        scroll.setWidget(content)
        self.setupScroll = scroll
        return scroll

    def _build_recipients_card(self, parent: QWidget) -> QFrame:
        card, layout = _card(parent, "1 · Παραλήπτες")

        layout.addWidget(_label("Αρχείο Excel", card))
        row = QHBoxLayout()
        row.setSpacing(6)
        self.txtExcel = QLineEdit(card)
        self.txtExcel.setObjectName("txtExcel")
        self.txtExcel.setReadOnly(True)
        self.txtExcel.setPlaceholderText("Δεν έχει επιλεγεί αρχείο")
        row.addWidget(self.txtExcel, 1)
        self.btnBrowseExcel = _button("Επιλογή…", card, "btnBrowseExcel")
        row.addWidget(self.btnBrowseExcel)
        layout.addLayout(row)

        layout.addWidget(_label("Στήλη email", card))
        self.comboEmailCol = QComboBox(card)
        self.comboEmailCol.setObjectName("comboEmailCol")
        layout.addWidget(self.comboEmailCol)
        return card

    def _build_sender_card(self, parent: QWidget) -> QFrame:
        card, layout = _card(parent, "2 · Αποστολέας")

        layout.addWidget(_label("Αποστολή μέσω", card))
        self.comboMailProvider = QComboBox(card)
        self.comboMailProvider.setObjectName("comboMailProvider")
        self.comboMailProvider.addItem("Outlook (εφαρμογή υπολογιστή)", "outlook")
        self.comboMailProvider.addItem("Gmail (SMTP)", "gmail")
        self.comboMailProvider.addItem("Brevo (API)", "brevo")
        layout.addWidget(self.comboMailProvider)

        self.providerStack = PageSwitcher(card)
        self.providerStack.setObjectName("providerStack")

        # Outlook page
        outlook_page = QWidget()
        outlook_layout = QVBoxLayout(outlook_page)
        outlook_layout.setContentsMargins(0, 4, 0, 0)
        outlook_layout.addWidget(_label(
            "Χρησιμοποιείται ο προεπιλεγμένος λογαριασμός του Outlook σε αυτόν τον υπολογιστή. "
            "Υποστηρίζει και αποθήκευση ως πρόχειρα.",
            outlook_page, "HelperLabel", wrap=True,
        ))
        self.providerStack.addWidget(outlook_page)

        # Gmail page
        gmail_page = QWidget()
        gmail_layout = QVBoxLayout(gmail_page)
        gmail_layout.setContentsMargins(0, 4, 0, 0)
        gmail_layout.setSpacing(6)
        self.lblGmailUser = _label("Διεύθυνση Gmail", gmail_page)
        gmail_layout.addWidget(self.lblGmailUser)
        self.txtGmailUser = QLineEdit(gmail_page)
        self.txtGmailUser.setObjectName("txtGmailUser")
        self.txtGmailUser.setPlaceholderText("name@gmail.com")
        gmail_layout.addWidget(self.txtGmailUser)
        self.lblGmailPassword = _label("Κωδικός εφαρμογής (App password)", gmail_page)
        gmail_layout.addWidget(self.lblGmailPassword)
        self.txtGmailPassword = QLineEdit(gmail_page)
        self.txtGmailPassword.setObjectName("txtGmailPassword")
        self.txtGmailPassword.setEchoMode(QLineEdit.EchoMode.Password)
        self.txtGmailPassword.setPlaceholderText("16 χαρακτήρες")
        gmail_layout.addWidget(self.txtGmailPassword)
        self.lblGmailHint = _label(
            "Χρησιμοποίησε κωδικό εφαρμογής Google, όχι τον κανονικό κωδικό σου.",
            gmail_page, "HelperLabel", wrap=True,
        )
        gmail_layout.addWidget(self.lblGmailHint)
        self.providerStack.addWidget(gmail_page)

        # Brevo page
        brevo_page = QWidget()
        brevo_layout = QVBoxLayout(brevo_page)
        brevo_layout.setContentsMargins(0, 4, 0, 0)
        brevo_layout.setSpacing(6)
        brevo_layout.addWidget(_label("API key", brevo_page))
        key_row = QHBoxLayout()
        key_row.setSpacing(6)
        self.txtBrevoApiKey = QLineEdit(brevo_page)
        self.txtBrevoApiKey.setObjectName("txtBrevoApiKey")
        self.txtBrevoApiKey.setEchoMode(QLineEdit.EchoMode.Password)
        self.txtBrevoApiKey.setPlaceholderText("xkeysib-…")
        key_row.addWidget(self.txtBrevoApiKey, 1)
        self.btnBrevoVerify = _button("Έλεγχος", brevo_page, "btnBrevoVerify")
        key_row.addWidget(self.btnBrevoVerify)
        brevo_layout.addLayout(key_row)
        self.chkBrevoRememberKey = QCheckBox("Απομνημόνευση κλειδιού", brevo_page)
        self.chkBrevoRememberKey.setToolTip(
            "Το κλειδί αποθηκεύεται κρυπτογραφημένο στη Διαχείριση διαπιστευτηρίων των Windows."
        )
        self.chkBrevoRememberKey.setObjectName("chkBrevoRememberKey")
        brevo_layout.addWidget(self.chkBrevoRememberKey)
        self.lblBrevoStatus = _label("", brevo_page, "HelperLabel", wrap=True)
        self.lblBrevoStatus.hide()
        brevo_layout.addWidget(self.lblBrevoStatus)

        brevo_layout.addWidget(_label("Email αποστολέα", brevo_page))
        self.comboBrevoSender = QComboBox(brevo_page)
        self.comboBrevoSender.setObjectName("comboBrevoSender")
        self.comboBrevoSender.setEditable(True)
        self.comboBrevoSender.lineEdit().setPlaceholderText("επιβεβαιωμένος αποστολέας στο Brevo")
        brevo_layout.addWidget(self.comboBrevoSender)
        brevo_layout.addWidget(_label("Όνομα αποστολέα", brevo_page))
        self.txtBrevoSenderName = QLineEdit(brevo_page)
        self.txtBrevoSenderName.setObjectName("txtBrevoSenderName")
        self.txtBrevoSenderName.setPlaceholderText("π.χ. Λογιστήριο")
        self.txtBrevoSenderName.setMaxLength(70)
        brevo_layout.addWidget(self.txtBrevoSenderName)
        brevo_layout.addWidget(_label(
            "Οι εικόνες στο HTML πρέπει να είναι διαδικτυακοί σύνδεσμοι (https://…). "
            "Τα ονόματα συνημμένων αποστέλλονται με λατινικούς χαρακτήρες.",
            brevo_page, "HelperLabel", wrap=True,
        ))
        self.providerStack.addWidget(brevo_page)

        layout.addWidget(self.providerStack)
        return card

    def _build_personal_pdf_card(self, parent: QWidget) -> QFrame:
        card, layout = _card(parent, "3 · Προσωπικά PDF")
        self.grpPersonalPdf = card

        layout.addWidget(_label(
            "Κάθε παραλήπτης παίρνει το δικό του αρχείο, με βάση τις τιμές της γραμμής του.",
            card, "HelperLabel", wrap=True,
        ))
        layout.addWidget(_label("Φάκελος PDF", card))
        row = QHBoxLayout()
        row.setSpacing(6)
        self.txtPdfFolderName = QLineEdit(card)
        self.txtPdfFolderName.setObjectName("txtPdfFolderName")
        self.txtPdfFolderName.setReadOnly(True)
        self.txtPdfFolderName.setPlaceholderText("Δεν έχει επιλεγεί φάκελος")
        row.addWidget(self.txtPdfFolderName, 1)
        self.btnBrowsePdfFolder = _button("Επιλογή…", card, "btnBrowsePdfFolder")
        row.addWidget(self.btnBrowsePdfFolder)
        layout.addLayout(row)

        layout.addWidget(_label("Μοτίβα ονόματος αρχείου", card))
        self.listPdfPatterns = QListWidget(card)
        self.listPdfPatterns.setObjectName("listPdfPatterns")
        self.listPdfPatterns.setMinimumHeight(64)
        self.listPdfPatterns.setMaximumHeight(110)
        layout.addWidget(self.listPdfPatterns)

        buttons = QHBoxLayout()
        buttons.setSpacing(6)
        self.btnAddPdfPattern = _button("Προσθήκη", card, "btnAddPdfPattern")
        buttons.addWidget(self.btnAddPdfPattern)
        self.btnRemovePdfPattern = _button("Αφαίρεση", card, "btnRemovePdfPattern")
        buttons.addWidget(self.btnRemovePdfPattern)
        buttons.addStretch(1)
        layout.addLayout(buttons)

        self.chkRequirePersonalPdf = QCheckBox("Υποχρεωτικό προσωπικό PDF", card)
        self.chkRequirePersonalPdf.setToolTip(
            "Αν λείπει το προσωπικό PDF ενός παραλήπτη, το email του δεν αποστέλλεται."
        )
        self.chkRequirePersonalPdf.setObjectName("chkRequirePersonalPdf")
        layout.addWidget(self.chkRequirePersonalPdf)
        return card

    def _build_shared_attachments_card(self, parent: QWidget) -> QFrame:
        card, layout = _card(parent, "4 · Κοινά συνημμένα")
        self.attachmentsCard = card

        layout.addWidget(_label("Αρχεία που πηγαίνουν σε όλους τους παραλήπτες.", card, "HelperLabel", wrap=True))
        self.listAttachments = QListWidget(card)
        self.listAttachments.setObjectName("listAttachments")
        self.listAttachments.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.listAttachments.setMinimumHeight(56)
        self.listAttachments.setMaximumHeight(110)
        layout.addWidget(self.listAttachments)

        buttons = QHBoxLayout()
        buttons.setSpacing(6)
        self.btnAddAttachments = _button("Προσθήκη αρχείων", card, "btnAddAttachments")
        buttons.addWidget(self.btnAddAttachments)
        self.btnClearAttachments = _button("Καθαρισμός", card, "btnClearAttachments")
        buttons.addWidget(self.btnClearAttachments)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        return card

    # ---------------------------------------------------------------- composer
    def _build_composer(self) -> QFrame:
        card = QFrame(self.centralwidget)
        card.setObjectName("Card")
        card.setMinimumWidth(380)
        self.composeCard = card
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 12, 14, 14)
        layout.setSpacing(8)

        layout.addWidget(_label("Μήνυμα", card, "CardTitle"))

        layout.addWidget(_label("Θέμα", card))
        self.txtSubject = QLineEdit(card)
        self.txtSubject.setObjectName("txtSubject")
        self.txtSubject.setPlaceholderText("π.χ. Βεβαίωση αποδοχών {ΕΠΩΝΥΜΟ}")
        layout.addWidget(self.txtSubject)

        self.editorCard = QFrame(card)
        self.editorCard.setObjectName("EditorCard")
        editor_layout = QVBoxLayout(self.editorCard)
        editor_layout.setContentsMargins(0, 0, 0, 0)
        editor_layout.setSpacing(0)

        toolbar_frame = QFrame(self.editorCard)
        toolbar_frame.setObjectName("EditorToolbar")
        toolbar = QHBoxLayout(toolbar_frame)
        toolbar.setContentsMargins(6, 4, 6, 4)
        toolbar.setSpacing(4)

        self.btnBold = _button("B", toolbar_frame, "btnBold", "tool")
        self.btnItalic = _button("I", toolbar_frame, "btnItalic", "tool")
        self.btnUnderline = _button("U", toolbar_frame, "btnUnderline", "tool")
        for btn, tip in ((self.btnBold, "Έντονα"), (self.btnItalic, "Πλάγια"), (self.btnUnderline, "Υπογράμμιση")):
            btn.setCheckable(True)
            btn.setToolTip(tip)
            toolbar.addWidget(btn)
        bold_font = self.btnBold.font()
        bold_font.setBold(True)
        self.btnBold.setFont(bold_font)
        italic_font = self.btnItalic.font()
        italic_font.setItalic(True)
        self.btnItalic.setFont(italic_font)
        underline_font = self.btnUnderline.font()
        underline_font.setUnderline(True)
        self.btnUnderline.setFont(underline_font)

        separator = QFrame(toolbar_frame)
        separator.setObjectName("ToolbarSeparator")
        separator.setFixedWidth(1)
        toolbar.addWidget(separator)

        self.btnImportHtml = _button("Εισαγωγή HTML…", toolbar_frame, "btnImportHtml", "tool")
        toolbar.addWidget(self.btnImportHtml)
        self.btnViewHtml = _button("Προβολή αρχικού HTML", toolbar_frame, "btnViewHtml", "tool")
        self.btnViewHtml.hide()
        toolbar.addWidget(self.btnViewHtml)
        self.btnTextEditor = _button("Επεξεργασία κειμένου", toolbar_frame, "btnTextEditor", "tool")
        self.btnTextEditor.hide()
        toolbar.addWidget(self.btnTextEditor)
        toolbar.addStretch(1)
        editor_layout.addWidget(toolbar_frame)

        self.lblHtmlStatus = _label("", self.editorCard, "HtmlStatus", wrap=True)
        self.lblHtmlStatus.hide()
        editor_layout.addWidget(self.lblHtmlStatus)

        self.lblBody = QTextEdit(self.editorCard)
        self.lblBody.setObjectName("lblBody")
        self.lblBody.setPlaceholderText("Γράψε εδώ το κείμενο του email. Χρησιμοποίησε πεδία όπως {ΟΝΟΜΑ}.")
        self.lblBody.setFrameShape(QFrame.NoFrame)
        editor_layout.addWidget(self.lblBody, 1)

        layout.addWidget(self.editorCard, 1)
        return card

    # --------------------------------------------------------------- side tabs
    def _build_side_tabs(self) -> QTabWidget:
        tabs = QTabWidget(self.centralwidget)
        tabs.setObjectName("SideTabs")
        tabs.setMinimumWidth(240)

        fields = QWidget()
        fields_layout = QVBoxLayout(fields)
        fields_layout.setContentsMargins(10, 10, 10, 10)
        fields_layout.setSpacing(6)
        self.lblPhHint = _label(
            "Οι στήλες του Excel. Διπλό κλικ για αντιγραφή και επικόλλησε στο θέμα, στο κείμενο ή στα μοτίβα PDF.",
            fields, "HelperLabel", wrap=True,
        )
        fields_layout.addWidget(self.lblPhHint)
        self.listPlaceholders = QListWidget(fields)
        self.listPlaceholders.setObjectName("listPlaceholders")
        self.listPlaceholders.setSelectionMode(QAbstractItemView.SingleSelection)
        fields_layout.addWidget(self.listPlaceholders, 1)
        self.grpPlaceholders = fields
        tabs.addTab(fields, "Πεδία")

        log = QWidget()
        log_layout = QVBoxLayout(log)
        log_layout.setContentsMargins(10, 10, 10, 10)
        log_layout.setSpacing(6)
        self.txtLog = QPlainTextEdit(log)
        self.txtLog.setObjectName("txtLog")
        self.txtLog.setReadOnly(True)
        self.txtLog.setPlaceholderText("Η καταγραφή της αποστολής εμφανίζεται εδώ…")
        log_layout.addWidget(self.txtLog, 1)
        self.grpRun = log
        tabs.addTab(log, "Καταγραφή")

        self.sideTabs = tabs
        return tabs

    # -------------------------------------------------------------- action bar
    def _build_action_bar(self) -> QFrame:
        bar = QFrame(self.centralwidget)
        bar.setObjectName("ActionBar")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(18, 10, 18, 10)
        layout.setSpacing(8)

        self.btnValidate = _button("Έλεγχος", bar, "btnValidate")
        self.btnValidate.setToolTip("Ελέγχει ότι έχουν συμπληρωθεί όλα τα απαραίτητα")
        layout.addWidget(self.btnValidate)
        self.btnPreview = _button("Προεπισκόπηση", bar, "btnPreview")
        self.btnPreview.setToolTip("Δείχνει το email της 1ης γραμμής με τα συνημμένα του")
        layout.addWidget(self.btnPreview)
        self.btnCheck = _button("Δοκιμή", bar, "btnCheck")
        self.btnCheck.setToolTip("Δοκιμαστικός έλεγχος: ελέγχει όλα τα emails και τα προσωπικά PDF χωρίς να στείλει τίποτα")
        layout.addWidget(self.btnCheck)

        self.progressBar = QProgressBar(bar)
        self.progressBar.setObjectName("progressBar")
        self.progressBar.setValue(0)
        self.progressBar.setMinimumWidth(80)
        self.progressBar.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        layout.addWidget(self.progressBar, 1)

        self.modeCard = QFrame(bar)
        self.modeCard.setObjectName("ModeSwitch")
        mode_layout = QHBoxLayout(self.modeCard)
        mode_layout.setContentsMargins(10, 0, 10, 0)
        mode_layout.setSpacing(12)
        self.radioDraft = QRadioButton("Πρόχειρα", self.modeCard)
        self.radioDraft.setObjectName("radioDraft")
        mode_layout.addWidget(self.radioDraft)
        self.radioSend = QRadioButton("Άμεση αποστολή", self.modeCard)
        self.radioDraft.setToolTip("Τα emails αποθηκεύονται στα Πρόχειρα του Outlook για έλεγχο πριν την αποστολή.")
        self.radioSend.setObjectName("radioSend")
        self.radioSend.setChecked(True)
        mode_layout.addWidget(self.radioSend)
        self.modeGroup = QButtonGroup(bar)
        self.modeGroup.addButton(self.radioDraft)
        self.modeGroup.addButton(self.radioSend)
        layout.addWidget(self.modeCard)

        self.btnRun = _button("Έναρξη αποστολής", bar, "btnRun", "primary")
        layout.addWidget(self.btnRun)
        return bar

# AF Mailer

Windows desktop app that sends each person in an Excel list a personalised email with their own documents. Three companies use it in place of manual mailings.

The interface is in Greek.

![AF Mailer main window with made-up recipients](assets/screenshot.png)

## What it does

- Reads the recipients from an Excel file and fills the subject and the message with their details. `{ΟΝΟΜΑ}` becomes the value in the column `ΟΝΟΜΑ`.
- Finds each person's PDFs from a file name pattern, such as `{ΑΦΜ} {ΕΠΩΝΥΜΟ}.pdf`, and attaches them. Files for everyone can be added too.
- Checks the list before sending: invalid addresses and missing PDFs.
- Shows a preview of the first email.
- Sends through Outlook, Gmail or the Brevo API. With Outlook it can also save drafts instead of sending.
- Saves an Excel report next to the list, with what was sent, what was skipped and why.

## Avoiding the wrong attachment

The main risk in a mailing like this is sending someone another person's file.

- Every Excel cell is read as text, so `001` stays `001`. Tax numbers are padded back to nine digits.
- With "required personal PDF" on, anyone with a missing file is skipped and listed in the report.
- A failed send is recorded as an error, and the run continues with the next person.

## Brevo

The app connects to a Brevo account through its API. With an API key it:

- loads the account's verified senders and shows the remaining email credits,
- sends each email with that person's attachments,
- waits and tries again when Brevo limits the rate. It does not repeat a send that may already have gone out.

## Run it

Needs Windows and Python 3. Outlook sending uses the Outlook desktop app.

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m app.main
```

Gmail needs an app password. Brevo needs an API key and a verified sender. If you choose to remember the Brevo key, it is stored in Windows Credential Manager.

## Tests

```powershell
python -m unittest discover -s tests
```

They cover reading the Excel file, building the emails, the Brevo requests, and that each recipient gets only their own PDF. No email is sent.

## Limits

- Drafts work only with Outlook.
- Brevo does not accept images embedded in the message. They must be links.
- Personal documents must be PDF files in one folder.

## Code

```
app/main_window.py   window and user actions
app/services/        sending, checks, Brevo client
app/utils/           Excel, templates, HTML, stored keys
tests/
```

## License

All rights reserved. The code is public for viewing only. See [LICENSE.txt](LICENSE.txt).

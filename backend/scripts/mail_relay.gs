/* Sends Business OS replies from this Gmail account, for hosts that block sending email.
   Set up in script.google.com, signed in as the mailbox in INBOX_USER. Steps: DEPLOY.md.
   Keep its web address private: whoever has it can send email as this account. */
function doPost(e) {
  const mail = JSON.parse(e.postData.contents);
  MailApp.sendEmail({
    to: mail.to, subject: mail.subject, body: mail.text, htmlBody: mail.html, name: 'Business OS',
  });
  return ContentService.createTextOutput(JSON.stringify({ sent: true }))
    .setMimeType(ContentService.MimeType.JSON);
}

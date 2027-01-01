/* Sends Business OS replies from this Gmail account, for hosts that block sending email, and wakes the
   site when a new email arrives, for hosts where nothing runs between visits.
   Set up in script.google.com, signed in as the mailbox in INBOX_USER. Steps: DEPLOY.md.
   Keep its web address and the secret below private: whoever has them can send email as this account. */
const SITE = '';   // the address of the website, such as https://my-site.vercel.app
const SECRET = ''; // the same as CRON_SECRET on the website

function doPost(e) {
  const mail = JSON.parse(e.postData.contents);
  MailApp.sendEmail({
    to: mail.to, subject: mail.subject, body: mail.text, htmlBody: mail.html, name: 'Business OS',
  });
  return ContentService.createTextOutput(JSON.stringify({ sent: true }))
    .setMimeType(ContentService.MimeType.JSON);
}

/* Run this once, by choosing it above and pressing Run. Running it again is harmless. */
function setUp() {
  if (!/^https:\/\/[^/]+$/.test(SITE) || !SECRET) throw new Error('Fill in SITE and SECRET at the top first.');
  ScriptApp.getProjectTriggers().forEach((trigger) => ScriptApp.deleteTrigger(trigger));
  ScriptApp.newTrigger('checkMail').timeBased().everyMinutes(1).create();
  const answer = wake();
  if (answer !== 204) throw new Error('The website answered ' + answer + '. Check SITE and SECRET.');
  console.log('Ready. New emails now start the agents within about a minute.');
}

function wake() {
  return UrlFetchApp.fetch(SITE + '/api/schedule/check', {
    method: 'post', headers: { Authorization: 'Bearer ' + SECRET }, muteHttpExceptions: true,
  }).getResponseCode();
}

/* Every minute. Calls the website only for a new email, or once an hour for its schedules. */
function checkMail() {
  const seen = PropertiesService.getScriptProperties();
  const threads = GmailApp.search('in:inbox is:unread newer_than:1d', 0, 1);
  const newest = threads.length ? String(threads[0].getLastMessageDate().getTime()) : '';
  const isNew = newest && newest !== seen.getProperty('newest');
  const hourPassed = Date.now() - Number(seen.getProperty('woke') || 0) > 60 * 60 * 1000;
  if (!isNew && !hourPassed) return;
  seen.setProperties({ newest: newest, woke: String(Date.now()) }); // first, as the agents can take a while
  try {
    wake();
  } catch (error) {
    console.log('No answer yet: ' + error.message); // the website carries on working
  }
}

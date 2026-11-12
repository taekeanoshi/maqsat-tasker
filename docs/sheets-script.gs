// Google Apps Script for the sheet "Данные по отчету Synthesia".
// Setup: sheet -> Extensions -> Apps Script -> paste this -> Project Settings -> Script properties:
// add TOKEN = any long random string. Deploy -> New deployment -> Web app -> Execute as: Me,
// Who has access: Anyone. Put the web app URL and the same token into Vercel (SHEETS_WEBHOOK_URL / SHEETS_WEBHOOK_TOKEN).
function doPost(e) {
  var data = JSON.parse(e.postData.contents);
  if (data.token !== PropertiesService.getScriptProperties().getProperty('TOKEN')) {
    return ContentService.createTextOutput('denied');
  }
  var sheet = SpreadsheetApp.getActiveSpreadsheet().getSheets()[0];
  if (sheet.getLastRow() === 0) sheet.appendRow(['Дата', 'Сотрудник', 'Что сделал']);
  sheet.appendRow([data.date, data.who, data.done]);
  return ContentService.createTextOutput('ok');
}

/**
 * Shelby Systems -> Google Sheets (backup/consulta).
 * Instale este código em Extensões > Apps Script, na planilha
 * "Shelby Systems — Clientes e operação".
 * O código secreto fica em Configurações do projeto > Propriedades do script,
 * com o nome SHELBY_SYNC_SECRET. Nunca coloque o segredo neste arquivo.
 */
const SHELBY_TABS = [
  'Clientes', 'Interessados', 'Pedidos', 'Assinaturas', 'Robôs e grupos',
  'Shelby Coins', 'Suporte', 'Marketing', 'Financeiro'
];

function doGet() {
  return json_({ok: true, service: 'Shelby Systems Sheets Sync'});
}

function doPost(e) {
  const lock = LockService.getScriptLock();
  lock.waitLock(30000);
  try {
    const body = JSON.parse((e && e.postData && e.postData.contents) || '{}');
    const expected = PropertiesService.getScriptProperties()
      .getProperty('SHELBY_SYNC_SECRET');
    if (!expected || String(body.secret || '') !== expected) {
      return json_({ok: false, error: 'Código secreto inválido'});
    }
    if (body.action === 'ping') return json_({ok: true});
    if (body.action === 'finish') {
      updateHome_(body.counts || {});
      return json_({ok: true});
    }
    if (body.action !== 'sync' || SHELBY_TABS.indexOf(body.tab) < 0) {
      return json_({ok: false, error: 'Ação ou aba inválida'});
    }
    const headers = (body.headers || []).map(String);
    const rows = body.rows || [];
    if (!headers.length || headers[0] !== 'ID' || rows.length > 500) {
      return json_({ok: false, error: 'Dados inválidos'});
    }
    upsert_(body.tab, headers, rows, body.final ? (body.all_ids || []) : null);
    return json_({ok: true, tab: body.tab, rows: rows.length});
  } catch (err) {
    return json_({ok: false, error: String(err && err.message || err).slice(0, 240)});
  } finally {
    lock.releaseLock();
  }
}

function upsert_(tabName, headers, rows, allIds) {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  let sheet = ss.getSheetByName(tabName);
  if (!sheet) sheet = ss.insertSheet(tabName);

  let headerRow = findHeaderRow_(sheet);
  if (!headerRow) {
    headerRow = sheet.getLastRow() ? sheet.getLastRow() + 2 : 1;
    sheet.getRange(headerRow, 1, 1, headers.length).setValues([headers]);
  }
  let currentHeaders = sheet.getRange(headerRow, 1, 1, Math.max(sheet.getLastColumn(), 1))
    .getValues()[0].map(function (v) { return String(v || '').trim(); });
  headers.forEach(function (header) {
    if (currentHeaders.indexOf(header) < 0) {
      currentHeaders.push(header);
      sheet.getRange(headerRow, currentHeaders.length).setValue(header);
    }
  });
  const idCol = currentHeaders.indexOf('ID') + 1;
  const lastRow = sheet.getLastRow();
  const existing = {};
  if (lastRow > headerRow) {
    const ids = sheet.getRange(headerRow + 1, idCol, lastRow - headerRow, 1).getValues();
    ids.forEach(function (row, i) {
      if (row[0] !== '') existing[String(row[0])] = headerRow + 1 + i;
    });
  }

  rows.forEach(function (row) {
    const id = String(row[0] || '');
    if (!id) return;
    const targetRow = existing[id] || sheet.getLastRow() + 1;
    const values = currentHeaders.map(function () { return ''; });
    headers.forEach(function (header, i) {
      values[currentHeaders.indexOf(header)] = safeCell_(row[i]);
    });
    sheet.getRange(targetRow, 1, 1, values.length).setValues([values]);
    existing[id] = targetRow;
  });

  if (allIds) {
    const keep = {};
    allIds.forEach(function (id) { keep[String(id)] = true; });
    for (let r = sheet.getLastRow(); r > headerRow; r--) {
      const id = String(sheet.getRange(r, idCol).getValue() || '');
      if (id && !keep[id]) sheet.deleteRow(r);
    }
  }
  sheet.setFrozenRows(headerRow);
}

function findHeaderRow_(sheet) {
  const rows = Math.min(sheet.getLastRow(), 10);
  if (!rows) return 0;
  const values = sheet.getRange(1, 1, rows, Math.max(sheet.getLastColumn(), 1)).getValues();
  for (let r = 0; r < values.length; r++) {
    if (values[r].map(function (v) { return String(v || '').trim(); }).indexOf('ID') >= 0) {
      return r + 1;
    }
  }
  return 0;
}

function updateHome_(counts) {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  let sheet = ss.getSheetByName('Início');
  if (!sheet) sheet = ss.insertSheet('Início', 0);
  const label = 'Última sincronização Shelby';
  const lastRow = Math.max(sheet.getLastRow(), 1);
  const values = sheet.getRange(1, 1, lastRow, Math.min(Math.max(sheet.getLastColumn(), 2), 6)).getValues();
  let row = 0;
  for (let r = 0; r < values.length && !row; r++) {
    for (let c = 0; c < values[r].length; c++) {
      if (String(values[r][c] || '').trim() === label) { row = r + 1; break; }
    }
  }
  if (!row) row = sheet.getLastRow() + 2;
  const total = Object.keys(counts).reduce(function (sum, key) {
    return sum + Number(counts[key] || 0);
  }, 0);
  sheet.getRange(row, 1).setValue(label);
  sheet.getRange(row, 2).setValue(new Date());
  sheet.getRange(row + 1, 1).setValue('Registros sincronizados');
  sheet.getRange(row + 1, 2).setValue(total);
}

function safeCell_(value) {
  if (typeof value !== 'string') return value == null ? '' : value;
  return /^[=+\-@]/.test(value) ? "'" + value : value;
}

function json_(value) {
  return ContentService.createTextOutput(JSON.stringify(value))
    .setMimeType(ContentService.MimeType.JSON);
}

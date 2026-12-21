import { signAwsV4 } from './awsv4.js';

const MOCK_DB = {
  '/version': { version: '6.2026.1109.908', api_version: 'v1.0' },
  '/profile': [
    {
      autokey: 1,
      companyname: 'Testing Company [2026]',
      brn: '202601001234',
      brn2: '123456-A',
      tin: 'C12345678090',
      salestaxno: 'W10-2026-00001234',
      servicetaxno: '',
      myinvois_startdate: '2025-08-01',
      peppolid: '',
      address1: 'No 1, Jalan Testing',
      address2: '47500 Subang Jaya',
      address3: 'Selangor',
      address4: 'Malaysia',
      myinvois_productioncred: 'SECRET_PROD_CRED_DO_NOT_LEAK',
      myinvois_sandboxcred: 'SECRET_SANDBOX_CRED_DO_NOT_LEAK',
      peppolapikey: 'SECRET_PEPPOL_KEY',
      logo: 'base64_logo_data',
    },
  ],
  '/account': [
    { code: '500-0000', description: 'Sales', acctype: 'Sales', specialacctype: '', currencycode: 'MYR', isactive: true },
    { code: '300-0000', description: 'Trade Debtors', acctype: 'Current Assets', specialacctype: 'Debtors Control', currencycode: 'MYR', isactive: true },
  ],
  '/customer': [
    { code: '300-A001', companyname: 'ABC Trading Sdn Bhd', brn: '202001009999', tin: 'C9988776600', idtype: 'BRN', idno: '202001009999', terms: '30 Days', creditlimit: 50000, currencycode: 'MYR', agent: 'AG01', status: 'Active', isactive: true },
  ],
  '/supplier': [
    { code: '400-S001', companyname: 'XYZ Supply Sdn Bhd', brn: '201901005555', tin: 'C5544332200', idtype: 'BRN', idno: '201901005555', terms: '30 Days', currencycode: 'MYR', status: 'Active', isactive: true },
  ],
  '/stockitem': [
    { dockey: 101, code: 'ITEM-001', description: 'Sample Widget', stockgroup: 'GENERAL', costingmethod: 'FIFO', suom: 'UNIT', balsqty: 120, sltax: 'ST10', phtax: '', irbm_classification: '022', isactive: true },
  ],
  '/stockbalanceinquiry': [
    { itemcode: 'ITEM-001', location: 'HQ', qty: 120, uom: 'UNIT', cost: 15.0 },
  ],
  '/salesinvoice': [
    {
      dockey: 2001,
      docno: 'IV-0001',
      docdate: '2026-12-10',
      code: '300-A001',
      companyname: 'ABC Trading Sdn Bhd',
      docamt: 1060.0,
      localdocamt: 1060.0,
      currencycode: 'MYR',
      cancelled: false,
      ta_status: 'Valid',
      ta_uuid: 'uuid-1234-5678',
      irbm_internalid: 'IV-0001',
      irbm_longid: 'LONGID123456',
      irbm_typeversion: '1.1',
      eiv_utc: '2026-12-10T02:00:00Z',
      eiv_validated_utc: '2026-12-10T02:01:00Z',
      peppol_status: '',
      updatecount: 1,
      sdsdetails: [{ dtlkey: 1, itemcode: 'ITEM-001', description: 'Sample Widget', qty: 10, unitprice: 100, amount: 1000 }],
    },
  ],
  '/purchaseinvoice': [
    { dockey: 3001, docno: 'PI-0001', docdate: '2026-12-08', code: '400-S001', companyname: 'XYZ Supply Sdn Bhd', docamt: 500.0, localdocamt: 500.0, currencycode: 'MYR', cancelled: false, updatecount: 1, sdsdetails: [] },
  ],
  '/customerpayment': [
    { dockey: 4001, docno: 'OR-0001', docdate: '2026-12-12', code: '300-A001', docamt: 1060.0, unappliedamt: 0.0, cancelled: false, updatecount: 1, sdsdetails: [] },
  ],
  '/glprofitloss': { rows: [{ account: '500-0000', description: 'Sales', amount: 1060.0 }], totals: { net_profit: 1060.0 } },
  '/customeraging': { rows: [{ code: '300-A001', companyname: 'ABC Trading Sdn Bhd', current: 0, d30: 0, d60: 0, d90_plus: 0, total: 0 }], totals: { total: 0 } },
  '/salesanalysisbydocument': { rows: [{ docno: 'IV-0001', docdate: '2026-12-10', code: '300-A001', docamt: 1060.0, cost: 150.0, profit: 910.0 }], totals: { docamt: 1060.0, cost: 150.0, profit: 910.0 } },
};

export class SqlClient {
  constructor(config) {
    this.host = (config.host || 'https://api.sql.my').replace(/\/$/, '');
    this.region = config.region || 'ap-southeast-5';
    this.service = config.service || 'sqlaccount';
    this.accessKey = config.accessKey || '';
    this.secretKey = config.secretKey || '';
    this.mockMode = Boolean(config.mockMode);
    this.maxConcurrent = 4;
    this.active = 0;
    this.failures = 0;
    this.circuitOpenUntil = 0;
  }

  async request(method, path, query = {}) {
    if (this.mockMode) {
      return this.#mockResponse(path, query);
    }
    if (Date.now() < this.circuitOpenUntil) {
      const err = new Error('SQL Account on-premise API is temporarily unreachable (circuit open)');
      err.code = 'on_prem_unreachable';
      throw err;
    }

    while (this.active >= this.maxConcurrent) {
      await new Promise((r) => setTimeout(r, 50));
    }

    const url = new URL(this.host + path);
    for (const [k, v] of Object.entries(query)) {
      if (v !== undefined && v !== null && v !== '') {
        url.searchParams.set(k, String(v));
      }
    }

    this.active++;
    try {
      let lastErr;
      for (let attempt = 0; attempt < 3; attempt++) {
        try {
          const headers = signAwsV4({
            method,
            url: url.toString(),
            accessKey: this.accessKey,
            secretKey: this.secretKey,
            region: this.region,
            service: this.service,
          });
          const res = await fetch(url.toString(), { method, headers });
          if (res.status === 401 || res.status === 403) {
            const err = new Error(`SQL API auth failed (${res.status})`);
            err.code = 'auth_failed';
            throw err;
          }
          if (res.status >= 500) {
            throw new Error(`SQL API server error (${res.status})`);
          }
          this.failures = 0;
          return await res.json();
        } catch (err) {
          lastErr = err;
          if (err.code === 'auth_failed') throw err;
          await new Promise((r) => setTimeout(r, 150 * 2 ** attempt));
        }
      }
      this.failures++;
      if (this.failures >= 3) {
        this.circuitOpenUntil = Date.now() + 30_000;
      }
      const out = new Error(lastErr?.message || 'SQL API unreachable');
      out.code = 'on_prem_unreachable';
      throw out;
    } finally {
      this.active--;
    }
  }

  #mockResponse(path, query) {
    // Handle /*?docno=... or /:KEY
    if (path.endsWith('/*')) {
      const base = path.slice(0, -2);
      const rows = MOCK_DB[base] || [];
      if (query.docno) {
        return rows.filter((r) => r.docno === query.docno);
      }
      return rows;
    }
    const parts = path.split('/').filter(Boolean);
    if (parts.length === 2) {
      const base = '/' + parts[0];
      const key = parts[1];
      const rows = MOCK_DB[base] || [];
      return rows.find((r) => String(r.dockey) === key || r.code === key || String(r.autokey) === key) || null;
    }
    return MOCK_DB[path] || [];
  }
}

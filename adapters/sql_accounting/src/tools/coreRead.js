const LOOKUP_PATHS = {
  agent: '/agent',
  area: '/area',
  company_category: '/companycategory',
  currency: '/currency',
  payment_method: '/pmmethod',
  project: '/project',
  terms: '/terms',
  shipper: '/shipper',
  tariff: '/tariff',
  tax: '/tax',
  withholding_tax: '/whtax',
  location: '/location',
};

const SALES_PATHS = {
  quotation: '/salesquotation',
  order: '/salesorder',
  delivery_order: '/deliveryorder',
  invoice: '/salesinvoice',
  cash_sales: '/cashsales',
  extra_do: '/extradeliveryorder',
  debit_note: '/salesdebitnote',
  credit_note: '/salescreditnote',
  cancelled_note: '/salescancellednote',
};

const PURCHASE_PATHS = {
  request: '/purchaserequest',
  order: '/purchaseorder',
  goods_received: '/goodsreceived',
  invoice: '/purchaseinvoice',
  cash_purchase: '/cashpurchase',
  extra_gr: '/extragoodsreceived',
  debit_note: '/purchasedebitnote',
  returned: '/purchasereturned',
  cancelled_note: '/purchasecancellednote',
};

const EINV_PATHS = {
  sales_invoice: '/salesinvoice',
  sales_credit_note: '/salescreditnote',
  sales_debit_note: '/salesdebitnote',
  cash_sales: '/cashsales',
  customer_invoice: '/customerinvoice',
  customer_credit_note: '/customercreditnote',
  customer_debit_note: '/customerdebitnote',
};

const FIN_REPORT_PATHS = {
  profit_loss: '/glprofitloss',
  balance_sheet: '/glbalancesheet',
  trial_balance: '/gltrialbalance',
  cash_flow: '/glcashflowstatement',
  project_pl_cash_flow: '/glprofitlosscashflow',
  ledger: '/glledger',
  receipt_payment: '/glreceiptpayment',
  journal_of_transaction: '/gljournaloftransaction',
  transaction_summary: '/gltransactionsummary',
  cash_book: '/gldocumentcb',
};

const FIN_ALLOWED_PARAMS = {
  profit_loss: ['date_from', 'date_to', 'acc_level', 'include_zero_balance', 'all_projects', 'project_codes', 'consolidate'],
  balance_sheet: ['date_to', 'acc_level', 'include_zero_balance', 'consolidate'],
  trial_balance: ['date_from', 'date_to', 'acc_level', 'include_zero_balance'],
  cash_flow: ['date_from', 'date_to'],
  project_pl_cash_flow: ['date_from', 'date_to', 'project_codes'],
  ledger: ['date_from', 'date_to'],
  receipt_payment: ['date_from', 'date_to'],
  journal_of_transaction: ['date_from', 'date_to'],
  transaction_summary: ['date_from', 'date_to'],
  cash_book: ['date_from', 'date_to'],
};

function pickAllowed(obj, allowed) {
  if (!obj || typeof obj !== 'object') return obj;
  const out = {};
  for (const k of allowed) {
    if (k in obj) out[k] = obj[k];
  }
  return out;
}

function maskIdNo(val, unmask = false) {
  if (!val || unmask) return val;
  const s = String(val);
  if (s.length <= 4) return '****';
  return '*'.repeat(s.length - 4) + s.slice(-4);
}

function toUtc8(iso) {
  if (!iso) return iso;
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const utc8 = new Date(d.getTime() + 8 * 3600 * 1000);
  return utc8.toISOString().replace('Z', '+08:00');
}

function applyListHygiene(rows, args = {}) {
  const includeCancelled = Boolean(args.include_cancelled);
  let list = Array.isArray(rows) ? rows : [];
  if (!includeCancelled) {
    list = list.filter((r) => !r.cancelled);
  }
  const limit = Math.min(Number(args.limit) || 50, 50);
  list = list.slice(0, limit);
  if (Array.isArray(args.fields) && args.fields.length > 0) {
    list = list.map((r) => pickAllowed(r, args.fields));
  }
  return { data: list, total_count: list.length };
}

async function resolveDoc(client, basePath, args) {
  if (args.dockey !== undefined) {
    return client.request('GET', `${basePath}/${encodeURIComponent(args.dockey)}`);
  }
  if (args.docno) {
    const res = await client.request('GET', `${basePath}/*`, { docno: args.docno });
    return Array.isArray(res) ? res[0] || null : res;
  }
  throw new Error('Either dockey or docno is required');
}

export const CORE_READ_TOOLS = [
  {
    name: 'setup_view_company_profile',
    description: 'Shows allowlisted company profile fields (registration, SST/TIN, MyInvois start date, address) and API version.',
    inputSchema: { type: 'object', properties: { autokey: { type: 'number' }, include_version: { type: 'boolean' } } },
    async handler(client, args) {
      const profiles = await client.request('GET', args.autokey ? `/profile/${args.autokey}` : '/profile');
      const raw = Array.isArray(profiles) ? profiles[0] : profiles;
      const profile = pickAllowed(raw, ['companyname', 'brn', 'brn2', 'tin', 'salestaxno', 'servicetaxno', 'myinvois_startdate', 'peppolid', 'address1', 'address2', 'address3', 'address4']);
      if (args.include_version) {
        const ver = await client.request('GET', '/version');
        profile.version = ver?.version || ver;
      }
      return profile;
    },
  },
  {
    name: 'setup_find_lookup_data',
    description: 'Lists reference/master data needed to build documents.',
    inputSchema: { type: 'object', required: ['type'], properties: { type: { type: 'string', enum: Object.keys(LOOKUP_PATHS) }, offset: { type: 'number' }, limit: { type: 'number' } } },
    async handler(client, args) {
      const path = LOOKUP_PATHS[args.type];
      if (!path) throw new Error(`Invalid lookup type: ${args.type}`);
      const rows = await client.request('GET', path, { offset: args.offset ?? 0 });
      return applyListHygiene(rows, args);
    },
  },
  {
    name: 'setup_view_lookup_item',
    description: 'Gets one lookup record by code or autokey.',
    inputSchema: { type: 'object', required: ['type', 'key'], properties: { type: { type: 'string', enum: Object.keys(LOOKUP_PATHS) }, key: { type: 'string' } } },
    async handler(client, args) {
      const path = LOOKUP_PATHS[args.type];
      if (!path) throw new Error(`Invalid lookup type: ${args.type}`);
      return client.request('GET', `${path}/${encodeURIComponent(args.key)}`);
    },
  },
  {
    name: 'setup_find_accounts',
    description: 'Searches the chart of accounts.',
    inputSchema: { type: 'object', properties: { search_text: { type: 'string' }, account_type: { type: 'string' }, is_active: { type: 'boolean' }, offset: { type: 'number' }, limit: { type: 'number' } } },
    async handler(client, args) {
      let rows = await client.request('GET', '/account', { offset: args.offset ?? 0 });
      if (args.search_text) {
        const q = args.search_text.toLowerCase();
        rows = rows.filter((r) => (r.code || '').toLowerCase().includes(q) || (r.description || '').toLowerCase().includes(q));
      }
      if (args.account_type) {
        rows = rows.filter((r) => r.acctype === args.account_type);
      }
      return applyListHygiene(rows, args);
    },
  },
  {
    name: 'setup_view_account',
    description: 'Gets one General Ledger account by code.',
    inputSchema: { type: 'object', required: ['code'], properties: { code: { type: 'string' } } },
    async handler(client, args) {
      return client.request('GET', `/account/${encodeURIComponent(args.code)}`);
    },
  },
  {
    name: 'contact_find_customers',
    description: 'Lists customers.',
    inputSchema: { type: 'object', properties: { search_text: { type: 'string' }, offset: { type: 'number' }, limit: { type: 'number' } } },
    async handler(client, args) {
      let rows = await client.request('GET', '/customer', { offset: args.offset ?? 0 });
      if (args.search_text) {
        const q = args.search_text.toLowerCase();
        rows = rows.filter((r) => (r.code || '').toLowerCase().includes(q) || (r.companyname || '').toLowerCase().includes(q));
      }
      return applyListHygiene(rows, args);
    },
  },
  {
    name: 'contact_view_customer',
    description: 'Gets one customer by code (idno masked by default for PDPA).',
    inputSchema: { type: 'object', required: ['code'], properties: { code: { type: 'string' }, unmask_id: { type: 'boolean' } } },
    async handler(client, args) {
      const c = await client.request('GET', `/customer/${encodeURIComponent(args.code)}`);
      if (!c) return null;
      return { ...c, idno: maskIdNo(c.idno, args.unmask_id) };
    },
  },
  {
    name: 'contact_find_suppliers',
    description: 'Lists suppliers.',
    inputSchema: { type: 'object', properties: { search_text: { type: 'string' }, offset: { type: 'number' }, limit: { type: 'number' } } },
    async handler(client, args) {
      let rows = await client.request('GET', '/supplier', { offset: args.offset ?? 0 });
      if (args.search_text) {
        const q = args.search_text.toLowerCase();
        rows = rows.filter((r) => (r.code || '').toLowerCase().includes(q) || (r.companyname || '').toLowerCase().includes(q));
      }
      return applyListHygiene(rows, args);
    },
  },
  {
    name: 'contact_view_supplier',
    description: 'Gets one supplier by code (idno masked by default for PDPA).',
    inputSchema: { type: 'object', required: ['code'], properties: { code: { type: 'string' }, unmask_id: { type: 'boolean' } } },
    async handler(client, args) {
      const s = await client.request('GET', `/supplier/${encodeURIComponent(args.code)}`);
      if (!s) return null;
      return { ...s, idno: maskIdNo(s.idno, args.unmask_id) };
    },
  },
  {
    name: 'stock_find_products',
    description: 'Lists stock items.',
    inputSchema: { type: 'object', properties: { search_text: { type: 'string' }, offset: { type: 'number' }, limit: { type: 'number' } } },
    async handler(client, args) {
      let rows = await client.request('GET', '/stockitem', { offset: args.offset ?? 0 });
      if (args.search_text) {
        const q = args.search_text.toLowerCase();
        rows = rows.filter((r) => (r.code || '').toLowerCase().includes(q) || (r.description || '').toLowerCase().includes(q));
      }
      return applyListHygiene(rows, args);
    },
  },
  {
    name: 'stock_view_product',
    description: 'Gets one stock item by dockey or code.',
    inputSchema: { type: 'object', properties: { dockey: { type: 'number' }, code: { type: 'string' } } },
    async handler(client, args) {
      if (args.dockey !== undefined) return client.request('GET', `/stockitem/${args.dockey}`);
      if (args.code) {
        const res = await client.request('GET', '/stockitem/*', { code: args.code });
        return Array.isArray(res) ? res[0] || null : res;
      }
      throw new Error('Either dockey or code is required');
    },
  },
  {
    name: 'stock_check_balance',
    description: 'Gets real-time stock balance or month-end stock balance.',
    inputSchema: { type: 'object', properties: { itemcode: { type: 'string' }, month_end: { type: 'boolean' }, offset: { type: 'number' }, limit: { type: 'number' } } },
    async handler(client, args) {
      const path = args.month_end ? '/stockmonthendbalance' : '/stockbalanceinquiry';
      const rows = await client.request('GET', path, { itemcode: args.itemcode, offset: args.offset ?? 0 });
      return applyListHygiene(rows, args);
    },
  },
  {
    name: 'sales_find_documents',
    description: 'Searches stock-based sales documents.',
    inputSchema: { type: 'object', required: ['type'], properties: { type: { type: 'string', enum: Object.keys(SALES_PATHS) }, docno: { type: 'string' }, code: { type: 'string' }, offset: { type: 'number' }, limit: { type: 'number' } } },
    async handler(client, args) {
      const path = SALES_PATHS[args.type];
      if (!path) throw new Error(`Invalid sales document type: ${args.type}`);
      const rows = await client.request('GET', path, { docno: args.docno, code: args.code, offset: args.offset ?? 0 });
      return applyListHygiene(rows, args);
    },
  },
  {
    name: 'sales_view_document',
    description: 'Gets one sales document with lines by dockey or docno.',
    inputSchema: { type: 'object', required: ['type'], properties: { type: { type: 'string', enum: Object.keys(SALES_PATHS) }, dockey: { type: 'number' }, docno: { type: 'string' } } },
    async handler(client, args) {
      const path = SALES_PATHS[args.type];
      if (!path) throw new Error(`Invalid sales document type: ${args.type}`);
      return resolveDoc(client, path, args);
    },
  },
  {
    name: 'purchase_find_documents',
    description: 'Searches stock-based purchase documents.',
    inputSchema: { type: 'object', required: ['type'], properties: { type: { type: 'string', enum: Object.keys(PURCHASE_PATHS) }, docno: { type: 'string' }, code: { type: 'string' }, offset: { type: 'number' }, limit: { type: 'number' } } },
    async handler(client, args) {
      const path = PURCHASE_PATHS[args.type];
      if (!path) throw new Error(`Invalid purchase document type: ${args.type}`);
      const rows = await client.request('GET', path, { docno: args.docno, code: args.code, offset: args.offset ?? 0 });
      return applyListHygiene(rows, args);
    },
  },
  {
    name: 'purchase_view_document',
    description: 'Gets one purchase document with lines by dockey or docno.',
    inputSchema: { type: 'object', required: ['type'], properties: { type: { type: 'string', enum: Object.keys(PURCHASE_PATHS) }, dockey: { type: 'number' }, docno: { type: 'string' } } },
    async handler(client, args) {
      const path = PURCHASE_PATHS[args.type];
      if (!path) throw new Error(`Invalid purchase document type: ${args.type}`);
      return resolveDoc(client, path, args);
    },
  },
  {
    name: 'payment_find_party_documents',
    description: 'Lists Accounts Receivable / Accounts Payable sub-ledger documents.',
    inputSchema: { type: 'object', required: ['party_type', 'doc_type'], properties: { party_type: { type: 'string', enum: ['customer', 'supplier'] }, doc_type: { type: 'string', enum: ['invoice', 'deposit', 'payment', 'debit_note', 'credit_note', 'refund', 'contra'] }, offset: { type: 'number' }, limit: { type: 'number' } } },
    async handler(client, args) {
      const slug = args.doc_type.replace('_', '');
      const rows = await client.request('GET', `/${args.party_type}${slug}`, { offset: args.offset ?? 0 });
      return applyListHygiene(rows, args);
    },
  },
  {
    name: 'payment_view_party_document',
    description: 'Gets one Accounts Receivable / Accounts Payable sub-ledger document by dockey or docno.',
    inputSchema: { type: 'object', required: ['party_type', 'doc_type'], properties: { party_type: { type: 'string', enum: ['customer', 'supplier'] }, doc_type: { type: 'string', enum: ['invoice', 'deposit', 'payment', 'debit_note', 'credit_note', 'refund', 'contra'] }, dockey: { type: 'number' }, docno: { type: 'string' } } },
    async handler(client, args) {
      const slug = args.doc_type.replace('_', '');
      return resolveDoc(client, `/${args.party_type}${slug}`, args);
    },
  },
  {
    name: 'report_financial',
    description: 'Runs native SQL Account General Ledger financial reports.',
    inputSchema: { type: 'object', required: ['report_type'], properties: { report_type: { type: 'string', enum: Object.keys(FIN_REPORT_PATHS) }, date_from: { type: 'string' }, date_to: { type: 'string' }, acc_level: { type: 'number' }, include_zero_balance: { type: 'boolean' }, all_projects: { type: 'boolean' }, consolidate: { type: 'boolean' } } },
    async handler(client, args) {
      const path = FIN_REPORT_PATHS[args.report_type];
      if (!path) throw new Error(`Invalid report_type: ${args.report_type}`);
      const allowed = FIN_ALLOWED_PARAMS[args.report_type] || [];
      for (const k of Object.keys(args)) {
        if (k !== 'report_type' && !allowed.includes(k)) {
          throw new Error(`Parameter '${k}' is not valid for report_type '${args.report_type}'. Valid parameters: ${allowed.join(', ')}`);
        }
      }
      return client.request('GET', path, { ReportDate: args.date_from, DateTo: args.date_to, AccLevel: args.acc_level });
    },
  },
  {
    name: 'report_ageing',
    description: 'Runs native Accounts Receivable / Accounts Payable ageing, due, balance, statement or Post-Dated Cheque reports.',
    inputSchema: { type: 'object', required: ['party_type', 'report_type'], properties: { party_type: { type: 'string', enum: ['customer', 'supplier'] }, report_type: { type: 'string', enum: ['aging', 'due', 'balance', 'statement', 'pdc'] }, aging_date: { type: 'string' } } },
    async handler(client, args) {
      const suffix = args.report_type === 'pdc' ? 'postdatedchequelisting' : args.report_type;
      return client.request('GET', `/${args.party_type}${suffix}`, { AgingDate: args.aging_date });
    },
  },
  {
    name: 'report_sales_summary',
    description: 'Runs native sales analysis, yearly sales, P&L by document, price history & picking list.',
    inputSchema: { type: 'object', required: ['report_type'], properties: { report_type: { type: 'string', enum: ['analysis_by_doc', 'yearly', 'profit_loss', 'price_history', 'picking_list'] }, date_from: { type: 'string' }, date_to: { type: 'string' } } },
    async handler(client, args) {
      const map = { analysis_by_doc: '/salesanalysisbydocument', yearly: '/salesyearlyanalysis', profit_loss: '/salesprofitloss', price_history: '/salespricehistory', picking_list: '/salespickinglist' };
      const path = map[args.report_type];
      if (!path) throw new Error(`Invalid report_type: ${args.report_type}`);
      return client.request('GET', path, { DateFrom: args.date_from, DateTo: args.date_to });
    },
  },
  {
    name: 'einvoice_view_status',
    description: 'Checks LHDN MyInvois status, UUID, long ID, and validation timestamps (UTC+8).',
    inputSchema: { type: 'object', required: ['type'], properties: { type: { type: 'string', enum: Object.keys(EINV_PATHS) }, dockey: { type: 'number' }, docno: { type: 'string' } } },
    async handler(client, args) {
      const path = EINV_PATHS[args.type];
      if (!path) throw new Error(`Invalid e-Invoice type: ${args.type}`);
      const doc = await resolveDoc(client, path, args);
      if (!doc) return null;
      return {
        docno: doc.docno,
        ta_status: doc.ta_status,
        ta_uuid: doc.ta_uuid,
        irbm_internalid: doc.irbm_internalid,
        irbm_longid: doc.irbm_longid,
        irbm_typeversion: doc.irbm_typeversion,
        eiv_utc: toUtc8(doc.eiv_utc),
        eiv_validated_utc: toUtc8(doc.eiv_validated_utc),
        peppol_status: doc.peppol_status,
      };
    },
  },
];

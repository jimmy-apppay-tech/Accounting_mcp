using System;
using System.Collections.Generic;
using System.Data.SqlClient;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Net;
using System.Net.WebSockets;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;

class Program
{
    public const string BridgeVersion = "1.0.10";
    static bool _subProjectStarted = false;
    static readonly string Server = Environment.GetEnvironmentVariable("AUTOCOUNT_SQL_SERVER") ?? @"(local)\A2006";
    public static readonly string Database = Environment.GetEnvironmentVariable("AUTOCOUNT_SQL_DATABASE") ?? "AED_DEMO";
    static readonly string? User = Environment.GetEnvironmentVariable("AUTOCOUNT_SQL_USER");
    static readonly string? Password = Environment.GetEnvironmentVariable("AUTOCOUNT_SQL_PASSWORD");
    static readonly string GatewayUrl = Environment.GetEnvironmentVariable("MCP_GATEWAY_URL") ?? "https://accounting-mcp-p07d.onrender.com";
    static readonly string AutoCountDir = Environment.GetEnvironmentVariable("AUTOCOUNT_INSTALL_DIR") ?? @"C:\Program Files (x86)\AutoCount\POS 5.2";
    static readonly string AcUser = Environment.GetEnvironmentVariable("AUTOCOUNT_USER") ?? "ADMIN";
    static readonly string AcPassword = Environment.GetEnvironmentVariable("AUTOCOUNT_PASSWORD") ?? "ADMIN";

    static string? TunnelUrl = "Direct WebSocket (No Tunnel Needed)";
    static BridgeForm? UI = null;
    static readonly object SdkLock = new();
    static bool _running = true;

    static string ConnStr => string.IsNullOrWhiteSpace(User)
        ? $"Server={Server};Database={Database};Trusted_Connection=True;TrustServerCertificate=True;"
        : $"Server={Server};Database={Database};User Id={User};Password={Password};TrustServerCertificate=True;";

    static void Log(string level, string msg)
    {
        UI?.AppendLog(level, msg);
    }

    public static void CheckForUpdate(bool manual)
    {
        Task.Run(() =>
        {
            try
            {
                ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12;
                using var wc = new WebClient();
                string baseUrl = GatewayUrl.TrimEnd('/');
                string verJson = wc.DownloadString($"{baseUrl}/bridge/version");
                var ser = new JavaScriptSerializer();
                var info = ser.Deserialize<Dictionary<string, object>>(verJson) ?? new();
                string remoteVer = info.TryGetValue("version", out var rv) ? rv?.ToString()?.Trim() ?? "" : "";
                string dlUrl = info.TryGetValue("url", out var u) ? u?.ToString()?.Trim() ?? "" : "";
                string expectedHash = info.TryGetValue("sha256", out var h) ? h?.ToString()?.Trim() ?? "" : "";

                if (string.IsNullOrWhiteSpace(remoteVer) || string.IsNullOrWhiteSpace(dlUrl))
                {
                    if (manual) Log("ERR", "Update check failed: invalid version metadata.");
                    return;
                }

                if (string.Equals(remoteVer, BridgeVersion, StringComparison.OrdinalIgnoreCase))
                {
                    if (manual)
                    {
                        Log("OK", $"Already on latest version (v{BridgeVersion}).");
                        UI?.BeginInvoke(() => MessageBox.Show($"Already up to date (v{BridgeVersion}).", "AutoCount Bridge Update", MessageBoxButtons.OK, MessageBoxIcon.Information));
                    }
                    return;
                }

                if (!manual)
                {
                    Log("REQ", $"Update v{remoteVer} available (current v{BridgeVersion}) — click Update to install.");
                    return;
                }

                Log("REQ", $"New version available: v{remoteVer} (current v{BridgeVersion}). Updating...");
                string currentExe = Application.ExecutablePath;
                string exeDir = Path.GetDirectoryName(currentExe) ?? AppDomain.CurrentDomain.BaseDirectory;
                string newExe = Path.Combine(exeDir, "AutoCountBridge.new.exe");

                wc.DownloadFile(dlUrl, newExe);
                if (!File.Exists(newExe) || new FileInfo(newExe).Length <= 10000)
                {
                    try { if (File.Exists(newExe)) File.Delete(newExe); } catch { }
                    throw new Exception("Downloaded update file is missing or too small.");
                }

                if (!string.IsNullOrWhiteSpace(expectedHash))
                {
                    using var sha = SHA256.Create();
                    using var fs = File.OpenRead(newExe);
                    string actualHash = BitConverter.ToString(sha.ComputeHash(fs)).Replace("-", "").ToLowerInvariant();
                    if (!string.Equals(actualHash, expectedHash.ToLowerInvariant(), StringComparison.OrdinalIgnoreCase))
                    {
                        try { File.Delete(newExe); } catch { }
                        throw new Exception("Update checksum mismatch.");
                    }
                }

                int pid = Process.GetCurrentProcess().Id;
                Log("OK", $"Downloaded v{remoteVer}. Restarting to apply update...");
                var psi = new ProcessStartInfo("cmd.exe", $"/c taskkill /F /PID {pid} >nul 2>&1 & ping 127.0.0.1 -n 2 >nul & move /Y \"{newExe}\" \"{currentExe}\" & start \"\" \"{currentExe}\"")
                {
                    CreateNoWindow = true,
                    UseShellExecute = false
                };
                Process.Start(psi);
            }
            catch (Exception ex)
            {
                if (manual)
                {
                    Log("ERR", $"Update failed: {ex.Message}");
                    UI?.BeginInvoke(() => MessageBox.Show($"Update failed: {ex.Message}", "AutoCount Bridge Update", MessageBoxButtons.OK, MessageBoxIcon.Error));
                }
            }
        });
    }

    static List<Dictionary<string, object?>> Query(string sql, params SqlParameter[] parameters)
    {
        var rows = new List<Dictionary<string, object?>>();
        using var conn = new SqlConnection(ConnStr);
        conn.Open();
        using var cmd = new SqlCommand(sql, conn) { CommandTimeout = 10 };
        if (parameters.Length > 0) cmd.Parameters.AddRange(parameters);
        using var reader = cmd.ExecuteReader();
        while (reader.Read())
        {
            var row = new Dictionary<string, object?>();
            for (int i = 0; i < reader.FieldCount; i++)
                row[reader.GetName(i)] = reader.IsDBNull(i) ? null : reader.GetValue(i);
            rows.Add(row);
        }
        return rows;
    }

    static (int limit, string search) ParseQuery(HttpListenerRequest req)
    {
        int limit = int.TryParse(req.QueryString["limit"], out var l) ? Math.Max(1, Math.Min(l, 100)) : 20;
        string search = req.QueryString["search"]?.Trim() ?? "";
        return (limit, search);
    }

    static void StartWebSocketBridge()
    {
        ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12;
        string wsUrl = GatewayUrl.Replace("https://", "wss://").Replace("http://", "ws://").TrimEnd('/') + $"/ws/bridge?company_id={Uri.EscapeDataString(Database)}";
        UI?.SetTunnelUrl(wsUrl);

        Task.Run(async () =>
        {
            var json = new JavaScriptSerializer { MaxJsonLength = int.MaxValue };
            while (_running)
            {
                using var ws = new ClientWebSocket();
                try
                {
                    UI?.SetStep("tunnel", 50, "Connecting...", false);
                    await ws.ConnectAsync(new Uri(wsUrl), CancellationToken.None);
                    UI?.SetStep("tunnel", 100, "Connected", false);
                    UI?.SetStep("gateway", 100, "Online", false);
                    Log("OK", $"WebSocket connected: {wsUrl}");

                    var buf = new byte[65536];
                    while (ws.State == WebSocketState.Open && _running)
                    {
                        using var ms = new MemoryStream();
                        WebSocketReceiveResult res;
                        do
                        {
                            res = await ws.ReceiveAsync(new ArraySegment<byte>(buf), CancellationToken.None);
                            if (res.MessageType == WebSocketMessageType.Close) break;
                            ms.Write(buf, 0, res.Count);
                        } while (!res.EndOfMessage);

                        if (res.MessageType == WebSocketMessageType.Close) break;

                        string text = Encoding.UTF8.GetString(ms.ToArray());
                        var req = json.Deserialize<Dictionary<string, object>>(text);
                        if (req == null || !req.TryGetValue("id", out var idObj)) continue;
                        string reqId = idObj?.ToString() ?? "";
                        string method = req.TryGetValue("method", out var mObj) ? mObj?.ToString() ?? "GET" : "GET";
                        string path = req.TryGetValue("path", out var pObj) ? pObj?.ToString() ?? "/health" : "/health";
                        string? bodyJson = req.TryGetValue("body", out var bObj) && bObj != null ? json.Serialize(bObj) : null;

                        int status = 200;
                        object? respBody;
                        try
                        {
                            using var wc = new WebClient { Encoding = Encoding.UTF8 };
                            if (method == "POST" && bodyJson != null)
                            {
                                wc.Headers[HttpRequestHeader.ContentType] = "application/json";
                                string outTxt = wc.UploadString($"http://localhost:8000{path}", "POST", bodyJson);
                                respBody = json.DeserializeObject(outTxt);
                            }
                            else
                            {
                                string outTxt = wc.DownloadString($"http://localhost:8000{path}");
                                respBody = json.DeserializeObject(outTxt);
                            }
                        }
                        catch (WebException wex)
                        {
                            status = (wex.Response as HttpWebResponse)?.StatusCode is HttpStatusCode sc ? (int)sc : 500;
                            string errTxt = "";
                            if (wex.Response != null)
                            {
                                using var sr = new StreamReader(wex.Response.GetResponseStream()!);
                                errTxt = sr.ReadToEnd();
                            }
                            respBody = string.IsNullOrEmpty(errTxt) ? new { error = wex.Message } : json.DeserializeObject(errTxt);
                        }
                        catch (Exception ex)
                        {
                            status = 500;
                            respBody = new { error = ex.Message };
                        }

                        var replyBytes = Encoding.UTF8.GetBytes(json.Serialize(new { id = reqId, status, body = respBody }));
                        await ws.SendAsync(new ArraySegment<byte>(replyBytes), WebSocketMessageType.Text, true, CancellationToken.None);
                    }
                }
                catch (Exception ex)
                {
                    UI?.SetStep("tunnel", 20, "Reconnecting...", true);
                    UI?.SetStep("gateway", 20, "Offline", true);
                    Log("ERR", $"WebSocket disconnected: {ex.Message}");
                }
                await Task.Delay(5000);
            }
        });
    }

    static (Assembly acAsm, Type userSessionType, Type dbSettingType, object userSession, object dbSetting) OpenAcSession()
    {
        var acAsm = Assembly.LoadFrom(Path.Combine(AutoCountDir, "AutoCount.dll"));
        var dbServerTypeEnum = acAsm.GetType("AutoCount.Data.DBServerType") ?? throw new Exception("DBServerType not found");
        var sql2000Val = Enum.Parse(dbServerTypeEnum, "SQL2000");
        var dbSettingType = acAsm.GetType("AutoCount.Data.DBSetting") ?? throw new Exception("DBSetting not found");
        var dbSetting = Activator.CreateInstance(dbSettingType, sql2000Val, Server, Database) ?? throw new Exception("DBSetting init failed");
        var userSessionType = acAsm.GetType("AutoCount.Authentication.UserSession") ?? throw new Exception("UserSession not found");
        var userSession = Activator.CreateInstance(userSessionType, dbSetting) ?? throw new Exception("UserSession init failed");
        userSessionType.GetMethod("Login")?.Invoke(userSession, new object[] { AcUser, AcPassword });
        return (acAsm, userSessionType, dbSettingType, userSession, dbSetting);
    }

    static string NextItemCode()
    {
        var rows = Query("SELECT TOP 1 ItemCode FROM Item WHERE ItemCode NOT LIKE '%[^0-9]%' ORDER BY LEN(ItemCode) DESC, ItemCode DESC");
        if (rows.Count > 0 && int.TryParse(rows[0]["ItemCode"]?.ToString(), out int n))
            return (n + 1).ToString("D5");
        return "00001";
    }

    static string NextDebtorCode()
    {
        var rows = Query("SELECT TOP 1 AccNo FROM Debtor WHERE AccNo LIKE '300-A[0-9][0-9][0-9]%' ORDER BY AccNo DESC");
        if (rows.Count > 0 && rows[0]["AccNo"]?.ToString() is string last && int.TryParse(last.Substring(5), out int n))
            return $"300-A{(n + 1):D3}";
        return "300-A001";
    }

    static string NextCreditorCode()
    {
        var rows = Query("SELECT TOP 1 AccNo FROM Creditor WHERE AccNo LIKE '400-A[0-9][0-9][0-9]%' ORDER BY AccNo DESC");
        if (rows.Count > 0 && rows[0]["AccNo"]?.ToString() is string last && int.TryParse(last.Substring(5), out int n))
            return $"400-A{(n + 1):D3}";
        return "400-A001";
    }

    static Dictionary<string, object?> CreateCreditorViaSdk(Dictionary<string, object> body)
    {
        string accNo = body.TryGetValue("acc_no", out var a) ? a?.ToString()?.Trim() ?? "" : "";
        if (string.IsNullOrWhiteSpace(accNo) || accNo.Equals("AUTO", StringComparison.OrdinalIgnoreCase))
            accNo = NextCreditorCode();
        string companyName = body.TryGetValue("company_name", out var c) ? c?.ToString()?.Trim() ?? "" : "";
        string currency = body.TryGetValue("currency_code", out var cur) ? cur?.ToString() ?? "MYR" : "MYR";
        decimal creditLimit = body.TryGetValue("credit_limit", out var cl) && decimal.TryParse(cl?.ToString(), out var clv) ? clv : 30000m;
        if (string.IsNullOrWhiteSpace(companyName))
            throw new ArgumentException("company_name is required.");

        var (_, userSessionType, dbSettingType, userSession, dbSetting) = OpenAcSession();
        var acctAsm = Assembly.LoadFrom(Path.Combine(AutoCountDir, "AutoCount.Accounting.dll"));
        var cmdType = acctAsm.GetType("AutoCount.ARAP.Creditor.CreditorDataAccess") ?? throw new Exception("CreditorDataAccess not found");
        var cmd = cmdType.GetMethod("Create", new[] { userSessionType, dbSettingType })?.Invoke(null, new[] { userSession, dbSetting });
        var creditor = cmdType.GetMethod("NewCreditor")?.Invoke(cmd, null) ?? throw new Exception("NewCreditor failed");

        void SetProp(string name, object val) => creditor.GetType().GetProperty(name)?.SetValue(creditor, val);
        SetProp("ControlAccount", "400-0000");
        SetProp("AccNo", accNo);
        SetProp("CompanyName", companyName);
        SetProp("CurrencyCode", currency);
        SetProp("CreditLimit", creditLimit);

        var saveMethod = cmdType.GetMethod("SaveCreditor", new[] { creditor.GetType(), typeof(string) }) ?? throw new Exception("SaveCreditor not found");
        saveMethod.Invoke(cmd, new[] { creditor, AcUser });
        return new Dictionary<string, object?> { ["ok"] = true, ["acc_no"] = accNo, ["company_name"] = companyName };
    }

    static Dictionary<string, object?> CreatePurchaseInvoiceViaSdk(Dictionary<string, object> body)
    {
        string creditorCode = body.TryGetValue("creditor_code", out var cc) ? cc?.ToString()?.Trim() ?? "" : "";
        if (string.IsNullOrWhiteSpace(creditorCode))
            throw new ArgumentException("creditor_code is required.");

        var (_, userSessionType, dbSettingType, userSession, dbSetting) = OpenAcSession();
        var purAsm = Assembly.LoadFrom(Path.Combine(AutoCountDir, "AutoCount.Purchase.dll"));
        var cmdType = purAsm.GetType("AutoCount.Invoicing.Purchase.PurchaseInvoice.PurchaseInvoiceCommand") ?? throw new Exception("PurchaseInvoiceCommand not found");
        var cmd = cmdType.GetMethod("Create", new[] { userSessionType, dbSettingType })?.Invoke(null, new[] { userSession, dbSetting });
        var doc = cmdType.GetMethod("AddNew", Type.EmptyTypes)?.Invoke(cmd, null) ?? throw new Exception("AddNew failed");

        doc.GetType().GetProperty("CreditorCode")?.SetValue(doc, creditorCode);
        InitDocDates(doc);

        if (body.TryGetValue("items", out var itemsObj) && itemsObj is System.Collections.IEnumerable itemsList)
        {
            var addDetail = doc.GetType().GetMethod("AddDetail", Type.EmptyTypes) ?? throw new Exception("AddDetail not found");
            int lineCount = 0;
            foreach (var entry in itemsList)
            {
                if (entry is not Dictionary<string, object> lineDict) continue;
                string ic = lineDict.TryGetValue("item_code", out var icObj) ? icObj?.ToString()?.Trim() ?? "" : "";
                decimal qv = lineDict.TryGetValue("qty", out var qObj) && decimal.TryParse(qObj?.ToString(), out var qParsed) ? qParsed : 0m;
                if (string.IsNullOrWhiteSpace(ic) || qv <= 0m)
                    throw new ArgumentException("Each line item requires item_code and qty > 0.");

                var detail = addDetail.Invoke(doc, null)!;
                InitDocDates(detail);
                detail.GetType().GetProperty("ItemCode")?.SetValue(detail, ic);
                string uom = ResolveItemUom(ic, lineDict.TryGetValue("uom", out var uObj) ? uObj?.ToString() : null);
                detail.GetType().GetProperty("UOM")?.SetValue(detail, uom);
                detail.GetType().GetProperty("Qty")?.SetValue(detail, qv);
                if (lineDict.TryGetValue("unit_price", out var up) && decimal.TryParse(up?.ToString(), out var upv))
                    detail.GetType().GetProperty("UnitPrice")?.SetValue(detail, upv);
                lineCount++;
            }
            if (lineCount == 0) throw new ArgumentException("At least one line item is required.");
        }
        else
        {
            throw new ArgumentException("items array is required.");
        }

        InitDocDates(doc);
        var saveMethod = cmdType.GetMethods(BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance)
            .FirstOrDefault(m => m.Name == "SaveData" && m.GetParameters().Length == 1)
            ?? throw new Exception("PurchaseInvoiceCommand.SaveData not found");
        saveMethod.Invoke(cmd, new[] { doc });
        string? docNo = doc.GetType().GetProperty("DocNo")?.GetValue(doc)?.ToString();
        return new Dictionary<string, object?> { ["ok"] = true, ["doc_no"] = docNo, ["creditor_code"] = creditorCode };
    }

    static Dictionary<string, object?> CreateARPaymentViaSdk(Dictionary<string, object> body)
    {
        string debtorCode = body.TryGetValue("debtor_code", out var dc) ? dc?.ToString()?.Trim() ?? "" : "";
        decimal amount = body.TryGetValue("amount", out var am) && decimal.TryParse(am?.ToString(), out var amv) ? amv : 0m;
        if (string.IsNullOrWhiteSpace(debtorCode) || amount <= 0m)
            throw new ArgumentException("debtor_code and amount > 0 are required.");
        string method = body.TryGetValue("payment_method", out var pm) && !string.IsNullOrWhiteSpace(pm?.ToString()) ? pm!.ToString()!.Trim() : "CASH";
        string desc = body.TryGetValue("description", out var ds) && !string.IsNullOrWhiteSpace(ds?.ToString()) ? ds!.ToString()!.Trim() : "Payment received";

        var (_, userSessionType, dbSettingType, userSession, dbSetting) = OpenAcSession();
        var acctAsm = Assembly.LoadFrom(Path.Combine(AutoCountDir, "AutoCount.Accounting.dll"));
        var cmdType = acctAsm.GetType("AutoCount.ARAP.ARPayment.ARPaymentDataAccess") ?? throw new Exception("ARPaymentDataAccess not found");
        var cmd = cmdType.GetMethod("Create", new[] { userSessionType, dbSettingType })?.Invoke(null, new[] { userSession, dbSetting });
        var payment = cmdType.GetMethod("NewARPayment", Type.EmptyTypes)?.Invoke(cmd, null) ?? throw new Exception("NewARPayment failed");

        payment.GetType().GetProperty("DebtorCode")?.SetValue(payment, debtorCode);
        payment.GetType().GetProperty("DocDate")?.SetValue(payment, DateTime.Today);
        payment.GetType().GetProperty("Description")?.SetValue(payment, desc);

        var dtl = payment.GetType().GetMethod("NewDetail", Type.EmptyTypes)?.Invoke(payment, null) ?? throw new Exception("NewDetail failed");
        dtl.GetType().GetProperty("PaymentMethod")?.SetValue(dtl, method);
        dtl.GetType().GetProperty("PaymentAmt")?.SetValue(dtl, amount);

        InitDocDates(payment);
        var saveMethod = cmdType.GetMethod("SaveARPayment", new[] { payment.GetType(), typeof(string) }) ?? throw new Exception("SaveARPayment not found");
        saveMethod.Invoke(cmd, new[] { payment, AcUser });
        string? docNo = payment.GetType().GetProperty("DocNo")?.GetValue(payment)?.ToString();
        return new Dictionary<string, object?> { ["ok"] = true, ["doc_no"] = docNo, ["debtor_code"] = debtorCode, ["amount"] = amount };
    }

    static Dictionary<string, object?> CreateDebtorViaSdk(Dictionary<string, object> body)
    {
        string accNo = body.TryGetValue("acc_no", out var a) ? a?.ToString()?.Trim() ?? "" : "";
        if (string.IsNullOrWhiteSpace(accNo) || accNo.Equals("AUTO", StringComparison.OrdinalIgnoreCase))
            accNo = NextDebtorCode();
        string companyName = body.TryGetValue("company_name", out var c) ? c?.ToString()?.Trim() ?? "" : "";
        string currency = body.TryGetValue("currency_code", out var cur) ? cur?.ToString() ?? "MYR" : "MYR";
        string controlAcc = body.TryGetValue("control_account", out var ca) ? ca?.ToString() ?? "300-0000" : "300-0000";
        if (string.IsNullOrWhiteSpace(companyName))
            throw new ArgumentException("company_name is required.");

        var (_, userSessionType, dbSettingType, userSession, dbSetting) = OpenAcSession();
        var acctAsm = Assembly.LoadFrom(Path.Combine(AutoCountDir, "AutoCount.Accounting.dll"));
        var cmdType = acctAsm.GetType("AutoCount.ARAP.Debtor.DebtorDataAccess") ?? throw new Exception("DebtorDataAccess not found");
        var cmd = cmdType.GetMethod("Create", new[] { userSessionType, dbSettingType })?.Invoke(null, new[] { userSession, dbSetting });
        var debtor = cmdType.GetMethod("NewDebtor")?.Invoke(cmd, null) ?? throw new Exception("NewDebtor failed");

        void SetProp(string name, object val) => debtor.GetType().GetProperty(name)?.SetValue(debtor, val);
        SetProp("AccNo", accNo);
        SetProp("CompanyName", companyName);
        SetProp("CurrencyCode", currency);
        SetProp("ControlAccount", controlAcc);

        var saveMethod = cmdType.GetMethod("SaveDebtor", new[] { debtor.GetType(), typeof(string) }) ?? throw new Exception("SaveDebtor not found");
        saveMethod.Invoke(cmd, new[] { debtor, AcUser });
        return new Dictionary<string, object?> { ["ok"] = true, ["acc_no"] = accNo, ["company_name"] = companyName };
    }

    static Dictionary<string, object?> CreateItemViaSdk(Dictionary<string, object> body)
    {
        string itemCode = body.TryGetValue("item_code", out var ic) ? ic?.ToString()?.Trim() ?? "" : "";
        if (string.IsNullOrWhiteSpace(itemCode) || itemCode.Equals("AUTO", StringComparison.OrdinalIgnoreCase))
            itemCode = NextItemCode();
        string desc = body.TryGetValue("description", out var d) ? d?.ToString()?.Trim() ?? "" : "";
        string uom = body.TryGetValue("uom", out var u) ? u?.ToString()?.Trim() ?? "" : "";
        decimal price = body.TryGetValue("price", out var p) && decimal.TryParse(p?.ToString(), out var pv) ? pv : -1m;
        decimal stdCost = body.TryGetValue("standard_cost", out var sc) && decimal.TryParse(sc?.ToString(), out var scv) ? scv : 0m;
        if (string.IsNullOrWhiteSpace(desc) || string.IsNullOrWhiteSpace(uom) || price < 0m)
            throw new ArgumentException("description, uom, and price (>= 0) are required.");

        var (_, userSessionType, dbSettingType, userSession, dbSetting) = OpenAcSession();
        var acctAsm = Assembly.LoadFrom(Path.Combine(AutoCountDir, "AutoCount.Accounting.dll"));
        var cmdType = acctAsm.GetType("AutoCount.Stock.Item.ItemDataAccess") ?? throw new Exception("ItemDataAccess not found");
        var cmd = cmdType.GetMethod("Create", new[] { userSessionType, dbSettingType })?.Invoke(null, new[] { userSession, dbSetting });
        var item = cmdType.GetMethod("NewItem", Type.EmptyTypes)?.Invoke(cmd, null) ?? throw new Exception("NewItem failed");

        void SetProp(object target, string name, object val) => target.GetType().GetProperty(name)?.SetValue(target, val);
        SetProp(item, "ItemCode", itemCode);
        SetProp(item, "Description", desc);

        var uomRow = item.GetType().GetProperty("BaseUomRecord")?.GetValue(item)
            ?? item.GetType().GetMethod("NewUom", new[] { typeof(string), typeof(decimal) })?.Invoke(item, new object[] { uom, 1m })
            ?? throw new Exception("Unable to get/create BaseUomRecord");
        SetProp(uomRow, "Uom", uom);
        SetProp(uomRow, "Rate", 1m);
        SetProp(uomRow, "StandardSellingPrice", price);
        SetProp(uomRow, "StandardCost", stdCost);

        SetProp(item, "BaseUom", uom);
        SetProp(item, "SalesUom", uom);
        SetProp(item, "PurchaseUom", uom);
        SetProp(item, "ReportUom", uom);

        var saveMethod = cmdType.GetMethod("SaveData", new[] { item.GetType(), typeof(string) }) ?? throw new Exception("ItemDataAccess.SaveData not found");
        saveMethod.Invoke(cmd, new[] { item, AcUser });
        return new Dictionary<string, object?> { ["ok"] = true, ["item_code"] = itemCode, ["description"] = desc, ["uom"] = uom, ["price"] = price, ["standard_cost"] = stdCost };
    }

    static void InitDocDates(object obj)
    {
        var minSqlDate = new DateTime(1753, 1, 1);
        var docDateProp = obj.GetType().GetProperty("DocDate");
        if (docDateProp != null && docDateProp.CanWrite && (docDateProp.PropertyType == typeof(DateTime) || docDateProp.PropertyType == typeof(DateTime?)))
        {
            try { docDateProp.SetValue(obj, DateTime.Today); } catch { }
        }
        static void FixTableDates(System.Data.DataTable dt, DateTime minDate)
        {
            foreach (System.Data.DataColumn col in dt.Columns)
            {
                if (col.DataType == typeof(string) &&
                    (string.Equals(col.ColumnName, "CreatedUserID", StringComparison.OrdinalIgnoreCase) ||
                     string.Equals(col.ColumnName, "LastModifiedUserID", StringComparison.OrdinalIgnoreCase)))
                {
                    foreach (System.Data.DataRow row in dt.Rows)
                    {
                        if (row.RowState == System.Data.DataRowState.Deleted) continue;
                        try
                        {
                            var v = row[col];
                            if (v == null || v == DBNull.Value || string.IsNullOrWhiteSpace(v.ToString()))
                                row[col] = AcUser;
                        }
                        catch { }
                    }
                    continue;
                }
                if (col.DataType != typeof(DateTime)) continue;
                foreach (System.Data.DataRow row in dt.Rows)
                {
                    if (row.RowState == System.Data.DataRowState.Deleted) continue;
                    try
                    {
                        var v = row[col];
                        if (v is DateTime d && d < minDate)
                            row[col] = DateTime.Today;
                        else if ((v == null || v == DBNull.Value) && !col.AllowDBNull)
                            row[col] = DateTime.Today;
                    }
                    catch { }
                }
            }
        }
        foreach (var p in obj.GetType().GetProperties(BindingFlags.Public | BindingFlags.Instance))
        {
            if (!p.CanRead || p.GetIndexParameters().Length != 0) continue;
            if (typeof(System.Data.DataSet).IsAssignableFrom(p.PropertyType))
            {
                try
                {
                    if (p.GetValue(obj) is System.Data.DataSet ds)
                        foreach (System.Data.DataTable dt in ds.Tables)
                            FixTableDates(dt, minSqlDate);
                }
                catch { }
                continue;
            }
            if (typeof(System.Data.DataTable).IsAssignableFrom(p.PropertyType))
            {
                try
                {
                    if (p.GetValue(obj) is System.Data.DataTable dt)
                        FixTableDates(dt, minSqlDate);
                }
                catch { }
                continue;
            }
            if (!p.CanWrite) continue;
            if (p.PropertyType == typeof(DateTime))
            {
                try
                {
                    var val = (DateTime)(p.GetValue(obj) ?? DateTime.MinValue);
                    if (val < minSqlDate) p.SetValue(obj, DateTime.Today);
                }
                catch { }
            }
            else if (p.PropertyType == typeof(DateTime?))
            {
                try
                {
                    var val = (DateTime?)p.GetValue(obj);
                    if (val.HasValue && val.Value < minSqlDate) p.SetValue(obj, (DateTime?)DateTime.Today);
                }
                catch { }
            }
        }
    }

    static string ResolveItemUom(string itemCode, string? providedUom)
    {
        if (!string.IsNullOrWhiteSpace(providedUom))
            return providedUom!.Trim();
        var rows = Query("SELECT TOP 1 BaseUOM FROM Item WHERE ItemCode = @c", new SqlParameter("@c", itemCode));
        if (rows.Count > 0 && rows[0].TryGetValue("BaseUOM", out var val) && !string.IsNullOrWhiteSpace(val?.ToString()))
            return val!.ToString()!.Trim();
        return "UNIT";
    }

    static Dictionary<string, object?> CreateSalesDocViaSdk(string cmdClassName, Dictionary<string, object> body)
    {
        string debtorCode = body.TryGetValue("debtor_code", out var dc) ? dc?.ToString() ?? "" : "";
        if (string.IsNullOrWhiteSpace(debtorCode))
            throw new ArgumentException("debtor_code is required.");

        var (_, userSessionType, dbSettingType, userSession, dbSetting) = OpenAcSession();
        var salesAsm = Assembly.LoadFrom(Path.Combine(AutoCountDir, "AutoCount.Sales.dll"));
        var cmdType = salesAsm.GetType(cmdClassName) ?? throw new Exception($"{cmdClassName} not found");
        var cmd = cmdType.GetMethod("Create", new[] { userSessionType, dbSettingType })?.Invoke(null, new[] { userSession, dbSetting });
        var doc = cmdType.GetMethod("AddNew", Type.EmptyTypes)?.Invoke(cmd, null) ?? throw new Exception("AddNew failed");

        doc.GetType().GetProperty("DebtorCode")?.SetValue(doc, debtorCode);
        InitDocDates(doc);

        if (body.TryGetValue("items", out var itemsObj) && itemsObj is System.Collections.IEnumerable itemsList)
        {
            var addDetail = doc.GetType().GetMethod("AddDetail", Type.EmptyTypes) ?? throw new Exception("AddDetail not found");
            int lineCount = 0;
            foreach (var entry in itemsList)
            {
                if (entry is not Dictionary<string, object> lineDict) continue;
                string ic = lineDict.TryGetValue("item_code", out var icObj) ? icObj?.ToString()?.Trim() ?? "" : "";
                decimal qv = lineDict.TryGetValue("qty", out var qObj) && decimal.TryParse(qObj?.ToString(), out var qParsed) ? qParsed : 0m;
                if (string.IsNullOrWhiteSpace(ic) || qv <= 0m)
                    throw new ArgumentException("Each line item requires item_code and qty > 0.");

                var detail = addDetail.Invoke(doc, null)!;
                InitDocDates(detail);
                detail.GetType().GetProperty("ItemCode")?.SetValue(detail, ic);
                string uom = ResolveItemUom(ic, lineDict.TryGetValue("uom", out var uObj) ? uObj?.ToString() : null);
                detail.GetType().GetProperty("UOM")?.SetValue(detail, uom);
                detail.GetType().GetProperty("Qty")?.SetValue(detail, qv);
                if (lineDict.TryGetValue("unit_price", out var up) && decimal.TryParse(up?.ToString(), out var upv))
                    detail.GetType().GetProperty("UnitPrice")?.SetValue(detail, upv);
                lineCount++;
            }
            if (lineCount == 0) throw new ArgumentException("At least one line item is required.");
        }
        else
        {
            throw new ArgumentException("items array is required.");
        }

        InitDocDates(doc);
        var saveMethod = cmdType.GetMethods(BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance)
            .FirstOrDefault(m => m.Name == "SaveData" && m.GetParameters().Length == 1)
            ?? throw new Exception($"{cmdClassName}.SaveData not found");
        saveMethod.Invoke(cmd, new[] { doc });
        string? docNo = doc.GetType().GetProperty("DocNo")?.GetValue(doc)?.ToString();
        return new Dictionary<string, object?> { ["ok"] = true, ["doc_no"] = docNo, ["debtor_code"] = debtorCode };
    }

    static Dictionary<string, object?> CreateStockAdjustmentViaSdk(Dictionary<string, object> body)
    {
        var (_, userSessionType, dbSettingType, userSession, dbSetting) = OpenAcSession();
        var stockAsm = Assembly.LoadFrom(Path.Combine(AutoCountDir, "AutoCount.Stock.dll"));
        var cmdType = stockAsm.GetType("AutoCount.Stock.StockAdjustment.StockAdjustmentCommand") ?? throw new Exception("StockAdjustmentCommand not found");
        var cmd = cmdType.GetMethod("Create", new[] { userSessionType, dbSettingType })?.Invoke(null, new[] { userSession, dbSetting });
        var doc = cmdType.GetMethod("AddNew", Type.EmptyTypes)?.Invoke(cmd, null) ?? throw new Exception("AddNew failed");

        InitDocDates(doc);
        if (body.TryGetValue("description", out var descObj) && !string.IsNullOrWhiteSpace(descObj?.ToString()))
            doc.GetType().GetProperty("Description")?.SetValue(doc, descObj!.ToString());

        if (body.TryGetValue("items", out var itemsObj) && itemsObj is System.Collections.IEnumerable itemsList)
        {
            var addDetail = doc.GetType().GetMethod("AddDetail", Type.EmptyTypes) ?? throw new Exception("AddDetail not found");
            int lineCount = 0;
            foreach (var entry in itemsList)
            {
                if (entry is not Dictionary<string, object> lineDict) continue;
                string ic = lineDict.TryGetValue("item_code", out var icObj) ? icObj?.ToString()?.Trim() ?? "" : "";
                decimal qv = lineDict.TryGetValue("qty", out var qObj) && decimal.TryParse(qObj?.ToString(), out var qParsed) ? qParsed : 0m;
                if (string.IsNullOrWhiteSpace(ic) || qv == 0m)
                    throw new ArgumentException("Each line item requires item_code and non-zero qty.");

                var detail = addDetail.Invoke(doc, null)!;
                InitDocDates(detail);
                detail.GetType().GetProperty("ItemCode")?.SetValue(detail, ic);
                string loc = lineDict.TryGetValue("location", out var lObj) && !string.IsNullOrWhiteSpace(lObj?.ToString()) ? lObj!.ToString()!.Trim() : "HQ";
                detail.GetType().GetProperty("Location")?.SetValue(detail, loc);
                string uom = ResolveItemUom(ic, lineDict.TryGetValue("uom", out var uObj) ? uObj?.ToString() : null);
                detail.GetType().GetProperty("UOM")?.SetValue(detail, uom);
                detail.GetType().GetProperty("Qty")?.SetValue(detail, qv);
                if (lineDict.TryGetValue("unit_cost", out var uc) && decimal.TryParse(uc?.ToString(), out var ucv))
                    detail.GetType().GetProperty("UnitCost")?.SetValue(detail, ucv);
                lineCount++;
            }
            if (lineCount == 0) throw new ArgumentException("At least one line item is required.");
        }
        else
        {
            throw new ArgumentException("items array is required.");
        }

        InitDocDates(doc);
        var saveMethod = cmdType.GetMethods(BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance)
            .FirstOrDefault(m => m.Name == "SaveData" && m.GetParameters().Length == 1)
            ?? throw new Exception("StockAdjustmentCommand.SaveData not found");
        saveMethod.Invoke(cmd, new[] { doc });
        string? docNo = doc.GetType().GetProperty("DocNo")?.GetValue(doc)?.ToString();
        return new Dictionary<string, object?> { ["ok"] = true, ["doc_no"] = docNo };
    }

    static Dictionary<string, object?> GetDocDetail(string docNo)
    {
        if (string.IsNullOrWhiteSpace(docNo))
            throw new ArgumentException("doc_no is required.");
        docNo = docNo.Trim();

        string companyName = "DEMO COMPANY";
        try
        {
            var prof = Query("SELECT TOP 1 CompanyName FROM Profile");
            if (prof.Count > 0 && prof[0].TryGetValue("CompanyName", out var cn) && !string.IsNullOrWhiteSpace(cn?.ToString()))
                companyName = cn!.ToString()!.Trim();
        }
        catch { }

        var company = new Dictionary<string, object?> { ["companyName"] = companyName, ["homeCurrency"] = "MYR" };

        var tables = new[]
        {
            ("IV", "IVDTL", "INVOICE"),
            ("SO", "SODTL", "SALES ORDER"),
            ("DO", "DODTL", "DELIVERY ORDER"),
            ("QT", "QTDTL", "QUOTATION"),
            ("CN", "CNDTL", "CREDIT NOTE")
        };

        foreach (var (masterTable, dtlTable, title) in tables)
        {
            var mRows = Query(
                $"SELECT TOP 1 m.DocKey, m.DocNo, m.DocDate, m.DebtorCode, ISNULL(d.CompanyName, m.DebtorName) AS DebtorName, ISNULL(d.Phone1, '') AS Phone1, ISNULL(m.NetTotal, 0) AS NetTotal, ISNULL(m.Tax, 0) AS Tax FROM {masterTable} m LEFT JOIN Debtor d ON m.DebtorCode = d.AccNo WHERE m.DocNo = @docNo",
                new SqlParameter("@docNo", docNo)
            );
            if (mRows.Count == 0) continue;

            var m = mRows[0];
            var docKey = m["DocKey"];
            var dRows = Query(
                $"SELECT ItemCode, Description, UOM, Qty, UnitPrice, SubTotal FROM {dtlTable} WHERE DocKey = @docKey ORDER BY Seq",
                new SqlParameter("@docKey", docKey ?? DBNull.Value)
            );

            decimal netTotal = Convert.ToDecimal(m["NetTotal"] ?? 0m);
            decimal tax = Convert.ToDecimal(m["Tax"] ?? 0m);
            string docDateStr = m["DocDate"] is DateTime dtVal ? dtVal.ToString("yyyy-MM-dd") : (m["DocDate"]?.ToString() ?? "");

            var master = new Dictionary<string, object?>
            {
                ["docNo"] = m["DocNo"]?.ToString() ?? docNo,
                ["docDate"] = docDateStr,
                ["debtorCode"] = m["DebtorCode"]?.ToString() ?? "",
                ["debtorName"] = m["DebtorName"]?.ToString() ?? "",
                ["phone1"] = m["Phone1"]?.ToString() ?? "",
                ["netTotal"] = netTotal,
                ["tax"] = tax,
                ["totalExTax"] = netTotal - tax,
                ["currencyCode"] = "MYR"
            };

            var details = new List<Dictionary<string, object?>>();
            foreach (var r in dRows)
            {
                details.Add(new Dictionary<string, object?>
                {
                    ["itemCode"] = r["ItemCode"]?.ToString() ?? "",
                    ["description"] = r["Description"]?.ToString() ?? "",
                    ["unit"] = r["UOM"]?.ToString() ?? "",
                    ["qty"] = Convert.ToDecimal(r["Qty"] ?? 0m),
                    ["unitPrice"] = Convert.ToDecimal(r["UnitPrice"] ?? 0m),
                    ["subTotal"] = Convert.ToDecimal(r["SubTotal"] ?? 0m)
                });
            }

            return new Dictionary<string, object?>
            {
                ["ok"] = true,
                ["title"] = title,
                ["company"] = company,
                ["master"] = master,
                ["details"] = details
            };
        }

        throw new Exception($"Document '{docNo}' not found.");
    }

    static Dictionary<string, object?> ExportNativeDocPdfViaSdk(string docNo)
    {
        if (string.IsNullOrWhiteSpace(docNo))
            throw new ArgumentException("doc_no is required.");
        docNo = docNo.Trim();

        var docSpecs = new[]
        {
            ("IV", "AutoCount.Sales.dll", "AutoCount.Invoicing.Sales.Invoice.InvoiceCommand", "Invoice"),
            ("SO", "AutoCount.Sales.dll", "AutoCount.Invoicing.Sales.SalesOrder.SalesOrderCommand", "Sales Order"),
            ("DO", "AutoCount.Sales.dll", "AutoCount.Invoicing.Sales.DeliveryOrder.DeliveryOrderCommand", "Delivery Order"),
            ("QT", "AutoCount.Sales.dll", "AutoCount.Invoicing.Sales.Quotation.QuotationCommand", "Quotation"),
            ("CN", "AutoCount.Sales.dll", "AutoCount.Invoicing.Sales.CreditNote.CreditNoteCommand", "Credit Note"),
            ("PI", "AutoCount.Purchase.dll", "AutoCount.Invoicing.Purchase.PurchaseInvoice.PurchaseInvoiceCommand", "Purchase Invoice")
        };

        string? dllName = null;
        string? cmdClassName = null;
        string? reportType = null;
        foreach (var (tbl, dll, cls, rt) in docSpecs)
        {
            var found = Query($"SELECT TOP 1 DocNo FROM {tbl} WHERE DocNo = @docNo", new SqlParameter("@docNo", docNo));
            if (found.Count > 0)
            {
                dllName = dll;
                cmdClassName = cls;
                reportType = rt;
                break;
            }
        }
        if (dllName == null || cmdClassName == null || reportType == null)
            throw new Exception($"Document '{docNo}' not found.");

        var candidates = new List<string>();
        void AddCandidate(string? n)
        {
            if (string.IsNullOrWhiteSpace(n)) return;
            string t = n!.Trim();
            if (!candidates.Any(c => string.Equals(c, t, StringComparison.OrdinalIgnoreCase)))
                candidates.Add(t);
        }

        // Confirmed system report name first (e.g., "Invoice", "Sales Order", etc.)
        AddCandidate(reportType);

        // 1 & 2. Schema-agnostic scan of DefaultReport and Report tables
        var debugSamples = new List<string>();
        foreach (var tblName in new[] { "DefaultReport", "Report" })
        {
            try
            {
                var colRows = Query(
                    "SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = @t AND DATA_TYPE IN ('varchar','nvarchar','char','nchar')",
                    new SqlParameter("@t", tblName)
                );
                var cols = colRows.Select(c => c["COLUMN_NAME"]?.ToString() ?? "").Where(c => !string.IsNullOrWhiteSpace(c)).ToList();
                if (cols.Count == 0) continue;
                string colList = string.Join(", ", cols.Select(c => $"[{c}]"));
                var rows = Query($"SELECT TOP 100 {colList} FROM [{tblName}]");
                int addedSamples = 0;
                foreach (var r in rows)
                {
                    bool matches = r.Values.Any(v => (v?.ToString() ?? "").IndexOf(reportType, StringComparison.OrdinalIgnoreCase) >= 0);
                    if (!matches) continue;
                    foreach (var kv in r)
                    {
                        if (kv.Key.IndexOf("Name", StringComparison.OrdinalIgnoreCase) >= 0 ||
                            (kv.Key.IndexOf("Report", StringComparison.OrdinalIgnoreCase) >= 0 && kv.Key.IndexOf("Type", StringComparison.OrdinalIgnoreCase) < 0))
                        {
                            var valStr = kv.Value?.ToString()?.Trim();
                            if (!string.IsNullOrWhiteSpace(valStr) && valStr.Length < 100)
                                AddCandidate(valStr);
                        }
                    }
                    if (addedSamples < 5)
                    {
                        var summary = string.Join(", ", r.Where(kv => kv.Value != null && !(kv.Value is byte[]) && (kv.Value.ToString()?.Length ?? 0) < 60).Select(kv => $"{kv.Key}={kv.Value}"));
                        debugSamples.Add($"{tblName}:{{{summary}}}");
                        addedSamples++;
                    }
                }
                if (addedSamples == 0 && tblName == "DefaultReport")
                {
                    foreach (var r in rows.Take(3))
                    {
                        var summary = string.Join(", ", r.Where(kv => kv.Value != null && !(kv.Value is byte[]) && (kv.Value.ToString()?.Length ?? 0) < 60).Select(kv => $"{kv.Key}={kv.Value}"));
                        debugSamples.Add($"SAMPLE {tblName}:{{{summary}}}");
                    }
                }
            }
            catch (Exception ex)
            {
                debugSamples.Add($"{tblName} ERR:{ex.Message}");
            }
        }

        var (_, userSessionType, dbSettingType, userSession, dbSetting) = OpenAcSession();
        string prevDir = Directory.GetCurrentDirectory();
        if (Directory.Exists(AutoCountDir))
            Directory.SetCurrentDirectory(AutoCountDir);

        string tmpPdf = Path.Combine(Path.GetTempPath(), $"ac_{Guid.NewGuid():N}.pdf");
        try
        {
            if (!_subProjectStarted)
            {
                try
                {
                    var meAsm = Assembly.LoadFrom(Path.Combine(AutoCountDir, "AutoCount.MainEntry.dll"));
                    Type[] meTypes;
                    try { meTypes = meAsm.GetTypes(); }
                    catch (ReflectionTypeLoadException rtle) { meTypes = rtle.Types.Where(x => x != null).ToArray()!; }
                    foreach (var mt in meTypes)
                    {
                        var spm = mt.GetMethods(BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Static | BindingFlags.Instance)
                            .FirstOrDefault(m => m.Name == "SubProjectStartup");
                        if (spm == null) continue;
                        object? target = spm.IsStatic
                            ? null
                            : mt.GetProperty("Default", BindingFlags.Public | BindingFlags.Static)?.GetValue(null)
                              ?? Activator.CreateInstance(mt);
                        var ps = spm.GetParameters();
                        if (ps.Length == 1 && ps[0].ParameterType.IsAssignableFrom(userSessionType))
                        {
                            spm.Invoke(target, new object[] { userSession });
                            _subProjectStarted = true;
                            debugSamples.Add($"SubProjectStartup OK:{mt.FullName}");
                            break;
                        }
                        if (ps.Length == 0)
                        {
                            spm.Invoke(target, null);
                            _subProjectStarted = true;
                            debugSamples.Add($"SubProjectStartup OK:{mt.FullName}()");
                            break;
                        }
                    }
                }
                catch (Exception spEx)
                {
                    debugSamples.Add($"SubProjectStartup ERR:{spEx.InnerException?.Message ?? spEx.Message}");
                }
                _subProjectStarted = true;
            }

            var docAsm = Assembly.LoadFrom(Path.Combine(AutoCountDir, dllName));
        var cmdType = docAsm.GetType(cmdClassName) ?? throw new Exception($"{cmdClassName} not found");
        var cmd = cmdType.GetMethod("Create", new[] { userSessionType, dbSettingType })?.Invoke(null, new[] { userSession, dbSetting })
            ?? throw new Exception($"{cmdClassName}.Create failed");
        var viewMethod = cmdType.GetMethod("View", new[] { typeof(string) }) ?? throw new Exception($"{cmdClassName}.View(string) not found");
        var doc = viewMethod.Invoke(cmd, new object[] { docNo }) ?? throw new Exception($"Document '{docNo}' could not be loaded via SDK.");

        var uiAsm = Assembly.LoadFrom(Path.Combine(AutoCountDir, "AutoCount.UI.dll"));
        var reportToolType = uiAsm.GetType("AutoCount.Report.ReportTool") ?? throw new Exception("AutoCount.Report.ReportTool not found");
        var exportFmtType = uiAsm.GetType("AutoCount.Report.ExportFormat") ?? throw new Exception("AutoCount.Report.ExportFormat not found");
        var exportMethod = reportToolType.GetMethods(BindingFlags.Public | BindingFlags.Static)
            .FirstOrDefault(m => m.Name == "ExportReportByName" && m.GetParameters().Length == 7)
            ?? throw new Exception("ReportTool.ExportReportByName not found");

        var exportParams = exportMethod.GetParameters();
        var basicOptType = exportParams[3].ParameterType;
        var reportOption = Activator.CreateInstance(basicOptType)!;
        var reportInfoType = exportParams[4].ParameterType;
        var reportInfo = Activator.CreateInstance(reportInfoType, reportType, "", "", "");

        // 3. ReportTool.SelectReport
        var selectMethod = reportToolType.GetMethod("SelectReport", BindingFlags.Public | BindingFlags.Static);
        if (selectMethod != null)
        {
            try
            {
                var selected = selectMethod.Invoke(null, new object?[] { reportType, doc, userSession, true, reportOption });
                if (selected is System.Collections.IEnumerable list)
                {
                    foreach (var item in list)
                    {
                        if (item == null) continue;
                        var nProp = item.GetType().GetProperty("Name") ?? item.GetType().GetProperty("ReportName");
                        AddCandidate(nProp?.GetValue(item)?.ToString() ?? item.ToString());
                    }
                }
            }
            catch { }
        }

        // 4. Built-in AutoCount defaults
        string[] builtins = reportType switch
        {
            "Invoice" => new[] { "Standard Invoice", "Full Tax Invoice", "Invoice (Item)", "Invoice" },
            "Sales Order" => new[] { "Standard Sales Order", "Sales Order" },
            "Delivery Order" => new[] { "Standard Delivery Order", "Delivery Order" },
            "Quotation" => new[] { "Standard Quotation", "Quotation" },
            "Credit Note" => new[] { "Standard Credit Note", "Credit Note" },
            "Purchase Invoice" => new[] { "Standard Purchase Invoice", "Purchase Invoice" },
            _ => new[] { reportType }
        };
        foreach (var b in builtins) AddCandidate(b);

        var pdfFmt = Enum.Parse(exportFmtType, "Pdf");
        string? lastErr = null;
        string? usedReport = null;
        foreach (var cand in candidates)
        {
            try
            {
                if (File.Exists(tmpPdf)) File.Delete(tmpPdf);
                exportMethod.Invoke(null, new object?[] { cand, doc, userSession, reportOption, reportInfo, tmpPdf, pdfFmt });
                if (File.Exists(tmpPdf) && new FileInfo(tmpPdf).Length > 0)
                {
                    usedReport = cand;
                    break;
                }
            }
            catch (Exception ex)
            {
                lastErr = ex.InnerException?.Message ?? ex.Message;
            }
        }

        if (usedReport == null)
        {
            throw new Exception($"No matching report found for '{reportType}'. Tried: [{string.Join(", ", candidates)}]. Samples: [{string.Join(" | ", debugSamples)}]. Last error: {lastErr}");
        }

        var pdfBytes = File.ReadAllBytes(tmpPdf);
        return new Dictionary<string, object?>
        {
            ["ok"] = true,
            ["doc_no"] = docNo,
            ["report_name"] = usedReport,
            ["pdf_base64"] = Convert.ToBase64String(pdfBytes)
        };
        }
        finally
        {
            try { if (File.Exists(tmpPdf)) File.Delete(tmpPdf); } catch { }
            try { Directory.SetCurrentDirectory(prevDir); } catch { }
        }
    }

    static void StartServer()
    {
        try
        {
            var info = Query("SELECT DB_NAME() AS db");
            UI?.SetStep("sql", 100, "100% Complete", false);
            Log("OK", $"SQL Server connected: {Server} ({info[0]["db"]})");
        }
        catch (Exception ex)
        {
            UI?.SetStep("sql", 25, "Error (SQL Stopped)", true);
            Log("ERR", $"SQL Server failed: {ex.Message}");
        }

        var listener = new HttpListener();
        listener.Prefixes.Add("http://localhost:8000/");
        listener.Start();
        Log("OK", "Bridge listening on http://localhost:8000");

        StartWebSocketBridge();

        var json = new JavaScriptSerializer { MaxJsonLength = int.MaxValue };
        while (true)
        {
            var ctx = listener.GetContext();
            Task.Run(() =>
            {
                string path = ctx.Request.Url?.AbsolutePath ?? "";
                string method = ctx.Request.HttpMethod;
                try
                {
                    object result;
                    int status = 200;
                    if (method == "POST" && path is "/debtors" or "/items" or "/sales-orders" or "/delivery-orders" or "/invoices" or "/stock-adjustments" or "/quotations" or "/credit-notes" or "/purchase-invoices" or "/creditors" or "/ar-payments")
                    {
                        using var sr = new StreamReader(ctx.Request.InputStream, Encoding.UTF8);
                        var body = json.Deserialize<Dictionary<string, object>>(sr.ReadToEnd()) ?? new();
                        lock (SdkLock)
                        {
                            object? staResult = null;
                            Exception? staEx = null;
                            var t = new Thread(() =>
                            {
                                object RunSdk() => path switch
                                {
                                    "/debtors" => CreateDebtorViaSdk(body),
                                    "/items" => CreateItemViaSdk(body),
                                    "/sales-orders" => CreateSalesDocViaSdk("AutoCount.Invoicing.Sales.SalesOrder.SalesOrderCommand", body),
                                    "/delivery-orders" => CreateSalesDocViaSdk("AutoCount.Invoicing.Sales.DeliveryOrder.DeliveryOrderCommand", body),
                                    "/invoices" => CreateSalesDocViaSdk("AutoCount.Invoicing.Sales.Invoice.InvoiceCommand", body),
                                    "/quotations" => CreateSalesDocViaSdk("AutoCount.Invoicing.Sales.Quotation.QuotationCommand", body),
                                    "/credit-notes" => CreateSalesDocViaSdk("AutoCount.Invoicing.Sales.CreditNote.CreditNoteCommand", body),
                                    "/purchase-invoices" => CreatePurchaseInvoiceViaSdk(body),
                                    "/creditors" => CreateCreditorViaSdk(body),
                                    "/ar-payments" => CreateARPaymentViaSdk(body),
                                    "/stock-adjustments" => CreateStockAdjustmentViaSdk(body),
                                    _ => new { error = "Not found" }
                                };
                                try
                                {
                                    try { staResult = RunSdk(); }
                                    catch (Exception ex) when ((ex.InnerException?.Message ?? ex.Message).Contains("AutoCount Server"))
                                    {
                                        staResult = RunSdk();
                                    }
                                }
                                catch (Exception ex) { staEx = ex; }
                            });
                            t.SetApartmentState(ApartmentState.STA);
                            t.Start();
                            t.Join();
                            if (staEx != null) throw staEx;
                            result = staResult!;
                        }
                    }
                    else if (method == "GET" && path == "/doc-pdf")
                    {
                        string docNo = ctx.Request.QueryString["doc_no"] ?? "";
                        lock (SdkLock)
                        {
                            object? staResult = null;
                            Exception? staEx = null;
                            var t = new Thread(() =>
                            {
                                try
                                {
                                    try { staResult = ExportNativeDocPdfViaSdk(docNo); }
                                    catch (Exception ex) when ((ex.InnerException?.Message ?? ex.Message).Contains("AutoCount Server"))
                                    {
                                        staResult = ExportNativeDocPdfViaSdk(docNo);
                                    }
                                }
                                catch (Exception ex) { staEx = ex; }
                            });
                            t.SetApartmentState(ApartmentState.STA);
                            t.Start();
                            t.Join();
                            if (staEx != null) throw staEx;
                            result = staResult!;
                        }
                    }
                    else
                    {
                        var (limit, search) = ParseQuery(ctx.Request);
                        int days = int.TryParse(ctx.Request.QueryString["days"], out var d) ? d : 30;
                        string like = $"%{search}%";
                        string prefix = $"{search}%";
                        SqlParameter P() => new("@s", like);
                        SqlParameter Px() => new("@p", prefix);
                        result = path switch
                        {
                            "/health" => new { connected = true, server = Server, database = Database, tunnel_url = TunnelUrl },
                            "/debtors" => Query($"SELECT TOP {limit} AccNo, CompanyName, CurrencyCode, CreditLimit FROM Debtor WHERE (@p = '%' OR AccNo LIKE @p OR CompanyName LIKE @s) ORDER BY AccNo", Px(), P()),
                            "/creditors" => Query($"SELECT TOP {limit} AccNo, CompanyName, CurrencyCode, CreditLimit FROM Creditor WHERE (@p = '%' OR AccNo LIKE @p OR CompanyName LIKE @s) ORDER BY AccNo", Px(), P()),
                            "/items" => Query($"SELECT TOP {limit} i.ItemCode, i.Description, i.ItemGroup, i.BaseUOM, ISNULL(u.Price, 0) AS Price, ISNULL(u.Cost, 0) AS StandardCost FROM Item i LEFT JOIN ItemUOM u ON i.ItemCode = u.ItemCode AND i.BaseUOM = u.UOM WHERE (@p = '%' OR i.ItemCode LIKE @p OR i.Description LIKE @s) ORDER BY i.ItemCode", Px(), P()),
                            "/sales-orders" => Query($"SELECT TOP {limit} DocKey, DocNo, DocDate, DebtorCode, DebtorName, NetTotal FROM SO WHERE (@p = '%' OR DocNo LIKE @p OR DebtorName LIKE @s) ORDER BY DocDate DESC", Px(), P()),
                            "/delivery-orders" => Query($"SELECT TOP {limit} DocKey, DocNo, DocDate, DebtorCode, DebtorName, NetTotal FROM DO WHERE (@p = '%' OR DocNo LIKE @p OR DebtorName LIKE @s) ORDER BY DocDate DESC", Px(), P()),
                            "/quotations" => Query($"SELECT TOP {limit} DocKey, DocNo, DocDate, DebtorCode, DebtorName, NetTotal FROM QT WHERE (@p = '%' OR DocNo LIKE @p OR DebtorName LIKE @s) ORDER BY DocDate DESC", Px(), P()),
                            "/credit-notes" => Query($"SELECT TOP {limit} DocKey, DocNo, DocDate, DebtorCode, DebtorName, NetTotal FROM CN WHERE (@p = '%' OR DocNo LIKE @p OR DebtorName LIKE @s) ORDER BY DocDate DESC", Px(), P()),
                            "/purchase-orders" => Query($"SELECT TOP {limit} DocKey, DocNo, DocDate, CreditorCode, CreditorName, NetTotal FROM PO WHERE (@p = '%' OR DocNo LIKE @p OR CreditorName LIKE @s) ORDER BY DocDate DESC", Px(), P()),
                            "/purchase-invoices" => Query($"SELECT TOP {limit} DocKey, DocNo, DocDate, CreditorCode, CreditorName, NetTotal FROM PI WHERE (@p = '%' OR DocNo LIKE @p OR CreditorName LIKE @s) ORDER BY DocDate DESC", Px(), P()),
                            "/invoices" => Query($"SELECT TOP {limit} DocKey, DocNo, DocDate, DebtorCode, DebtorName, NetTotal FROM IV WHERE (@p = '%' OR DocNo LIKE @p OR DebtorName LIKE @s) ORDER BY DocDate DESC", Px(), P()),
                            "/accounts" => Query($"SELECT TOP {limit} AccNo, Description, AccType, SpecialAccType FROM GLMast WHERE (@p = '%' OR AccNo LIKE @p OR Description LIKE @s) ORDER BY AccNo", Px(), P()),
                            "/stock-balance" => Query($"SELECT TOP {limit} i.ItemCode, i.Description, i.BaseUOM, ISNULL(u.Price, 0) AS Price, ISNULL(SUM(b.BalQty), 0) AS BalQty FROM Item i LEFT JOIN ItemUOM u ON i.ItemCode = u.ItemCode AND i.BaseUOM = u.UOM LEFT JOIN ItemBatchBalQty b ON i.ItemCode = b.ItemCode WHERE (@p = '%' OR i.ItemCode LIKE @p OR i.Description LIKE @s) GROUP BY i.ItemCode, i.Description, i.BaseUOM, u.Price ORDER BY i.ItemCode", Px(), P()),
                            "/ar-aging" => Query($"SELECT TOP {limit} DebtorCode, COUNT(*) AS OpenInvoices, SUM(Outstanding) AS TotalOutstanding FROM ARInvoice WHERE Outstanding > 0 AND (@p = '%' OR DebtorCode LIKE @p) GROUP BY DebtorCode ORDER BY TotalOutstanding DESC", Px()),
                            "/doc-detail" => GetDocDetail(ctx.Request.QueryString["doc_no"] ?? ""),
                            "/sales-summary" => days > 0
                                ? Query("SELECT COUNT(*) AS InvoiceCount, ISNULL(SUM(NetTotal), 0) AS TotalSales, @d AS Days FROM IV WHERE Cancelled = 'F' AND DocDate >= DATEADD(day, -@d, GETDATE())", new SqlParameter("@d", days))
                                : Query("SELECT COUNT(*) AS InvoiceCount, ISNULL(SUM(NetTotal), 0) AS TotalSales, 0 AS Days FROM IV WHERE Cancelled = 'F'"),
                            _ => new { error = "Not found" }
                        };
                        status = path is "/health" or "/debtors" or "/creditors" or "/items" or "/sales-orders" or "/delivery-orders" or "/quotations" or "/credit-notes" or "/purchase-orders" or "/purchase-invoices" or "/invoices" or "/accounts" or "/stock-balance" or "/ar-aging" or "/sales-summary" or "/doc-detail" ? 200 : 404;
                    }
                    Log("REQ", $"{method} {path} -> {status}");
                    ctx.Response.StatusCode = status;
                    var bytes = Encoding.UTF8.GetBytes(json.Serialize(result));
                    ctx.Response.ContentType = "application/json; charset=utf-8";
                    ctx.Response.OutputStream.Write(bytes, 0, bytes.Length);
                }
                catch (Exception ex)
                {
                    Log("ERR", $"{method} {path} -> {ex.InnerException?.Message ?? ex.Message}");
                    ctx.Response.StatusCode = 500;
                    var bytes = Encoding.UTF8.GetBytes(json.Serialize(new { error = ex.InnerException?.Message ?? ex.Message }));
                    ctx.Response.ContentType = "application/json; charset=utf-8";
                    ctx.Response.OutputStream.Write(bytes, 0, bytes.Length);
                }
                finally { ctx.Response.Close(); }
            });
        }
    }

    [STAThread]
    static void Main()
    {
        AppDomain.CurrentDomain.AssemblyResolve += (_, args) =>
        {
            string name = new AssemblyName(args.Name).Name + ".dll";
            string path = Path.Combine(AutoCountDir, name);
            return File.Exists(path) ? Assembly.LoadFrom(path) : null;
        };

        AppDomain.CurrentDomain.UnhandledException += (_, e) =>
            File.AppendAllText(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "bridge_crash.log"), $"[{DateTime.Now}] Unhandled: {e.ExceptionObject}\n");
        Application.ThreadException += (_, e) =>
            File.AppendAllText(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "bridge_crash.log"), $"[{DateTime.Now}] Thread: {e.Exception}\n");

        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        UI = new BridgeForm();
        UI.Shown += (_, _) => Task.Run(() => StartServer());
        Application.ApplicationExit += (_, _) => { _running = false; };
        Application.Run(UI);
    }
}

class BridgeForm : Form
{
    readonly Label _overallLbl, _uptimeLbl;
    readonly Label _sqlPill, _tunnelPill, _gwPill;
    readonly bool[] _states = { false, false, false };
    readonly TextBox _urlBox;
    readonly RichTextBox _logBox;
    readonly Button _toggleBtn, _copyLogsBtn;
    readonly NotifyIcon _tray;
    readonly DateTime _startedAt = DateTime.Now;
    bool _logsVisible = false;

    public BridgeForm()
    {
        Text = $"AutoCount Bridge Manager v{Program.BridgeVersion}";
        Size = new Size(580, 440);
        FormBorderStyle = FormBorderStyle.FixedSingle;
        MaximizeBox = false;
        StartPosition = FormStartPosition.CenterScreen;
        BackColor = Color.White;
        ForeColor = Color.FromArgb(17, 24, 39);
        Font = new Font("Segoe UI", 9.5f);

        var title = new Label { Text = "AutoCount Bridge", Font = new Font("Segoe UI Semibold", 15f), Location = new Point(26, 18), AutoSize = true };
        _overallLbl = new Label { Text = "Starting Services...", Font = new Font("Segoe UI Semibold", 9f), ForeColor = Color.FromArgb(217, 119, 6), Location = new Point(28, 48), AutoSize = true };
        _uptimeLbl = new Label { Text = "Uptime: 00:00:00", ForeColor = Color.FromArgb(107, 114, 128), Location = new Point(410, 24), Size = new Size(130, 20), TextAlign = ContentAlignment.MiddleRight, Font = new Font("Segoe UI", 8.5f) };
        var div1 = new Panel { Location = new Point(0, 78), Size = new Size(580, 1), BackColor = Color.FromArgb(229, 231, 235) };
        Controls.AddRange(new Control[] { title, _overallLbl, _uptimeLbl, div1 });

        _sqlPill = AddStatusCard("SQL Server", $"{Program.Database} · Local", "Checking...", 26, 96);
        _tunnelPill = AddStatusCard("WebSocket Link", "Direct outbound to Gateway", "Connecting...", 26, 158);
        _gwPill = AddStatusCard("MCP Gateway", "accounting-mcp-p07d.onrender.com", "Waiting...", 26, 220);

        var urlBoxPanel = new Panel { Location = new Point(26, 286), Size = new Size(512, 54), BackColor = Color.FromArgb(243, 244, 246) };
        var urlLbl = new Label { Text = "Gateway WebSocket", ForeColor = Color.FromArgb(75, 85, 99), Font = new Font("Segoe UI Semibold", 8.5f), Location = new Point(12, 7), AutoSize = true };
        _urlBox = new TextBox { Location = new Point(12, 26), Size = new Size(364, 20), ReadOnly = true, BackColor = Color.FromArgb(243, 244, 246), ForeColor = Color.FromArgb(17, 24, 39), BorderStyle = BorderStyle.None, Font = new Font("Consolas", 9f), Text = "Waiting for tunnel..." };

        var copyBtn = new Button { Text = "Copy", Location = new Point(384, 20), Size = new Size(58, 26), FlatStyle = FlatStyle.Flat, BackColor = Color.White, ForeColor = Color.FromArgb(17, 24, 39), Font = new Font("Segoe UI", 8f), Cursor = Cursors.Hand };
        copyBtn.FlatAppearance.BorderColor = Color.FromArgb(209, 213, 219);
        copyBtn.Click += (_, _) => { if (_urlBox.Text.StartsWith("http")) { Clipboard.SetText(_urlBox.Text); copyBtn.Text = "Copied"; } };

        var openBtn = new Button { Text = "Open", Location = new Point(446, 20), Size = new Size(56, 26), FlatStyle = FlatStyle.Flat, BackColor = Color.White, ForeColor = Color.FromArgb(17, 24, 39), Font = new Font("Segoe UI", 8f), Cursor = Cursors.Hand };
        openBtn.FlatAppearance.BorderColor = Color.FromArgb(209, 213, 219);
        openBtn.Click += (_, _) => { if (_urlBox.Text.StartsWith("http")) Process.Start(new ProcessStartInfo($"{_urlBox.Text}/health") { UseShellExecute = true }); };

        urlBoxPanel.Controls.AddRange(new Control[] { urlLbl, _urlBox, copyBtn, openBtn });
        Controls.Add(urlBoxPanel);

        _toggleBtn = new Button { Text = "Show Logs", Location = new Point(26, 354), Size = new Size(96, 34), FlatStyle = FlatStyle.Flat, BackColor = Color.White, ForeColor = Color.FromArgb(55, 65, 81), Cursor = Cursors.Hand };
        _toggleBtn.FlatAppearance.BorderColor = Color.FromArgb(209, 213, 219);
        _toggleBtn.Click += (_, _) => ToggleLogs();

        _copyLogsBtn = new Button { Text = "Copy Logs", Location = new Point(128, 354), Size = new Size(96, 34), FlatStyle = FlatStyle.Flat, BackColor = Color.White, ForeColor = Color.FromArgb(55, 65, 81), Cursor = Cursors.Hand, Visible = false };
        _copyLogsBtn.FlatAppearance.BorderColor = Color.FromArgb(209, 213, 219);
        _copyLogsBtn.Click += (_, _) => { if (_logBox.TextLength > 0) Clipboard.SetText(_logBox.Text); };

        var updateBtn = new Button { Text = "Update", Location = new Point(256, 354), Size = new Size(84, 34), FlatStyle = FlatStyle.Flat, BackColor = Color.White, ForeColor = Color.FromArgb(37, 99, 235), Font = new Font("Segoe UI Semibold", 9f), Cursor = Cursors.Hand };
        updateBtn.FlatAppearance.BorderColor = Color.FromArgb(191, 219, 254);
        updateBtn.Click += (_, _) => Program.CheckForUpdate(true);

        var restartBtn = new Button { Text = "Restart", Location = new Point(348, 354), Size = new Size(96, 34), FlatStyle = FlatStyle.Flat, BackColor = Color.FromArgb(17, 24, 39), ForeColor = Color.White, Font = new Font("Segoe UI Semibold", 9f), Cursor = Cursors.Hand };
        restartBtn.FlatAppearance.BorderSize = 0;
        restartBtn.Click += (_, _) => { Application.Restart(); Environment.Exit(0); };

        var stopBtn = new Button { Text = "Stop", Location = new Point(452, 354), Size = new Size(86, 34), FlatStyle = FlatStyle.Flat, BackColor = Color.White, ForeColor = Color.FromArgb(17, 24, 39), Font = new Font("Segoe UI Semibold", 9f), Cursor = Cursors.Hand };
        stopBtn.FlatAppearance.BorderColor = Color.FromArgb(209, 213, 219);
        stopBtn.Click += (_, _) =>
        {
            if (MessageBox.Show("Stop AutoCount Bridge? Online MCP tools will disconnect.", "Confirm Stop", MessageBoxButtons.YesNo, MessageBoxIcon.Question) == DialogResult.Yes)
                Application.Exit();
        };

        Controls.AddRange(new Control[] { _toggleBtn, _copyLogsBtn, updateBtn, restartBtn, stopBtn });

        var autoUpdateTimer = new System.Windows.Forms.Timer { Interval = 3000 };
        autoUpdateTimer.Tick += (_, _) =>
        {
            autoUpdateTimer.Stop();
            autoUpdateTimer.Dispose();
            Program.CheckForUpdate(false);
        };
        autoUpdateTimer.Start();

        _logBox = new RichTextBox { Location = new Point(26, 402), Size = new Size(512, 130), ReadOnly = true, BackColor = Color.FromArgb(249, 250, 251), ForeColor = Color.FromArgb(31, 41, 55), BorderStyle = BorderStyle.FixedSingle, Font = new Font("Consolas", 8.5f), Visible = false };
        Controls.Add(_logBox);

        var timer = new System.Windows.Forms.Timer { Interval = 1000 };
        timer.Tick += (_, _) => _uptimeLbl.Text = $"Uptime: {(DateTime.Now - _startedAt):hh\\:mm\\:ss}";
        timer.Start();

        var menu = new ContextMenuStrip();
        menu.Items.Add("Show", null, (_, _) => { Show(); WindowState = FormWindowState.Normal; });
        menu.Items.Add("Exit", null, (_, _) => Application.Exit());
        _tray = new NotifyIcon { Icon = SystemIcons.Application, Text = "AutoCount Bridge", ContextMenuStrip = menu, Visible = true };
        _tray.DoubleClick += (_, _) => { Show(); WindowState = FormWindowState.Normal; };
        Resize += (_, _) => { if (WindowState == FormWindowState.Minimized) Hide(); };
        FormClosing += (_, _) => _tray.Visible = false;
    }

    void ToggleLogs()
    {
        _logsVisible = !_logsVisible;
        _logBox.Visible = _logsVisible;
        _copyLogsBtn.Visible = _logsVisible;
        _toggleBtn.Text = _logsVisible ? "Hide Logs" : "Show Logs";
        Size = new Size(580, _logsVisible ? 585 : 440);
    }

    Label AddStatusCard(string title, string sub, string initialPill, int x, int y)
    {
        var card = new Panel { Location = new Point(x, y), Size = new Size(512, 52), BackColor = Color.FromArgb(249, 250, 251), BorderStyle = BorderStyle.FixedSingle };
        var lbl = new Label { Text = title, ForeColor = Color.FromArgb(17, 24, 39), Location = new Point(12, 8), AutoSize = true, Font = new Font("Segoe UI Semibold", 9.5f) };
        var subLbl = new Label { Text = sub, ForeColor = Color.FromArgb(107, 114, 128), Location = new Point(12, 28), AutoSize = true, Font = new Font("Segoe UI", 8f) };
        var pill = new Label { Text = initialPill, ForeColor = Color.FromArgb(217, 119, 6), Location = new Point(360, 14), Size = new Size(138, 22), TextAlign = ContentAlignment.MiddleRight, Font = new Font("Segoe UI Semibold", 9f) };
        card.Controls.AddRange(new Control[] { lbl, subLbl, pill });
        Controls.Add(card);
        return pill;
    }

    public void SetStep(string key, int percent, string statusText, bool isError)
    {
        if (InvokeRequired) { BeginInvoke(() => SetStep(key, percent, statusText, isError)); return; }
        int idx = key == "sql" ? 0 : key == "tunnel" ? 1 : 2;
        _states[idx] = !isError && percent == 100;
        var pill = idx == 0 ? _sqlPill : idx == 1 ? _tunnelPill : _gwPill;
        pill.Text = isError ? $"● {statusText}" : percent == 100 ? (idx == 0 ? "● Connected" : idx == 1 ? "● Active" : "● Running") : statusText;
        pill.ForeColor = isError ? Color.FromArgb(220, 38, 38) : percent == 100 ? Color.FromArgb(22, 163, 74) : Color.FromArgb(217, 119, 6);

        if (_states[0] && _states[1] && _states[2])
        {
            _overallLbl.Text = "● All Systems Operational";
            _overallLbl.ForeColor = Color.FromArgb(22, 163, 74);
        }
        else if (isError)
        {
            _overallLbl.Text = "● Action Needed — Check Status";
            _overallLbl.ForeColor = Color.FromArgb(220, 38, 38);
        }
    }

    public void SetTunnelUrl(string url)
    {
        if (InvokeRequired) { BeginInvoke(() => SetTunnelUrl(url)); return; }
        _urlBox.Text = url;
    }

    public void AppendLog(string level, string msg)
    {
        if (InvokeRequired) { BeginInvoke(() => AppendLog(level, msg)); return; }
        _logBox.SelectionStart = _logBox.TextLength;
        _logBox.SelectionColor = level == "ERR" ? Color.FromArgb(220, 38, 38) : level == "OK" ? Color.FromArgb(22, 163, 74) : Color.FromArgb(37, 99, 235);
        _logBox.AppendText($"[{DateTime.Now:HH:mm:ss}] [{level}] ");
        _logBox.SelectionColor = Color.FromArgb(31, 41, 55);
        _logBox.AppendText($"{msg}\n");
        _logBox.ScrollToCaret();
    }
}

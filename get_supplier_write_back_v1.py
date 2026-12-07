import clr
clr.AddReference('Kingdee.BOS')
clr.AddReference('Kingdee.BOS.Core')
clr.AddReference('System')
clr.AddReference('System.Net')
clr.AddReference('Newtonsoft.Json')

from System import *
from System.Text import Encoding
from System.Net import WebRequest, ServicePointManager, SecurityProtocolType, WebException
from System.IO import StreamReader
from Newtonsoft.Json import JsonConvert
from Kingdee.BOS import LocaleValue

btnKey = "Get_Supplier_Return_Button"
FIELD_TAX_CODE = "FTaxRegisterCode"  # 统一社会信用代码字段

# 很多第三方 HTTPS 接口要求 TLS 1.2；.NET 4.5 默认可能还是 TLS 1.0
try:
    ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12
except Exception:
    pass  # .NET 4.0 没有 Tls12 枚举，忽略即可

DEFAULT_HEADERS = {
    "Content-Type": "application/json; charset=utf-8",
    "Accept": "application/json",
}
DEFAULT_TIMEOUT = 10  # 秒

# 请求底层封装
def httpRequest(method, url, body, headers, timeout):
    """
    最底层封装，返回 (status_code, response_text)。

    - method: GET / POST / PUT / DELETE ...
    - body:   unicode/str，按 UTF-8 发送；None 表示无 body
    - headers: dict，会覆盖 DEFAULT_HEADERS 里的同名项
    - timeout: 秒；连接和读写都会受它限制
    - 非 2xx 不抛异常，把状态码和错误响应体一起返回，方便业务判断
    """

    # 归一化超时时间
    timeout = (10 if timeout is None else timeout) * 1000
    # 归一化请求头
    hdrs = dict(DEFAULT_HEADERS)
    if headers:
        hdrs.update(headers)

    req = WebRequest.Create(url) # 创建请求客户端
    req.Method = method.upper() # 设置请求方法
    req.Timeout = timeout # 设置超时
    req.ReadWriteTimeout = timeout # 设置读取超时
    req.UserAgent = "Kingdee-K3Cloud-Plugin/1.0" # 设置User-Agent
    req.AllowAutoRedirect = True # 允许自动重定向

    # 设置请求头
    for key, value in hdrs.items():
        if key == "Content-Type":
            req.ContentType = value
        elif key == "UserAgent":
            req.UserAgent = value
        elif key == "Accept":
            setattr(req, "Accept", value)
        else:
            req.Headers.Add(key, value)

    # 设置请求体，None视为无请求体
    if body is not None:
        data = Encoding.UTF8.GetBytes(body)
        req.ContentLength = data.Length
        stream = req.GetRequestStream()
        try:
            stream.Write(data, 0, data.Length)
        finally:
            stream.Close()

    try:
        resp = req.GetResponse()
    except WebException as ex:
        # 4xx/5xx 时 .NET 会抛 WebException，真正的响应体在 ex.Response 里
        resp = ex.Response
        if resp is None:
            raise Exception("网络请求失败：" + ex.Message)

    try:
        status = Convert.ToInt32(resp.StatusCode)
        reader = StreamReader(resp.GetResponseStream(), Encoding.UTF8)
        try:
            text = reader.ReadToEnd()
        finally:
            reader.Close()
        return status, text
    finally:
        resp.Close()

# GET请求
def httpGet(url, headers, timeout):
    return httpRequest(u"GET", url, None, headers, timeout)

# POST请求
def httpPost(url, payload, headers, timeout):
    """
    POST JSON，返回 (status_code, text)。
    payload 支持两种：
      1) Python dict —— 自动用 Newtonsoft 序列化
      2) 已经是 JSON 的字符串 —— 直接发送
    """
    if isinstance(payload, basestring):
        body = payload
    else:
        body = toJsonStr(payload)
    return httpRequest(u"POST", url, body, headers, timeout)


# 序列化为json字符串
def toJsonStr(obj):
    return JsonConvert.SerializeObject(obj)

# 反序列化为Json节点对象
def toJsonObj(text):
    return JsonConvert.DeserializeObject(text)


def toStr(s):
    if s is None:
        return "None"
    if isinstance(s, basestring):
        return s
    return str(s)

# 获取类型
def getType(obj):
        raise Exception("类型：" + toStr(type(obj)))
 
# 设置表单字段“创建组织”的值 
def setOrg(current):
    current.View.Model.SetItemValueByNumber("FCreateOrgId", "100", 0)
    current.View.UpdateView("FCreateOrgId")

# 设置表单字段“供应商名称”的值
def setSupplierName(current, name):
    lv = LocaleValue() # 名称字段类型是localeValue，不是字符串
    lv[2052] = name        # 2052表示简体
    current.View.Model.SetValue("FName", lv)
    current.View.UpdateView("FName")

# 设置银行分录
def setBanks(current, banks):
    if banks is None:
        return
    for i in range(banks.Count):
        bank = banks[i]
        current.Model.CreateNewEntryRow("FBankInfo")
        ba = Convert.ToString(bank["bankaccount"]) 
        an = Convert.ToString(bank["accountname"])
        b_a = Convert.ToString(bank["bank_name"]) 
        current.View.Model.SetValue("FBankCode", ba, i)
        current.View.Model.SetValue("FBankHolder", an, i)
        current.View.Model.SetValue("FOpenBankName", b_a, i)
        current.View.UpdateView("FBankInfo")

    
def BarItemClick(e):
    if e.BarItemKey != btnKey:
        return
    code = this.Model.GetValue(FIELD_TAX_CODE)
    if not code:
        this.View.ShowErrMessage("请填写统一社会信用代码")
        return
    url = "http://172.16.54.66:82/webhook/6d4c0bf2-e016-4b72-9386-2ee98e377aea/supplier/{0}?src=cosmic".format(code)
    status, res = httpGet(url, {"X-Api-Key":"835114a6-958d-4567-a629-0e64220dc33d"}, 30)
    if not res:
        this.View.ShowWarnningMessage("财务共享平台未查询到该供应商信息（统一社会信用代码：{0}）".format(code))
        return
    
    jsonObj = toJsonObj(res)
    if status != 200:
        err = Convert.ToString(jsonObj["message"])
        this.View.ShowErrMessage(err)
        return

    rows = jsonObj["data"]["rows"]
    row = rows[0]
    
    # setOrg(this.View)
    
    name = row["name"] # 反序列化后嵌套内的字符串字反出来不是字符串，而是JValue
    name = Convert.ToString(name)       # JValue 转换为字符串， 实现了 IConvertible
    setSupplierName(this, name)
    
    banks = row["entry_bank"]
    setBanks(this, banks)
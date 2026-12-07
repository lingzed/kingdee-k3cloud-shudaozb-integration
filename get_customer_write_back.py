# 获取客户信息并回写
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

btnKey = "Get_Customer_Return_Button"

DEFAULT_HEADERS = {
    "Content-Type": "application/json; charset=utf-8",
    "Accept": "application/json",
}
DEFAULT_TIMEOUT = 10  # 秒


# 请求底层封装
def httpRequest(method, url, body, headers, timeout):
    # 很多第三方 HTTPS 接口要求 TLS 1.2；.NET 4.5 默认可能还是 TLS 1.0，.NET 4.0 没有 Tls12 枚举，忽略即可
    try:
        ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12
    except Exception:
        pass  

    # 归一化超时时间 & 请求头
    timeout = (10 if timeout is None else timeout) * 1000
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
            req.Accept = value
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

        try:
            # 响应头 X-Exec-Id，执行id，用于日志追踪
            execId = resp.Headers["x-exec-id"]
        except Exception as ex:
            execId = None
        
        reader = StreamReader(resp.GetResponseStream(), Encoding.UTF8)
        try:
            text = reader.ReadToEnd()
        finally:
            reader.Close()
        
        return status, text, execId
    finally:
        resp.Close()


# GET请求
def httpGet(url, headers, timeout):
    return httpRequest("GET", url, None, headers, timeout)


# 序列化为json字符串
def toJsonStr(obj):
    return JsonConvert.SerializeObject(obj)


# 反序列化为Json节点对象
def toJsonObj(text):
    try:
        return JsonConvert.DeserializeObject(text)
    except Exception as ex:
        msg = "反序列化失败：{0}\n原json字符串：{1}".format(ex, text)
        raise Exception(msg)


# 设置表单字段“创建组织”的值 
# def setOrg(current):
#     current.View.Model.SetItemValueByNumber("FCreateOrgId", "100", 0)
#     current.View.UpdateView("FCreateOrgId")


# 设置表单字段“供应商名称”的值
def setCustomerName(name):
    lv = LocaleValue() # 名称字段类型是localeValue，不是字符串
    lv[2052] = name        # 2052表示简体
    this.View.Model.SetValue("FName", lv)
    this.View.UpdateView("FName")


# 设置银行分录
def setBanks(banks):
    if banks is None:
        return
    props = ["bankaccount", "accountname", "bank_name"]
    keys = ["FBankCode", "FAccountName", "FOpenBankName"]
    for i in range(banks.Count):
        bank = banks[i]
        this.Model.CreateNewEntryRow("FT_BD_CUSTBANK")
        for j in props.Count:
            val = Convert.ToString(bank[props[j]])
            this.View.Model.SetValue(keys[j], val, i)
        this.View.UpdateView("FT_BD_CUSTBANK")


# 设置分组
def setGroup(groupCode):
    if groupCode is None:
            return
    this.View.Model.SetItemValueByNumber("FGroup", groupCode, 0)
    this.View.UpdateView("FGroup")



# ======================================================================================
# ==================================== BarItemClick ====================================
# ======================================================================================    
def BarItemClick(e):
    if e.BarItemKey != btnKey:
        return

    FIELD_TAX_CODE = "FTaxRegisterCode"  # 税务登记号字段
    FIELD_SOCIAL_CODE = "FSocialCreCode" # 统一社会信用代码字段
    
    sCode = this.Model.GetValue(FIELD_SOCIAL_CODE) # 获取统一社会信用代码
    if not sCode:
        this.View.ShowErrMessage("请填写统一社会信用代码")
        return
    
    url = "http://172.16.54.66:82/webhook/6d4c0bf2-e016-4b72-9386-2ee98e377aea/customer/{0}?src=cosmic".format(sCode)
    status, resText, execId = httpGet(url, {"X-Api-Key":"835114a6-958d-4567-a629-0e64220dc33d"}, 30)
    
    title = "X-Exec-Id：{0}\n".format("无响应头X-Exec-Id" if execId is None else execId)
    if status != 200:
        errMsg = "{0}获取客户信息接口异常，响应码：{1}，响应体：{2}".format(title, status, resText)
        this.View.ShowErrMessage(errMsg)
        return
    
    if not resText:
        this.View.ShowErrMessage("{0}财务共享平台未查询到该客户信息（统一社会信用代码：{1}）".format(title, sCode))
        return
    
    jsonObj = toJsonObj(resText)
    rows = jsonObj["data"]["rows"]
    row = rows[0]

    # 客户有效性校验
    cStatus = Convert.ToString(row["status"]) # 状态
    enable = Convert.ToString(row["enable"]) # 启用
    if cStatus != "C" or enable != "1":
        this.View.ShowErrMessage("{0}该客户在财务共享平台中无效，状态：{1}，是否启用：{2}".format(title, cStatus, enable))
        return

    # 税务登记号更新为统一社会信用代码
    this.View.Model.SetValue(FIELD_TAX_CODE, sCode) 
    this.View.UpdateView(FIELD_TAX_CODE)    
    
    # 回写客户名称
    name = row["name"] # 反序列化后嵌套内的字符串字反出来不是字符串，而是JValue
    name = Convert.ToString(name)       # JValue 转换为字符串， 实现了 IConvertible
    setCustomerName(name)

    # 回写银行
    setBanks(row["entry_bank"])

    # 回写分组
    setGroup(row["group_number"])
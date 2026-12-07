# 将选中的核算单据同步到财务共享平台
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

btnKey = "HSDJ_SYNC_BUTTON"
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


# POST请求
def httpPost(url, payload, headers, timeout):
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
    try:
        return JsonConvert.DeserializeObject(text)
    except Exception as ex:
        msg = "反序列化失败：{0}\n原json字符串：{1}".format(ex, text)
        raise Exception(msg)


# 响应结果处理方式1
def resProcess1(resItem):
    code = Convert.ToString(resItem["errorCode"])
    if code == "200":
        return True, ""
    action = Convert.ToString(resItem["Action"])
    msg = "同步操作（{0}）错误信息：\n".format(action)
    message = Convert.ToString(resItem["message"])
    ms = message.split("；")
    for i in range(ms.Count):
        m = ms[i]
        msg += "{0}、{1}\n".format(i + 1, m)
    return False, msg + "\n" # 多个操作之间空一行分隔


# 响应结果处理方式2
def resProcess2(resItem, *keys):
    # resItem["Result"]["ResponseStatus"]["Errors"]
    temp = None
    for k in keys:
        temp = resItem[k]
    errors = temp["Errors"]
    if errors is None or errors.Count == 0:
        return True, ""
    action = Convert.ToString(resItem["Action"])
    msg = "同步操作（{0}）错误信息：\n".format(action)
    for i in range(errors.Count):
        err = Convert.ToString(errors[i])
        msg += "{0}、{1}\n".format(i + 1, err)
    return False, msg + "\n" # 多个操作之间空一行分隔


# 响应结果处理方式3
def resProcess3(resItem):
    action = Convert.ToString(resItem["Action"])
    msg = "同步操作（{0}）错误信息：\n".format(action)
    isSuccess = True
    datas = resItem["Data"]
    i = 1
    for d in datas:
        code = Convert.ToString(d["errorCode"])
        if code == "200":
            continue
        isSuccess = False
        err = Convert.ToString(d["message"])
        msg += "{0}、{1}\n".format(i, err)
        i += 1
    return isSuccess, msg + "\n" # 多个操作之间空一行分隔


# ======================================================================================
# ==================================== BarItemClick ====================================
# ======================================================================================
def BarItemClick(e):
    if e.BarItemKey != btnKey:
        return
    rows = this.View.SelectedDataRows          # DataRow[]，勾选行
    if not rows or rows.Count == 0:
        this.View.ShowErrMessage("请选择至少一行核算单据")
        return
    
    url = "http://172.16.54.66:82/webhook/v1/tally-bill/sync-job"
    uid   = Convert.ToString(this.Context.UserId)
    datas = []
    billNoSet = set()
    for row in rows:
        #this.View.ShowErrMessage()
        typeId = row["FBILLFROMID"] # 单据类型id
        billNo   = row["FBillNo"]   # 单据编号
        if billNo in billNoSet:
            continue
        billNoSet.add(billNo)
        datas.append({
            "Src": "galaxy",
            "Dst": "cosmic",
            "Action": "save",
            "SrcDocBillNo": billNo,
            "SrcDocFormId": typeId,
            "creator": uid
        })
    body = {"Data": datas}
    status, resText, execId = httpPost(url, body, {"X-Api-Key":"835114a6-958d-4567-a629-0e64220dc33d"}, 60)
    
    msg = "X-Exec-Id：{0}\n".format("无响应头X-Exec-Id" if execId is None else execId)
    if status != 200:
        msg = "{0}核算单据同步接口异常，响应码：{1}，响应体：{2}".format(msg, status, resText)
        this.View.ShowErrMessage(msg)
    
    if not resText:
        msg += "响应为空，核算单据同步失败"
        this.View.ShowErrMessage(msg)

    resObj = toJsonObj(resText)
    res = resObj["Res"]
    isErr = False
    for r in res:
        if r["Result"] is not None:
            isSuccess, m =resProcess2(r, "Result", "ResponseStatus")
        elif r["ResponseStatus"] is not None:
            isSuccess, m =resProcess2(r, "ResponseStatus")
        elif r["Data"] is not None:
            isSuccess, m =resProcess3(r)
        else:
            isSuccess, m =resProcess1(r)

        if isSuccess:
            continue
        
        isErr = True
        msg += m

    if isErr:
        this.View.ShowErrMessage(msg)
    else:
        this.View.ShowMessage("核算单据同步成功")
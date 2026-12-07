# 付款申请单下推付款单转换插件
import clr
clr.AddReference('Kingdee.BOS')
clr.AddReference('Kingdee.BOS.Core')
clr.AddReference('Kingdee.BOS.DataEntity')
clr.AddReference('Kingdee.BOS.ServiceHelper')
clr.AddReference('Newtonsoft.Json')

from System import *
from Kingdee.BOS.Core import *
from Kingdee.BOS.DataEntity import *
from Kingdee.BOS.Orm.DataEntity import DynamicObject
from Kingdee.BOS.ServiceHelper import BusinessDataServiceHelper, DBServiceHelper
from Newtonsoft.Json import JsonConvert

# 有效结算方式数组
VALID_PM = ["10", "11", "JSFS01_SYS", "JSFS06_SYS", "JSFS07_SYS", "JSFS09_SYS"]

# 需要票据流水号的结算方式数组
NEED_BILL_FLOW_PM = VALID_PM[2:5]

# 需要应收票据背书的票据流水号的结算方法
NEED_BILL_BS_PM = "JSFS09_SYS"

# 结算方式编码到ID映射
PM_ID_MAP = {
    "10": {"name":"转账","id":1223910},
    "11": {"name":"不付款","id":4159915},
    "JSFS01_SYS": {"name":"现金","id":1},
    "JSFS06_SYS": {"name":"商业承兑汇票","id":6},
    "JSFS07_SYS": {"name":"银行承兑汇票","id":7},
    "JSFS09_SYS": {"name":"应收票据背书","id":9}
}

# 应付票据的票据类型对应的结算方式，1：银行承兑汇票，2：商业承兑汇票
PAY_BILL_TYPE_PM_ID_MAP = {
    "1": "JSFS07_SYS", 
    "2": "JSFS06_SYS"
}


# 安全获取字典key值
def mapGet(m, key):
    if not m:
        return None
    try:
        return m[key]
    except Exception:
        return None


# 序列化为json字符串
def toJsonStr(obj):
    return JsonConvert.SerializeObject(obj)


# 通过票据流水号查询应付票据实体
def getPayableBillByFlowNumber(billFlowNumbers):
    res = {}
    numbers = ""
    for number in billFlowNumbers:
        prefix = "," if numbers else ""
        numbers += "{0}'{1}'".format(prefix, number)
    sql = "/*dialect*/ SELECT * FROM V_CN_BILLPAYABLE WHERE FNUMBER IN ({0})".format(numbers)
    # 执行sql，若无查询结果集，不会返回None，而是空集合Count = 0
    rows = DBServiceHelper.ExecuteDynamicObject(this.Context, sql)
    for row in rows:
      # 编码映射应付票据实体
        res[row["FNUMBER"]] = row
    return res


# 取消
def cancel(msg):
    if msg is None:
        raise Exception("empty error message")
    raise Exception(msg if isinstance(msg, basestring) else str(msg))


# 更新DynamicObject类型的对象中DynamicObject类型的字段的值
def setBaseDataFieldValue(fieldMeta, dataObj, newId):
    # 转换为Int64，金蝶的id都是long类型的
    newLongId = Convert.ToInt64(newId)
    # 按id查一条记录，返回这条记录的数据实体（DynamicObject 数据包）
    # fieldMeta.RefFormDynamicObjectType 表示按什么类型装配数据包，比如当前的 bdField 是结算方式字段的字段元数据对象
    # 那么最终返回的 DynamicObject 数据包就是结算方式数据包
    newDO = BusinessDataServiceHelper.LoadSingle(this.Context, newLongId, fieldMeta.RefFormDynamicObjectType)
    if newDO is None:
        return False
    # 用新的数据包替换老的
    fieldMeta.DynamicProperty.SetValue(dataObj, newDO)          # 引用数据包：界面显示
    if fieldMeta.RefIDDynamicProperty is not None:
        # 用新的id，替换老的数据包里面的id字段，如 SETTLETYPEID_Id
        fieldMeta.RefIDDynamicProperty.SetValue(dataObj, newId)    # 引用内码：落库、列表取数
    else:
        dataObj[fieldMeta.PropertyName + "_Id"] = newId
    return True


# 获取字段元数据对象
def getFieldMeta(e):
    # 分别为 结算方式, 我方银行账号, 应付票据-票据流水号 的字段元数据key
    keys = ["FSETTLETYPEID", "FACCOUNTID", "FBILLID"]
    # 通过key取出指定字段的元数据对象（BaseDataField）
    return tuple(e.TargetBusinessInfo.GetField(k) for k in keys)


# 更新单据分录金额
def updateBillDetailAmt(row, amt):
    row["PAYTOTALAMOUNTFOR"] = amt # 应付金额（原币）
    row["PAYTOTALAMOUNT"] = amt # 应付金额（本位币）
    row["PAYAMOUNTFOR_E"] = amt # 付款金额（原币）
    row["PAYAMOUNT_E"] = amt # 付款金额（本位币）
    row["REALPAYAMOUNTFOR"] = amt # 实付金额（原币）
    row["REALPAYAMOUNT"] = amt # 实付金额（本位币）
    row["SETTLEPAYAMOUNTFOR"] = amt # 折后金额
    row["SETTLEPAYAMOUNT"] = amt # 折后金额


# 更新应付票据分录
def updatePayableBillDetail(billHead, bfFieldMeta, billFlowNumbers, reqAmtTotal):
    # 应付票据分录列表，类型：DynamicObjectCollection
    details = billHead["PAYBILLPAYABLE"] 
    # 应付票据分录实体，DynamicObject
    detail = details[0]
    # 请求中的票据流水号
    billFlowNumber = billFlowNumbers[0] 
    # 通过票据流水号列表查询应付票据实体
    res = getPayableBillByFlowNumber(billFlowNumbers)
    ticket = res[billFlowNumber]
    # 应付票据id
    payableBillId = ticket["fbillid"] 
    # 更新应付票据分录实体下的票据流水号
    setBaseDataFieldValue(bfFieldMeta, detail, payableBillId)
    
    # ---- 关键：写票据页签的金额，否则保存校验过不去 ----
    face = Convert.ToDecimal(ticket["FPARAMOUNTFOR"] or 0)   # 票面金额
    remaining = face - reqAmtTotal
    detail["USEDAMOUNTFOR"] = reqAmtTotal          # 当前占用金额（原币） 
    detail["USEDAMOUNT"] = reqAmtTotal             # 当前占用金额（本位币）
    detail["PARLEFTAMOUNTFOR"] = remaining          # 剩余金额（原币）
    detail["PARLEFTAMOUNT"] = remaining             # 剩余金额（本位币）
    detail["BPPARAMOUNT"] = face                 # 票面金额
    detail["FKDBPPARAMOUNT"] = face              # 引用票据票面金额
    detail["FKDBPBILLNO"] = ticket["FBILLNUMBER"] or "" # 票据（包）号


# 新单据分录行
def newBillDetailRow(e, billDetails):
    bd = billDetails[0] # 取第1个分录作为值模板
    size = billDetails.Count # 分录总数量
    # FPAYBILLENTRY 是单据头中单据分录字段标识，带F前缀，通过这个标识拿到 DynamicObject 类型，再通过类型创建 DynamicObject 对象
    entry_type = e.TargetBusinessInfo.GetEntity("FPAYBILLENTRY").DynamicObjectType
    row = DynamicObject(entry_type)
    row["Seq"] = size + 1 # 序号，排序用
    row["FPayType"] = "A" # 支付类型
    row["FPOSTDATE"] = bd["FPOSTDATE"] # 登账日期
    row["FRuZhangType"] = "1" # 入账类型
    row["SETTLETYPEID_Id"] = bd["SETTLETYPEID_Id"] # 结算方式_id
    row["SETTLETYPEID"] = bd["SETTLETYPEID"] # 结算方式
    row["PURPOSEID_Id"] = bd["PURPOSEID_Id"] # 付款用途_id
    row["PURPOSEID"] = bd["PURPOSEID"] # 付款用途
    row["RecType"] = "0" # 收款类型
    updateBillDetailAmt(row, Decimal(0))
    billDetails.Add(row)
    return row


# 获取分录金额总额
def getBillAmtTotal(billDetails):
    total = Decimal(0)
    for d in billDetails:
        # REALPAYAMOUNTFOR：实付金额（原币），REALPAYAMOUNT：实付金额（本位币）
        if d["REALPAYAMOUNTFOR"] is not None:
            total += d["REALPAYAMOUNTFOR"]
    return total


# 通过银行账号获取对应的id
def findBankAccountId(bankAccountSet):
    banKAccountIds = {}
    accounts = ""
    for account in bankAccountSet:
        prefix = "," if accounts else ""
        accounts += "{0}'{1}'".format(prefix, account)
    sql = "/*dialect*/ SELECT FBANKACNTID, FNUMBER FROM T_CN_BANKACNT WHERE FNUMBER IN ({0})".format(accounts)
    # 执行sql，若无查询结果集，返回空集合，Count = 0
    rows = DBServiceHelper.ExecuteDynamicObject(this.Context, sql)
    for row in rows:
      # 编码映射id
        banKAccountIds[row["FNUMBER"]] = Convert.ToInt64(row["FBANKACNTID"])
    return banKAccountIds


# 更新源单分录金额
def updateSrcDetailAmt(srcDetail, reqAmtTotal):
    # 计划付款金额，更新会影响源单明细中计划付款金额
    # srcDetail["PLANPAYAMOUNT"] = reqAmtTotal 
    # 本次付款金额
    srcDetail["REALPAYAMOUNT"] = reqAmtTotal # 原币
    srcDetail["FREALPAYAMOUNTLOC"] = reqAmtTotal # 本位币
    # 税后总额（不知道改动会影响什么）
    srcDetail["AFTTAXTOTALAMOUNT"] = reqAmtTotal
    # FPAYBILLSRCENTRY_Link 就是这条源单明细的上游关联记录 DynamicObjectCollection
    links = srcDetail["FPAYBILLSRCENTRY_Link"]
    links[0]["REALPAYAMOUNT"] = reqAmtTotal # 改动其中的本次付款金额（不知道改动会影响什么）


# 更新表头金额
def updateHeadAmt(billHead, reqAmtTotal):
    # 付款总金额（这个字段要更新，否则后面参与校验不通过）
    billHead["PAYTOTALAMOUNTFOR"] = reqAmtTotal   # 原币
    billHead["PAYTOTALAMOUNT"] = reqAmtTotal      # 本位币
    # 付款金额（这个字段更新不知道有什么影响）
    billHead["PAYAMOUNTFOR"] = reqAmtTotal        # 原币
    billHead["PAYAMOUNT"] = reqAmtTotal           # 本位币
    # 实付金额（这个字段更新控制付款单表单页面中的实付金额字段）
    billHead["REALPAYAMOUNTFOR"] = reqAmtTotal    # 原币
    billHead["REALPAYAMOUNT_H"] = reqAmtTotal     # 本位币


# 校验customParams，并返回参数上下文
def checkCustomParams(customParams):
    # Detail字段对应单据分录数组，如果没有Detail字段，视为前台下推，走标准下推流程
    reqDetails = mapGet(customParams, "Detail")
    if not reqDetails:
        return True, None, None
    
    # 依次为：结算方式，银行账号列表，有效的参数列表，请求分录金额总额，错误信息
    pmCode, bankAccountSet, validParams, reqAmtTotal, errMsg = None, set(), [], Decimal(0), ""

    for i in range(reqDetails.Count):
        prefix = "{0}第{1}条分录参数校验失败：".format("" if i == 0 else "；", i + 1)
        reqDetail = reqDetails[i]
        param = {}

        # 校验结算方式
        pmCode = reqDetail.Get("PaymentMethod")
        if not pmCode:
            errMsg += prefix + "缺少结算方式"
            continue
        if pmCode not in VALID_PM:
            errMsg += prefix + "无效的结算方式"
            continue
        param["pmCode"] = pmCode

        # 校验实付金额
        reqAmt = reqDetail.Get("ActualPaymentAmount")
        if not reqAmt:
            errMsg += prefix + "缺少实付金额"
            continue
        try:
            reqAmt = Decimal.Parse(reqAmt) # 解析金额字符串
        except FormatException:
            errMsg += prefix + "无效的实付金额"
            continue
        if reqAmt < Decimal(0):
            errMsg += prefix + "实付金额不能为负数"
            continue
        param["reqAmt"] = reqAmt
        reqAmtTotal += reqAmt

        # 结算方式为10时，校验银行账户
        if pmCode == VALID_PM[0]:
            account = reqDetail.Get("BankAccount")
            if not account:
                errMsg += prefix + "当前结算方式（编码：{0}）的业务分类为银行业务，需要录入银行账号".format(pmCode)
                continue
            bankAccountSet.add(account)
            param["account"] = account

        validParams.append(param)


    # 是否有票据流水号，防止非票据业务的结算方式传递流水号误触
    hasBillFlow = pmCode in NEED_BILL_FLOW_PM
    billFlowNumbers = mapGet(customParams, "BillDetail") 
    if hasBillFlow and not billFlowNumbers:
        errMsg += "当前结算方式（编码：{0}）的业务分类为票据业务，需要录入票据流水号".format(pmCode)

    if errMsg:
        return False, (True, errMsg), None

    # 查询银行账户id
    bankAccountIds = findBankAccountId(bankAccountSet) if pmCode == VALID_PM[0] else []
    return False, (False, None), (pmCode, PM_ID_MAP[pmCode]["id"], validParams, reqAmtTotal, bankAccountIds, hasBillFlow, billFlowNumbers)


# ======================================================================================
# ==================================== AfterConvert ====================================
# ======================================================================================
def AfterConvert(e):
    # 读取请求参数中的 CustomParams 参数，返回值类型是字典
    customParams = this.Option.GetVariables()
    notThirdApi, invalid, paramCtx = checkCustomParams(customParams)

    # 不是第三方接口，走默认下推
    if notThirdApi:
        return

    # 参数校验失败
    isInvalid, errMsg = invalid
    if isInvalid:
        cancel(errMsg)

    # 获取下游付款单单据头集合，类型：DynamicObjectCollection
    billHeads = e.Result.FindByEntityKey("FBillHead") 
    if not billHeads:
        return

    # 解构所需字段元数据对象和请求参数
    pmFieldMeta, accountFieldMeta, bfFieldMeta = getFieldMeta(e)
    pmCode, pmCodeId, validParams, reqAmtTotal, bankAccountIds, hasBillFlow, billFlowNumbers = paramCtx

    # 下游付款单单据头  DynamicObject
    billHead = billHeads[0].DataEntity
    # 付款单分录明细列表 类型：DynamicObjectCollection
    billDetails = mapGet(billHead, "PAYBILLENTRY")
    if not billDetails:
        return

    # 原单分录金额总额必须>=请求分录总金额
    billAmtTotal = getBillAmtTotal(billDetails)
    if billAmtTotal < reqAmtTotal:
        cancel("单据分录的总金额（{0}）不能小于请求分录总金额（{1}）".format(billAmtTotal, reqAmtTotal))

    # 请求总金额与单据总金额不一致才更新
    if billAmtTotal != reqAmtTotal:
        # 更新单据头实付金额
        updateHeadAmt(billHead, reqAmtTotal)
        # 更新源单明细的金额
        srcDetail = billHead["PAYBILLSRCENTRY"][0] # 源单明细
        updateSrcDetailAmt(srcDetail, reqAmtTotal)
    

    for i in range(validParams.Count):
        validParam = validParams[i]
        
        # 以请求中的分录数量为准，当i == 单据分录数量时，需要补充单据分录
        billDetail = newBillDetailRow(e, billDetails) if i == billDetails.Count else billDetails[i]
        
        # 更新结算方式
        setBaseDataFieldValue(pmFieldMeta, billDetail, pmCodeId)

        # 更新实付金额
        reqAmt = validParam["reqAmt"]
        updateBillDetailAmt(billDetail, reqAmt)

        # 更新银行账号
        if pmCode == VALID_PM[0]:
            account = validParam["account"]
            try:
                accountId = bankAccountIds[account]
            except Exception:
                raise Exception("银行账号（{0}）无效，无法获取账号 ID".format(account))
            # 我方银行账号这个字段属于基础资料（DynamicObject），用setBaseDataFieldValue()更新
            setBaseDataFieldValue(accountFieldMeta, billDetail, accountId)

    # cancel(toJsonStr(billDetails))
    # cancel(toJsonStr(billHead["PAYBILLSRCENTRY"]))
    # cancel("表头 应付={0}/{1}，付款={2}/{3}，实付={4}/{5}".format(billHead["PAYTOTALAMOUNTFOR"], billHead["PAYTOTALAMOUNT"],billHead["PAYAMOUNTFOR"], billHead["PAYAMOUNT"],billHead["REALPAYAMOUNTFOR"], billHead["REALPAYAMOUNT_H"]))

    # 无票据流水号不处理
    if not hasBillFlow:
        return

    if pmCode == NEED_BILL_BS_PM:
        # 处理应收票据背书
        pass
    else:
        # 处理应付票据
        updatePayableBillDetail(billHead, bfFieldMeta, billFlowNumbers)
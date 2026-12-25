# QuoteLint 报价单体检

纯本地、零依赖的报价单体检小工具：报价发出去之前，给它一份 CSV/TSV 报价单，它逐行复算数量×单价，对小计、税额、价税合计，挑出同品不同价、完全重复行、缺单位、零单价、有效期过期，并给出健康分。**默认只读、不联网、不上传、不改原文件**；金额全程用 Decimal 精确计算，1 分钱差也报。修正副本必须显式加 `--fixed`，且拒绝覆盖原文件。

A local-first, zero-dependency quotation auditor for CSV/TSV: line math, subtotal/tax/grand-total reconciliation, same item at different prices, duplicates, missing units, expired validity — with a health score. Read-only by default; exact Decimal money math.

## 为什么不用网页核对工具 / AI 报价审查

- 网页金额核对工具要把报价（客户名、价格）贴进浏览器页面，销售价格是敏感信息，不该离开本机；且多数只查数量×单价，不查税额、价税合计与有效期。
- AI 报价审查（Copilot 类）要企业账号与云端文档处理，算术还可能被模型“算错”；报价复算是确定性计算，应该由代码精确复算。
- QuoteLint 只做一件事：发报价前一条命令出中文体检报告，先看清再发；能机械修的（金额复算）给修正副本，要人工拍板的（同品两个价哪个对）只提示、绝不替你决定。

## 安装与使用

需要 Python ≥ 3.10，无第三方依赖。

```bash
git clone https://github.com/t1318759030-debug/quotelint
cd quotelint
python -m quotelint 报价单.csv
python -m quotelint 报价单.csv --tax-rate 13% --valid-until 2026-01-15
python -m quotelint 报价单.csv --format md -o 体检报告.md
python -m quotelint 报价单.csv --fixed 报价单-修正.csv   # 金额复算副本，原文件不动
```

表头自动识别中英文（品名/规格/单位/数量/单价/金额/税率/备注，name/spec/unit/qty/price/amount），无表头按「品名,规格,单位,数量,单价,金额」顺序读；GBK 编码、¥/￥、千分位逗号、全角数字都能读。表内的「合计/税额/价税合计/运费/折扣」行会被识别为表内合计并逐项对账。

试一下自带示例（虚构数据）：

```bash
python -m quotelint examples/demo.csv --tax-rate 13%   # 行金额/小计/税额/合计全错+同品多价，健康分 48
python -m quotelint examples/clean.csv                 # 整齐报价单，健康分 100
```

## 检查项

| 级别 | 内容 |
|---|---|
| 错误 | 行金额≠数量×单价、小计/税额/价税合计对不上、缺品名/数量/单价、数量≤0、单价为负、非数字、有效期已过期 |
| 警告 | 同品同规格多个单价、完全重复行、缺单位、零单价（赠品请备注）、有效期剩 ≤3 天、缺行金额 |
| 提示 | 明细里有多个税率 |

安全规则：默认只读；`--fixed` 只写新文件、拒绝覆盖原文件，且只复算金额，不动品名、数量、单价。

## 退出码

`0` 没发现警告/错误 · `1` 发现警告/错误 · `2` 文件不存在或拒绝覆盖原文件。可作发报价前的闸门。

## 付费与定制

核心工具开源免费（MIT）。行业报价规范包（建材/工程/贸易报价专用检查项）与定制规则为付费服务，联系：1318759030@qq.com

## License

MIT

# Security Policy

## Reporting a vulnerability

Please report security issues through **GitHub's private vulnerability reporting** on this repository (Security → Report a vulnerability). Do not open a public issue for anything that would expose data or a working exploit before it is fixed.

Please include what you did, what happened, and what you expected. If your report involves data that looks like real personal information, describe the *shape* of it (e.g. "an 18-digit ID number") rather than pasting the value.

## What this project does and does not protect

This is an evaluation toolkit, not a security product. Being explicit about the boundary is more useful than implying a stronger one:

**Not a security boundary.** The PII guard in `docs/data/pii-guard.js` runs in the browser. It exists to catch *accidental* pastes and *accidental* local data files, and anyone who wants to bypass it can simply edit the page. Do not treat it as access control, and do not rely on it as the only thing between real customer data and a distributed file.

**Known and deliberate limits of the PII guard:**

- It does not detect personal names. Chinese names have no reliable surface form, and a regex for them would false-positive so often that users would learn to ignore the warning. Names must be redacted by hand.
- It detects a number only when the whole digit run is exactly the right length. A number concatenated to other digits with no separator — an order number running straight into a mobile number, say — is not detected. This is a deliberate trade for eliminating false positives on long digit strings, which previously reached 98%.
- It covers mainland-China mobile numbers, 15- and 18-digit ID numbers, payment-card numbers (issuer prefix + Luhn), and email addresses. Other identifiers — addresses, bank account numbers, passport numbers — are not covered.

**The real protection is procedural.** Real data lives only in `docs/data/spine.local.js`, which is gitignored along with any `spine.local*.js` copy. Never commit it, never screenshot it, never send the file over IM. Git history cannot truly be erased.

## In scope

- Anything that causes real data to be committed, transmitted, or exposed against the documented workflow.
- Denial of service in the browser tools — for example a pasted input that hangs the page. A regression test budgets the PII guard at 1000 ms for 80 KB adversarial inputs; an input that blows past that is a valid report.
- Defects that make scoring silently wrong rather than failing loudly, since a silently wrong evaluation is worse than a broken one.

## Out of scope

- Bypassing the client-side PII guard by editing the page or the data file. This is expected; see above.
- The synthetic demo data in this repository. All of it is fictional by design.
- Findings that require an attacker to already control the machine running the workbook.

---

## 中文摘要

请通过本仓库的 **GitHub 私密漏洞报告**（Security → Report a vulnerability）提交，不要先开公开 issue。报告中若涉及疑似真实个人信息，请描述其**形态**（如"一个 18 位身份证号"），不要粘贴原值。

`docs/data/pii-guard.js` 的脱敏检测**不是安全边界**：它跑在浏览器里，只防误粘贴和误提交，想绕过改一下页面即可。它**不识别姓名**；且只在整段数字长度精确匹配时命中，与其它数字无分隔符直连的号码（例如订单号后紧跟手机号、中间无任何分隔）不会被检出——这是为了消除长数字串上曾高达 98% 的误报所做的取舍。

真正的防线是流程：真实数据只存在于 `docs/data/spine.local.js`（连同任何 `spine.local*.js` 副本已被 gitignore），永不 commit、不截图、不通过 IM 传输。

**属于范围内**：任何导致真实数据被提交或外泄的缺陷；浏览器工具的拒绝服务（如粘贴某输入使页面卡死）；让判分**静默算错而不报错**的缺陷。

**不属于范围内**：通过修改页面绕过客户端检测；仓库内的虚构演示数据。

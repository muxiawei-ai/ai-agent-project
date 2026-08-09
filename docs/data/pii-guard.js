/**
 * 脱敏检测 —— 全站唯一实现
 *
 * 两个用途：
 *   1. 页面载入 spine.local.js 之后自动扫描 window.JOURNEY_SPINE，
 *      发现明文 PII 时在页面顶部显示警示条。spine.local.js 是文档
 *      主动引导用户填真实对话数据的地方，此前该路径没有任何检测。
 *   2. 供回放剧场的导入口调用（window.PII_GUARD.scan）。
 *
 * 定位：防误粘贴、防误提交，不是防对抗——客户端校验可被绕过，
 * 不作为安全边界。
 *
 * 不检测姓名：中文姓名无可靠的形态特征，正则化必然大量误报，
 * 而一个天天误报的拦截器会被用户学会无视，比不拦更危险。姓名须人工脱敏。
 */
(function (global) {
  'use strict';

  function luhnOk(d) {
    var sum = 0, alt = false;
    for (var i = d.length - 1; i >= 0; i--) {
      var n = d.charCodeAt(i) - 48;
      if (alt) { n *= 2; if (n > 9) n -= 9; }
      sum += n; alt = !alt;
    }
    return sum % 10 === 0;
  }

  // 18 位身份证校验位（GB 11643，ISO 7064 MOD 11-2）
  function idCard18Ok(d) {
    var w = [7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2], sum = 0;
    for (var i = 0; i < 17; i++) sum += (d.charCodeAt(i) - 48) * w[i];
    return '10X98765432'.charAt(sum % 11) === d.charAt(17).toUpperCase();
  }

  function scan(raw) {
    var text = String(raw == null ? '' : raw);

    // 量词必须有上界：无上界的 [A-Za-z0-9._%+-]+@ 在不含 @ 的长串上会逐位
    // 回溯，复杂度 O(n²)——80KB 纯字母输入曾耗时 7.9 秒，足以冻结页面。
    // 长度上界取自 RFC 5321 的 local/domain 限制，不损失真实邮箱的召回。
    if (text.indexOf('@') !== -1) {
      var mail = text.match(/[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,255}\.[A-Za-z]{2,24}/);
      if (mail) return { kind: '邮箱', sample: mail[0] };
    }

    // 按人写号码的两种形态取出片段：连续数字，或 3~4 位一组的分组写法
    // （138 1234 5678、6222 0212 3456 7894）。
    //
    // 关键：整段长度必须恰好等于某类号码的长度才命中，不做子串滑窗。
    // 真实号码是独立 token，不会嵌在长数字块里；而滑窗会让长数字串
    // （日志、订单号、时间戳拼接）几乎必然误报——实测 60 位随机数字
    // 在滑窗实现下误报率 98%。
    var run = /(?:\+?86[\s-]?)?(?:\d{3,4}(?:[\s.-]\d{3,4})+|\d{5,}[Xx]?)/g, m;
    while ((m = run.exec(text)) !== null) {
      var shown = m[0].trim();
      var d = shown.replace(/[^\dXx]/g, '');
      if (/^86\d{11}$/.test(d)) d = d.slice(2);
      if (/^1[3-9]\d{9}$/.test(d)) return { kind: '手机号', sample: shown };
      if (d.length === 18 && idCard18Ok(d)) return { kind: '身份证号', sample: shown };
      if (d.length === 15 && /^[1-8]\d{7}(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])\d{3}$/.test(d)) {
        return { kind: '身份证号（一代）', sample: shown };
      }
      // 银行卡：长度、发卡行前缀、Luhn 校验位三者同时成立才算
      if (d.length >= 16 && d.length <= 19 &&
          /^(4|5[1-5]|6[024589]|3[47]|35)/.test(d) && luhnOk(d)) {
        return { kind: '银行卡号', sample: shown };
      }
    }
    return null;
  }

  /**
   * 深度遍历任意对象里的字符串字段并逐个扫描。
   * 返回首个命中，附带出问题的字段路径，便于直接定位到 spine.local.js 的哪一行。
   */
  function scanDeep(value, path, depth) {
    path = path || '$';
    depth = depth || 0;
    if (depth > 12) return null;
    if (typeof value === 'string') {
      var hit = scan(value);
      return hit ? { kind: hit.kind, sample: hit.sample, path: path } : null;
    }
    if (Array.isArray(value)) {
      for (var i = 0; i < value.length; i++) {
        var a = scanDeep(value[i], path + '[' + i + ']', depth + 1);
        if (a) return a;
      }
      return null;
    }
    if (value && typeof value === 'object') {
      for (var k in value) {
        if (!Object.prototype.hasOwnProperty.call(value, k)) continue;
        var o = scanDeep(value[k], path + '.' + k, depth + 1);
        if (o) return o;
      }
    }
    return null;
  }

  function showBanner(hit) {
    if (typeof document === 'undefined') return;
    var bar = document.createElement('div');
    bar.setAttribute('role', 'alert');
    bar.style.cssText = [
      'position:fixed', 'top:0', 'left:0', 'right:0', 'z-index:99999',
      'background:#7f1d1d', 'color:#fff', 'padding:12px 16px',
      'font:600 14px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif',
      'box-shadow:0 2px 12px rgba(0,0,0,.35)'
    ].join(';');
    bar.textContent =
      '⚠ 数据脊柱中检测到疑似未脱敏的' + hit.kind + '（位置 ' + hit.path +
      '，如「' + hit.sample.slice(0, 4) + '…」）。请先脱敏再使用；' +
      'spine.local.js 永远不要 commit、截图或通过 IM 传输。' +
      '注意本检测不识别姓名，姓名须自行脱敏。';
    var attach = function () { document.body.insertBefore(bar, document.body.firstChild); };
    if (document.body) attach();
    else document.addEventListener('DOMContentLoaded', attach);
  }

  function checkSpine() {
    // 只在本地数据真的覆盖了演示数据时才有意义；仓库内 spine.js 全为虚构数据。
    var spine = global.JOURNEY_SPINE;
    if (!spine) return null;
    var hit = scanDeep(spine, '$JOURNEY_SPINE');
    if (hit) showBanner(hit);
    return hit;
  }

  global.PII_GUARD = { scan: scan, scanDeep: scanDeep, checkSpine: checkSpine };

  if (typeof document !== 'undefined') checkSpine();

  if (typeof module !== 'undefined' && module.exports) {
    module.exports = global.PII_GUARD;
  }
})(typeof window !== 'undefined' ? window : globalThis);

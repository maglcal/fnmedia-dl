/**
 * 飞牛插件反馈 SDK（原生 JS，无依赖）
 *
 * 用法：
 *   <script src="feedback-sdk.js"
 *           data-endpoint="https://你的反馈中心域名"
 *           data-plugin="fnmedia-ext"
 *           data-version="1.2.0"></script>
 * 引入后页面右下角出现「反馈」按钮，点击弹出表单。
 *
 * 可选属性：
 *   data-position="left|right"   按钮位置，默认 right
 *   data-accent="#5b8cff"        主题色，默认与反馈中心后台一致
 *   data-privacy="..."           自定义隐私提示文案
 *
 * 或手动初始化：
 *   FeedbackSDK.init({ endpoint, plugin, version, position, accent, privacy })
 */
(function () {
  "use strict";

  var CFG = {
    endpoint: "",
    plugin: "",
    version: "",
    position: "right",
    accent: "#5b8cff",
    showContext: true,
    privacy: "",
  };

  // 与反馈中心管理后台（admin.html）保持同一套设计变量
  var T = {
    bgSoft: "#0f1320",
    card: "#131720",
    card2: "#181d28",
    line: "#242b38",
    lineSoft: "#1c2230",
    text: "#e9edf5",
    text2: "#b9c2d4",
    muted: "#7e8799",
    accent2: "#8b6cff",
  };

  var ICONS = {
    bug:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" ' +
      'stroke-linecap="round" stroke-linejoin="round"><path d="M8.5 7a3.5 3.5 0 0 1 7 0"/>' +
      '<rect x="7" y="8" width="10" height="9" rx="5"/><path d="M12 9v7M7 11.5H4M7 15.5H4' +
      'M17 11.5h3M17 15.5h3M9.5 4.5 8 3M14.5 4.5 16 3"/></svg>',
    idea:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" ' +
      'stroke-linecap="round" stroke-linejoin="round"><path d="M9.5 18h5M10.5 21h3"/>' +
      '<path d="M12 3a6 6 0 0 0-3.6 10.8c.6.5 1 1.1 1 1.8v.4h5.2v-.4c0-.7.4-1.3 1-1.8' +
      'A6 6 0 0 0 12 3Z"/></svg>',
    smile:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" ' +
      'stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="8.5"/>' +
      '<path d="M8.8 14c.8 1.2 1.9 1.8 3.2 1.8s2.4-.6 3.2-1.8M9.3 9.5h.01M14.7 9.5h.01"/></svg>',
    chat:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" ' +
      'stroke-linecap="round" stroke-linejoin="round"><path d="M20 15.5a2.5 2.5 0 0 1-2.5 2.5H9' +
      'l-4 3v-3.5A2.5 2.5 0 0 1 3 15V7.5A2.5 2.5 0 0 1 5.5 5h12A2.5 2.5 0 0 1 20 7.5Z"/>' +
      '<path d="M7.5 10.5h9M7.5 13.5h5"/></svg>',
    close:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" ' +
      'stroke-linecap="round"><path d="M6 6l12 12M18 6 6 18"/></svg>',
    check:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" ' +
      'stroke-linecap="round" stroke-linejoin="round"><path d="M4 12.5 9.5 18 20 6.5"/></svg>',
  };

  var toastEl = null;

  function el(tag, attrs, style) {
    var e = document.createElement(tag);
    if (attrs) for (var k in attrs) e.setAttribute(k, attrs[k]);
    if (style) for (var s in style) e.style[s] = style[s];
    return e;
  }

  // 把 hex 调亮/调暗，用于生成渐变的第二个色
  function shade(hex, pct) {
    var h = String(hex || "").replace("#", "");
    if (h.length === 3) h = h[0] + h[0] + h[1] + h[1] + h[2] + h[2];
    if (h.length !== 6 || /[^0-9a-f]/i.test(h)) return hex || T.text;
    var num = parseInt(h, 16);
    var r = Math.round(Math.min(255, Math.max(0, ((num >> 16) & 255) * (1 + pct))));
    var g = Math.round(Math.min(255, Math.max(0, ((num >> 8) & 255) * (1 + pct))));
    var b = Math.round(Math.min(255, Math.max(0, (num & 255) * (1 + pct))));
    return "#" + ((1 << 24) + (r << 16) + (g << 8) + b).toString(16).slice(1);
  }

  function rgba(hex, a) {
    var h = String(hex || "").replace("#", "");
    if (h.length === 3) h = h[0] + h[0] + h[1] + h[1] + h[2] + h[2];
    if (h.length !== 6 || /[^0-9a-f]/i.test(h)) return "rgba(91,140,255," + a + ")";
    var num = parseInt(h, 16);
    return "rgba(" + ((num >> 16) & 255) + "," + ((num >> 8) & 255) + "," + (num & 255) + "," + a + ")";
  }

  // 样式只注入一次，全部用 fsdk- 前缀 + #fsdk- 作用域，避免污染插件页面
  function injectStyle() {
    if (document.getElementById("fsdk-style")) return;
    var css =
      '#fsdk-root{--fsdk-a:' + CFG.accent + ';--fsdk-a2:' + shade(CFG.accent, -0.18) + ';' +
      '--fsdk-a-soft:' + rgba(CFG.accent, 0.16) + ';--fsdk-a-line:' + rgba(CFG.accent, 0.45) + ';' +
      '--fsdk-a-glow:' + rgba(CFG.accent, 0.55) + ';' +
      '--fsdk-bg-soft:' + T.bgSoft + ';--fsdk-card:' + T.card + ';--fsdk-card2:' + T.card2 + ';' +
      '--fsdk-line:' + T.line + ';--fsdk-line-soft:' + T.lineSoft + ';' +
      '--fsdk-text:' + T.text + ';--fsdk-text2:' + T.text2 + ';--fsdk-muted:' + T.muted + ';' +
      '--fsdk-a2-c:' + T.accent2 + ';}' +
      '#fsdk-root *{box-sizing:border-box}' +
      '#fsdk-root .fsdk-fab{position:fixed;bottom:24px;z-index:2147483000;display:inline-flex;' +
      'align-items:center;gap:7px;padding:9px 15px 9px 13px;border-radius:999px;cursor:pointer;' +
      'border:1px solid var(--fsdk-a-line);color:#fff;font-size:13px;font-weight:500;' +
      'font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Hiragino Sans GB",' +
      '"Microsoft YaHei",sans-serif;line-height:1.4;letter-spacing:.2px;' +
      'background:linear-gradient(135deg,var(--fsdk-a),var(--fsdk-a2));' +
      'box-shadow:0 10px 26px -12px var(--fsdk-a-glow),0 2px 8px rgba(0,0,0,.35);' +
      'transition:transform .16s ease,filter .16s ease,box-shadow .16s ease}' +
      '#fsdk-root .fsdk-fab svg{width:16px;height:16px;flex:none;opacity:.95}' +
      '#fsdk-root .fsdk-fab:hover{transform:translateY(-1px);filter:brightness(1.07);' +
      'box-shadow:0 14px 30px -12px var(--fsdk-a-glow),0 3px 10px rgba(0,0,0,.4)}' +
      '#fsdk-root .fsdk-fab:active{transform:translateY(0)}' +
      '#fsdk-root .fsdk-mask{position:fixed;inset:0;z-index:2147483000;display:flex;' +
      'align-items:center;justify-content:center;padding:16px;background:rgba(6,8,14,.62);' +
      '-webkit-backdrop-filter:blur(6px);backdrop-filter:blur(6px);animation:fsdk-fade .18s ease}' +
      '#fsdk-root .fsdk-card{position:relative;display:flex;flex-direction:column;width:478px;' +
      'max-width:100%;max-height:88vh;overflow:hidden;background:var(--fsdk-card);color:var(--fsdk-text);' +
      'border:1px solid var(--fsdk-line);border-radius:14px;' +
      'box-shadow:0 1px 2px rgba(0,0,0,.35),0 24px 64px -24px rgba(0,0,0,.92);' +
      'font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Hiragino Sans GB",' +
      '"Microsoft YaHei",sans-serif;font-size:14px;line-height:1.6;text-align:left;' +
      'animation:fsdk-pop .2s cubic-bezier(.2,.8,.3,1)}' +
      '#fsdk-root .fsdk-head{display:flex;align-items:flex-start;gap:11px;padding:16px 16px 14px;' +
      'border-bottom:1px solid var(--fsdk-line-soft);' +
      'background:linear-gradient(180deg,var(--fsdk-card2),var(--fsdk-card))}' +
      '#fsdk-root .fsdk-ico{width:34px;height:34px;flex:none;display:flex;align-items:center;' +
      'justify-content:center;border-radius:10px;color:var(--fsdk-a);' +
      'background:linear-gradient(135deg,var(--fsdk-a-soft),' + rgba(T.accent2, 0.14) + ');' +
      'border:1px solid var(--fsdk-a-line)}' +
      '#fsdk-root .fsdk-ico svg{width:18px;height:18px}' +
      '#fsdk-root .fsdk-title{font-size:15px;font-weight:600;letter-spacing:.2px;line-height:1.35}' +
      '#fsdk-root .fsdk-sub{font-size:12px;color:var(--fsdk-muted);margin-top:3px;line-height:1.55}' +
      '#fsdk-root .fsdk-x{margin-left:auto;width:28px;height:28px;flex:none;display:flex;' +
      'align-items:center;justify-content:center;padding:0;border-radius:8px;cursor:pointer;' +
      'background:transparent;border:1px solid transparent;color:var(--fsdk-muted);transition:.15s}' +
      '#fsdk-root .fsdk-x svg{width:14px;height:14px}' +
      '#fsdk-root .fsdk-x:hover{background:#1d2330;border-color:var(--fsdk-line);color:var(--fsdk-text)}' +
      '#fsdk-root .fsdk-body{padding:16px 16px 6px;overflow-y:auto;overscroll-behavior:contain}' +
      '#fsdk-root .fsdk-field{margin-bottom:14px}' +
      '#fsdk-root .fsdk-label{display:block;font-size:12px;font-weight:500;color:var(--fsdk-muted);' +
      'margin-bottom:6px;letter-spacing:.2px}' +
      '#fsdk-root .fsdk-label i{font-style:normal;color:#5f6a7d;font-weight:400}' +
      '#fsdk-root .fsdk-types{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}' +
      '#fsdk-root .fsdk-type{display:flex;flex-direction:column;align-items:center;gap:5px;' +
      'padding:10px 6px 9px;border-radius:10px;cursor:pointer;font-family:inherit;' +
      'background:var(--fsdk-bg-soft);border:1px solid var(--fsdk-line);color:var(--fsdk-text2);' +
      'font-size:12px;line-height:1.3;transition:border-color .16s,background .16s,color .16s}' +
      '#fsdk-root .fsdk-type svg{width:17px;height:17px;opacity:.7;transition:opacity .16s}' +
      '#fsdk-root .fsdk-type:hover{border-color:#39435a;color:var(--fsdk-text)}' +
      '#fsdk-root .fsdk-type.on{background:var(--fsdk-a-soft);border-color:var(--fsdk-a-line);' +
      'color:var(--fsdk-text)}' +
      '#fsdk-root .fsdk-type.on svg{color:var(--fsdk-a);opacity:1}' +
      '#fsdk-root .fsdk-input,#fsdk-root .fsdk-area{display:block;width:100%;padding:9px 12px;' +
      'background:var(--fsdk-bg-soft);border:1px solid var(--fsdk-line);border-radius:10px;' +
      'color:var(--fsdk-text);font-size:13px;font-family:inherit;line-height:1.6;' +
      'transition:border-color .16s,box-shadow .16s}' +
      '#fsdk-root .fsdk-area{resize:vertical;min-height:96px}' +
      '#fsdk-root .fsdk-input::placeholder,#fsdk-root .fsdk-area::placeholder{color:#5f6a7d}' +
      '#fsdk-root .fsdk-input:focus,#fsdk-root .fsdk-area:focus{outline:none;' +
      'border-color:var(--fsdk-a-line);box-shadow:0 0 0 3px var(--fsdk-a-soft)}' +
      '#fsdk-root .fsdk-foot{display:flex;align-items:center;gap:10px;padding:13px 16px 15px;' +
      'border-top:1px solid var(--fsdk-line-soft);background:var(--fsdk-card)}' +
      '#fsdk-root .fsdk-hint{font-size:11.5px;color:#5f6a7d;line-height:1.5;margin-right:auto}' +
      '#fsdk-root .fsdk-btn{display:inline-flex;align-items:center;justify-content:center;gap:6px;' +
      'padding:8px 16px;border-radius:10px;cursor:pointer;font-size:13px;font-weight:500;' +
      'font-family:inherit;white-space:nowrap;transition:border-color .16s,color .16s,' +
      'background .16s,transform .1s,filter .16s}' +
      '#fsdk-root .fsdk-btn.ghost{background:transparent;border:1px solid var(--fsdk-line);' +
      'color:var(--fsdk-text2)}' +
      '#fsdk-root .fsdk-btn.ghost:hover{border-color:#39435a;color:var(--fsdk-text);background:#1d2330}' +
      '#fsdk-root .fsdk-btn.primary{background:linear-gradient(135deg,var(--fsdk-a),var(--fsdk-a2));' +
      'border:1px solid transparent;color:#fff;padding:8px 20px;' +
      'box-shadow:0 6px 18px -10px var(--fsdk-a-glow)}' +
      '#fsdk-root .fsdk-btn.primary:hover{filter:brightness(1.07)}' +
      '#fsdk-root .fsdk-btn:active{transform:translateY(1px)}' +
      '#fsdk-root .fsdk-btn:disabled{opacity:.55;cursor:not-allowed;transform:none;filter:none}' +
      '#fsdk-root .fsdk-toast{position:fixed;left:50%;bottom:92px;transform:translateX(-50%);' +
      'display:flex;align-items:center;gap:8px;padding:9px 15px;max-width:82vw;z-index:2147483001;' +
      'background:rgba(19,23,32,.97);border:1px solid var(--fsdk-line);border-radius:10px;' +
      'color:var(--fsdk-text);font-size:13px;line-height:1.5;pointer-events:none;opacity:0;' +
      'box-shadow:0 12px 32px -12px rgba(0,0,0,.9);transition:opacity .2s ease,transform .2s ease;' +
      'font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}' +
      '#fsdk-root .fsdk-toast.show{opacity:1;transform:translateX(-50%) translateY(-4px)}' +
      '#fsdk-root .fsdk-toast svg{width:15px;height:15px;flex:none;color:#3fb950}' +
      '#fsdk-root .fsdk-toast.err svg{color:#f85149}' +
      '@keyframes fsdk-fade{from{opacity:0}to{opacity:1}}' +
      '@keyframes fsdk-pop{from{opacity:0;transform:translateY(8px) scale(.985)}' +
      'to{opacity:1;transform:none}}' +
      '@keyframes fsdk-sheet{from{opacity:0;transform:translateY(24px)}to{opacity:1;transform:none}}' +
      '@media (max-width:520px){' +
      '#fsdk-root .fsdk-mask{padding:0;align-items:flex-end}' +
      '#fsdk-root .fsdk-card{width:100%;max-height:92vh;border-radius:16px 16px 0 0;' +
      'border-bottom:none;animation:fsdk-sheet .22s cubic-bezier(.2,.8,.3,1)}' +
      '#fsdk-root .fsdk-head{padding:15px 15px 13px}' +
      '#fsdk-root .fsdk-body{padding:14px 15px 4px}' +
      '#fsdk-root .fsdk-foot{padding:12px 15px calc(14px + env(safe-area-inset-bottom));' +
      'flex-wrap:wrap}' +
      '#fsdk-root .fsdk-hint{width:100%;margin:0 0 10px}' +
      '#fsdk-root .fsdk-btn.ghost{flex:1}' +
      '#fsdk-root .fsdk-btn.primary{flex:1.4}' +
      '#fsdk-root .fsdk-fab{bottom:18px}' +
      '}' +
      '@media (prefers-reduced-motion:reduce){' +
      '#fsdk-root .fsdk-mask,#fsdk-root .fsdk-card{animation:none}' +
      '}';

    var st = el("style", { id: "fsdk-style", type: "text/css" });
    st.appendChild(document.createTextNode(css));
    (document.head || document.documentElement).appendChild(st);

    var root = document.getElementById("fsdk-root");
    if (!root) {
      root = el("div", { id: "fsdk-root" });
      document.body.appendChild(root);
    }
  }

  function root() {
    return document.getElementById("fsdk-root") || document.body;
  }

  function toast(msg, isErr) {
    if (!toastEl) {
      toastEl = el("div", { class: "fsdk-toast", role: "status", "aria-live": "polite" });
      root().appendChild(toastEl);
    }
    toastEl.className = "fsdk-toast" + (isErr ? " err" : "");
    toastEl.innerHTML =
      (isErr
        ? '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" ' +
          'stroke-linecap="round"><circle cx="12" cy="12" r="9"/><path d="M12 7.5v5.5M12 16.5h.01"/></svg>'
        : ICONS.check) + "<span></span>";
    toastEl.querySelector("span").textContent = msg;
    // 强制重排，保证连续提示也能重放动画
    void toastEl.offsetWidth;
    toastEl.classList.add("show");
    clearTimeout(toast._t);
    toast._t = setTimeout(function () { toastEl.classList.remove("show"); }, isErr ? 2600 : 2200);
  }

  // 采集上下文：尽力而为，取不到就空
  function collectContext() {
    var ctx = {
      os_version: "",
      locale: navigator.language || "",
      page: location.href,
      user_id: "",
      username: "",
    };
    try {
      // 飞牛微应用若注入全局身份，可在此读取（不同版本字段可能不同，做兼容）
      if (window.TRIM_USER) {
        ctx.user_id = window.TRIM_USER.userid || window.TRIM_USER.id || "";
        ctx.username = window.TRIM_USER.username || window.TRIM_USER.name || "";
      }
    } catch (e) {}
    try {
      // 尝试从 URL 或 meta 拿系统版本（宿主可能注入）
      var m = document.querySelector('meta[name="fnos-version"]');
      if (m) ctx.os_version = m.getAttribute("content") || "";
    } catch (e) {}
    return ctx;
  }

  var ESC_HANDLER = null;

  function buildModal() {
    injectStyle();

    var mask = el("div", { class: "fsdk-mask", role: "dialog", "aria-modal": "true" });

    var card = el("div", { class: "fsdk-card" });
    card.innerHTML =
      '<div class="fsdk-head">' +
      '<div class="fsdk-ico">' + ICONS.chat + "</div>" +
      "<div>" +
      '<div class="fsdk-title">提交反馈</div>' +
      '<div class="fsdk-sub">' +
      (CFG.privacy || "反馈会提交到开发者服务器，请勿填写密码等敏感信息。") +
      "</div></div>" +
      '<button class="fsdk-x" type="button" aria-label="关闭">' + ICONS.close + "</button>" +
      "</div>" +
      '<div class="fsdk-body">' +
      '<div class="fsdk-field"><span class="fsdk-label">类型</span>' +
      '<div class="fsdk-types" id="fsdk-types"></div></div>' +
      '<div class="fsdk-field"><label class="fsdk-label" for="fsdk-title">标题</label>' +
      '<input class="fsdk-input" id="fsdk-title" maxlength="120" ' +
      'placeholder="一句话描述你遇到的问题或想法"></div>' +
      '<div class="fsdk-field"><label class="fsdk-label" for="fsdk-content">详细描述</label>' +
      '<textarea class="fsdk-area" id="fsdk-content" rows="4" maxlength="5000" ' +
      'placeholder="发生了什么 / 你期望怎样"></textarea></div>' +
      '<div class="fsdk-field"><label class="fsdk-label" for="fsdk-contact">' +
      "联系方式 <i>选填</i></label>" +
      '<input class="fsdk-input" id="fsdk-contact" maxlength="120" ' +
      'placeholder="邮箱 / IM，方便回复你"></div>' +
      // 蜜罐字段：正常人看不见也不会填
      '<input id="fsdk-website" type="text" tabindex="-1" autocomplete="off" ' +
      'style="position:absolute;left:-9999px;width:1px;height:1px;opacity:0" aria-hidden="true">' +
      "</div>" +
      '<div class="fsdk-foot">' +
      '<div class="fsdk-hint">将自动附带插件版本与当前页面信息</div>' +
      '<button class="fsdk-btn ghost" id="fsdk-cancel" type="button">取消</button>' +
      '<button class="fsdk-btn primary" id="fsdk-submit" type="button">提交</button>' +
      "</div>";

    mask.appendChild(card);
    root().appendChild(mask);

    // 类型选择
    var types = [
      { v: "issue", t: "问题", icon: ICONS.bug },
      { v: "suggestion", t: "建议", icon: ICONS.idea },
      { v: "experience", t: "体验", icon: ICONS.smile },
    ];
    var chosen = "issue";
    var typeWrap = card.querySelector("#fsdk-types");
    types.forEach(function (tp, i) {
      var b = el("button", { class: "fsdk-type" + (i === 0 ? " on" : ""), type: "button" });
      b.innerHTML = tp.icon + "<span>" + tp.t + "</span>";
      b.onclick = function () {
        chosen = tp.v;
        Array.prototype.forEach.call(typeWrap.children, function (c, ci) {
          c.className = "fsdk-type" + (ci === i ? " on" : "");
        });
      };
      typeWrap.appendChild(b);
    });

    function close() {
      if (ESC_HANDLER) {
        document.removeEventListener("keydown", ESC_HANDLER, true);
        ESC_HANDLER = null;
      }
      mask.remove();
    }
    card.querySelector(".fsdk-x").onclick = close;
    card.querySelector("#fsdk-cancel").onclick = close;
    mask.addEventListener("click", function (e) { if (e.target === mask) close(); });

    // Esc 关闭。用捕获阶段，避免被宿主页面自己的快捷键拦掉
    ESC_HANDLER = function (e) {
      if (e.key === "Escape" || e.keyCode === 27) {
        e.stopPropagation();
        close();
      }
    };
    document.addEventListener("keydown", ESC_HANDLER, true);

    card.querySelector("#fsdk-submit").onclick = function () {
      var title = card.querySelector("#fsdk-title").value.trim();
      var content = card.querySelector("#fsdk-content").value.trim();
      var contact = card.querySelector("#fsdk-contact").value.trim();
      var honeypot = card.querySelector("#fsdk-website").value;

      if (!title) { toast("请填写标题", true); return; }
      if (!content) { toast("请填写详细描述", true); return; }

      var btn = this;
      btn.disabled = true;
      btn.textContent = "提交中…";

      FeedbackSDK.submit({
        type: chosen, title: title, content: content, contact: contact,
        website: honeypot,
        context: CFG.showContext ? collectContext() : {},
      }).then(function (res) {
        if (res && res.ok) {
          close();
          toast("已提交，感谢反馈！");
        } else {
          throw new Error("提交失败");
        }
      }).catch(function () {
        btn.disabled = false;
        btn.textContent = "提交";
        toast("提交失败，请稍后重试", true);
      });
    };

    setTimeout(function () {
      var t = card.querySelector("#fsdk-title");
      if (t) t.focus();
    }, 50);
  }

  function buildButton() {
    if (document.querySelector("#fsdk-root .fsdk-fab")) return;
    injectStyle();
    var b = el("button", {
      class: "fsdk-fab",
      type: "button",
      title: "提交问题 · 建议 · 体验",
      "aria-label": "提交反馈",
    });
    b.style.right = CFG.position === "left" ? "auto" : "24px";
    b.style.left = CFG.position === "left" ? "24px" : "auto";
    b.innerHTML = ICONS.chat + "<span>反馈</span>";
    b.onclick = buildModal;
    root().appendChild(b);
  }

  var FeedbackSDK = {
    init: function (opts) {
      if (opts) for (var k in opts) if (opts[k] !== undefined) CFG[k] = opts[k];
      if (!CFG.endpoint || !CFG.plugin) {
        console.error("[FeedbackSDK] 缺少 endpoint 或 plugin 配置");
        return;
      }
      CFG.endpoint = CFG.endpoint.replace(/\/+$/, "");
      if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", buildButton);
      } else {
        buildButton();
      }
    },

    // 供插件自行调用（不弹默认表单时）
    submit: function (payload) {
      var url = CFG.endpoint + "/api/feedback";
      var body = Object.assign({
        plugin: CFG.plugin,
        plugin_version: CFG.version,
        type: "issue",
        title: "",
        content: "",
        contact: "",
        context: {},
      }, payload);

      return fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      }).then(function (r) {
        if (!r.ok) throw new Error("HTTP " + r.status);
        return r.json();
      });
    },
  };

  window.FeedbackSDK = FeedbackSDK;

  // 自动从 script 标签 data-* 初始化
  (function auto() {
    var s = document.currentScript;
    if (!s) {
      var all = document.getElementsByTagName("script");
      for (var i = 0; i < all.length; i++) {
        if (/feedback-sdk(\.min)?\.js/.test(all[i].src)) { s = all[i]; break; }
      }
    }
    if (!s) return;
    var endpoint = s.getAttribute("data-endpoint");
    var plugin = s.getAttribute("data-plugin");
    if (endpoint && plugin) {
      FeedbackSDK.init({
        endpoint: endpoint,
        plugin: plugin,
        version: s.getAttribute("data-version") || "",
        position: s.getAttribute("data-position") || "right",
        accent: s.getAttribute("data-accent") || CFG.accent,
        privacy: s.getAttribute("data-privacy") || "",
      });
    }
  })();
})();

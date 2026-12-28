"use strict";
const one = selector => document.querySelector(selector);
const menu = one(".menu");
function toggleMenu(open) {
  one("nav").classList.toggle("open", open);
  menu.setAttribute("aria-expanded", String(open));
}
menu.onclick = () => toggleMenu(!one("nav").classList.contains("open"));
one("nav").onclick = () => toggleMenu(false);
document.addEventListener("keydown", e => { if (e.key === "Escape") toggleMenu(false); });

if (one("#unlock")) {
  const mock = "Tide!47_Vault";
  let timer;
  function hideDemo() {
    one("#secret").textContent = "••••••••••";
    one("#reveal").textContent = "显示示例密码";
    one("#reveal").setAttribute("aria-pressed","false");
    window.clearTimeout(timer);
  }
  one("#unlock").onclick = () => {
    one("#locked").hidden = true;
    one("#unlocked").hidden = false;
    one("#reveal").focus({preventScroll:true});
  };
  one("#relock").onclick = () => {
    hideDemo();
    one("#locked").hidden = false;
    one("#unlocked").hidden = true;
    one("#unlock").focus({preventScroll:true});
  };
  one("#reveal").onclick = () => {
    if (one("#secret").textContent === mock) return hideDemo();
    one("#secret").textContent = mock;
    one("#reveal").textContent = "隐藏示例密码";
    one("#reveal").setAttribute("aria-pressed","true");
    timer = window.setTimeout(hideDemo,10000);
  };
  const directions = document.querySelectorAll("[data-flow]");
  for (const button of directions) button.onclick = () => {
    for (const tab of directions) {
      tab.setAttribute("aria-pressed", String(tab === button));
      document.getElementById(tab.dataset.flow).hidden = tab !== button;
    }
  };
  const entry = "示例邮箱\n\ndemo@example.com\n" + mock + "\n我的收藏";
  const stages = [
    ["电脑 · 本机解锁", entry, "示例条目在本机解锁。保存时，应用先在本机加密密码库，再通过 HTTPS 上传。"],
    [one("#stage").textContent, one("#payload").textContent, one("#explanation").textContent],
    ["手机 · 本机解锁", entry, "手机下载加密文件后，用主密码在本机解锁。坚果云的应用密码只授权网盘访问，不能解密密码库。"]
  ];
  const buttons = document.querySelectorAll("[data-stage]");
  for (const b of buttons) b.onclick = () => {
    buttons.forEach(btn => btn.setAttribute("aria-pressed",String(btn === b)));
    const [title, payload, detail] = stages[Number(b.dataset.stage)];
    one("#stage").textContent = title;
    one("#payload").textContent = payload;
    one("#explanation").textContent = detail;
  };
  if (!/Windows/.test(navigator.userAgent)) {
    const target = /Android/.test(navigator.userAgent) ? "#android" : /Macintosh/.test(navigator.userAgent) ? "#arm" : "";
    one("#quick").href = "releases.html" + target;
    one("#quick").lastChild.textContent = target === "#android" ? "下载 Android 版" : "选择下载版本";
    one(".actions .link").textContent = "加密流程 ↓";
    one(".actions .link").href = "#privacy";
  }
}
for (const b of document.querySelectorAll(".copy")) b.onclick = async () => {
  const code = b.previousElementSibling;
  try {
    await navigator.clipboard.writeText(code.textContent);
    b.textContent = "已复制";
  } catch {
    const range = document.createRange();
    range.selectNodeContents(code);
    getSelection().removeAllRanges();
    getSelection().addRange(range);
    b.textContent = "已选中";
  }
  setTimeout(() => b.textContent = "复制",2200);
};

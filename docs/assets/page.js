const feedback = document.getElementById("feedback");
let feedbackTimeout;

function announce(message) {
  clearTimeout(feedbackTimeout);
  feedback.textContent = message;
  feedbackTimeout = setTimeout(() => { feedback.textContent = ""; }, 3200);
}

for (const button of document.querySelectorAll("[data-copy]")) {
  const source = document.getElementById(button.dataset.copy);
  if (!source) continue;
  const icon = button.querySelector("use");
  const label = source.id === "install-command" ? "安装命令" : "接入提示词";
  let resetIcon;

  function showCopyIcon() {
    icon.setAttribute("href", "#copy");
    button.classList.remove("copied");
  }

  button.hidden = false;
  button.addEventListener("click", async () => {
    clearTimeout(resetIcon);
    showCopyIcon();
    try {
      await navigator.clipboard.writeText(source.textContent);
      icon.setAttribute("href", "#tick");
      button.classList.add("copied");
      announce(label + "已复制");
      resetIcon = setTimeout(showCopyIcon, 2000);
    } catch {
      source.scrollIntoView({ block: "center", behavior: "instant" });
      const selection = window.getSelection();
      if (selection) {
        const range = document.createRange();
        range.selectNodeContents(source);
        selection.removeAllRanges();
        selection.addRange(range);
      }
      announce("未能自动复制，请手动复制" + label);
    }
  });
}
